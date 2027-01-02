"""全局 Tab 左右滑动切换 + 连续刷新去重守卫（2026-11-28）。

用户诉求：
  1) 结果页顶层三 Tab（执行动态/数据报告/云端任务）与报告子层三 Tab
     （天气/ETF/机票）都要支持手指左右滑动切换（主流 App 交互）。
  2) 连续点「刷新」后报告页中间一直转圈、过一会自己消失 —— 根因是刷新
     无去重：后一次点击的 onStart(loading=true) 覆盖前一次 onCache(false)，
     loading 一直亮到最后一次网络结束（最长 25s）。修法：飞行中去重 + finally 复位。
"""
from _screens_src import screens_src
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
SCREENS = screens_src()
import _app_src
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = APP / "MainActivity.kt"
ALL_SRC = _app_src.activity_all()


def _strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _body(src, start_marker, end_marker):
    i = src.index(start_marker)
    j = src.index(end_marker, i) if end_marker in src[i:] else len(src)
    return src[i:j]


# ---- 顶层三 Tab 左右滑动 ----
def test_top_tabs_use_horizontal_pager():
    src = _strip_comments(SCREENS)
    body = _body(src, "fun ResultsScreen(", "/** 可左右甩出删除的通知卡片")
    assert "rememberPagerState" in body, "未创建 Pager 状态"
    assert "HorizontalPager" in body, "三 Tab 未用 HorizontalPager，无法左右滑动"
    assert "pageCount = { 5 }" in body, "未用单层 5 页 Pager（A79 返程合并；嵌套 Pager 会互吃手势）"
    assert "animateScrollToPage" in body, "点击 Tab 未用 animateScrollToPage 联动 Pager"
    assert "pagerState.currentPage" in body, "TabRow 选中态未与 Pager 联动（滑动时指示条不动）"
    assert "initialPage = startPage" in body, "通知直达落点(initialTab)未接入 Pager initialPage"
    # A179：执行动态入口删除；三页平级 Tab 映射底层 5 页 Pager 的 1/2/3。
    assert "REPORT_KEYS[page - 1]" in body, "报告子页未映射到 5 页 Pager"
    for label in ("☀天气日报", "▦ETF看板", "✈机票监控"):
        assert f'"{label}"' in body, f"三页 Tab 文案 {label} 丢失"
    assert '"☁云端任务"' not in body, "云端任务须从 TabRow 拿掉（A179，仅首页统计卡直达）"
    assert '"执行动态"' not in body, "执行动态入口须删除（A178）"


def test_top_pager_keeps_notice_swipe_delete():
    """顶层左右滑不能吃掉通知卡左滑删除（用户明确要求保留，守卫 test_tab_perf 亦锁定）。"""
    src = _strip_comments(SCREENS)
    body = _body(src, "internal fun SwipeableNoticeCard", "internal val REPORT_KEYS")
    assert "detectHorizontalDragGestures" in body, "左滑删除手势被 Pager 改造吃掉"
    assert "Animatable(offsetX)" in body, "甩出回弹动画丢失"


