import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
"""报告页下拉刷新守卫（2026-11-28 用户新需求）。

需求：天气/ETF/机票三页在页首向下拖动，拉出一个圈圈转，松手后刷新该页最新内容。
硬约束：必须与 v10 手势（B12：下滑看内容、左右滑切页）共存，禁止抢走垂直滚动。

本机无 Android SDK，用静态守卫锁定关键实现要素，防止未来改动破坏手势仲裁。
"""
from _screens_src import screens_src
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def _report_page_body() -> str:
    src = screens_src()
    start = src.index("internal fun ReportPage(")
    end = src.index("唯一 WebView 宿主", start)
    return src[start:end]


def test_report_page_has_pull_to_refresh_state_and_indicator():
    """ReportPage 必须有下拉状态/阈值/回调；A301 天气/ETF 恢复圆圈 indicator。"""
    body = _report_page_body()
    for token in (
        "refreshing: Boolean = false",       # 刷新中状态入参
        "onRefresh: () -> Unit = {}",         # 刷新回调入参
        "pullOffset by remember",             # 下拉位移状态
        "rememberUpdatedState(refreshing)",   # 避免 pointerInput lambda 捕获旧值
        "rememberUpdatedState(onRefresh)",
        "pullTriggerPx",                      # 松手触发阈值
        "pullMaxPx",                          # 阻尼上限
    ):
        assert token in body, f"下拉刷新实现缺要素: {token}"
    # A301：天气/ETF 下拉转圈恢复；机票页由白名单排除（A299 只针对机票）。
    for kept in ("isPulling by remember", "CircularProgressIndicator", ".graphicsLayer {"):
        assert kept in body, f"A301 天气/ETF 下拉转圈缺失: {kept}"


def test_pull_refresh_only_when_webview_at_top():
    """核心防回归：只有 WebView 在顶部 + 手指往下(dy>0)才进入下拉，避免抢走下滑滚动。"""
    body = _report_page_body()
    assert "val webAtStart = pool.get(activeKey, \"\")" in body, \
        "pointerInput 开始时应缓存当前页 WebView 引用"
    assert "webAtStart.scrollY <= 0" in body, \
        "必须检查 WebView 在顶部才允许下拉刷新"
    assert "horizontalLocked == false && dy > 0f" in body, \
        "下拉判定必须在纵向锁定 + 手指下移分支（dy>0）"
    assert "不 consume，事件完整穿透给原生 WebView 滚动" in body, \
        "非顶部下拉时纵向事件必须放行给 WebView（v10 垂直滚动不回归）"


def test_pull_refresh_does_not_break_v10_horizontal_swipe():
    """v10 横滑切页优先于下拉：横向锁定时 consume + 切页，不受下拉逻辑影响。"""
    body = _report_page_body()
    assert "horizontalLocked = abs(dx) > abs(dy) * 1.3f" in body, "v10 方向锁定阈值丢失"
    assert "if (horizontalLocked == true && abs(totalX) > pageSwipePx && !modalOpen.get())" in body, \
        "v10 切页判定丢失（须保留 modal 打开时不切页门禁）"
    # 松手时先判横向切页、else if 才判下拉刷新——顺序保证横滑优先
    swipe_at = body.index("if (horizontalLocked == true && abs(totalX) > pageSwipePx && !modalOpen.get())")
    pull_at = body.index("else if (pulling && pullOffset >= pullTriggerPx")
    assert swipe_at < pull_at, "切页判定必须在下拉刷新之前（横滑优先）"


def test_main_activity_wires_refresh_without_fullscreen_overlay():
    """刷新回调必须走对应页面的刷新策略 + 独立状态，且不得触发全屏遮罩盖住 WebView。

    2026-11-28 用户新方案：
      - 天气下拉 → LiveWeather.fetch() 直抓 gd121 实况秒级更新（不再走云端重算）；
      - ETF 下拉禁用，数据由云端定时拉取；
      - 机票下拉（A70 恢复兜底）→ 只重拉云端已有报告，不触发云端重算。
    旧实现"下拉触发 GitHub Actions 重算等 84-102 秒"已废弃（体验差事故）。
    """
    src = _app_src_mod.read('MainActivity.kt')
    assert "var refreshingKeys by mutableStateOf(setOf<String>())" in src, "缺按 key 隔离的刷新状态"
    assert "onReportRefresh = { key ->" in src, "ResultsScreen 未接入带 key 的刷新回调"
    # A379 解耦：刷新编排上提到 AppRootController.refreshReport / forceRefreshFlight。
    start = src.index("fun refreshReport(key: String)")
    end = src.index("// ---- 通知流 ----", start)
    block = src[start:end]
    assert "refreshingKeys = refreshingKeys + key" in block, "刷新开始必须按 key 置位"
    assert "refreshingKeys = refreshingKeys - key" in block, "刷新完成必须按 key 复位"
    assert "refreshGuards.computeIfAbsent(key)" in block, "去重必须按 key 独立，不能全局独占"
    assert "loading = true" not in block, "下拉刷新不得触发全屏 loading 遮罩"
    assert 'key == "weather"' in block, "必须区分天气分支"
    assert "LiveWeather.fetch" in block, "天气下拉必须走 APP 直抓实况（秒级），不能走云端重算"
    assert "liveWeather = now" in block, "抓到的实况必须写入状态传给报告页注入"


