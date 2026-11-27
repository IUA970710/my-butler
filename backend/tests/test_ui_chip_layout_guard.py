# -*- coding: utf-8 -*-
"""守卫：选项 chip 组必须在手机窄屏换行，禁止竖排文字（2026-11-27 实机事故）。

事故：编辑页「重复规则」4 个长标签塞进单行 Row，第 4 个被挤到极窄宽度，
「每年（生日）」逐字竖排。依据 Material 3 Chips：空间不足时 reflow 换行，
不做横向滚动；chip 标签需 >=3:1 对比度、触控目标 >=48dp。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCREENS = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
           "example" / "butler" / "ui" / "Screens.kt")
CONTRAST_GUARD = ROOT / "backend" / "tests" / "test_ui_contrast_guard.py"

LABELS = ["每周（按星期）", "每月固定日", "每月最后一天", "每年（生日）"]


def _edit_segment():
    s = SCREENS.read_text(encoding="utf-8")
    return s[s.index("fun TaskEditScreen("):s.index("fun ResultsScreen(")]


def test_rule_chips_wrap_in_grid():
    seg = _edit_segment()
    assert "ruleLabels.chunked(2)" in seg, \
        "重复规则 4 个长标签必须 chunked(2) 换行，禁止单行 Row 硬塞"
    assert "verticalArrangement = Arrangement.spacedBy(8.dp)" in seg, \
        "换行后的两行之间必须有间距"


def test_four_labels_do_not_fit_360dp():
    """构造用户真实窄屏场景：360dp 屏、编辑页左右各 20dp padding。"""
    available = 360 - 20 * 2
    chip_padding = 12 * 2
    gap_single_row = 8 * 3
    total = sum(len(label) * 13 for label in LABELS) + chip_padding * 4 + gap_single_row
    assert total > available, \
        f"4 个 chip 估算宽 {total}dp 超出可用 {available}dp，必须换行"
    half = sum(len(l) * 13 for l in LABELS[:2]) + chip_padding * 2 + 8
    assert half <= available, \
        f"2×2 网格每行估算宽 {half}dp 必须放得下，否则文字仍会竖排"


def test_contrast_guard_has_no_whitelist():
    g = CONTRAST_GUARD.read_text(encoding="utf-8")
    assert "allowed_bare" not in g, \
        "对比度守卫禁止用白名单豁免裸 Text（本次事故根因）"