# ---- 报告子层三 Tab 左右滑动 + WebView 手势隔离 ----
def test_report_tabs_are_views_of_single_pager():
    """A179：三页平级 Tab 是底层 5 页 Pager 的视图，不再有嵌套 Pager。"""
    src = _strip_comments(SCREENS)
    results = _body(src, "fun ResultsScreen(", "/** 可左右甩出删除的通知卡片")
    assert "if (curPage in 1..3)" in results, "云端页不得渲染 TabRow（A179）"
    assert "TabRow(selectedTabIndex = curPage - 1)" in results, \
        "三页 Tab 选中态未由 Pager 反推"
    assert "fontSize = 15.sp" in results, "三页 Tab 未放大到 15sp（A179）"
    assert "animateScrollToPage(i + 1)" in results, "三页 Tab 点击未映射到 5 页 Pager"
    assert "REPORT_LABELS.take(3)" not in results, "旧报告子三 Tab 必须删除（A178）"
    for label in ("☀天气日报", "▦ETF看板", "✈机票监控"):
        assert f'"{label}"' in results, f"三页 Tab 文案 {label} 丢失"
    assert "coerceIn(1, 3)" in results, "横滑须钳制在三页范围（A179）"
    # ReportPage 是单页视图，不含自己的 Pager（嵌套会互吃手势）
    rp_src = (APP / "ui" / "ScreensResults.kt").read_text(encoding="utf-8")
    rpage = _body(_strip_comments(rp_src), "internal fun ReportPage", "唯一 WebView 宿主")
    assert "HorizontalPager" not in rpage, "ReportPage 内不得嵌套 Pager"
    # 历史事故是「alpha 叠放多个 WebView 容器」导致多原生 View 争抢手势。
    # 2026-11-28 下拉刷新 indicator 用 Modifier.alpha 做透明度动画（单一 WebView，非叠放），
    # 不属该事故。故精确锁：ReportPage 内只能有一个 ReportHost、且不得用 alpha 叠放多个宿主。
    assert rpage.count("ReportHost(pool = pool, activeKey = activeKey)") == 1, \
        "ReportPage 只能有一个 WebView 宿主调用（禁止 alpha 叠放多 WebView）"
    # A87（2026-12-01）：indicator 用 graphicsLayer 惰性读 pullOffset 做跟手位移
    # （绘制阶段，不重组父布局，解决下拉卡顿）——这是单一 indicator 层，不是多 WebView 叠放。
    # 历史禁令只针对「graphicsLayer 叠放透明 WebView 容器」，故改为精确断言：
    # WebView 宿主调用前后不得出现 graphicsLayer。
    host_at = rpage.index("ReportHost(pool = pool, activeKey = activeKey)")
    assert "graphicsLayer" not in rpage[max(0, host_at - 120):host_at + 120], \
        "禁止用 graphicsLayer 叠放透明 WebView 容器（indicator 层除外）"
    assert "ReportHost(pool = pool, activeKey = activeKey)" in rpage, "WebView 宿主调用被破坏"


# ---- P0: 报告页垂直滚动 vs 左右切页手势仲裁（2026-11-28）----
def test_report_page_vertical_scroll_not_stolen_by_pager():
    """报告页是原生 WebView：必须关掉 Pager 内置横向手势，改由严格方向锁定手势仲裁，
    否则用户斜向下滑看报告时被误判横向切页、页面左右晃动卡死（用户真机 P0 反馈）。"""
    src = _strip_comments(SCREENS)
    results = _body(src, "fun ResultsScreen(", "/** 可左右甩出删除的通知卡片")
    # 1) 报告页动态关掉 Pager 内置手势（非报告页保持启用，LazyColumn 无冲突）
    assert "val reportPageNow = pagerState.settledPage in 1..3" in results, \
        "必须用 settledPage 判报告页（用 currentPage 会在拖拽中途 true→false 取消手势、卡在页间）"
    assert "userScrollEnabled = !reportPageNow" in results, "报告页未关闭 Pager 内置手势，垂直滚动仍会被抢"
    # 2) 报告页用 onSwipePage 回调切页（自定义方向锁定手势触发）
    assert "onSwipePage = { dir ->" in results, "报告页未接入自定义切页回调"
    assert "swiftPageBy(pagerState, coroutineScope, page, dir)" in results, "缺报告页切页辅助调用"
    # 3) ReportPage 内严格方向锁定：纵向放行、横向才消费
    rpage = _body(src, "internal fun swiftPageBy", "/**\n * 唯一 WebView 宿主")
    assert "awaitEachGesture" in rpage and "awaitFirstDown" in rpage, "报告页未用底层手势仲裁"
    assert "PointerEventPass.Initial" in rpage, "未在 Initial pass 观察手势（过晚会抢走 WebView 滚动）"
    assert "horizontalLocked = abs(dx) > abs(dy) * 1.3f" in rpage, "方向锁定阈值(1.3)丢失——须用主流 ViewPager 经验值，过高横滑失灵/过低误伤纵滑"
    assert "change.consume()" in rpage, "横向占优时未消费事件（WebView 会左右晃动）"
    # 2026-11-28 ETF 放大 modal 修复：modal 打开时不消费、不切页，Chart.js 平移优先。
    assert "if (horizontalLocked == true && abs(totalX) > pageSwipePx && !modalOpen.get())" in rpage, \
        "松手切页判定丢失（须保留 modal 打开时不切页的门禁）"
    # 阈值必须 dp 化，不能硬编码 px（不同 density 设备手感差异过大）
    assert "directionSlopPx = with(density) { 16.dp.toPx() }" in rpage, "方向判定点未 dp 化到 16dp（过早会因手抖误判方向）"
    assert "pageSwipePx = with(density) { 34.dp.toPx() }" in rpage, "切页位移阈值未 dp 化"
    # 4) 关键：纵向分支绝不 consume（守卫核心——防止再次抢走垂直滚动）
    assert "不 consume" in SCREENS, "纵向放行语义注释缺失（防止未来误改成消费）"
    # 5) 通知卡左滑删除仍保留（不能因本次修复被牺牲）
    assert "detectHorizontalDragGestures" in src, "通知卡左滑删除手势被误删"