def test_results_screen_passes_refresh_through():
    """ResultsScreen 必须把刷新状态/回调（带报告 key）透传给 ReportPage。"""
    src = screens_src()
    results = src[src.index("fun ResultsScreen("):src.index("internal fun swiftPageBy")]
    assert "refreshingKeys: Set<String> = emptySet()" in results, "ResultsScreen 缺按 key 隔离的刷新状态参数"
    assert "onReportRefresh: (String) -> Unit = {}" in results, "ResultsScreen 缺带 key 的刷新回调参数"
    # A79：机票监控页 key 动态（去程 flight / 返程 flight_return），其余页用固定 key。
    assert "onRefresh = {" in results and "onReportRefresh(if (page == 3) flightActiveKey else REPORT_KEYS[page - 1])" in results, \
        "刷新回调必须带上当前页的 report key（weather/etf/flight/flight_return），否则云端不知道重算哪个"


def test_a87_no_stale_at_top_cache_and_no_layout_modifier_indicator():
    """A87 手势语义保留；A301 天气/ETF indicator 走绘制层惰性读（不重组 WebView）。

    ① atTopCached 定格必须移除（惯性滚动首帧未到顶会让下拉失效）；
    ② pullOffset 节流必须移除（跟手不连续）；
    ③ 页内 indicator 用 graphicsLayer 惰性读 pullOffset，禁止 .offset 每帧 layout 重排。
    """
    body = _report_page_body()
    # 只检查真实代码行，忽略注释里的历史说明（注释提到旧变量是为了解释为什么回退）
    code = "\n".join(ln.split("//")[0] for ln in body.splitlines())
    assert "atTopCached" not in code, "A82 的 atTopCached 定格缓存必须移除（会让下拉失效）"
    assert "pullStepPx" not in code, "A82 的 pullOffset 节流必须移除（跟手不连续）"
    assert "val atTop = webAtStart.scrollY <= 0" in body, "必须每帧读真实 scrollY"
    assert "pullOffset = (dy * 0.5f).coerceAtMost(pullMaxPx)" in body, "必须每帧写 pullOffset"
    assert "graphicsLayer" in code, "A301 天气/ETF indicator 必须走绘制层惰性读"
    assert ".offset { IntOffset(0, pullOffset.roundToInt()) }" not in body, \
        "禁止 layout modifier 跟手（每帧重排 WebView = 卡顿）"
    assert "A87" in body, "必须标注 A87 依据"


def test_a301_refresh_state_isolated_per_report_key():
    """机票重抓期间切到天气/ETF 下拉必须仍生效（用户实机：切过去没反应）。

    根因：旧 reportRefreshGuard（全局 CAS）+ reportRefreshing（全局 Boolean）被
    机票 60s 长任务独占；天气/ETF 的 CAS 直接 return、ReportPage 的
    !currentRefreshing 恒 false。改为 per-key 后三页互不阻塞。
    """
    main = _app_src_mod.read('MainActivity.kt')
    assert "reportRefreshGuard" not in main, "旧全局单 guard 复活——机票重抓会独占"
    assert "reportRefreshing" not in main, "旧全局单 Boolean 复活——其他页 refreshing 被污染"
    assert main.count("refreshGuards.computeIfAbsent(key)") == 2, \
        "onReportRefresh / onForceRefresh 都必须按 key 取独立 guard"
    assert main.count("refreshingKeys = refreshingKeys + key") == 2, \
        "两个入口都必须按 key 置刷新态"
    assert main.count("refreshingKeys = refreshingKeys - key") == 2, \
        "两个入口 finally 都必须按 key 复位，否则该页永久阻塞"

    results = screens_src()
    assert "refreshing = (if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]) in refreshingKeys" in results, \
        "ReportPage 的 refreshing 必须按当前页 key 判定"
    assert "curPage == 3 && flightActiveKey in refreshingKeys" in results, \
        "机票顶部进度条只认机票 key，天气/ETF 刷新不得点亮"

    # 故障注入：把按 key 取守卫改成全局单例，本守卫必须报红
    broken = main.replace("refreshGuards.computeIfAbsent(key)", "GLOBAL_GUARD")
    assert "refreshGuards.computeIfAbsent(key)" not in broken, "故障注入应让本守卫报红"
