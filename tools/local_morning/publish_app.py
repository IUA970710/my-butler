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
    'flight_1400': '机票监控提醒',
    'flight_2330': '机票监控提醒',
    'flight_0100': '机票监控提醒',
}


def log(msg):
    print('[publish_app]', msg, flush=True)


def write_notices(today, manual_title=None):
    """按当天 guard state 写通知；manual_title 用于人工补发验证弹窗。"""
    from butler.models import Notice
    from butler.storage import LocalStorage

    os.environ['DATA_DIR'] = DATA
    storage = LocalStorage(DATA)
    existing = {getattr(n, 'id', None) for n in storage.read_notices(limit=500)}

    written = 0
    if manual_title:
        nid = 'local-%s-manual' % today
        if nid not in existing:
            storage.append_notice(Notice(
                id=nid,
                decision_id='LOCAL-%s-MANUAL' % today,
                task_id='manual',
                title=manual_title,
                body='本地早报链路已修复，通知与报告现在会自动同步到 APP。',
                level='info',
                created_at=datetime.now(CST).isoformat(timespec='seconds'),
            ))
            written += 1

    state = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    day = (state.get('history') or {}).get(today, {})
    for task_id, res in day.items():
        if res.get('dry'):          # 演练不写通知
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
            created_at=datetime.now(CST).isoformat(timespec='seconds'),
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


def push_data():
    r = subprocess.run(['git', 'pull', '--rebase', 'origin', 'master'],
                       cwd=PROJECT, capture_output=True, text=True)
    log('git pull rc=%d' % r.returncode)
    if r.returncode != 0:
        raise RuntimeError('git pull failed: %s' % (r.stderr or r.stdout)[-300:])

    subprocess.run(['git', 'add', 'backend/data/'], cwd=PROJECT, check=True)
    r = subprocess.run(['git', 'diff', '--staged', '--quiet'], cwd=PROJECT)
    if r.returncode == 0:
        log('no data changes to push')
        return
    msg = 'chore: publish morning data %s' % datetime.now(CST).strftime('%Y-%m-%d %H:%M')
    subprocess.run(['git', 'commit', '-m', msg], cwd=PROJECT, check=True)
    subprocess.run(['git', 'push', 'origin', 'master'], cwd=PROJECT, check=True)
    log('pushed to origin/master')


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
