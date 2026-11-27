# -*- coding: utf-8 -*-
"""守卫：深色主题下文字对比度必须可读（2026-11-27 用户实机反馈）。

事故：新建/编辑提醒页标签（重复规则/星期/分类/置顶/启用提醒等）在深色背景上
几乎看不清。根因是辅助文字用 onSurfaceVariant，且部分 Text 未指定 color，
在深色主题下落到过暗的 LocalContentColor。长效机制：本守卫锁定编辑页所有
主要文字必须用高对比的 onSurface/onPrimary，且禁止无 color 的裸 Text。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCREENS = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "Screens.kt"


def _task_edit_segment():
    s = SCREENS.read_text(encoding="utf-8")
    start = s.index("fun TaskEditScreen(")
    end = s.index("fun ResultsScreen(")
    return s[start:end]


def test_edit_labels_use_high_contrast():
    """编辑页不得再用 onSurfaceVariant 做主要标签（对比度不足）。"""
    seg = _task_edit_segment()
    assert "cs.onSurfaceVariant" not in seg, \
        "编辑页主要标签禁止用 onSurfaceVariant，必须用 onSurface（高对比）"


def test_no_bare_text_in_edit_screen():
    """编辑页所有 Text 必须显式 color（除 OutlinedTextField 的 label/标题/按钮）。"""
    seg = _task_edit_segment()
    exempt_by_design = (
        'Text("保存")',  # 按钮内容 onPrimary 由 Button 提供
        'label = { Text("',  # OutlinedTextField label 有自己的样式
    )
    for line in seg.split("\n"):
        stripped = line.strip()
        if "Text(" in stripped and "color" not in stripped and "OutlinedTextField" not in stripped:
            if any(a in stripped for a in exempt_by_design):
                continue
            raise AssertionError(f"编辑页裸 Text（未指定 color，对比度不可控）: {stripped[:100]}")


def test_edit_title_has_explicit_color():
    """页标题必须显式 color——实机事故正是白名单豁免了裸 Text（深字深底）。"""
    seg = _task_edit_segment()
    title_lines = [l for l in seg.split("\n") if '"新建提醒"' in l and "Text(" in l]
    assert title_lines, "未找到页标题 Text"
    for line in title_lines:
        assert "color = cs.onSurface" in line, \
            f"页标题必须显式 color = cs.onSurface: {line.strip()[:120]}"


def test_theme_tokens_meet_contrast():
    """主题令牌：深色主题 onSurface 必须浅色、onSurfaceVariant 令牌必须存在。"""
    main = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
            "example" / "butler" / "MainActivity.kt").read_text(encoding="utf-8")
    assert "onSurface = Color(0xFFE2DDD2)" in main, "深色主题 onSurface 必须是浅米色（高对比）"
    assert "onSurfaceVariant = Color(0xFFB6B0A3)" in main, "onSurfaceVariant 令牌缺失"
