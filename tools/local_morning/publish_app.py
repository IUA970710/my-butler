#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把本地早报执行结果发布到私有仓库，供 APP 轮询通知 + 拉取新报告。

背景（2026-11-27 APP 无弹窗 + 数据旧事故）：
  云端 cron 延迟 1~1.5h 超出调度窗口 window=6min，任务全部 executed=0，
  导致 notices.json 长期没有新条目（APP 不弹窗）、报告不入仓（APP 看旧数据）。
  本地 08:25 点火器准时执行，故由它承担"写通知 + 更新 manifest + 推 data"职责。
  这样本地一次执行同时喂饱邮件与 APP，数据源重新合一。

设计要点：
  1) 通知 id 按"日期+任务"幂等，08:25/08:40/唤醒补跑重复触发不会重复弹窗；
  2) created_at 用 +08:00（遵守机票通知时区 P0 教训，APP 严格解析）；
  3) 推送前 git pull --rebase，避免覆盖云端 CI 的提交；
  4) 重算 manifest，保证 freshness 守卫绿；
  5) 任何失败都非零退出，让 guard 能感知并告警。
"""
import os
import sys
import json
import time
import base64
import subprocess
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.normpath(os.path.join(HERE, '..', '..'))
BACKEND = os.path.join(PROJECT, 'backend')
DATA = os.path.join(BACKEND, 'data')
STATE = os.path.join(BACKEND, 'scripts', 'rebuild', 'guard', 'state.json')

sys.path.insert(0, os.path.join(BACKEND, 'src'))
sys.path.insert(0, os.path.join(BACKEND, 'scripts', 'shared'))
sys.path.insert(0, os.path.join(PROJECT, 'tools'))  # A263 PII 门禁
from pii_enforce import enforce_files, PIIBlocked  # noqa: E402

CST = timezone(timedelta(hours=8))

TITLES = {
    'etf': 'ETF看板已更新',
    'weather': '天气日报已生成',
}

# 机票静默规则（2026-11-27 用户明确）：未命中低价票不发任何弹窗，
# 命中时的提醒由 check.py 直接写 notices.json（flight_hit task_id）。
# 发布器绝不为 flight_* 写"执行成功"通知，否则每天三次都会无意义弹窗。
SILENT_TASKS = ('flight_1400', 'flight_2330', 'flight_0100')


def log(msg):
    print('[publish_app]', msg, flush=True)


def parse_ts(value):
    """解析 +08:00 ISO 时间为 epoch 秒；解析失败当 0（不阻断通知写入）。"""
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, TypeError):
        return 0.0


def write_notices(today, manual_title=None):
    """按当天 guard state 写通知；manual_title 用于人工补发验证弹窗。

    A58（2026-11-30）：自动早报通知改由云端 GitHub Actions 写入并推达，
    电脑关机也能弹；本机不再写，避免重复弹窗和重新引入电脑依赖。
    --manual 补发验证保留本机能力（链路实测/暴力测试仍可用）。
    """
    if not manual_title and os.environ.get('LOCAL_NOTICE_DISABLED', '1') == '1':
        log('auto notices skipped: A58 cloud-owned (manual still allowed)')
        return 0
    from butler.models import Notice
    from butler.storage import LocalStorage

    os.environ['DATA_DIR'] = DATA
    storage = LocalStorage(DATA)
    existing = {getattr(n, 'id', None) for n in storage.read_notices(limit=500)}

    # 水位去重依赖 created_at 唯一且严格递增：三条通知若同一秒写入，
    # APP 端 fetchNew 的 sortedBy{created_at}+drop(lastIndex+1) 会跳过同时间戳的其余条目。
    # 这里用单调时钟保证每条比上一条至少晚 1 秒，彻底消除同时间戳边界。
    all_existing = storage.read_notices(limit=500)
    last_ts = max(
        (parse_ts(getattr(n, 'created_at', '')) for n in all_existing),
        default=0.0)
    clock = [max(datetime.now(CST).timestamp(), last_ts + 1.0)]

    def next_ts():
        clock[0] += 1.0
        return datetime.fromtimestamp(clock[0], CST).isoformat(timespec='seconds')

    written = 0
    if manual_title:
        # 补发验证通知的 id 带时钟后缀：同一天多次 --manual 也能产生新条目触发弹窗。
        nid = 'local-%s-manual-%d' % (today, int(clock[0]))
        if nid not in existing:
            storage.append_notice(Notice(
                id=nid,
                decision_id='LOCAL-%s-MANUAL' % today,
                task_id='manual',
                title=manual_title,
                body='本地早报链路已修复，通知与报告现在会自动同步到 APP。',
                level='info',
                created_at=next_ts(),
            ))
            written += 1

    state = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    day = (state.get('history') or {}).get(today, {})
    for task_id, res in day.items():
        if res.get('dry'):          # 演练不写通知
            continue
        if task_id in SILENT_TASKS:  # 机票未命中静默；命中通知由 check.py 自己写
            continue
        nid = 'local-%s-%s' % (today, task_id)
        if nid in existing:         # 幂等：一天只写一次
            continue
        ok = bool(res.get('ok'))
        title = TITLES.get(task_id, task_id)
        body = ('%s 执行成功（耗时 %.1fs），报告已在「数据报告」更新。'
                % (title, float(res.get('sec') or 0))) if ok else ('%s 执行失败，请查看执行动态。' % title)
        storage.append_notice(Notice(
            id=nid,
            decision_id='LOCAL-%s-%s' % (today, task_id),
            task_id=task_id,
            title=title,
            body=body,
            level='info' if ok else 'error',
            created_at=next_ts(),
        ))
        written += 1
    log('notices written: %d' % written)
    return written


def recompute_manifest():
    import artifact_manifest as am
    am.write()
    rc = am.verify()
    if rc != 0:
        raise RuntimeError('manifest verify failed after write')
    log('manifest recomputed and verified')


def _token():
    """多源取 GitHub token；任何单一来源缺失都不许让发布链崩掉。

    A53（2026-11-30 08:40 漏弹事故）：自动化环境里 `git` 不在 PATH，
    旧实现直接 subprocess.run(['git', ...]) 抛 WinError 2，连 Git Data API
    兜底都没走到，本地通知永远上不了云。顺序：环境变量 → git credential →
    gh CLI；每一步都 try-catch，失败只换下一个来源。
    """
    for key in ('GH_TOKEN', 'GITHUB_TOKEN'):
        value = os.environ.get(key, '').strip()
        if value:
            return value
    try:
        r = subprocess.run(['git', 'credential', 'fill'], cwd=PROJECT,
                           input='protocol=https\nhost=github.com\n\n',
                           capture_output=True, text=True, timeout=15)
        for line in (r.stdout or '').splitlines():
            if line.startswith('password='):
                return line.split('=', 1)[1].strip()
    except Exception as exc:
        log('git credential 不可用：%s' % str(exc)[-120:])
    gh = os.environ.get('GH_CLI_PATH', r'C:/Program Files/GitHub CLI/gh.exe')
    if os.path.exists(gh):
        try:
            r = subprocess.run([gh, 'auth', 'token'], capture_output=True,
                               text=True, timeout=15)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip().splitlines()[0].strip()
        except Exception as exc:
            log('gh CLI token 不可用：%s' % str(exc)[-120:])
    return ''


def _push_via_api(files):
    """git 传输不可用时，用 REST Contents API 逐文件上传兜底。"""
    import base64
    import urllib.request

    token = _token()
    if not token:
        raise RuntimeError('git 与 API 均无可用凭据')
    repo = 'IUA970710/my-butler'
    branch = 'master'
    api_base = 'https://api.github.com/repos/%s' % repo

    def call(method, path, body=None):
        payload = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            api_base + path, data=payload, method=method,
            headers={'Authorization': 'Bearer ' + token,
                     'Accept': 'application/vnd.github+json',
                     'Content-Type': 'application/json',
                     'User-Agent': 'haodong-publisher'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())

    for rel in files:
        abs_path = os.path.join(PROJECT, rel)
        if not os.path.exists(abs_path):
            continue
        content = base64.b64encode(open(abs_path, 'rb').read()).decode()
        try:
            cur = call('GET', '/contents/%s?ref=%s' % (rel, branch))
            sha = cur.get('sha')
        except Exception:
            sha = None
        # [skip ci]：数据发布不跑回归守卫，避免逐文件提交产生大量中间态失败通知。
        # 守卫针对代码变更；数据正确性由 manifest + 每日定时回归保证。
        body = {'message': '[skip ci] chore: publish morning data %s' %
                datetime.now(CST).strftime('%Y-%m-%d %H:%M'),
                'content': content, 'branch': branch}
        if sha:
            body['sha'] = sha
        call('PUT', '/contents/%s' % rel, body)
        log('api published: %s' % rel)


def _data_files():
    files = ['backend/data/notifications/notices.json',
             'backend/data/reports/.manifest.json']
    for name in ('etf.html', 'weather.html', 'weather_plan.json', 'flight.html'):
        p = os.path.join(DATA, 'reports', name)
        if os.path.exists(p):
            files.append('backend/data/reports/%s' % name)
    return files


def _push_via_git_data_api(files):
    """【2026-11-28 通知断更根治】用 Git Data API 一次原子提交数据。

    为什么不用 git pull --rebase：
      本地工作区常驻大量未提交代码改动（v15 开发期就是如此），rebase 直接失败，
      旧实现降级到逐文件 Contents API PUT，而逐文件 PUT 在 [skip ci] 下仍会因
      中间态与云端 CI 相互覆盖，最终 notices.json 推不上去 —— 本机写了通知，
      云端 17:42 之后一条没有，APP 读云端自然不弹窗。
    Git Data API 特点：blob→tree→commit→ref 一次 ref 更新，不碰工作区、
    不受未提交改动影响，与 tools/git_atomic_push.py 同一套已被验证的机制。
    """
    sys.path.insert(0, os.path.join(PROJECT, 'tools'))
    from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers

    tok = github_token(PROJECT)
    if not tok:
        raise RuntimeError('Git Data API 无可用凭据')
    base = GITHUB_API + '/repos/' + DEFAULT_REPO
    headers = gh_headers(tok, 'haodong-publisher')

    def call(method, path, body=None):
        payload = json.dumps(body).encode('utf-8') if body is not None else None
        req = urllib.request.Request(base + path, data=payload, method=method,
                                     headers=dict(headers, **({'Content-Type': 'application/json'}
                                                              if payload else {})))
        with urllib.request.urlopen(req, timeout=45) as resp:
            return json.loads(resp.read())

    # 【2026-11-29 发布链根治】带重试 + 409 冲突重取 HEAD。
    # 事故：11-29 早上 publish 静默失败，本地 08:27 通知没推上云，APP 执行动态空。
    # 旧实现只跑一次：一旦 PATCH ref 撞上 CI 并发提交（409）或网络抖动就整个失败，
    # 再降级到逐文件 PUT 又互相覆盖。现在同一套原子提交最多重试 3 次，
    # 每次重新 GET 最新 HEAD 再建 commit，409 自然消解；任一成功即返回。
    last_err = None
    for attempt in range(1, 4):
        try:
            ref = call('GET', '/git/ref/heads/master')
            head = ref['object']['sha']
            tree_items = []
            for rel in files:
                abs_path = os.path.join(PROJECT, rel)
                if not os.path.isfile(abs_path):
                    continue
                if rel == 'backend/data/notifications/notices.json':
                    # A58：本机早报不再写自动通知，但发布时仍会把本地 notices.json
                    # 整体推上去。必须先按 id 合并云端最新通知，否则会把云端任务
                    # 刚写入的 weather_daily/etf_daily/flight_hit 全部覆盖掉。
                    try:
                        cloud = _cloud_notices()
                        local = json.loads(open(abs_path, encoding='utf-8').read())
                        known = {n.get('id') for n in local}
                        merged = [n for n in cloud if n.get('id') not in known] + local
                        merged.sort(key=lambda n: n.get('created_at', ''))
                        merged = merged[-500:]
                        raw = json.dumps(merged, ensure_ascii=False, indent=2).encode('utf-8')
                        log('notices merged before publish: %d local + %d cloud = %d'
                            % (len(local), len(merged) - len(local), len(merged)))
                    except Exception as exc:
                        log('云端通知合并失败，按本地直推: %s' % str(exc)[:120])
                        raw = open(abs_path, 'rb').read()
                else:
                    raw = open(abs_path, 'rb').read()
                content = base64.b64encode(raw).decode('ascii')
                blob = call('POST', '/git/blobs', {'content': content, 'encoding': 'base64'})
                tree_items.append({'path': rel, 'mode': '100644', 'type': 'blob', 'sha': blob['sha']})
            tree = call('POST', '/git/trees', {'base_tree': head, 'tree': tree_items})
            msg = '[skip ci] chore: publish morning data %s' % datetime.now(CST).strftime('%Y-%m-%d %H:%M')
            commit = call('POST', '/git/commits', {'message': msg, 'tree': tree['sha'], 'parents': [head]})
            call('PATCH', '/git/refs/heads/master', {'sha': commit['sha'], 'force': False})
            log('原子提交数据成功 %s（%d 文件，第 %d 次，未触碰工作区）'
                % (commit['sha'][:8], len(tree_items), attempt))
            return
        except urllib.error.HTTPError as exc:
            last_err = exc
            log('原子提交第 %d 次 HTTP %d：%s' % (attempt, exc.code, str(exc)[-160:]))
        except Exception as exc:
            last_err = exc
            log('原子提交第 %d 次失败：%s' % (attempt, str(exc)[-160:]))
        if attempt < 3:
            time.sleep(2 * attempt)   # 1→2s、2→4s 退避，避开 CI 并发写窗口
    raise RuntimeError('Git Data API 原子提交 3 次均失败：%s' % str(last_err)[-200:])


PUBLISH_STATUS = os.path.join(DATA, 'publish_status.json')


def write_status(ok, detail, cloud_verified=False):
    """把发布结果写成本地状态文件，供巡检与人工核对（不推云端，避免自指污染）。"""
    status = {
        'ok': bool(ok),
        'at': datetime.now(CST).isoformat(timespec='seconds'),
        'detail': str(detail)[:300],
        'cloud_verified': bool(cloud_verified),
    }
    try:
        with open(PUBLISH_STATUS, 'w', encoding='utf-8') as f:
            json.dump(status, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        log('状态文件写入失败：%s' % str(exc)[-120:])


def _cloud_notices():
    """只读云端 notices.json，用于发布后到达核验。失败抛异常，绝不当成功。"""
    sys.path.insert(0, os.path.join(PROJECT, 'tools'))
    from _common import GITHUB_API, DEFAULT_REPO, github_token, gh_headers

    tok = github_token(PROJECT)
    if not tok:
        raise RuntimeError('到达核验无可用凭据')
    url = GITHUB_API + '/repos/' + DEFAULT_REPO + '/contents/backend/data/notifications/notices.json'
    req = urllib.request.Request(url, headers=dict(
        gh_headers(tok, 'haodong-publisher'), **{'Accept': 'application/vnd.github.raw+json'}))
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def verify_cloud_arrival(expect_ids):
    """核验期望的通知 id 全部出现在云端；最多等 3 次每次 3 秒（API 读有短暂缓存）。

    这是本次事故的根治点：旧实现 push 返回 0 就当成功，从不去读云端确认，
    于是「本地写了、云端没到」静默发生一整天，APP 执行动态全空。
    """
    for attempt in range(1, 4):
        try:
            cloud = _cloud_notices()
            cloud_ids = {n.get('id') for n in cloud}
            missing = [i for i in expect_ids if i not in cloud_ids]
            if not missing:
                log('云端到达核验通过：%d 条通知全部在云端' % len(expect_ids))
                return True
            log('云端到达核验第 %d 次：缺 %s' % (attempt, [str(m)[:40] for m in missing[:3]]))
        except Exception as exc:
            log('云端到达核验第 %d 次读失败：%s' % (attempt, str(exc)[-160:]))
        if attempt < 3:
            time.sleep(3)
    return False


def push_data(expect_ids=None):
    """发布数据：先 git pull+push；工作区脏/传输失败时走 Git Data API 原子提交。

    2026-11-28 P0：原先降级路径是逐文件 Contents API PUT，会在 CI 与本地之间
    相互覆盖导致 notices.json 停更（机票命中写了却不弹窗）。改为 Git Data API
    一次原子提交，彻底绕开本地工作区状态。
    2026-11-29 P0：push 成功返回 ≠ 数据到达。新增云端到达核验 + 重试，
    核验失败必须非零退出，让 run_local / 巡检能感知，不许再静默。
    """
    files = _data_files()

    # A263 PII 门禁：两条推送路径（Git Data API / REST）都走这里，统一在入口拦截。
    # 发布的是脱敏报告，若生成器漏脱敏（真金额/坐标/邮箱），在此拒绝，绝不上云。
    try:
        scanned = enforce_files(files)
        log('PII 门禁通过：%d 文件零命中' % scanned)
    except PIIBlocked as exc:
        log('PII-BLOCKED: %s' % exc)
        raise

    pushed_via = None

    # A53：彻底移除 git 子进程快路径。2026-11-30 自动化环境里 git 不在 PATH，
    # 未捕获的 WinError 2 让整个发布函数在第一句就崩，Git Data API 兜底形同虚设。
    # Git Data API 不碰工作区、不依赖 git 可执行文件，是唯一主路径。
    try:
        _push_via_git_data_api(files)
        pushed_via = 'git-data-api'
    except Exception as exc:
        log('Git Data API 失败：%s' % str(exc)[-200:])

    # 最后兜底：REST 逐文件（保留兼容，但不再作为主要路径）
    if not pushed_via:
        _push_via_api(files)
        pushed_via = 'rest-fallback'

    log('published via %s' % pushed_via)

    # 【2026-11-29 根治】push 返回 ≠ 到达。必须读云端核验通知真的上去了。
    if expect_ids:
        arrived = verify_cloud_arrival(expect_ids)
        write_status(arrived, '%s; 核验 %d 条' % (pushed_via, len(expect_ids)),
                     cloud_verified=arrived)
        if not arrived:
            raise RuntimeError('通知已本地写入但云端到达核验失败，APP 仍会读旧数据；'
                               '见 %s' % os.path.relpath(PUBLISH_STATUS, PROJECT))
        return True
    write_status(True, '%s; 无待核验通知' % pushed_via)
    return True


def main(argv):
    today = datetime.now(CST).strftime('%Y-%m-%d')
    manual = None
    if '--manual' in argv:
        i = argv.index('--manual')
        manual = argv[i + 1] if i + 1 < len(argv) else 'APP 链路修复验证'
    write_notices(today, manual_title=manual)
    recompute_manifest()

    # 期望到达云端的通知 id = 本地全部通知 id（本地即今日权威产物）。
    # 核验覆盖所有本地通知，任何一条没上去都判失败，不许再静默。
    from butler.storage import LocalStorage
    storage = LocalStorage(DATA)
    expect_ids = [getattr(n, 'id', None) for n in storage.read_notices(limit=1000)]
    expect_ids = [i for i in expect_ids if i]
    push_data(expect_ids=expect_ids)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Exception as exc:
        log('发布失败（非零退出，巡检会感知）：%s' % str(exc)[-300:])
        write_status(False, str(exc)[:300])
        sys.exit(1)
