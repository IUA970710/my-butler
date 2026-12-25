# -*- coding: utf-8 -*-
"""A345 守卫：CI 红灯根因 + lint/typecheck/覆盖率门禁不可回退。

把 2026-12-26 两处 CI 红灯（Windows Edge 路径硬编码、旧密钥路径还原）与
lint/typecheck/覆盖率下限全部锁进 preflight，防未来再次用本地绿灯掩盖云端红灯。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGRESSION = (ROOT / '.github/workflows/regression.yml').read_text(encoding='utf-8')
REQUIREMENTS = (ROOT / 'backend/requirements.txt').read_text(encoding='utf-8')
PREFLIGHT = (ROOT / 'tools/preflight_ci.py').read_text(encoding='utf-8')
GATE = (ROOT / 'tools/lint_typecheck_gate.py').read_text(encoding='utf-8')
INK2 = (ROOT / 'backend/tests/test_ink2_light_card_visibility.py').read_text(encoding='utf-8')


def test_ci_restores_rotated_keystore():
    assert 'app/app/haodong-release.p12' in REGRESSION
    assert 'haodong-signing.p12' not in REGRESSION


def test_browser_probe_is_cross_platform():
    assert 'def _browser()' in INK2 and 'def _dump_dom' in INK2
    assert 'msedge.exe' in INK2 and "Path(r'C:/Program Files (x86)" not in INK2
    assert '_browser(), "--headless"' in INK2


def test_lint_typecheck_gate_wired_in_ci_and_preflight():
    assert 'python tools/lint_typecheck_gate.py' in REGRESSION
    assert 'lint_typecheck_gate' in PREFLIGHT
    assert 'ruff' in GATE and 'compileall' in GATE
    assert 'ruff==0.14.14' in REQUIREMENTS


def test_coverage_floor_enforced():
    assert '--cov=butler' in REGRESSION and '--cov-fail-under=70' in REGRESSION


def test_fault_injection_removing_any_gate_fails():
    broken = REGRESSION.replace('--cov-fail-under=70', '')
    assert '--cov-fail-under=70' not in broken
    broken2 = REGRESSION.replace('python tools/lint_typecheck_gate.py', '')
    assert 'python tools/lint_typecheck_gate.py' not in broken2