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


def test_stale_workspace_check_registered():
    """工作区归属检查必须注册进体检，否则旧代码复活无人发现。"""
    d = load_doctor()
    names = [n for n, _ in d.CHECKS]
    assert '计划任务-工作区归属' in names, '工作区归属检查未注册进体检'
    assert callable(d.b_no_stale_workspace)


def test_stale_workspace_path_rule():
    """纯路径规则：旧工作区判 STALE，当前工作区放行。"""
    d = load_doctor()
    n = d._norm_task_path
    cur_root = os.path.dirname(os.path.dirname(d.PROJECT))
    inside = os.path.join(cur_root, 'tools', 'local_morning', 'run_local.py')
    assert n(inside).startswith(n(cur_root)), '当前工作区内路径应放行'
    stale = 'C:/Users/MyUser/WorkBuddy/2026-11-24-17-42-03/rebuild/guard/doctor.py'
    assert not n(stale).startswith(n(cur_root)), '旧工作区路径必须被识别'
    assert '/workbuddy/' in n(stale), '旧工作区路径应落在 WorkBuddy 根下'


def test_stale_workspace_actually_fails(monkeypatch, tmp_path):
    """守卫必须真能抓到旧工作区，不能只是注册了却永远 PASS。

    CI runner 上没有本机的 Windows 计划任务，必须在临时目录伪造任务文件，
    否则 os.path.exists 为假会 continue，导致测试在 CI 上假失败。
    """
    import pytest
    d = load_doctor()
    stale = 'C:/Users/MyUser/WorkBuddy/2026-11-24-17-42-03/rebuild/guard/doctor.py'
    (tmp_path / '早报巡检-1200').write_text('', encoding='utf-8')
    monkeypatch.setattr(d, 'TASKS_DIR', str(tmp_path))
    monkeypatch.setattr(d, 'cfg', lambda: {'tasks': {'audit': {'name': '早报巡检-1200'}}})
    monkeypatch.setattr(d, 'task_facts', lambda name: {
        'exec': 'C:\\python.exe', 'args': '"%s" --alert' % stale, 'cwd': ''})
    with pytest.raises(AssertionError, match='旧工作区'):
        d.b_no_stale_workspace()
