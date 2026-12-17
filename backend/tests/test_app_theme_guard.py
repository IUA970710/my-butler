"""护眼主题守卫：防止"新增 WebView 页面/报告裸加载浅色模板"回归。

背景：曾出现"APP 外壳深色护眼、报告 WebView 却是刺眼白底"的问题。
根因是主题只做在 Compose 层，后端邮件模板写死浅色，WebView 裸加载。
闭环约束：所有 WebView 必须经 ReportTheme.inject 注入护眼主题，
且 APP 主题色与报告主题色保持一致。本测试静态扫描源码强制执行这条纪律。
"""
from _screens_src import screens_src
from pathlib import Path

import pytest

# backend/tests/ -> 项目根
ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def test_report_theme_module_exists_with_palette():
    """统一主题层必须存在，且含深浅两套护眼配色。"""
    src = _read("ui/ReportTheme.kt")
    assert "object ReportTheme" in src
    assert "fun inject" in src
    assert "evaluateJavascript" in src, "主题必须通过 JS 注入 WebView"
    # 深色配色（与 MainActivity.DarkColors 一致）
    for color in ("#101215", "#181C1F", "#E4E8EA", "#969FA5"):
        assert color in src, f"深色主题缺少配色 {color}"
    # 浅色配色（与 MainActivity.LightColors 一致）
    for color in ("#F2F4F5", "#FFFFFF", "#171D21"):
        assert color in src, f"浅色主题缺少配色 {color}"
    # 语义色保护：不能一刀切覆盖所有文字色
    assert "neutral(" in src, "必须按中性度判断，保留红涨绿跌等语义色"


def test_every_webview_uses_theme_inject():
    """任何创建 WebView 的源码文件都必须调用 ReportTheme.inject，禁止裸加载。"""
    kt_files = list(APP_SRC.rglob("*.kt"))
    webview_files = [f for f in kt_files if "WebView(" in f.read_text(encoding="utf-8")]
    assert webview_files, "未找到任何 WebView 创建点，检查是否被误删"
    for f in webview_files:
        src = f.read_text(encoding="utf-8")
        assert "ReportTheme.inject" in src, (
            f"{f.name} 创建了 WebView 但未注入护眼主题，会导致白底刺眼。"
            "必须调用 ReportTheme.inject(webView, dark)。"
        )


def test_report_view_follows_system_dark():
    """报告页必须跟随 APP 内深浅主题（A183），不能写死/跟随系统。"""
    src = screens_src()
    assert "LocalAppDark.current" in src, "结果页必须读取 APP 内深浅色（A183 不跟随系统）"
    assert "configureDark(dark)" in src, "深浅色变化必须通知 WebView 池重新注入"
    # 池化后，onPageFinished 注入逻辑迁到 WebViewPool.kt（WebView 集中创建处）
    pool = _read("ui/WebViewPool.kt")
    assert "onPageFinished" in pool, "必须在页面加载完成后注入主题"
    assert "ReportTheme.inject(it, dark)" in pool, "注入必须用池当前深浅色状态"
    assert "configureDark" in pool, "池必须支持深浅色切换后对全部已加载页重新注入"


def test_app_and_report_palette_aligned():
    """APP 原生主题与报告 WebView 主题配色必须一致，避免外壳/内容割裂。"""
    import _app_src
    main_src = _app_src.activity_all()
    theme_src = _read("ui/ReportTheme.kt")
    # 深色背景与卡片色两处必须相同
    assert "background = Color(0xFF101215)" in main_src
    assert "#101215" in theme_src
    assert "surface = Color(0xFF181C1F)" in main_src
    assert "#181C1F" in theme_src
