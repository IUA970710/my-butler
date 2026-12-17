#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定时任务心跳：按「预期调度时刻」判定漏跑，替代固定 26 小时宽限。

设计动机：三个机票任务各自每天固定时刻运行，用「距上次运行 > 26h」会误判
（尤其凌晨任务跨日时）。本模块把每个任务的调度时刻显式登记，检查
「上一个应调度点是否已被心跳覆盖」，判定精确且可单测。

用法：
    python heartbeat.py check <TASK_KEY>
        -> FIRST_RUN / OK / MISSED:<小时数>:<漏跑次数>
    python heartbeat.py touch <TASK_KEY>
        -> TOUCHED:<iso8601>
    python heartbeat.py status
        -> 每行 TASK_KEY|STATUS|detail，供 task_watchdog.py 复用

可用环境变量 WB_MONITOR_STATE 覆盖心跳文件路径（便于测试）。
"""
import datetime
import json
import os
import sys

CST = datetime.timezone(datetime.timedelta(hours=8))
DEFAULT_STATE = os.environ.get('WB_MONITOR_STATE') or r'C:/Users/MyUser/WorkBuddy/2026-11-24-15-34-41/.workbuddy/monitor-state.json'

# 任务键 -> 每日预期调度时刻（本地时间）
SCHEDULE = {
    'daily-14':   (14, 0),
    'daily-2330': (23, 30),
    'daily-01':   (1, 0),
}
GRACE_HOURS = 2.0   # 允许提前/延后 2 小时，覆盖系统调度抖动


def state_path():
    return os.environ.get('WB_MONITOR_STATE') or DEFAULT_STATE


def load_state():
    try:
        with open(state_path(), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    path = state_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(tmp, path)


def parse_ts(value):
    try:
        d = datetime.datetime.fromisoformat(value)
        if d.tzinfo is None:
            d = d.replace(tzinfo=CST)
        return d.astimezone(CST)
    except (TypeError, ValueError):
        return None


def last_slot(now, hh, mm):
    """返回 <= now 的最近一个预期调度时刻。"""
    candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return candidate if candidate <= now else candidate - datetime.timedelta(days=1)


def count_slots(last, expected, hh, mm):
    """统计 (last, expected] 区间内跨过了几个预期调度点。"""
    day = last.date()
    n = 0
    while day <= expected.date():
        moment = datetime.datetime.combine(day, datetime.time(hh, mm), tzinfo=CST)
        if last < moment <= expected:
            n += 1
        day += datetime.timedelta(days=1)
    return n


def check(key, now=None):
    """返回 (状态, 距上次小时数, 漏跑次数, 说明)。不写文件。"""
    if key not in SCHEDULE:
        raise KeyError('unknown task key: %s' % key)
    now = now or datetime.datetime.now(CST)
    hh, mm = SCHEDULE[key]
    raw = ((load_state().get('tasks') or {}).get(key) or {}).get('lastRun')
    if not raw:
        return 'FIRST_RUN', 0.0, 0, '首次运行'
    last = parse_ts(raw)
    if last is None:
        return 'FIRST_RUN', 0.0, 0, '心跳时间戳无法解析，按首次运行处理'
    expected = last_slot(now, hh, mm)
    elapsed = (now - last).total_seconds() / 3600.0
    if last >= expected - datetime.timedelta(hours=GRACE_HOURS):
        return 'OK', elapsed, 0, '上一个调度点 %s 已覆盖' % expected.isoformat(timespec='minutes')
    missed = count_slots(last, expected, hh, mm)
    return 'MISSED', elapsed, missed, '应调度 %s，心跳停留在 %s' % (
        expected.isoformat(timespec='minutes'), last.isoformat(timespec='minutes'))


def touch(key, now=None):
    now = now or datetime.datetime.now(CST)
    if key not in SCHEDULE:
        raise KeyError('unknown task key: %s' % key)
    state = load_state()
    tasks = state.setdefault('tasks', {})
    entry = tasks.setdefault(key, {})
    entry['name'] = entry.get('name') or key
    entry['lastRun'] = now.isoformat(timespec='seconds')
    hh, mm = SCHEDULE[key]
    entry['intervalHours'] = 24
    entry['scheduleAt'] = '%02d:%02d' % (hh, mm)
    save_state(state)
    return entry['lastRun']


def status():
    for key in SCHEDULE:
        st, hours, missed, detail = check(key)
        print('%s|%s|%.1fh|missed=%d|%s' % (key, st, hours, missed, detail))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd == 'check':
        st, hours, missed, detail = check(argv[1])
        if st == 'MISSED':
            print('MISSED:%.1f:%d' % (hours, missed))
        else:
            print(st)
        print(detail, file=sys.stderr)
        return 0
    if cmd == 'touch':
        print('TOUCHED:' + touch(argv[1]))
        return 0
    if cmd == 'status':
        status()
        return 0
    print('unknown command: %s' % cmd, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
