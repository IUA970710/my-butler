#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务跑完后，在确认无人操作时让电脑自动进入 S3 待机。

设计目标（对应"明早自动唤醒完成任务，之后自动休眠"）：
  guard 任务批次由 Windows 计划任务唤醒执行；本脚本在该批次结束后一段时间运行，
  只有四个条件全部满足才休眠，任何一项不满足就安静退出：
    1. guard state.json 的 last_run_at 落在最近 RECENT_MIN 分钟内（刚有任务跑完）
    2. last_summary 全部为 OK（任务批次成功，失败绝不休眠）
    3. 键鼠空闲 >= IDLE_MIN 分钟（用户正在用电脑就不打断）
    4. 该批次尚未休眠过（用 last_run_at 做幂等键，避免同一批次反复休眠）

唤醒链路不受影响：休眠使用 SetSuspendState(S3, 非强制, 允许唤醒事件)，
系统开机时已启用 RTC 唤醒定时器（powercfg RTCWAKE/AC=1），
Windows 计划任务的 WakeToRun 负责明早把机器叫醒。

用法：
    python auto_sleep.py            # 实际执行（满足条件才休眠）
    python auto_sleep.py --dry      # 演练：只输出判定，不休眠
    python auto_sleep.py --status   # 只看判定结果
    python auto_sleep.py --idle 3 --recent 30   # 自定义阈值（分钟）
"""
import argparse
import ctypes
import datetime
import json
import os
import sys

SHARED = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SHARED)
import wb_common as common  # noqa: E402

GUARD_STATE = os.environ.get('WB_GUARD_STATE') or r'C:/Users/MyUser/WorkBuddy/2026-11-24-17-42-03/rebuild/guard/state.json'
SELF_STATE = os.path.join(SHARED, 'auto_sleep_state.json')
CST = datetime.timezone(datetime.timedelta(hours=8))


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [('cbSize', ctypes.c_uint), ('dwTime', ctypes.c_ulong)]


def idle_seconds():
    """返回键鼠空闲秒数；非 Windows 或调用失败返回 -1（视为有人，绝不休眠）。"""
    try:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(lii)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return -1
        elapsed = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
        if elapsed < 0:              # 系统 tick 回绕（约 49.7 天）
            return -1
        return elapsed / 1000.0
    except Exception:  # noqa: BLE001
        return -1


def load_json(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save_json(path, data):
    common.save_json(path, data)


def evaluate(recent_min, idle_min, now=None):
    """返回 (是否可以休眠, 判定明细 dict)。不写文件、不休眠。"""
    now = now or datetime.datetime.now(CST)
    detail = {'now': now.isoformat(timespec='seconds'), 'checks': []}

    st = load_json(GUARD_STATE) or {}
    raw = st.get('last_run_at')
    last_run = None
    if raw:
        try:
            last_run = datetime.datetime.strptime(raw, '%Y-%m-%d %H:%M:%S').replace(tzinfo=CST)
        except ValueError:
            last_run = None
    if last_run is None:
        detail['checks'].append(('任务批次', 'FAIL', 'guard 无 last_run_at'))
        return False, detail
    age_min = (now - last_run).total_seconds() / 60.0
    detail['last_run_at'] = raw
    detail['age_min'] = round(age_min, 1)
    if age_min < 0 or age_min > recent_min:
        detail['checks'].append(('任务批次', 'FAIL',
                                 '距上次运行 %.1f 分钟，不在 %d 分钟窗口内' % (age_min, recent_min)))
        return False, detail
    detail['checks'].append(('任务批次', 'OK', '%.1f 分钟前刚跑完' % age_min))

    summary = st.get('last_summary') or {}
    if not summary or any(str(v).upper() != 'OK' for v in summary.values()):
        bad = ','.join('%s=%s' % (k, v) for k, v in summary.items() if str(v).upper() != 'OK')
        detail['checks'].append(('任务结果', 'FAIL', '存在失败项：%s' % (bad or '无成功记录')))
        return False, detail
    detail['checks'].append(('任务结果', 'OK', '%d 项全部 OK' % len(summary)))

    idle = idle_seconds()
    detail['idle_min'] = round(idle / 60.0, 1) if idle >= 0 else None
    if idle < 0:
        detail['checks'].append(('无人操作', 'FAIL', '空闲时间不可用，按有人处理'))
        return False, detail
    if idle < idle_min * 60:
        detail['checks'].append(('无人操作', 'FAIL',
                                 '空闲 %.1f 分钟 < %d 分钟阈值' % (idle / 60.0, idle_min)))
        return False, detail
    detail['checks'].append(('无人操作', 'OK', '空闲 %.1f 分钟' % (idle / 60.0)))

    mine = load_json(SELF_STATE) or {}
    if mine.get('slept_after') == raw:
        detail['checks'].append(('批次幂等', 'FAIL', '该批次已休眠过'))
        return False, detail
    detail['checks'].append(('批次幂等', 'OK', '该批次尚未休眠'))

    return True, detail


def do_suspend():
    """进入 S3 待机；允许唤醒事件（保证 RTC 明早能把机器叫醒）。"""
    # SetSuspendState(hibernate=0, force=0, wakeupEventsDisabled=0)
    ctypes.windll.powrprof.SetSuspendState(0, 0, 0)


def main(argv=None):
    ap = argparse.ArgumentParser(description='任务后无人操作时自动休眠')
    ap.add_argument('--dry', action='store_true', help='演练，不实际休眠')
    ap.add_argument('--status', action='store_true', help='只输出判定，等价于 --dry')
    ap.add_argument('--idle', type=float, default=10.0, help='键鼠空闲阈值（分钟，默认 10）')
    ap.add_argument('--recent', type=float, default=45.0, help='任务批次窗口（分钟，默认 45）')
    args = ap.parse_args(argv)

    ok, detail = evaluate(args.recent, args.idle)
    print('判定时间：%s' % detail['now'])
    if detail.get('last_run_at'):
        print('上次任务批次：%s（%.1f 分钟前）' % (detail['last_run_at'], detail['age_min']))
    if detail.get('idle_min') is not None:
        print('键鼠空闲：%.1f 分钟' % detail['idle_min'])
    for name, verdict, note in detail['checks']:
        print('  [%s] %-8s %s' % (verdict, name, note))

    if not ok:
        print('RESULT: SKIP')
        return 0
    print('RESULT: WILL_SLEEP')
    if args.dry or args.status:
        print('[DRY] 未实际休眠')
        return 0

    try:
        do_suspend()
    except Exception as exc:  # noqa: BLE001
        print('SUSPEND_FAILED: %s: %s' % (type(exc).__name__, str(exc)[:160]))
        return 1
    # 醒来后才会执行到这里：记录该批次已休眠，避免重复
    save_json(SELF_STATE, {'slept_after': detail['last_run_at'],
                           'slept_at': datetime.datetime.now(CST).isoformat(timespec='seconds')})
    print('SLEEP_OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
