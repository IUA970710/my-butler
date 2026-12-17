# -*- coding: utf-8 -*-
"""A45 守卫：悬浮「回到顶部」按钮，APP 层统一注入三份报告。

2026-11-29 用户拍板：
  1) 按钮只在长报告页下拉超过约 1 屏后出现，回到页首自动隐藏（悬浮感，非常驻）；
  2) 三份报告页（天气/ETF/机票）都要有，统一在 APP 展示层注入；
  3) 不改后端报告生成器/邮件模板（邮件端保持原样）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel):
    return (APP / rel).read_text(encoding="utf-8")


def test_floating_button_injected_in_theme_layer():
    """悬浮按钮脚本必须在 ReportTheme 注入层，保证三份 WebView 报告都覆盖。"""
    src = _read("ui/ReportTheme.kt")
    assert "backToTop" in src or "back_to_top" in src or "back-to-top" in src, \
        "ReportTheme 必须含悬浮回到顶部注入脚本"
    assert "A45" in src, "必须标注 A45 依据"


def test_button_hidden_at_top_shown_after_scroll():
    src = _read("ui/ReportTheme.kt")
    assert "scrollY" in src, "必须监听滚动位置"
    assert "innerHeight" in src, "触发阈值按一屏（innerHeight）计算"
    assert "opacity" in src, "必须用透明度做淡入淡出，不是硬切"


def test_button_fixed_bottom_right_with_touch_target():
    src = _read("ui/ReportTheme.kt")
    assert "position:fixed" in src, "按钮必须固定定位（悬浮感）"
    assert "right:" in src and "bottom:" in src, "按钮固定在右下角"
    assert "48px" in src, "触控热区至少 48px（Material 无障碍标准）"


def test_smooth_scroll_and_theme_aware():
    src = _read("ui/ReportTheme.kt")
    assert "behavior:'smooth'" in src or 'behavior:"smooth"' in src or "scrollTo" in src, \
        "点击必须平滑滚回顶部"
    assert "DARK" in src, "按钮配色必须跟随深浅色主题"


def test_appears_within_one_screen_and_no_rectangle_highlight():
    """A126：半屏即出现（早于一屏），并去掉 WebView 点击后的矩形高亮。"""
    src = _read("ui/ReportTheme.kt")
    assert "(window.innerHeight || 0) * 0.5" in src, \
        "出现阈值必须从 0.9 屏降到 0.5 屏（约 300-400px）"
    assert "opacity .15s ease" in src, "淡入动画必须缩短，避免视觉上'出现晚了'"
    assert "-webkit-tap-highlight-color:transparent" in src, \
        "Android WebView 默认点击矩形高亮未关闭（用户红框反馈）"
    assert "__hd_backtop_style" in src and ":active" in src, \
        "按压反馈必须只作用于按钮自身，不能依赖系统默认高亮"


def test_injection_idempotent():
    src = _read("ui/ReportTheme.kt")
    assert "getElementById" in src and "remove" in src, \
        "重复注入必须先移除旧按钮，避免切换深浅色时叠加多个按钮"


def test_all_three_reports_use_injection_point():
    """三份报告 WebView 都必须走 ReportTheme.inject（既有主题守卫已覆盖），
    这里确认注入脚本不挑报告：脚本按 body 注入，不写死某一份报告的文件名。"""
    src = _read("ui/ReportTheme.kt")
    assert "flight.html" not in src and "etf.html" not in src and "weather.html" not in src, \
        "悬浮按钮脚本必须对所有报告通用，禁止写死报告文件名"


def test_mail_template_untouched():
    """报告 HTML 生成器里不得出现悬浮按钮脚本（邮件端保持原样）。"""
    gen = (ROOT / "backend" / "scripts" / "rebuild" / "flight" / "check.py").read_text(encoding="utf-8")
    assert "position:fixed" not in gen and "scrollY" not in gen, \
        "后端报告生成器禁止注入悬浮按钮脚本（那是 APP 展示层职责）"
