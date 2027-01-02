# 全 APP 顶栏一致性 + 财务两页横滑守卫（A125，2026-12-08 用户拍板）。
#
# 事故根因：
#  ① 返回按钮三个页面各写各的——财务 12sp/#2FB89A、结果默认 16sp/#7FB89A、
#    更新 14sp/#7FB89A，且全无点击内边距，热区只有文字本身；
#  ② 财务统计「资产总览 / 投资净值」只有 TabRow 点击切换，用户要求与结果页
#    同一套左右横滑翻页操作逻辑。
# 本守卫把「唯一顶栏组件 + 唯一手感规格 + 财务两页可横滑」锁死：
# 任何页面私写 Text("返回") 或财务页退回 when(tab) 都立即红。
from pathlib import Path

import pytest
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"
CHROME = UI / "AppChrome.kt"
FINANCE = UI / "ScreensFinance.kt"
RESULTS = UI / "ScreensResults.kt"
UPDATE = UI / "UpdateScreen.kt"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


# ---- 统一规格：唯一返回组件 ----
def test_back_button_single_source():
    """三个二级页必须共用 AppBackButton，禁止私写 Text("返回")。"""
    for p in (FINANCE, RESULTS, UPDATE):
        src = _s(p)
        assert "AppBackButton(" in src, f"{p.name} 未用统一返回组件"
        assert 'Text("返回"' not in src, f"{p.name} 仍私写返回按钮（风格割裂根因）"
        assert 'FTxt("返回"' not in src, f"{p.name} 仍私写返回按钮（风格割裂根因）"


def test_touch_target_matches_material_guidelines():
    """全网核实规范：Material 3 48dp 热区 / 18sp Medium 文字 / 统一顶栏色（A185冷银灰阶）。"""
    c = _s(CHROME)
    assert "const val ACTION_TEXT_SP = 18" in c, "字号未锁 18sp（A185 放大）"
    assert "const val MIN_HIT_DP = 48" in c, "热区未锁 48dp（Material 3 最小触摸目标）"
    assert "fontWeight = FontWeight.Medium" in c, "字重未锁 Medium"
    assert ".heightIn(min = AppChrome.MIN_HIT_DP.dp)" in c, "返回/操作按钮缺 48dp 热区"
    # [GUARD-UPDATED 2027-01-02] A380 用户批准返回钮改玻璃圆片并按压缩放：
    # 点击语义由 Motion.pressScale 统一提供（其内部仍 .clickable），必须同时锁定两处。
    assert ".pressScale(onClick = onBack)" in c, "返回按钮热区未绑定点击"
    motion = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
              / "ui" / "Motion.kt").read_text(encoding="utf-8")
    assert "fun Modifier.pressScale(onClick: () -> Unit" in motion and ".clickable(" in motion, \
        "pressScale 必须自带 clickable 点击语义（否则返回钮不可点）"
    assert "Color(0xFFCFD5D9)" in c and "Color(0xFF2E363B)" in c, "统一灰阶色值丢失（A185）"
    assert "LocalAppDark.current" in c, "APP 内深浅主题自适应丢失（A183）"


def test_all_three_pages_share_same_color_rule():
    """财务固定深色表面；结果/更新跟随 APP 内主题（A183）。三页同一色值函数。"""
    assert "AppBackButton(onBack = onBack, isDarkSurface = true)" in _s(FINANCE)
    assert "AppBackButton(onBack = onBack)" in _s(RESULTS)
    assert "AppBackButton(onBack = onClose)" in _s(UPDATE)


def test_header_right_actions_use_same_spec():
    """A178：结果页顶栏检查更新已删，全 APP 只留首页一个入口。
    A128：财务页编辑按钮已按用户要求删除（金额直接点开改值），右侧改为等宽占位。"""
    r = _s(RESULTS)
    assert "AppHeaderAction(" not in r, "结果页顶栏检查更新须删除（A178）"
    assert '"检查中…" else "检查更新"' not in r, "结果页不得残留检查更新文案"
    home = (UI / "ScreensHome.kt").read_text(encoding="utf-8")
    hub = (UI / "ScreensCategory.kt").read_text(encoding="utf-8")
    # 2026-12-23 首页 4 大类重构：检查更新收进「设置 · 本机」，首页不再显示。
    assert 'Text("检查更新 ›"' not in home, "首页不得再显示检查更新入口"
    assert 'HubItem("更", "检查更新", "版本号与更新说明"' in hub, "设置·本机大类缺检查更新入口"
    f = _s(FINANCE)
    assert "⋯ 编辑" not in f, "财务页编辑按钮必须删除（A128）"
    assert "Spacer(Modifier.width(AppChrome.MIN_HIT_DP.dp))" in f, "删除后标题须用等宽占位保持居中"


# ---- 财务两页横滑 ----
def test_finance_two_pages_have_horizontal_pager():
    """资产总览/投资净值必须可左右横滑，不再是 when(tab) 点击切换。"""
    s = _s(FINANCE)
    assert "HorizontalPager(" in s, "财务两页缺横滑 Pager"
    assert "rememberPagerState(initialPage = 0, pageCount = { 2 })" in s, "Pager 页数必须为 2"
    assert "when (tab)" not in s, "仍用旧 when(tab) 切换（无横滑）"
    assert "pagerState.animateScrollToPage(i)" in s, "Tab 点击未联动 Pager"
    assert "val tab = pagerState.currentPage" in s, "Tab 选中态未随横滑反推"
    assert "AppChrome.MIN_HIT_DP.dp" in s, "右侧占位宽度未跟随统一热区"


def test_finance_webview_swipe_uses_strict_direction_lock():
    """WebView 页必须严格方向锁定：纵向放行滚动，只有明确横向才切页。"""
    s = _s(FINANCE)
    assert "userScrollEnabled = !reportPageNow" in s, "WebView 页未关 Pager 内置手势"
    assert "val reportPageNow = pagerState.settledPage == 1" in s, "必须用 settledPage 判定"
    assert "currentPage" not in s.split("val reportPageNow")[1].split("HorizontalPager")[0], \
        "横滑判定不得用 currentPage（中途 true→false 会取消拖拽）"
    assert "financeReportSwipeModifier(" in s, "缺报告页严格方向锁定手势"
    assert "directionSlopPx" in s and "abs(dx) > abs(dy) * 1.3f" in s, "方向阈值偏离已验证口径"
    assert "pageSwipePx" in s, "缺切页位移阈值"
    assert "onSwipePage(" in s, "横滑回调未接入"


# ---- 零回归：既有 5 页 Pager 不许被 finance 改动 ----
def test_existing_five_page_pager_untouched():
    s = _s(RESULTS)
    assert "pageCount = { 5 }" in s, "既有 5 页 Pager 被改动"
    assert 'arrayOf("weather", "etf", "flight", "flight_return")' in s
    assert "if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]" in s
    assert "pageCount = { 2 }" not in s, "财务 2 页 Pager 不得混进结果页"


# ---- 故障注入 ----
def test_guard_fails_when_back_button_regresses():
    with pytest.raises(AssertionError):
        fake = _s(RESULTS).replace("AppBackButton(onBack = onBack)", 'Text("返回")')
        assert 'Text("返回"' not in fake


def test_guard_fails_when_finance_swipe_removed():
    with pytest.raises(AssertionError):
        fake = _s(FINANCE).replace("HorizontalPager(", "Column(")
        assert "HorizontalPager(" in fake
