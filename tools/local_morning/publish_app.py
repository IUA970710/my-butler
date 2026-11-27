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
import subprocess
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.normpath(os.path.join(HERE, '..', '..'))
BACKEND = os.path.join(PROJECT, 'backend')
DATA = os.path.join(BACKEND, 'data')
STATE = os.path.join(BACKEND, 'scripts', 'rebuild', 'guard', 'state.json')

sys.path.insert(0, os.path.join(BACKEND, 'src'))
sys.path.insert(0, os.path.join(BACKEND, 'scripts', 'shared'))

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
    """按当天 guard state 写通知；manual_title 用于人工补发验证弹窗。"""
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
    """从 git credential 取 GitHub token（本地已登录）。"""
    r = subprocess.run(['git', 'credential', 'fill'], cwd=PROJECT,
                       input='protocol=https\nhost=github.com\n\n',
                       capture_output=True, text=True)
    for line in (r.stdout or '').splitlines():
        if line.startswith('password='):
            return line.split('=', 1)[1].strip()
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


def push_data():
    """优先 git pull+push；git 传输失败（如代理 502）时自动降级到 REST API。"""
    files = ['backend/data/notifications/notices.json',
             'backend/data/reports/.manifest.json']
    for name in ('etf.html', 'weather.html', 'weather_plan.json', 'flight.html'):
        p = os.path.join(DATA, 'reports', name)
        if os.path.exists(p):
            files.append('backend/data/reports/%s' % name)

    r = subprocess.run(['git', 'pull', '--rebase', 'origin', 'master'],
                       cwd=PROJECT, capture_output=True, text=True)
    log('git pull rc=%d' % r.returncode)
    if r.returncode == 0:
        subprocess.run(['git', 'add', 'backend/data/'], cwd=PROJECT, check=True)
        d = subprocess.run(['git', 'diff', '--staged', '--quiet'], cwd=PROJECT)
        if d.returncode == 0:
            log('no data changes to push')
            return
        # [skip ci]：数据推送不触发回归守卫（同上），消除逐文件/每次推送的失败邮件风暴。
        msg = '[skip ci] chore: publish morning data %s' % datetime.now(CST).strftime('%Y-%m-%d %H:%M')
        subprocess.run(['git', 'commit', '-m', msg], cwd=PROJECT, check=True)
        pr = subprocess.run(['git', 'push', 'origin', 'master'], cwd=PROJECT,
                            capture_output=True, text=True)
        if pr.returncode == 0:
            log('pushed to origin/master via git')
            return
        log('git push failed, fallback to API: %s' % (pr.stderr or '')[-160:])
    else:
        log('git pull failed, fallback to API: %s' % (r.stderr or r.stdout)[-160:])

    # git 传输不通（代理/网络），走 REST API 兜底
    _push_via_api(files)
    log('published via REST API')


def main(argv):
    today = datetime.now(CST).strftime('%Y-%m-%d')
    manual = None
    if '--manual' in argv:
        i = argv.index('--manual')
        manual = argv[i + 1] if i + 1 < len(argv) else 'APP 链路修复验证'
    write_notices(today, manual_title=manual)
    recompute_manifest()
    push_data()


if __name__ == '__main__':
    main(sys.argv[1:])
