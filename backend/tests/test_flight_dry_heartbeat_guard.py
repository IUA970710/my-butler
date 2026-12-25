# -*- coding: utf-8 -*-
"""A345 守卫：机票 check.py --dry 对 last_run 心跳必须完全只读。

旧实现 dry 时 pop('last_run') + st['last_run_dry']=True，APP 下拉重算会抹掉真实心跳，
使 watchdog 误判 UNKNOWN、下一次真实运行漏判补跑。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'scripts' / 'shared'))
sys.path.insert(0, str(ROOT / 'backend' / 'scripts' / 'rebuild' / 'flight'))
sys.path.insert(0, str(ROOT / 'backend' / 'scripts' / 'rebuild' / 'guard'))

import check  # noqa: E402


def test_dry_run_does_not_touch_last_run():
    st = {'last_run': '2026-12-25T10:00:00', 'alerts': {}, 'degraded': False}
    before = dict(st)
    check.mark_run(st, dry=True)
    assert st == before, f'--dry 修改了 state 心跳: {st}'
    assert 'last_run_dry' not in st


def test_real_run_sets_last_run_and_clears_legacy_dry_flag():
    st = {'last_run_dry': True, 'alerts': {}}
    check.mark_run(st, dry=False)
    assert 'last_run_dry' not in st
    assert st.get('last_run') and len(st['last_run']) >= 19


def test_dry_preserves_prev_run_for_catchup_judgement():
    st = {'last_run': '2026-12-20T00:00:00'}
    check.mark_run(st, dry=True)
    assert check.catchup_gap_note(st.get('last_run'), dry=True) == ''
    assert check.catchup_gap_note(st.get('last_run'), dry=False) != '', '真实心跳被 dry 抹掉后漏判补跑'


def test_fault_injection_restoring_old_dry_pop_fails():
    src = (ROOT / 'backend/scripts/rebuild/flight/check.py').read_text(encoding='utf-8')
    assert "st.pop('last_run', None)" not in src, '旧 dry 清空心跳实现回归'
    assert "st['last_run_dry'] = True" not in src, '旧 dry 标记回归'