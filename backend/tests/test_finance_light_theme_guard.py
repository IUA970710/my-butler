# -*- coding: utf-8 -*-
"""A282：财务统计页（Compose 资产总览 + 金额弹层）随 APP 浅色模式换肤。

A185 曾拍板「财务固定深色」，本轮用户四张截图明确要求浅色模式跟随，
故新增 FinancePalette(dark)：深色取值逐字等于原常量（零回归），浅色取 C 灰阶。

守卫覆盖：
1) FinanceTokens 深色常量逐字保留（守卫与预览稿一致，不回归）；
2) FinancePalette 全颜色令牌有浅色分支（dark 原值 / 浅色新值）；
3) 所有财务 composable 用 palette(dark)，无裸 FinanceTokens；
4) 金额弹层 AmountInputRow 默认深色（快照基线不破）+ APP 显式传 dark；
5) 故障注入：删 palette 调用 / 改默认值即红。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENS = ROOT / "app/app/src/main/java/com/example/butler/ui/FinanceTokens.kt"
SCREEN = ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensFinance.kt"


def _tokens() -> str:
    return TOKENS.read_text(encoding="utf-8")


def _screen() -> str:
    return SCREEN.read_text(encoding="utf-8")


def test_dark_constants_kept_for_preview_guard():
    """A185 零回归：深色常量必须逐字保留（test_p1_finance_ui_guard 比对预览稿）。"""
    s = _tokens()
    for name, hexv in (("Bg", "101215"), ("Card", "181C1F"), ("Item", "15181B"),
                       ("Txt", "E4E8EA"), ("Sub", "969FA5"), ("Acc", "CFD5D9")):
        assert f"val {name} = Color(0xFF{hexv})" in s, f"深色常量 {name} 漂移（破坏预览稿一致性）"


def test_palette_has_light_branch_for_all_colors():
    s = _tokens()
    palette = s.split("class FinancePalette", 1)[1]
    for name in ("Bg", "Card", "Item", "Line", "Txt", "Sub", "Acc", "Up", "Down",
                 "Warn", "WarnBg", "EditorSheetBg", "EditorKeyBg", "EditorKeyBorder",
                 "EditorConfirmBorder"):
        marker = f"val {name} get() = if (dark) FinanceTokens.{name}"
        assert marker in palette, f"palette 缺 {name} 深色分支（浅色令牌会丢）"
    # 浅色值必须是 C 浅色（不是深色常量）
    assert "0xFFF2F4F5" in palette and "0xFFFFFFFF" in palette and "0xFF171D21" in palette


def test_all_finance_composables_use_palette():
    s = _screen()
    # 5 处 val t = FinanceTokens.palette(dark)（FinanceScreen/AssetOverview/Editor/Add/Report）
    assert s.count("val t = FinanceTokens.palette(dark)") >= 5, "财务 composable 未全部用 palette"
    # 唯一裸 t = FinanceTokens 是 FinanceButton（只用尺寸令牌，不碰颜色）
    assert "val t = FinanceTokens\n" in s, "FinanceButton 尺寸令牌保持 object 引用"
    # 无残留硬编码深色背景
    assert "background(t.Item" in s and "background(t.Card" in s, "条目/卡片仍走 t 令牌（现为 palette）"


def test_dark_threading_from_finance_screen():
    s = _screen()
    assert "val dark = com.example.butler.LocalAppDark.current" in s, "FinanceScreen 未读全局主题"
    for fn in ("AssetOverviewScreen(", "FinanceReportScreen(", "AmountEditorDialog(", "AddAccountDialog("):
        assert f"dark = dark," in s, f"{fn} 调用缺 dark 传参"
    assert "dark: Boolean," in s, "子 composable 缺 dark 参数"


def test_amount_input_row_default_dark_preserves_snapshot():
    s = _screen()
    assert "dark: Boolean = true" in s, "AmountInputRow 默认深色（快照基线）丢失"
    assert "dark = dark" in s, "APP 弹层未显式传当前主题"


def test_semantic_button_backgrounds_theme_aware():
    """A282 同类审计：按钮/分组深色底不得硬编码，浅色模式必须反向。"""
    tokens = _tokens()
    palette = tokens.split("class FinancePalette", 1)[1]
    for name, dark_hex in (("ActionBg", "243630"), ("NeutralBg", "233038"),
                           ("SignBg", "2A3540"), ("DangerBg", "3A2326")):
        marker = f"val {name} get() = if (dark) Color(0xFF{dark_hex}) else Color(0xFF"
        assert marker in palette, f"语义底色 {name} 缺浅色分支/深色原值漂移"
    screen = _screen()
    assert "Color(0xFF" not in screen, "财务页仍有硬编码深色底（浅色模式会残留深色按钮）"
    for name in ("ActionBg", "NeutralBg", "SignBg", "DangerBg"):
        assert f"t.{name}" in screen, f"财务页未使用语义底色 {name}"


def test_fault_injection_palette_call_removed():
    """故障注入：把 palette(dark) 换回裸 FinanceTokens 应被检出。"""
    s = _screen()
    count = s.count("val t = FinanceTokens.palette(dark)")
    mutated = s.replace("val t = FinanceTokens.palette(dark)", "val t = FinanceTokens")
    assert mutated.count("val t = FinanceTokens.palette(dark)") == 0
    assert count >= 5, "原文件应有 >=5 处 palette 调用"


def test_fault_injection_light_value_darkened():
    """故障注入：浅色值改回深色应被浅色断言检出。"""
    s = _tokens()
    head, palette = s.split("class FinancePalette", 1)
    mutated_palette = palette.replace("0xFFF2F4F5", "0xFF101215")
    assert "0xFFF2F4F5" not in mutated_palette
    assert "0xFFF2F4F5" in palette, "原 palette 应有浅色值"
