# -*- coding: utf-8 -*-
"""A253（2026-12-16）：进结果页/财务页零重建 WebView。

用户反馈「首页点数据看板显示天气日报有零点几秒延迟」。根因不是转场动画，
而是 ResultsScreen / FinanceScreen 各自的 WebViewPool 随页面组合销毁，重进时
new WebView + loadUrl + 解析大 HTML 的空窗。

闭环约束（行为+静态双层）：
  1) WebViewPool 在 AppRoot（Activity 级）唯一持有并 destroyAll，跨进出保活；
  2) 冷启动首帧后预热天气 WebView，点看板只 attach 已渲染视图；
  3) ResultsScreen / FinanceScreen 接收 hoisted 池，本地兜底池仅独立调用使用；
  4) 首帧态透传到页面，A179 预热/财务骨架不回归；
  5) ReportHost.update 仍无 loadUrl（切页零重载）。
"""
import re
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
MAIN = APP / "MainActivity.kt"
HOST = APP / "ReportWebHost.kt"
RESULTS = APP / "ui" / "ScreensResults.kt"
FINANCE = APP / "ui" / "ScreensFinance.kt"


def _s(p):
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _code(s):
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))


def test_app_root_owns_and_destroys_single_pool():
    host = _code(_s(HOST))
    main = _code(_s(MAIN))
    assert "val pool = remember {" in host, "池必须在 AppRoot 唯一持有"
    assert "DisposableEffect(pool) { onDispose { pool.destroyAll() } }" in host, \
        "AppRoot 销毁时必须统一 destroyAll，不泄漏"
    assert host.count("WebViewPool(") == 1, "AppRoot 只准建一个池（其余页面接收提升池）"
    assert "rememberReportWebHost(c.reports)" in main, "AppRoot 必须通过 helper 持有池（行数门禁）"


def test_startup_prewarms_weather_without_blocking_first_frame():
    main = _code(_s(MAIN))
    host = _code(_s(HOST))
    # 预热必须在 LaunchedEffect 内（首帧后），不能用同步代码压首页首帧
    prewarm = re.search(r"LaunchedEffect\(reports\)\s*\{\s*reports\[\"weather\"\]\?\.let\s*\{\s*pool\.get\(\"weather\",\s*it\)\s*\}\s*\}", host)
    assert prewarm, "冷启动必须在 LaunchedEffect 中按缓存 URI 预热天气 WebView"
    assert "sync.cachedReports()" in _s(MAIN), "预热依赖同步缓存 URI，缓存入口丢失"
    # ETF/机票不得在 AppRoot 预热（476KB 压首帧路径）
    assert "pool.get(\"etf\"" not in host and "pool.get(\"flight\"" not in host, \
        "ETF/机票仍由 ReportPage 首帧后预热，不得压首页首帧"


def test_screens_receive_hoisted_pool_and_first_frame():
    res = _code(_s(RESULTS))
    fin = _code(_s(FINANCE))
    assert "hoistedWebPool: WebViewPool? = null" in res
    assert "hoistedFirstFrame: Boolean = false" in res
    assert "val activePool = hoistedWebPool ?: webPool" in res, "结果页必须用提升池"
    assert "LaunchedEffect(hoistedFirstFrame) { if (hoistedFirstFrame) firstFrame = true }" in res, \
        "结果页首帧态未透传，A179 预热会失效"
    assert "hoistedWebPool: WebViewPool? = null" in fin
    assert "hoistedFirstFrame: Boolean = false" in fin
    assert "val activePool = hoistedWebPool ?: pool" in fin, "财务页必须用提升池"
    assert "LaunchedEffect(hoistedFirstFrame) { if (hoistedFirstFrame) firstFrameReady = true }" in fin, \
        "财务页首帧态未透传，骨架不收起"


def test_main_passes_pool_to_both_screens():
    main = _code(_s(MAIN))
    assert "hoistedWebPool = reportWebHost.pool," in main and "hoistedFirstFrame = reportWebHost.reportFirstFrame," in main, \
        "MainActivity 必须把提升池传给结果页"
    assert "hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.financeFirstFrame" in main, \
        "MainActivity 必须把提升池传给财务页"


def test_report_host_still_attaches_without_reload():
    s = _code(_s(RESULTS))
    assert "fun ReportHost" in s
    body = s[s.index("fun ReportHost"):]
    body = body[:body.index("\n}") + 2]
    assert "loadUrl" not in body, "ReportHost.update 不得 loadUrl，进页必须零重载"
    assert "addView(" in body and "removeAllViews()" in body, "attach/detach 逻辑丢失"


def test_theme_follows_app_dark_after_hoist():
    host = _code(_s(HOST))
    assert "val appDark = LocalAppDark.current" in host, "提升池必须读 APP 内深浅主题"
    assert "LaunchedEffect(appDark) { pool.configureDark(appDark) }" in host, \
        "预热前必须按 APP 主题注入，避免浅色先闪"
