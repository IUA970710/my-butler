#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CI 任务结果原子提交（A70 根治"push 被拒静默丢通知"）。

事故（2026-11-30 23:30 机票命中 ¥740 却没弹窗）：
  scheduled.yml 的任务在 checkout 后写好了 flight.html + notices.json，邮件
  也在脚本内直发成功；但提交环节用裸 `git commit && git push`，撞上本机
  publish_app.py 在 checkout 之后抢推的 commit（38a22be0）→ push 被拒
  `fetch first`，而该步骤 `continue-on-error: true` 把失败吞掉 → 整批结果
  （含写好的机票命中通知）静默丢失。APP 轮询云端自然没有新通知可弹，
  用户只能杀进程重开才重新加载报告。

根因：A26/A35 早已为"本机发布"确立了 Git Data API 原子提交 + 重取 HEAD
重试的机制，但云端 CI 的提交环节没跟上，仍是裸 git push。本机与云端
并发写同一批 backend/data/ 文件是常态（本机早报 08:40/23:32），冲突必然
发生，必须双方都用可重试的原子提交。

本工具在 scheduled.yml 的 Commit results 步骤被调用：
  1. 用 Git Data API 一次原子提交（blob→tree→commit→ref），不依赖工作区；
  2. notices.json 提交前按 id 合并云端最新版本，绝不覆盖其他写入方的新通知；
  3. 冲突（PATCH ref 409）自动重试 3 次，每次重取最新 HEAD；
  4. 任一失败非零退出 → CI 红灯，绝不静默吞结果。

用法：
  python tools/ci_commit_results.py --message "chore: task results ..."
