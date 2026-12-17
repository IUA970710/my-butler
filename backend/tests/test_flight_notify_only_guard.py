# -*- coding: utf-8 -*-
"""守卫：机票命中只发 APP 弹窗、不发邮件（A9 + A5，2026-11-27）。

机票从未要求发邮件（A9 原文"命中低价票才发弹窗，未命中静默"），
check.py 命中时的 notify.send 是邮件时代遗留，与 A5 冲突。
本地点火器默认 FLIGHT_NO_MAIL=1；APP 通知时间戳必须严格递增（C2）。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.normpath(os.path.join(HERE, '..'))
PROJECT = os.path.normpath(os.path.join(BACKEND, '..'))
CHECK = os.path.join(BACKEND, 'scripts', 'rebuild', 'flight', 'check.py')
RUN_LOCAL = os.path.join(PROJECT, 'tools', 'local_morning', 'run_local.py')


def _read(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def test_check_has_no_mail_switch():
    src = _read(CHECK)
    assert "os.environ.get('FLIGHT_NO_MAIL') == '1'" in src, \
        'check.py 必须支持 FLIGHT_NO_MAIL=1 跳过邮件'
    # notify.send 必须被开关包住，不能无条件发信
    seg = src[src.find('if fresh and not dry:'):src.find('sent = True', src.find('if fresh and not dry:'))]
    assert 'FLIGHT_NO_MAIL' in seg, '发信路径必须在 FLIGHT_NO_MAIL 开关内'


def test_local_runner_disables_mail():
    src = _read(RUN_LOCAL)
    assert "FLIGHT_NO_MAIL='1'" in src, \
        '本地点火器必须默认 FLIGHT_NO_MAIL=1（机票只弹窗不发信）'


def test_notice_timestamp_monotonic(tmp_path):
    """A113 后写入收敛到 append_app_notice：用行为断言验证 C2 严格递增，不看文本。"""
    import importlib.util
    import json
    import datetime as _dt
    spec = importlib.util.spec_from_file_location('flight_check_c2', CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = str(tmp_path / 'notices.json')
    past = (_dt.datetime.now(mod.CST) - _dt.timedelta(days=1)).isoformat(timespec='seconds')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([{'id': 'old', 'created_at': past}], f, ensure_ascii=False)
    ts = mod.append_app_notice(path, 'flight-hit-', 'flight_hit',
                               '【机票低价】测试', '正文', 'info')
    assert ts > past, 'APP 通知时间戳必须严格递增，否则水位去重漏弹（C2）'
