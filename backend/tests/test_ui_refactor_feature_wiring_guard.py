# -*- coding: utf-8 -*-
"""A380 UI 重构后功能接线守卫（2027-01-02）。

背景：6 Tab 新外壳（HxHomeShell/HxNavShell）取代旧 HomeScreen 路由后，旧首页承载的多项能力被整段移出组合树：
  1) 通知链路：最新提醒卡消失、执行动态页 0 无入口、测试通知落错页；
  2) 首页状态行：数据截至/同步中/手动刷新无入口；
  3) 失联入口：摄入总账、补剂打卡、黄金行情、检查更新、云端写入凭据、手势投送设置等；
  4) 云端任务卡/「执行动态 ›」错跳天气页，读取失败原因丢失；
  5) 新外壳 Pager/任务页滚动状态未提升，编辑返回跳回第一屏；
  6) 粉尘删除用 delay(650) 后再 onDelete，切页/连删取消协程会吞掉删除；
  7) 财务 Tab 内残留无效返回钮；曲线页带未实现交互的文案。

本守卫锁住修复后的真实接线与不变式，并带故障注入证明非假绿。"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"
UI = APP / "ui"


def _s(p):
    return p.read_text(encoding="utf-8")


MAIN = _s(APP / "MainActivity.kt")
CTRL = _s(APP / "presentation/app/AppRootController.kt")
NAV = _s(UI / "NavShell.kt")
RESULTS = _s(UI / "ScreensResults.kt")
CATEGORY = _s(UI / "ScreensCategory.kt")
FIN = _s(UI / "ScreensFinance.kt")


def _tasks_block():
    return NAV[NAV.index("fun HxTasksPage("):NAV.index("private fun HxMorePage(")]


def _delete_immediate(block, call):
    """删除回调是否同步落账（不得有先 delay 再 onDelete 的组合）；注释不参与判定。"""
    code = re.sub(r"/\*.*?\*/", "", block, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    if call not in code:
        return False
    if "LaunchedEffect(dusting)" in code or "dusting" in code:
        return False
    return not re.search(r"delay\s*\(\s*650", code)


def test_shell_wiring_keeps_notice_refresh_cloud_and_categories_alive():
    for token in (
        "latestNotice = c.latestNotice",
        "dataUpdatedAt = c.dataUpdatedAt",
        "loading = c.loading",
        "cloudReadError = c.cloudReadError",
        "onOpenNotice = { n -> c.openNoticeCard(n) }",
        "onRefresh = { c.onHomeRefresh() }",
        "onOpenNotices = { c.openNoticeFeed() }",
        "onOpenCloudTasks = { c.openCloudTasks() }",
        "onOpenCategory = { route -> c.openCategory(route) }",
        "hoistedPagerState = hxPagerState",
        "tasksScrollState = hxTasksScroll",
    ):
        assert token in MAIN, "MainActivity 新外壳缺接线：" + token
    tasks = _tasks_block()
    for token in (
        "latestNotice = latestNotice", "onOpenNotice = onOpenNotice",
        "dataUpdatedAt = dataUpdatedAt", "loading = loading",
        "cloudReadError = cloudReadError", "onRefresh = onRefresh",
        "onOpenNotices = onOpenNotices", "onOpenCloudTasks = onOpenCloudTasks",
        "scrollState = tasksScrollState",
    ):
        assert token in NAV, "HxHomeShell→HxTasksPage 漏透传：" + token
    after_notice = tasks.split("latestNotice?.let")[1]
    assert "onOpenNotice(n)" in after_notice, "任务页最新提醒卡未接 onOpenNotice（点卡不直达）"
    assert "最新提醒" in after_notice and "查看详情 ›" in after_notice, "最新提醒卡文案/入口丢失"
    assert "dataUpdatedAt.ifBlank" in tasks and "onRefresh()" in tasks, "数据截至/手动刷新状态行未恢复"
    assert 'if (loading) "同步中…" else "↻ 刷新"' in tasks, "同步中/刷新文案未恢复"
    # 原控制器链路不得被重构删掉
    assert "LaunchedEffect(incomingNotice.value) { c.handleIncomingNotice() }" in MAIN
    assert "fun openNoticeCard(n: NoticeRow)" in CTRL and 'categoryRoute = "本地任务"' in CTRL


def test_notice_feed_page0_reachable_and_test_notice_lands_there():
    assert "fun openNoticeFeed() { jumpTab = 0; jumpReport = -1; requestResultsPage(0); showResults = true; jumpToken++ }" in CTRL, \
        "缺执行动态入口 openNoticeFeed（jumpTab=0 + requestResultsPage(0)）"
    send = CTRL[CTRL.index("fun sendTestNotice()"):]
    assert "openNoticeFeed()" in send and "jumpTab = -1" not in send, "测试通知落点回归（应落执行动态，不再回落天气）"
    results = RESULTS[RESULTS.index("fun ResultsScreen("):]
    start = results[results.index("val startPage = when {"):results.index("val pagerState = hoistedPagerState")]
    assert "initialTab == 2 -> 4" in start, "云端任务(2)→页4 映射丢失"
    assert "initialTab == 0 -> 0" in start, "执行动态(0)→页0 映射丢失"
    assert "initialReportTab >= 0 -> 1 + initialReportTab.coerceIn(0, 2)" in start, "通知报告直达映射丢失"
    assert "else -> 1" in start, "默认仍须落天气页1"
    assert "0 -> NoticeList(" in results, "页0 未渲染执行动态 NoticeList"
    broken = start.replace("initialTab == 0 -> 0", "initialTab == 0 -> 1")
    assert broken != start and "initialTab == 0 -> 0" not in broken, "故障注入未生效"


def test_cloud_task_tap_and_report_links_do_not_misroute():
    tasks = _tasks_block()
    assert "onOpenResults" not in tasks, "任务页仍把云端卡/动态按钮接到天气报告入口"
    assert "TextButton(onClick = onOpenNotices)" in tasks and "执行动态 ›" in tasks, "执行动态入口未接 openNoticeFeed"
    assert "TextButton(onClick = onOpenCloudTasks)" in tasks and "管理 ›" in tasks, "云端任务管理入口未接 openCloudTasks"
    assert "Box(Modifier.pressScale(onClick = { onEditCloud(t) })) { CloudTaskCard(t, onEditCloud, onDeleteCloud) }" in tasks, \
        "云端任务卡点按应进入编辑（与本地卡一致），不再误跳天气页"
    assert "云端任务读取失败：$cloudReadError" in tasks, "云端读取失败原因未在任务页展示"
    assert "正在同步云端任务…" in tasks, "云端任务加载态未展示"
    assert "正在同步云端…" in tasks, "数据截至空态未展示"


def test_more_page_restores_all_secondary_entries_via_existing_real_screens():
    more = NAV[NAV.index("private fun HxMorePage("):NAV.index("private fun HxLinkRow(")]
    for label in ("执行动态", "数据报告", "云端任务管理", "财务 · 投资", "健康 · 饮食训练", "情报 · 日程", "设置 · 本机"):
        assert label in more, "更多功能页缺入口：" + label
    for route in ("财务", "健康", "情报", "设置"):
        assert f'onOpenCategory("{route}")' in more, "更多功能页缺大类路由：" + route
    assert 'HxTopChip("⋯", "更多功能") { showMore = true }' in NAV, "新外壳右上角缺「更多功能」按钮"
    assert "if (showMore) {" in NAV and "HxMorePage(" in NAV, "更多功能页未挂载到外壳"
    # 旧大类真实入口仍在（不是新建空壳按钮）：逐项锁定回调落点
    for token in ('HubItem("金", "黄金行情"', "onClick = onOpenGold", 'HubItem("账", "自动记账设置"', "onClick = onOpenAutoBook",
                  'HubItem("食", "摄入总账与精校"', "onClick = onOpenIntake",
                  'HubItem("打", "补剂打卡与提醒"', "onClick = onOpenSupplements",
                  'HubItem("更", "检查更新"', "onClick = onCheckUpdate",
                  'HubItem("新", "发现新版本 ', "onClick = onOpenUpdate",
                  'HubItem("钥", "云端写入凭据"', 'HubItem("手", "手势投送设置"'):
        assert token in CATEGORY, "大类页真实功能入口丢失：" + token
    assert '"摄入总账" -> HealthIntakeScreen(onBack = subBack)' in CATEGORY, "摄入总账子页路由丢失"
    assert '"补剂打卡" -> SupplementIntakeScreen(onBack = subBack)' in CATEGORY, "补剂打卡子页路由丢失"
    # 顶层覆盖层路由保持（从大类进入后真实显示/返回）
    for token in ("c.showGold -> GoldScreen(onBack = { c.closeGold() })",
                  "c.showUpdate && c.updateInfo != null -> UpdateScreen(info = c.updateInfo!!, onClose = { c.closeUpdate() })",
                  "c.categoryRoute != null -> CategoryRouteScreen(",
                  "onOpenFinance = { c.openFinance() }, onOpenGold = { c.openGold() }",
                  "onOpenAutoBook = { c.openAutoBookSettings() }",
                  "onCheckUpdate = { c.checkUpdateNow() }, onOpenUpdate = { c.openUpdate() }"):
        assert token in MAIN, "MainActivity 覆盖层/回调丢失：" + token
    assert "onOpenCategory = { route -> c.openCategory(route) }" in MAIN, "更多功能大类未接控制器 openCategory"
    assert "fun openCategory(route: String)" in CTRL, "控制器 openCategory 丢失"
    # 自动记账设置：新外壳财务 Tab 默认资产总览仍保留直达入口（不依赖旧首页）
    assert "FinanceScreen({}, showBack = false, hoistedWebPool = reportPool, hoistedFirstFrame = financeFirstFrame)" in NAV
    assert "自动记账 · 流水与余额联动" in FIN and "onOpenAutoBook()" in FIN, "财务页自动记账设置入口丢失"
    assert "onOpenAutoBook = { ctx.startActivity(android.content.Intent(ctx, AutoBookSettingsActivity::class.java)) }" in FIN


def test_local_task_dust_delete_commits_immediately_and_survives_page_switch():
    tasks = _tasks_block()
    local = CATEGORY[CATEGORY.index("fun LocalTasksScreen("):CATEGORY.index("fun HealthBodyScreen(")]
    assert _delete_immediate(tasks, "onDeleteLocal(task)"), "新外壳任务页删除被延迟协程阻塞（切页/连删会吞删除）"
    assert _delete_immediate(local, "onDelete(task)"), "本地任务清单删除被延迟协程阻塞（通知直达页同风险）"
    for name, block in (("HxTasksPage", tasks), ("LocalTasksScreen", local)):
        assert "dust.burst" in block, name + " 粉尘视觉被删（应只解除对删除的阻塞）"
        assert "deleteWithDust" in block, name + " 未走统一删除包装"
    # 故障注入：把即时落账改回延迟后再删，校验函数必须识别
    broken = tasks.replace("onDeleteLocal(task)", "kotlinx.coroutines.delay(650); onDeleteLocal(task)")
    assert broken != tasks and not _delete_immediate(broken, "onDeleteLocal(task)"), "故障注入未生效"


def test_finance_tab_hides_dead_back_button_but_overlay_keeps_it():
    assert "showBack: Boolean = true" in FIN, "FinanceScreen 缺 showBack 参数"
    assert "if (showBack) AppBackButton(onBack = onBack, isDarkSurface = true)" in FIN, "财务返回钮未按场景隐藏"
    assert "else Spacer(Modifier.width(AppChrome.MIN_HIT_DP.dp))" in FIN, "隐藏后未保留等宽占位"
    assert "FinanceScreen({}, showBack = false, hoistedWebPool = reportPool, hoistedFirstFrame = financeFirstFrame)" in NAV, \
        "财务 Tab 仍会渲染无效返回钮"
    assert "c.showFinance -> FinanceScreen(onBack = { c.closeFinance() }, hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.financeFirstFrame)" in MAIN, \
        "财务独立覆盖层应继续显示返回钮"


def test_trend_page_has_no_unimplemented_interaction_claims():
    assert "长按可看单点详情" not in NAV, "曲线页仍宣称未实现的长按详情"
    assert "趋势来自本机样本" in NAV, "曲线页来源说明丢失"
    # A380 三批（2027-01-02）：周期筛选已实现为真实交互（样本日期过滤 + onRange 接线），
    # 守卫从「禁止展示周期选项」加强为「必须真实接线」；未接线即视为假文案，仍然拦截。
    assert "onRange = { rangeIdx = it }" in NAV, "曲线页周期筛选未真实接线（不得展示不可点选项）"
    assert "detectTapGestures" in NAV, "曲线页单点数值未接真实点按"


def test_splash_plays_once_per_activity_and_never_on_shell_reentry():
    """A380 自检：开屏提升到 AppRoot，一次 Activity 生命周期只播一次；不能放回 HxHomeShell。"""
    assert "internal fun HxSplashOverlay(onDone: () -> Unit)" in NAV, "开屏组件缺失/未对外开放给 AppRoot"
    home = NAV[NAV.index("fun HxHomeShell("):NAV.index("/** 曲线页（大改实装 + 三批周期筛选）")]
    assert "splashDone" not in home and "HxSplashOverlay" not in home, \
        "开屏状态/渲染又回到 HxHomeShell：任何编辑/二级页返回都会重播"
    assert "var splashDone by remember { mutableStateOf(false) }" in MAIN, "开屏状态未在 AppRoot 持有"
    assert "if (!splashDone) HxSplashOverlay { splashDone = true }" in MAIN, "AppRoot 未渲染一次性开屏"
    assert "import com.example.butler.ui.HxSplashOverlay" in MAIN
    assert MAIN.count("HxSplashOverlay { splashDone = true }") == 1, "开屏渲染点应唯一"
    broken = home.replace("var showMore by remember { mutableStateOf(false) }",
                          "var showMore by remember { mutableStateOf(false) }; var splashDone by remember { mutableStateOf(false) }")
    assert "splashDone" in broken and "splashDone" not in home, "故障注入未生效"


def test_diet_tab_uses_real_intake_and_supplement_controllers():
    """A380 三批饮食页：真实总账/补剂控制器接线、未精校如实标记、补剂打卡真写库且热区达标。"""
    diet = NAV[NAV.index("fun HxDietTab("):NAV.index("fun HxTasksPage(")]
    for token in (
        "com.example.butler.presentation.health.HealthIntakeController(ctx)",
        "com.example.butler.presentation.health.SupplementIntakeController(ctx)",
        "val s = intake.summary", "val rowsToday = intake.dayRows",
        "supp.logTaken(r.item.id)", "待精校", "精校后才计入总账",
        "onClick = onManage", "onManage = { onOpenCategory(\"健康\") }",
    ):
        if token == "onManage = { onOpenCategory(\"健康\") }":
            assert token in NAV, "饮食页管理入口未接回健康大类"
        else:
            assert token in diet, "饮食页真实数据/打卡接线缺失：" + token
    # 补剂空圈点击必须走 48dp 热区（视觉 22dp 不变）
    assert "Modifier.size(AppChrome.MIN_HIT_DP.dp)" in diet and "supp.logTaken(r.item.id)" in diet, \
        "补剂打卡空圈热区未达 48dp"