"""
import os
import sys
import json
import time
import base64
import argparse
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from _common import (GITHUB_API, DEFAULT_REPO, github_token, gh_headers)  # noqa: E402
# A263 PII 门禁
from pii_enforce import enforce_files, PIIBlocked  # noqa: E402

REPO = os.environ.get('GITHUB_REPO', DEFAULT_REPO)
BRANCH = os.environ.get('GITHUB_BRANCH', 'master')
NOTICES_REL = 'backend/data/notifications/notices.json'
DATA_PREFIX = 'backend/data/'

# A117（2026-12-04 23:34 用户截图双弹）：双通道并行 run 各自 checkout、
# 各自写通知，_slot_done 读的 runs jsonl 因 commit 时序差看不到对方 → 幂等失效，
# 同一份内容弹两次（23:31:34 与 23:33:40 逐字雷同；11-30 14:00 也发生过）。
# 在「所有写入方最后的收敛点」按内容去重：同 task_id+title+body 在
# DEDUP_WINDOW_SEC 秒内只保留最早一条。不影响 A113 每档必弹（各档标题不同）、
# 不影响天气/ETF 每日通知（间隔 24h）。
DEDUP_WINDOW_SEC = 600


def dedup_notices(arr: list[dict], window_sec: int = DEDUP_WINDOW_SEC) -> tuple[list[dict], int]:
    """按 (task_id, title, body) 在时间窗内去重，保留最早一条。

    返回 (去重后列表, 丢弃条数)。无 created_at 的脏数据各自独立保留，
    绝不因为解析失败而误删通知。
    """
    from datetime import datetime

    def ts(v):
        try:
            d = datetime.fromisoformat(v)
            return d.timestamp() if d.tzinfo else d.replace(tzinfo=datetime.now().astimezone().tzinfo).timestamp()
        except Exception:
            return None

    rows = sorted(arr, key=lambda n: (n.get('created_at') or '', n.get('id') or ''))
    kept: list[dict] = []
    last_at: dict[tuple, float] = {}
    dropped = 0
    for n in rows:
        key = (n.get('task_id', ''), n.get('title', ''), n.get('body', ''))
        t = ts(n.get('created_at', ''))
        if t is None or key in ('', '', ''):
            kept.append(n)
            continue
        prev = last_at.get(key)
        if prev is not None and 0 <= t - prev <= window_sec:
            dropped += 1
            continue
        kept.append(n)
        last_at[key] = t
    return kept, dropped
# A111：机票 state 不在 backend/data/ 下，A70 的自动提交范围漏掉它——
# 导致 check.py 写的去重水位(alerts/alert_px)与 fare_lows 从不落云端，
# 下一个任务全新 checkout 读到旧 state → 12h 去重失效 + 同一破纪录反复播报。
# 这两个 state 必须与通知一起原子提交，且提交前同样要合并云端最新版本。
STATE_FILES = [
    'backend/scripts/rebuild/flight/state.json',
    'backend/scripts/rebuild/flight/state_return.json',
]
MAX_RETRY = 3


def log(msg):
    print('[ci-commit] ' + str(msg), flush=True)


def collect_files(explicit=None, with_notices=True, with_state=True):
    """汇总本轮要提交的文件（A246：抽成纯函数，显式/默认路径同一套收集规则）。

    可测性铁律：A245 的 untracked 盲区之所以能藏 3 天，是因为收集逻辑埋在
    main() 里无法行为断言。抽出来后守卫可直接喂 untracked 文件验证两条路径。
    """
    files = list(explicit or [])
    if not files:
        # CI 环境：checkout 后任务改了 backend/data/，git diff 列出变更文件。
        import subprocess
        out = subprocess.check_output(
            ['git', 'diff', '--name-only', 'HEAD', '--', DATA_PREFIX],
            cwd=PROJECT, text=True).strip()
        files = [f for f in out.splitlines() if f.startswith(DATA_PREFIX)]
        # A245：untracked 的 custom-* runs jsonl 不在 git diff 里，必须并收集。
        new_out = subprocess.check_output(
            ['git', 'ls-files', '--others', '--exclude-standard', '--', DATA_PREFIX],
            cwd=PROJECT, text=True).strip()
        files += [f for f in new_out.splitlines() if f.startswith(DATA_PREFIX)]
    # A111/A246：state 水位文件在所有路径纳入，显式 --files 不绕过。
    # A248：build-apk 场景用 --no-state opt-out——它只回填 manifest，checkout
    # 的 state 可能落后于并发提交时的 HEAD，写回等于用旧水位覆盖云端新水位。
    if with_state:
        for st in STATE_FILES:
            if os.path.isfile(os.path.join(PROJECT, st)):
                files.append(st)
    # A84：--no-notices 场景（build-apk 回填 manifest）不纳入旧通知。
    if with_notices and NOTICES_REL not in files:
        files.append(NOTICES_REL)
    return sorted(set(files))


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', required=True)
    ap.add_argument('--files', nargs='*', default=None,
                    help='要提交的文件（相对仓库根）；省略则用 git diff --name-only')
    ap.add_argument('--no-notices', action='store_true',
                    help='A84：不强制纳入 notices.json。build-apk.yml 回填 manifest 时用——'
                         'CI checkout 的 notices 是旧的，纳入会覆盖云端新通知。')
    ap.add_argument('--no-state', action='store_true',
                    help='A248：不纳入 flight state。build-apk 只回填 manifest，'
                         'checkout 的 state 可能落后于并发 HEAD，写回会覆盖云端新水位。')
    a = ap.parse_args(argv)

    tok = github_token(PROJECT)
    if not tok:
        log('ERROR: 无 GitHub 凭据，无法原子提交结果')
        return 2

    files = collect_files(a.files, with_notices=not a.no_notices,
                          with_state=not a.no_state)
    log('提交文件(%d): %s' % (len(files), ', '.join(files)))

    # A263 PII 门禁：CI 通道走 Git Data API，pre-push 不触发。上传前逐文件拦截，
    # CI 无本地黑名单时靠通用模式（邮箱/坐标字段）兜底，命中即拒绝提交。
    try:
        scanned = enforce_files(files)
        log('PII 门禁通过：%d 文件零命中' % scanned)
    except PIIBlocked as exc:
        log('ERROR: %s' % exc)
        return 2

    base = GITHUB_API + '/repos/' + REPO
    headers = gh_headers(tok, 'ci-commit-results')

    def call(method, path, body=None):
        data = json.dumps(body).encode('utf-8') if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers=dict(headers, **({'Content-Type': 'application/json'}
                                                              if data else {})))
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None

    def cloud_notices():
        """读当前远端 HEAD 的 notices.json，按 id 合并本地，防并发覆盖。"""
        url = base + '/contents/' + NOTICES_REL
        req = urllib.request.Request(url, headers=dict(
            headers, **{'Accept': 'application/vnd.github.raw+json'}))
        with urllib.request.urlopen(req, timeout=30) as resp:
            cloud = json.loads(resp.read())
        local_path = os.path.join(PROJECT, NOTICES_REL)
        local = json.loads(open(local_path, encoding='utf-8').read())
        known = {n.get('id') for n in local}
        merged = [n for n in cloud if n.get('id') not in known] + local
        merged.sort(key=lambda n: n.get('created_at', ''))
        # A117：双通道并行 run 各写一条雷同通知，合并时按内容去重，
        # 保留最早一条（先落库的那条），杜绝同内容弹两次。
        merged, dropped = dedup_notices(merged)
        if dropped:
            log('双弹去重: 丢弃 %d 条同内容重复通知（A117）' % dropped)
        return merged[-500:]

    last_err = None
    for attempt in range(1, MAX_RETRY + 1):
        try:
            # 每次重试都重取最新 HEAD——本机若在这期间抢推，自动消解冲突。
            ref = call('GET', '/git/ref/heads/' + BRANCH)
            head = ref['object']['sha']
            tree_items = []
            for rel in files:
                abs_path = os.path.join(PROJECT, rel)
                if not os.path.isfile(abs_path):
                    continue
                if rel == NOTICES_REL:
                    try:
                        merged = cloud_notices()
                        raw = json.dumps(merged, ensure_ascii=False, indent=2).encode('utf-8')
                        log('notices 合并云端: %d 条' % len(merged))
                    except Exception as exc:
                        # 云端合并失败绝不能用 checkout 的旧本地副本覆盖远端，
                        # 否则会静默删掉本机发布器/另一 workflow 期间新增的通知。
                        # 抛出后由外层重试整轮原子提交（最多 MAX_RETRY 次）。
                        raise RuntimeError(
                            '云端通知合并失败，拒绝以本地快照覆盖远端: %s' % str(exc)[:120]
                        ) from exc
                else:
                    raw = open(abs_path, 'rb').read()
                content = base64.b64encode(raw).decode('ascii')
                blob = call('POST', '/git/blobs', {'content': content, 'encoding': 'base64'})
                tree_items.append({'path': rel, 'mode': '100644',
                                   'type': 'blob', 'sha': blob['sha']})
            tree = call('POST', '/git/trees', {'base_tree': head, 'tree': tree_items})
            # 幂等：若新 tree 与远端 HEAD tree 完全相同，说明本轮无可提交变更
            # （notices 合并后也与云端一致），跳过提交，避免空 commit 刷屏。
            head_tree = call('GET', '/git/commits/' + head)['tree']['sha']
            if tree['sha'] == head_tree:
                log('无实质变更（tree 与远端一致），跳过提交')
                return 0
            commit = call('POST', '/git/commits',
                          {'message': a.message, 'tree': tree['sha'], 'parents': [head]})
            call('PATCH', '/git/refs/heads/' + BRANCH,
                 {'sha': commit['sha'], 'force': False})
            log('原子提交成功 %s（%d 文件，第 %d 次）' % (commit['sha'][:8], len(tree_items), attempt))
            return 0
        except urllib.error.HTTPError as exc:
            last_err = exc
            log('第 %d 次 HTTP %d：%s' % (attempt, exc.code, str(exc)[-160:]))
        except Exception as exc:
            last_err = exc
            log('第 %d 次失败：%s' % (attempt, str(exc)[-160:]))
        if attempt < MAX_RETRY:
            time.sleep(2 * attempt)
    log('ERROR: 原子提交 %d 次均失败，结果未落云端：%s' % (MAX_RETRY, str(last_err)[-200:]))
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
