# -*- coding: utf-8 -*-
"""体检动作判定守卫：wrapper 架构下不得再误报"未接入保障程序"。

背景（2026-11-27 12:00 误报告警）：
  计划任务动作由直连 guard.py --due 改为经 run_local.py wrapper（为收敛发信权），
  doctor.py 旧判定硬编码 "guard.py" in args，导致每天 12:00 误发 2 项 FAIL 告警。
  本守卫锁定正确判定：直连 + 经源码校验的 wrapper 都算接入，伪 wrapper 不算。
"""
import os
import sys
import types

REBUILD = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        '..', 'scripts', 'rebuild'))
GUARD = os.path.join(REBUILD, 'guard')
sys.path.insert(0, GUARD)


def load_doctor():
    sys.modules.pop('doctor', None)
    import doctor
    return doctor


def test_direct_guard_action_passes():
    d = load_doctor()
    assert d.reaches_guard('"C:\\python.exe" "C:\\repo\\guard\\guard.py" --due') is True


def test_missing_due_is_rejected():
    d = load_doctor()
    assert d.reaches_guard('"C:\\python.exe" "C:\\repo\\guard\\guard.py"') is False


def test_real_wrapper_passes():
    """真实 run_local.py 源码含 guard.py --due，应算接入。"""
    d = load_doctor()
    wrapper = os.path.join(os.path.dirname(REBUILD), '..', '..', 'tools', 'local_morning', 'run_local.py')
    wrapper = os.path.normpath(wrapper)
    assert os.path.exists(wrapper), 'wrapper 不存在：%s' % wrapper
    assert d.reaches_guard('"%s"' % wrapper) is True


def test_fake_wrapper_is_rejected():
    """同名但源码不调用 guard 的脚本必须被拒，防止绕过守卫。"""
    import tempfile
    d = load_doctor()
    with tempfile.TemporaryDirectory() as td:
        fake = os.path.join(td, 'run_local.py')
        with open(fake, 'w', encoding='utf-8') as f:
            f.write('# fake\nprint("no guard here")\n')
        assert d.reaches_guard('"%s"' % fake) is False


def test_unknown_script_is_rejected():
    d = load_doctor()
    assert d.reaches_guard('"C:\\repo\\old\\send_report.py"') is False
