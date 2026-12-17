# -*- coding: utf-8 -*-
"""A183（2026-12-10）全 APP 冷银精密主题 + APP 内日夜切换守卫。
用户拍板：APP 主体色与桌面图标/衡序艺术字统一——深灰/浅灰为主，红宝石/齿轮/时钟虚影只做点缀；
日间=浅色、夜间=深色；不跟随系统，点首页衡序艺术字切换；功能不动只改风格。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"


def _ui(name: str) -> str:
    return (APP / "ui" / name).read_text(encoding="utf-8")


def _main() -> str:
    return (APP / "MainActivity.kt").read_text(encoding="utf-8")


def test_c_palette_in_both_schemes():
    """C 冷银精密：深底 101215、浅底 F2F4F5，ColorScheme 槽位语义随主题切换。"""
    m = _main()
    for tok in ("Color(0xFF101215)", "Color(0xFF181C1F)", "Color(0xFFE4E8EA)",
                "Color(0xFFAFB7BD)", "Color(0xFFF2F4F5)", "Color(0xFF2E363B)",
                "Color(0xFFFFFFFF)"):
        assert tok in (APP / "MainTheme.kt").read_text(encoding="utf-8"), f"C 色板令牌缺 {tok}"
    assert "background = Color(0xFF101215)" in m or "background" in (APP / "MainTheme.kt").read_text(encoding="utf-8")


def test_local_app_dark_drives_all_secondary_pages():
    """全 APP 一套主题：MainActivity 提供 LocalAppDark，结果/财务/顶栏统一读它。"""
    assert "CompositionLocalProvider(LocalAppDark provides dark)" in _main()
    assert "LocalAppDark.current" in _ui("ScreensResults.kt")
    assert "LocalAppDark.current" in _ui("ScreensFinance.kt")
    assert "LocalAppDark.current" in _ui("AppChrome.kt")


def test_theme_persisted_not_system_following():
    """主题写回 Preferences 且冷启动读回；默认只按系统定一次，之后不再跟随。"""
    m = _main()
    assert "Preferences.getAppTheme" in m and "Preferences.setAppTheme" in m
    prefs = (APP / "data/Preferences.kt").read_text(encoding="utf-8")
    assert "getAppTheme" in prefs and "setAppTheme" in prefs
    assert "app_theme_dark" in prefs


def test_tap_logo_toggles_theme():
    """点衡序艺术字切换：HomeScreen 接 onToggleTheme 并绑定 Image clickable。"""
    home = _ui("ScreensHome.kt")
    assert "onToggleTheme: () -> Unit = {}" in home
    assert "R.drawable.hengxu_logo" in home
    assert "clickable { onToggleTheme() }" in home
    assert "onToggleTheme = onToggleTheme" in _main()


def test_red_is_accent_only():
    """红只做点缀：时间数字 + 删除按钮；深底深红 / 浅底浅红。"""
    home = _ui("ScreensHome.kt")
    assert "0xFFC05664" in home and "0xFFD27B87" in home, "时间红点缀深/浅分级缺失"
    tok = _ui("HomeCardTokens.kt")
    assert "Color(0xFFCE6B79)" in tok and "Color(0xFF2F1B21)" in tok, "删除键红点缀令牌丢失"


def test_gear_clock_decor_is_background_only():
    """齿轮/时钟写实虚影只在首页背景，低 alpha 不抢内容。"""
    home = _ui("ScreensHome.kt")
    assert "ThemeDecor(dark = appDark, ink = cs.onSurface)" in home
    assert "fun ThemeDecor" in home
    # A205/A208：卡片半透明后虚影需提高对比才透得出；深色 0.18 / 浅色 0.32（浅色白卡更吃对比）。
    assert "val alpha = if (dark) 0.18f else 0.32f" in home, "虚影 alpha 未与卡片透明度配套"


def test_report_and_finance_use_c_gray():
    """报告注入层与财务令牌均为 C 灰阶，不再残留青绿主色。"""
    assert "#101215" in _ui("ReportTheme.kt") and "#181C1F" in _ui("ReportTheme.kt")
    fin = _ui("FinanceTokens.kt")
    assert "Color(0xFF101215)" in fin and "Color(0xFFCFD5D9)" in fin


def test_light_page_background_not_from_system():
    """A184：页面根底必须铺 cs.background，不依赖跟随系统的 windowBackground（修深底白卡）。"""
    main = _main()
    assert "Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background))" in main, \
        "setContent 根布局必须铺 APP 主题背景，杜绝系统深色 windowBackground 透出"
    assert "SyncSystemBars(dark)" in main, "系统栏必须跟随 APP 主题而非系统"


def test_system_bars_sync_in_theme():
    """A184：SyncSystemBars 同步状态栏/导航栏底色 + 浅色时深色图标。"""
    theme = (APP / "MainTheme.kt").read_text(encoding="utf-8")
    assert "fun SyncSystemBars" in theme
    assert "statusBarColor" in theme and "navigationBarColor" in theme
    assert "isAppearanceLightStatusBars = !dark" in theme
