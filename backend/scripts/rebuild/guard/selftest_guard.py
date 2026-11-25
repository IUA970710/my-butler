# -*- coding: utf-8 -*-
"""保障程序自身的回归测试（不联网、不发信、不碰生产状态）。

覆盖 6 个关键分支，每次改动 guard.py 后跑一遍，确保"保护机制本身没有退化"：
  A 正常成功        rc=0 且命中断言 → 记为成功
  B 假成功          rc=0 但缺断言 → 记为失败（这是最容易被忽略的坑）
  C 幂等            同一天第二次执行 → 跳过，不重复干活
  D 窗口外          不在执行窗口 → 直接跳过
  E 未到点等待      at 还没到但机器已醒 → 等到点再执行（兜住触发器漏跑）
  F 并发锁          已有实例在跑 → 本次跳过

用法：
    python guard/selftest_guard.py            # 全量（含 E，约 65 秒）
    python guard/selftest_guard.py --fast     # 跳过 E（约 10 秒）
"""
import os
import sys
import json
import time
import shutil
import datetime
import tempfile
import subprocess

GUARD = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(GUARD)
PY = sys.executable
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append(('PASS' if cond else 'FAIL', name, detail))
    print('[%s] %-16s %s' % ('PASS' if cond else 'FAIL', name, detail))


def make_cfg(tmp, at='00:00', window=('00:00', '23:59'), expect=('OK',), retry=0, settle=0):
    return {
        'version': 1,
        'defaults': {'window': list(window), 'grace_min': 600, 'max_session_sec': 120,
                     'settle_sec': settle, 'retry': retry, 'retry_delay': 5,
                     'keep_alive_tick': 5, 'net_wait_sec': 5, 'wait_due_max_min': 15,
                     'alert_on_fail': False, 'history_days': 30},
        'tasks': {'main': {'name': 'test', 'slots': [at]}},
        'jobs': [{
            'id': 'demo', 'name': '演示任务', 'enabled': True, 'order': 1, 'at': at,
            'net': [],
            'steps': [{'name': '干活',
                       'cmd': ['{PY}', '-c', 'print("OK")'],
                       'cwd': tmp, 'timeout': 30, 'expect': list(expect)}]
        }]
    }


def scenario(tmp, cfg, extra_env=None, argv=None, state_name='state.json'):
    cfg_path = os.path.join(tmp, 'jobs.json')
    st_path = os.path.join(tmp, state_name)
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False)
    env = dict(os.environ, GUARD_CFG=cfg_path, GUARD_STATE=st_path,
               GUARD_LOCKDIR=tmp,        # 锁也隔离，避免撞上正在运行的真实保障实例
               PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    if extra_env:
        env.update(extra_env)
    p = subprocess.run([PY, os.path.join(GUARD, 'guard.py')] + (argv or ['--due']),
                       capture_output=True, text=True, encoding='utf-8', errors='replace',
                       env=env, timeout=300, cwd=ROOT)
    st = {}
    if os.path.exists(st_path):
        try:
            st = json.load(open(st_path, encoding='utf-8'))
        except Exception:
            st = {}
    return p.returncode, (p.stdout or '') + (p.stderr or ''), st


def rec(st):
    return (st.get('history', {}).get(datetime.date.today().isoformat(), {}) or {}).get('demo') or {}


def main(argv):
    fast = '--fast' in argv
    tmp = tempfile.mkdtemp(prefix='guardtest_')
    print('临时目录：%s\n' % tmp)
    try:
        # A 正常成功
        rc, out, st = scenario(tmp, make_cfg(tmp), state_name='a_state.json')
        r = rec(st)
        check('A 正常成功', rc == 0 and r.get('ok') is True,
              'rc=%s ok=%s' % (rc, r.get('ok')))

        # B 假成功：rc=0 但输出里没有成功标记
        rc, out, st = scenario(tmp, make_cfg(tmp, expect=['NEVER']), state_name='b_state.json')
        r = rec(st)
        check('B 假成功拦截', rc == 1 and r.get('ok') is False and '未出现成功标记' in out,
              'rc=%s reason=%s' % (rc, (r.get('reason') or '')[:40]))

        # C 幂等：同一天第二次执行应跳过
        cfg = make_cfg(tmp)
        scenario(tmp, cfg, state_name='c_state.json')
        rc2, out2, st2 = scenario(tmp, cfg, state_name='c_state.json')
        check('C 当日幂等', rc2 == 0 and '今天已完成' in out2,
              '第二次 rc=%s' % rc2)

        # D 窗口外
        cfg = make_cfg(tmp, window=('00:00', '00:01'), at='00:00')
        rc, out, st = scenario(tmp, cfg, state_name='d_state.json')
        check('D 窗口外跳过', rc == 0 and '不在执行窗口' in out and rec(st).get('ok') is None,
              'rc=%s' % rc)

        # E 未到点等待（at = 1 分钟后）
        if fast:
            print('[SKIP] E 未到点等待       --fast')
        else:
            soon = (datetime.datetime.now() + datetime.timedelta(minutes=1)).strftime('%H:%M')
            cfg = make_cfg(tmp, at=soon)
            t0 = time.time()
            rc, out, st = scenario(tmp, cfg, state_name='e_state.json')
            waited = time.time() - t0
            check('E 未到点等待', rc == 0 and rec(st).get('ok') is True and waited >= 30,
                  '等待 %.0fs 后执行，ok=%s' % (waited, rec(st).get('ok')))

        # F 并发锁
        lock = os.path.join(tmp, 'job-demo.lock')
        open(lock, 'w').write(str(os.getpid()))   # 用活着的 PID，模拟真占用
        try:
            rc, out, st = scenario(tmp, make_cfg(tmp), state_name='f_state.json')
            check('F 并发锁', rc == 0 and '另一实例正在运行' in out,
                  'rc=%s' % rc)
        finally:
            try:
                os.remove(lock)
            except Exception:
                pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    f = sum(1 for r in RESULTS if r[0] == 'FAIL')
    print('\n%d 通过 / %d 失败' % (len(RESULTS) - f, f))
    return 1 if f else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
