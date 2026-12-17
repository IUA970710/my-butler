# -*- coding: utf-8 -*-
"""A47/A48/A49 复盘固化流程守卫（2026-11-29 用户"都要"拍板）。

锁三件事：
1. 效率/数量类判断必须先跑 --durations（A47 已写进硬约束）；
2. 外部审计做删除决策前必须自验同类项（A48 工具可用）；
3. 守卫删除必须留四要素注释，A46 的 8 处删除点已回填（A49）。
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONSTRAINTS = ROOT / "docs" / "需求硬约束清单.md"
TOOL = ROOT / "tools" / "audit_selfcheck.py"
TESTS = ROOT / "backend" / "tests"

REMOVED_FILES = [
    "test_artifact_freshness.py",
    "test_etf_chart_v18_guard.py",
    "test_etf_chart_v19_guard.py",
    "test_etf_chart_v20_guard.py",
    "test_etf_landed_guard.py",
    "test_render_guard.py",
    "test_topbar_refresh_removed_guard.py",
    "test_wind_10m_guard.py",
]
FOUR_FIELDS = ("删了什么：", "为什么：", "谁覆盖：", "自验：")


def test_a47_durations_rule_is_locked_in_constraints():
    src = CONSTRAINTS.read_text(encoding="utf-8")
    assert "| A47 |" in src, "A47 必须先给数字再下结论写进硬约束"
    assert "--durations=20" in src, "A47 必须给出可执行的耗时分布命令"
    assert "先跑耗时分布" in src or "拿到数字再开口" in src


def test_a48_selfcheck_flow_is_locked_in_constraints():
    src = CONSTRAINTS.read_text(encoding="utf-8")
    assert "| A48 |" in src, "A48 审计自验必须写进硬约束"
    assert "audit_selfcheck.py" in src, "A48 必须指向可执行的自验工具"


def test_a49_template_single_source_and_executable():
    src = TOOL.read_text(encoding="utf-8")
    assert 'GUARD_REMOVAL_TEMPLATE = ' in src, "删除注释模板必须由工具常量单一定义"
    assert "--template" in src and "--pattern" in src
    for field in FOUR_FIELDS:
        assert field in src, "模板缺少要素：" + field
    out = subprocess.run(
        [sys.executable, str(TOOL), "--template"],
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert out.returncode == 0, out.stderr
    for field in FOUR_FIELDS:
        assert field in out.stdout, "模板输出缺少要素：" + field


def test_a46_removal_sites_backfilled_with_four_fields():
    for name in REMOVED_FILES:
        src = (TESTS / name).read_text(encoding="utf-8")
        assert "[GUARD-REMOVED 2026-11-29 A46]" in src, name + " 缺删除注释标记"
        for field in FOUR_FIELDS:
            assert field in src, name + " 缺要素：" + field


def test_selfcheck_tool_actually_scans_matches():
    """A48 工具必须真能扫出同类命中，不能只是摆设。"""
    out = subprocess.run(
        [sys.executable, str(TOOL), "--pattern", "test_artifact_hashes_match_manifest", "--glob", "*.py"],
        capture_output=True, text=True, encoding="utf-8", timeout=20,
    )
    assert out.returncode == 0, out.stderr
    assert "命中 " in out.stdout, out.stdout
    assert "test_artifact_freshness.py:" in out.stdout, out.stdout
