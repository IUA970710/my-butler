# -*- coding: utf-8 -*-
"""体检脚本的共享状态与 helper。

从 doctor.py 抽出，供主文件与检查子模块（doctor_checks.py）共同引用，
避免子模块反向 import 主文件造成循环依赖。逻辑与原 doctor.py 完全一致。
"""
import os
import sys
import datetime

GUARD = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(GUARD)
PROJECT = os.path.dirname(ROOT)
TASKS_DIR = 'C:/Windows/System32/Tasks'
LOGS = os.path.join(GUARD, 'logs')
sys.path.insert(0, GUARD)

RESULTS = []
FIXES = []


def ok(n, d=''):
    RESULTS.append(('PASS', n, d))


def warn(n, d=''):
    RESULTS.append(('WARN', n, d))


def fail(n, d=''):
    RESULTS.append(('FAIL', n, d))


def run(name, fn):
    try:
        r = fn()
        if r is None:
            ok(name)
        elif isinstance(r, tuple):
            lvl, detail = r
            (warn if lvl == 'WARN' else ok)(name, detail)
        else:
            ok(name, r)
    except AssertionError as e:
        fail(name, str(e)[:260])
    except Exception as e:
        fail(name, '%s: %s' % (type(e).__name__, str(e)[:220]))


def hhmm(s):
    h, m = str(s).split(':')[:2]
    return int(h) * 60 + int(m)


def now_min():
    n = datetime.datetime.now()
    return n.hour * 60 + n.minute


def cfg():
    import guard
    return guard.load_cfg()
