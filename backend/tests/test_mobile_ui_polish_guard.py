# -*- coding: utf-8 -*-
"""A127 守卫：全网案例优化落地——骨架占位 / 降级轻提示 / 无障碍标签 / 安全区。

2026-12-08 用户按上轮全网对比建议明确「按这个建议修改」，落地 4 条：
  1) 首次安装无缓存骨架占位（与报告同色 #14191D）；
  2) 刷新失败轻量提示「使用本地缓存 · 下拉重试」，不铺全屏报错；
  3) 无障碍：返回/编辑补 contentDescription + 键盘焦点；回顶圆钮补 aria-label/
     tabindex/键盘触发；
  4) 底部安全区 env(safe-area-inset-bottom)，避免手势条机型贴边。
（第 5 条「刷新入口保持现状 + Tab 横向过渡动画不改」按建议保持，仅锁不回归。）

A179（2026-12-10 用户拍板提速）：结果页改为传 onFirstFrame 回调，
用于「首屏优先加载当前报告、首帧后预热其余两页」，不渲染骨架；5 页 Pager /
报告降级横幅 / 既有下拉刷新逻辑逐字不动。任何回退立即红。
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
POOL = UI / "WebViewPool.kt"
CHROME = UI / "AppChrome.kt"
THEME = UI / "ReportTheme.kt"
RESULTS = UI / "ScreensResults.kt"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _code(s: str) -> str:
    """去掉注释与字符串外的干扰：注释里会写旧值，守卫只管实际代码。"""
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))


# ---- 1. 首次无缓存骨架占位 ----
def test_webview_pool_optional_first_frame_callback():
    p = _s(POOL)
    assert "onFirstFrame: ((String) -> Unit)? = null" in p, \
        "WebViewPool 首帧回调必须可选（默认 null），否则结果页受影响"
    assert "onFirstFrame?.invoke(key)" in p, "onPageFinished 未回调首帧就绪"
    # A179：结果页传首帧回调用于预热提速（不用于骨架），且首帧态只驱动预热。
    assert "WebViewPool(context, onFirstFrame = { firstFrame = true })" in _s(RESULTS), \
        "结果页未接首帧回调（A179 提速）"
    assert "if (!firstFrame) return@LaunchedEffect" in _s(RESULTS) and \
        "pool.preloadSerial(" in _s(RESULTS), "首帧后串行预热逻辑丢失（A179/A332）"
    assert "Box(Modifier.fillMaxSize().background(t.Bg))" not in _s(RESULTS), \
        "结果页不得套财务骨架，首帧回调仅用于预热"


def test_finance_skeleton_uses_report_color_and_dismisses_on_first_frame():
    s = _s(FINANCE)
    assert "firstFrameReady" in s, "骨架缺首帧就绪状态"
    assert 'WebViewPool(ctx, onFirstFrame = { key -> if (key == "finance") firstFrameReady = true })' in s, \
        "财务页未接首帧回调"
    assert "if (!firstFrameReady)" in s, "骨架未在首帧前显示"
    assert "Box(Modifier.fillMaxSize().background(t.Bg))" in s, \
        "骨架底色必须是报告同色 FinanceTokens.Bg（#14191D），不能白屏"


# ---- 2. 刷新失败轻量提示 ----
def test_degrade_hint_is_lightweight_and_uses_report_meta():
    # A379 解耦：reportMeta / metaEpoch 读取上提到 FinanceReportController。
    s = _s(FINANCE) + _app_src_mod.read('presentation/finance/FinanceReportController.kt')
    assert 'CloudData.reportMeta("finance")' in s, "降级判定未复用结果页 reportMeta 口径"
    assert "CloudData.metaEpoch()" in s, "来源/戳变化必须触发横幅重组合（A47 口径）"
    assert "degradeSource.contains(\"失败\")" in s, "只在来源含失败时显示提示"
    assert "使用本地缓存 · 下拉重试" in s, "轻提示文案丢失"
    assert "⚠ 使用本地缓存" in s, "文案须带警示前缀"
    # 不能是 errorContainer 全屏报错（那是结果页三报告的样式，财务走令牌深色）。
    assert "errorContainer" not in s, "财务降级提示不得用全屏 Material 报错样式"


# ---- 3. 无障碍标签 + 键盘焦点 ----
def test_top_bar_has_semantics_and_keyboard_focus():
    c = _s(CHROME)
    assert "import androidx.compose.foundation.focusable" in c, "缺焦点导入"
    assert "import androidx.compose.ui.semantics.contentDescription" in c, "缺语义标签导入"
    assert ".semantics { contentDescription = \"返回\" }" in c, "返回按钮缺语义标签"
    assert ".semantics { contentDescription = text }" in c, "右侧操作缺语义标签"
    assert c.count(".focusable(true)") == 2, "返回/右侧操作都必须可键盘聚焦"


def test_backtop_button_has_aria_and_keyboard():
    s = _s(THEME)
    assert "btn.setAttribute('aria-label', '回到顶部')" in s, "回顶圆钮缺 aria-label"
    assert "btn.setAttribute('tabindex', '0')" in s, "回顶圆钮不可键盘聚焦"
    assert "btn.addEventListener('keydown'" in s, "回顶圆钮缺键盘事件"
    assert "e.key === 'Enter'" in s and "e.key === ' '" in s, "Enter/Space 未触发回顶"
    assert "e.preventDefault()" in s, "Space 未阻止默认滚动"


# ---- 4. 底部安全区 ----
def test_backtop_respects_safe_area():
    s = _s(THEME)
    assert "env(safe-area-inset-bottom, 0px)" in s, \
        "回顶圆钮 bottom 未加安全区，手势条机型会贴边"
    assert "bottom:calc(22px + env(safe-area-inset-bottom, 0px))" in s, \
        "安全区必须叠加在原有 22px 之上，不能改变默认间距"


# ---- 零回归：第 5 条建议「保持现状」+ 既有能力 ----
def test_refresh_entry_and_tab_transition_kept():
    """第 5 条建议：首页刷新 + 各页下拉并存、Tab 横向过渡动画不改。"""
    assert "↻ 刷新" in _s(UI / "ScreensHome.kt"), "首页刷新入口不得删除"
    assert "animateScrollToPage(i)" in _s(FINANCE), "财务 Tab 横向过渡动画不得改硬切"
    assert "pageCount = { 5 }" in _s(RESULTS), "既有 5 页 Pager 被改动"


def test_existing_report_degrade_banner_untouched():
    r = _s(RESULTS)
    assert "statusPresenter.reportMetaState.source.contains(\"失败\")" in r, "既有报告降级横幅被改"
    assert "⚠ ${statusPresenter.reportMetaState.source}" in r, "既有降级文案被改"


# ---- 故障注入 ----
def test_guard_fails_when_skeleton_color_white():
    with pytest.raises(AssertionError):
        fake = _s(FINANCE).replace("background(t.Bg)", "background(Color.White)")
        assert "Box(Modifier.fillMaxSize().background(t.Bg))" in fake


def test_guard_fails_when_safe_area_removed():
    with pytest.raises(AssertionError):
        fake = _s(THEME).replace("bottom:calc(22px + env(safe-area-inset-bottom, 0px))", "bottom:22px")
        assert "env(safe-area-inset-bottom, 0px)" in fake


def test_guard_fails_when_semantics_removed():
    with pytest.raises(AssertionError):
        fake = _s(CHROME).replace('.semantics { contentDescription = "返回" }', "")
        assert '.semantics { contentDescription = "返回" }' in fake
