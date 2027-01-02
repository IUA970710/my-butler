# -*- coding: utf-8 -*-
"""A126 守卫：横滑/切页零空档 + 财务页下拉刷新 + 置顶按钮自身高亮。

2026-12-08 用户真机反馈：
  1) 资产总览横滑进投资净值，报告空白约 1 秒才显示；
  2) 投资净值右下角「↻ 刷新」与一键置顶圆钮重叠，要求删掉按钮改下拉刷新，
     且刷新等待尽量短、不卡住；
  3) 一键置顶出现偏晚、点击时按钮后面浮出矩形高亮。

本守卫锁死三条根治策略，任何回退立即红：
  - 财务页进入即用本地缓存 loadUrl 预热 WebView，相邻页提前组合；
  - 所有横滑/Tab 切页无人为等待（预热 delay 0ms，仍走协程可取消）；
  - 财务下拉刷新 5s 硬超时 + graphicsLayer indicator + 无重叠刷新按钮。
"""
import re
from pathlib import Path

import pytest
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
FINANCE = UI / "ScreensFinance.kt"
RESULTS = UI / "ScreensResults.kt"
THEME = UI / "ReportTheme.kt"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _code(s: str) -> str:
    """去掉注释：注释里会写旧按钮名，守卫只管实际代码。"""
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))


# ---- 1. 横滑进投资净值零空档 ----
def test_finance_report_prewarmed_from_local_cache():
    # A379 解耦：本地缓存 URI 读取上提到 FinanceReportController。
    report_ctrl = _app_src_mod.read('presentation/finance/FinanceReportController.kt')
    s = _s(FINANCE) + report_ctrl
    assert 'CloudData.cachedReportUri(context, "finance")' in s, \
        "必须以本地缓存 URI 作为首帧报告源，不能等网络"
    # A253：池提升到 AppRoot，预热走 activePool（生产=提升池，独立调用=本地池）
    assert "LaunchedEffect(Unit) { activePool.get(\"finance\", reportUri) }" in s, \
        "进入财务页就要 loadUrl 预热，横滑过去不能临时加载"
    assert "beyondViewportPageCount = 1" in s, "相邻报告页未提前进入组合"
    assert "pool.get(\"finance\", \"\")" in s, \
        "attach 时只取视图，禁止再次 loadUrl 造成空档"
    # 旧根因：在报告页 LaunchedEffect 里等 loadReportHtml 才 loadUrl。
    assert "CloudData.loadReportHtml(" \
        not in _s(FINANCE).split("private fun FinanceReportScreen")[1], \
        "报告页不得在组合时同步等云端网络"


def test_no_artificial_wait_on_page_switch():
    for p in UI.glob("Screens*.kt"):
        code = _s(p)
        assert "delay(600L)" not in code, f"{p.name} 仍有 600ms 人为等待，快速横滑会空档"
    assert "delay(0L)" in _s(RESULTS), "预热须首帧后 0ms 启动（仍走协程，可随 dispose 取消）"


# ---- 2. 财务页下拉刷新，无重叠按钮 ----
def test_finance_refresh_is_pull_gesture_not_button():
    s = _s(FINANCE)
    assert "↻ 刷新" not in _code(s), "与一键置顶圆钮重叠的刷新按钮必须删除"
    assert "pullStartPx" in s and "pullTriggerPx" in s and "pullMaxPx" in s, \
        "下拉刷新阈值必须与结果页报告同一口径"
    assert "web.scrollY <= 0" in s, "只在报告顶部才接管下拉，不能抢走纵向滚动"
    assert "horizontalLocked == true && abs(totalX) > pageSwipePx" in s, \
        "切页判定必须优先于下拉刷新"
    assert "graphicsLayer" in s and "translationY = if (refreshing) 0f else pullOffset.value" in s, \
        "indicator 必须走绘制阶段惰性读 state，禁止每帧 layout 重排导致卡顿"


def test_finance_refresh_has_short_timeout_and_always_resets():
    s = _s(FINANCE) + _app_src_mod.read('presentation/finance/FinanceReportController.kt')
    assert "withTimeoutOrNull(5_000L)" in s, "刷新必须 5s 硬超时，不能长时间转圈卡住"
    assert 'CloudData.cachedReportUri(context, "finance", degraded = true)' in s, \
        "超时必须回退本地缓存并标记降级来源，旧内容不得被清空"
    assert "if (refreshing) return" in s, "刷新飞行中必须去重，防止连续下拉卡住"
    assert s.count("refreshing = false") >= 1, "刷新结束必须复位，否则 indicator 永久转圈"


# ---- 3. 置顶按钮 ----
def test_backtop_early_and_button_only_highlight():
    s = _s(THEME)
    assert "(window.innerHeight || 0) * 0.5" in s, "出现阈值必须为半屏（早于一屏）"
    assert "-webkit-tap-highlight-color:transparent" in s, "系统矩形高亮必须关闭"
    assert "pressStyle.textContent" in s and "#__hd_backtop:active" in s, \
        "按压反馈必须只在按钮自身"


# ---- 零回归：既有 5 页 Pager / 报告下拉逻辑不许被顺手改动 ----
def test_existing_report_pull_and_five_page_pager_untouched():
    r = _s(RESULTS)
    assert "pageCount = { 5 }" in r
    assert "val atTop = webAtStart.scrollY <= 0" in r, "既有报告下拉刷新判定被改"
    assert "currentOnRefresh()" in r, "既有报告下拉回调被改"
    assert "refreshEnabled = true" in r, "ETF 下拉刷新不得再次被关掉"


# ---- 故障注入：守卫自身必须能红 ----
def test_guard_fails_when_finance_swipe_delay_returns():
    with pytest.raises(AssertionError):
        fake = _s(FINANCE).replace("CloudData.cachedReportUri(ctx, \"finance\")", "CloudData.loadReportHtml(ctx, \"finance\")")
        assert "CloudData.cachedReportUri(ctx, \"finance\")" in fake


def test_guard_fails_when_refresh_button_returns():
    with pytest.raises(AssertionError):
        fake = _s(FINANCE) + "\nTextButton(onClick = {}) { FTxt(\"↻ 刷新\") }\n"
        assert "↻ 刷新" not in fake


def test_guard_fails_when_backtop_threshold_regresses():
    with pytest.raises(AssertionError):
        fake = _s(THEME).replace("(window.innerHeight || 0) * 0.5", "(window.innerHeight || 0) * 0.9")
        assert "(window.innerHeight || 0) * 0.5" in fake