# ---- 连续刷新去重 ----
def test_refresh_is_deduplicated():
    src = _strip_comments(ALL_SRC)
    body = src[src.index("fun loadCloudData("):]
    assert "inFlight" in body, "缺少刷新飞行中去重标志"
    assert "if (inFlight) return" in body, "未对连点刷新去重"
    assert "inFlight = true" in body, "去重标志未置位"
    assert "finally" in body and "inFlight = false" in body, "去重标志未在 finally 复位（失败后永久无法刷新）"


# ---- A186：数据看板入口不得落回已删的执行动态页 ----
def test_dashboard_entry_never_lands_on_removed_notice_page():
    """2026-12-10 真机事故：点「数据看板」显示「共 0 条 / 暂无执行记录」。

    根因：A168 提升的 PagerState initialPage=0（执行动态），A178 删入口时只改了
    ResultsScreen 的 startPage 默认值；MainActivity 仍传同一提升态，且 onOpenResults
    只置 jumpTab=-1、jumpToken 不变 → LaunchedEffect 不切页，首帧直接落页 0。
    守卫必须同时锁「提升态初始页」和「入口显式回页 1」，少任一都会复发。
    """
    main = _strip_comments(_app_src_mod.activity_all())
    assert "rememberPagerState(initialPage = 1" in main, \
        "提升态首帧必须是天气页(1)，否则数据看板开局落在已删的执行动态页(0)"

    assert "onOpenResults = { c.openResults() }" in main, "首页数据看板入口未接 openResults"
    entry_m = re.search(r"fun openResults\(\) \{([^\n]*)\}", main)
    assert entry_m, "找不到数据看板入口 openResults"
    entry = entry_m.group(1)
    for token in ("jumpTab = -1", "jumpReport = -1", "requestResultsPage(1)",
                  "showResults = true", "jumpToken++"):
        assert token in entry, "数据看板入口缺 %s（A186 空页事故复发）" % token
    assert "resultsPagerState.requestScrollToPage(page)" in main, \
        "入口显式回页 1 未接到提升态 Pager"

    results = _strip_comments(SCREENS)
    start = results[results.index("val startPage = when {"):results.index("val pagerState = hoistedPagerState")]
    # [GUARD-UPDATED 2027-01-02] A380 修复：新外壳补回「执行动态」入口，仅显式 initialTab==0 才直达页0；
    # 默认（else）与数据看板 openResults 仍必须落天气页1，不得回到 A186 空页事故。
    assert "initialTab == 0 -> 0" in start, "显式执行动态请求未映射到页0（通知记录页重新不可达）"
    assert "else -> 1" in start, "默认首屏必须是天气页1（否则数据看板开局落在执行动态页）"
    assert "initialTab >= 0 -> 1" not in start, "旧兜底仍把显式请求吞成天气页1"
    broken = start.replace("else -> 1", "else -> 0")
    assert broken != start and "else -> 0" in broken, "故障注入未生效"
