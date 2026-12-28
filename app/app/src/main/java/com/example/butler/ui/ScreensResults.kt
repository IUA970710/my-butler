package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.roundToInt
import java.util.concurrent.atomic.AtomicBoolean
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LunarCalendar
import com.example.butler.data.NoticeRow
import com.example.butler.data.ReminderSchedule
import com.example.butler.data.UpdateInfo
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ResultsScreen(
    tasks: List<CloudTask>,
    cloudReadError: String = "",
    notices: List<NoticeRow>,
    reports: Map<String, String>,
    loading: Boolean,
    refreshingKeys: Set<String> = emptySet(),   // A301：按报告 key 隔离刷新态，机票重抓不阻塞天气/ETF
    liveWeather: com.example.butler.data.LiveWeather.Now? = null,
    liveWeatherTick: Int = 0,   // A312：每次下拉成功抓取递增，内容未变也要重新注入秒更条
    liveWeatherConsumedTick: Int = 0,   // A312b：已展示过的 tick，防重挂载/跳转重复弹
    onLiveWeatherConsumed: (Int) -> Unit = {},
    onBack: () -> Unit,
    onReportRefresh: (String) -> Unit = {},
    onForceRefresh: (String) -> Unit = {},   // A271/A272：机票渠道降级「↻ 重抓报价（强制）」，参数是当前报告 key
    onDismissNotice: (NoticeRow) -> Unit,
    onClearNotices: () -> Unit,
    onEditCloud: (CloudTask) -> Unit,
    onDeleteCloud: (CloudTask) -> Unit,
    onAddCloud: () -> Unit,
    onTestNotice: () -> Unit,
    onCheckUpdate: () -> Unit = {},   // A178：报告页不再使用，保留参数只为兼容旧调用方
    checkingUpdate: Boolean = false,
    initialReportTab: Int = -1,
    initialTab: Int = -1,
    jumpToken: Int = 0,
    // A168（2026-12-10 用户拍板）：Pager 页索引与云端任务列表滚动位置由调用方提升，
    // 编辑云端任务进出时结果页不丢当前页。默认 null 走内部 remember（快照测试零回归）。
    hoistedPagerState: androidx.compose.foundation.pager.PagerState? = null,
    hoistedCloudListState: androidx.compose.foundation.lazy.LazyListState? = null,
    // A253：WebView 池由 AppRoot 提升持有，跨进出保活（消除点看板重建 WebView 的延迟）。
    // 默认 null 走内部 remember（快照测试/独立调用零回归）；生产路径由 MainActivity 传入。
    hoistedWebPool: WebViewPool? = null,
    hoistedFirstFrame: Boolean = false
) {
    val cs = MaterialTheme.colorScheme
    val context = LocalContext.current
    val dark = com.example.butler.LocalAppDark.current
    // webPool 是本地兜底池（无 WebView 产生，除非独立调用真的用到）；生产路径走 AppRoot 提升池。
    var firstFrame by remember { mutableStateOf(false) }
    val webPool = remember { WebViewPool(context, onFirstFrame = { firstFrame = true }) }
    val activePool = hoistedWebPool ?: webPool
    DisposableEffect(webPool) {
        onDispose { webPool.destroyAll() }
    }
    // AppRoot 池的首帧态透传到本页局部变量，A179 首帧后预热逻辑照旧生效。
    LaunchedEffect(hoistedFirstFrame) { if (hoistedFirstFrame) firstFrame = true }
    LaunchedEffect(dark) { activePool.configureDark(dark) }
    // 天气实况秒更：只在下拉成功抓取时注入到 weather WebView（顶部实况条）。
    // A312：用递增 tick 而非 liveWeather 内容做 key——Now 是 data class，
    // 内容未变时 equals 相同，单用它会漏触发（第二次拉不出秒更条）。
    // A312b：只有 tick > 已消费 tick 才注入；跳转/点击/重组 tick 未前进，一律不弹。
    // 注入后立即回写消费位，避免重挂载重放同一 tick。
    LaunchedEffect(liveWeatherTick) {
        if (liveWeatherTick > liveWeatherConsumedTick) {
            liveWeather?.let { now ->
                if (activePool.hasLoaded("weather")) {
                    // A361：报告与实况同时刷新时，新报告会重载 WebView；等本次 URI 的首帧完成
                    // 再画 3 秒实况条，避免先画在旧 DOM 上随即被新报告 loadUrl 冲掉。
                    // 报告没重载（已是最新）时 same URI+ready 立即注入，保留 A311/A312 行为。
                    activePool.whenPageReady("weather", reports["weather"].orEmpty()) { web ->
                        LiveWeatherInject.inject(web, now, dark)
                    }
                }
            }
            onLiveWeatherConsumed(liveWeatherTick)
        }
    }
    // A79（2026-12-01 用户拍板）：返程机票不再独立详情页，合并进「机票监控」同一页，
    // 有去程任务显示去程、有返程显示返程（两者互斥，见 CloudTaskEditScreen）。
    // 单层 5 页 Pager：0=执行动态, 1=天气, 2=ETF, 3=机票监控(去程/返程动态), 4=云端任务。
    // 用单层而非「顶层3页嵌套报告3页」，因为嵌套同向 Pager 会互吃横向手势（子 Pager
    // 先消费 delta，父 Pager 永远切不出去）——单层可从任意页一路滑到相邻页。
    // 顶层三 Tab 与报告子三 Tab 都是这个 5 页 Pager 的「视图」：点击 → animateScrollToPage，
    // 滑动 → 用 settledPage 反推两个 Tab 的选中态，双向联动。
    // 去程/返程选择：只有返程任务启用且去程任务全停时才显示返程报告，否则显示去程。
    val outboundEnabled = tasks.any { it.id.startsWith("flight_") && !it.id.contains("return") && it.enabled }
    val returnEnabled = tasks.any { it.id == "flight_return" && it.enabled }
    val flightActiveKey = if (returnEnabled && !outboundEnabled) "flight_return" else "flight"
    val startPage = when {
        initialTab == 2 -> 4                              // 云端任务直达（首页卡片）
        initialReportTab >= 0 -> 1 + initialReportTab.coerceIn(0, 2) // 报告直达（通知，3 份报告）
        initialTab >= 0 -> 1                              // A178：执行动态入口已删，回落天气日报
        else -> 1                                         // A178：默认首屏为天气日报
    }
    // A168：优先用调用方提升的 state（跨编辑页保持），无则回落内部 remember（测试独立）。
    val pagerState = hoistedPagerState ?: rememberPagerState(initialPage = startPage, pageCount = { 5 })
    val coroutineScope = rememberCoroutineScope()
    // 结果页已在组合中时收到新的跳转请求（点通知栏/卡片）：initialPage 只在首次组合生效，
    // 必须靠 jumpToken 变化主动切页。jumpToken=0（普通进入）时跳过，避免覆盖用户的当前页。
    LaunchedEffect(jumpToken) {
        if (jumpToken > 0 && pagerState.currentPage != startPage) {
            // A180：结果页已打开时收到新跳转，用瞬切而非动画，避免 animate 穿过中间页
            // 造成"一闪而过的窗口"。首帧场景 MainActivity 已提前 scrollToPage。
            pagerState.scrollToPage(startPage)
        }
    }
    val curPage = pagerState.currentPage
    var pendingDelete by remember { mutableStateOf<CloudTask?>(null) }
    var selectedNotice by remember { mutableStateOf<NoticeRow?>(null) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
            // A125：全 APP 二级页返回按钮统一走 AppChrome（16sp/Medium/48dp 热区/同色）。
            AppBackButton(onBack = onBack)
            Spacer(Modifier.weight(1f))
            // A178（2026-12-10 用户拍板）：报告页顶栏删除「检查更新」，全 APP 只留首页一个入口。
            // 顶栏中间「数据报告」标识本就不渲染；右侧只留空白，不再放任何操作。
            // 【2026-11-28 用户指令】移除顶栏「刷新」按钮：报告页已有下拉刷新（带更新时间前进反馈），
            // 顶栏刷新只拉缓存不重算、意义重复，删掉减少误点。首页「↻ 刷新」与下拉刷新不受影响。
        }
        if (checkingUpdate) {
            LinearProgressIndicator(Modifier.fillMaxWidth().height(3.dp))
        }
        // A300（2026-12-21 用户实机：天气页顶部出现 A296 的"拉取报告"进度条——
        // A296 把范围写成 curPage in 1..3 波及天气/ETF，用户没要求改这两页）：
        // 进度条只在机票页显示（机票下拉=云端重抓约 1 分钟，需要可见等待态）。
        // 天气/ETF 下拉只重拉云端已有报告（秒级），恢复原状、不显示任何进度条/转圈。
        // A301：进度条由「当前机票 key 是否在刷新集合」驱动，天气/ETF 的刷新不点亮它；
        // 机票重抓期间也不让天气/ETF 的 refreshing 变 true（per-key 隔离）。
        if (curPage == 3 && flightActiveKey in refreshingKeys) {
            Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 2.dp)) {
                LinearProgressIndicator(Modifier.fillMaxWidth().height(3.dp))
                Text(
                    text = "正在重抓本程报价…约 1 分钟",
                    fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
        // A179（2026-12-10 用户拍板）：天气/ETF/机票三页平级横滑，15sp 文字+符号同步放大。
        // 云端任务页只由首页统计卡直达，整条 TabRow 不渲染；底层仍复用 5 页 Pager 的 1/2/3/4 页，
        // 页0 执行动态保留代码但无入口且不可滑达。
        if (curPage in 1..3) {
            TabRow(selectedTabIndex = curPage - 1) {
                listOf("☀天气日报", "▦ETF看板", "✈机票监控").forEachIndexed { i, label ->
                    Tab(selected = curPage == i + 1,
                        onClick = { coroutineScope.launch { pagerState.animateScrollToPage(i + 1) } },
                        text = { Text(label, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, maxLines = 1) })
                }
            }
        }
        // 单层 6 页左右滑动：HorizontalPager 懒组合，相邻页才在组合内。
        // 仍保留 when(page) 按需组合（禁止 alpha 叠放多个滚动容器抢手势的历史事故）。
        // WebView 池化不变：池内 WebView 复用，只有活动页 attach 到容器。
        // 【P0 手势冲突修复 2026-11-28】报告页(1/2/3/4)是原生 WebView，若让 Pager 直接接管
        // 横向手势，其 touchSlop 判定过敏感，用户斜向下滑看报告时被误判为横向切页 →
        // WebView 垂直滚动被吃掉、页面左右晃动。故报告页关掉 Pager 内置手势（userScrollEnabled=false），
        // 改由 ReportPage 内的严格方向锁定手势处理：只有明确横向意图才切页，垂直滑动完全放行给 WebView。
        // 非报告页(0 执行动态 / 5 云端任务)是 LazyColumn（Compose 内部组件），Pager 原生手势无冲突，保持启用。
        // 必须用 settledPage（稳定后的页）而非 currentPage：currentPage 在拖拽/动画进行中实时变化，
        // 若中途 true→false 会让 Pager 取消进行中的拖拽（Draggable.resetGestureNodes），卡在页间。
        val reportPageNow = pagerState.settledPage in 1..3
        Box(Modifier.fillMaxSize()) {
            HorizontalPager(
                state = pagerState,
                modifier = Modifier.fillMaxSize(),
                userScrollEnabled = !reportPageNow
            ) { page ->
                when (page) {
                    0 -> NoticeList(notices, onDismiss = onDismissNotice, onOpen = { selectedNotice = it }, onClear = onClearNotices)
                    1, 2, 3 -> ReportPage(
                        activeKey = if (page == 3) flightActiveKey else REPORT_KEYS[page - 1],
                        reports = reports, pool = activePool,
                        onSwipePage = { dir -> swiftPageBy(pagerState, coroutineScope, page, dir) },
                        refreshing = (if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]) in refreshingKeys,
                        firstFrame = firstFrame,
                        // A83(2026-12-01 用户拍板)：ETF 下拉刷新回归——用户实测"ETF 下拉没反应"
                        // 与"要求回归"不符，恢复为与天气/机票同款。三页下拉均只重拉云端
                        // 已有报告（MainActivity else 分支），不触发云端重算、不发信、不改戳。
                        // 机票页 A70 兜底语义保留；返程与去程共用本页，key 动态切换。
                        refreshEnabled = true,
                        onRefresh = {
                            onReportRefresh(if (page == 3) flightActiveKey else REPORT_KEYS[page - 1])
                        },
                        // A271/A272：机票页（去程/返程共用）渠道降级时暴露强制重抓入口
                        onForceRefresh = { if (page == 3) onForceRefresh(flightActiveKey) }
                    )
                    4 -> CloudTaskList(tasks, cloudReadError, onEditCloud, { pendingDelete = it }, onAddCloud,
                        listState = hoistedCloudListState)
                }
            }
            // A179：去掉全屏半透明遮罩+转圈（冷启动/刚点刷新时最长留 25s），
            // 报告缺失时用页内既有占位提示，不遮内容。
        }
    }
    pendingDelete?.let { task ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("删除云端任务") },
            text = { Text("确定删除「${task.name}」吗？删除后云端将不再执行该任务。") },
            confirmButton = {
                TextButton(onClick = { onDeleteCloud(task); pendingDelete = null }) {
                    Text("删除", color = cs.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) { Text("取消") }
            }
        )
    }
    selectedNotice?.let { n ->
        AlertDialog(
            onDismissRequest = { selectedNotice = null },
            title = { Text(n.title) },
            text = {
                Column {
                    Text(n.body, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
                    Spacer(Modifier.height(8.dp))
                    Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    val reportTabHint = when {
                        n.title.contains("天气") -> "天气"
                        n.title.contains("ETF") -> "ETF"
                        n.title.contains("机票") -> "机票"
                        else -> ""
                    }
                    if (reportTabHint.isNotBlank()) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "完整数据请到「数据报告 → $reportTabHint」页查看",
                            style = MaterialTheme.typography.bodySmall, color = cs.primary
                        )
                    }
                }
            },
            confirmButton = { TextButton(onClick = { selectedNotice = null }) { Text("关闭") } }
        )
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun NoticeList(
    notices: List<NoticeRow>,
    onDismiss: (NoticeRow) -> Unit,
    onOpen: (NoticeRow) -> Unit,
    onClear: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("共 ${notices.size} 条", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            Spacer(Modifier.weight(1f))
            if (notices.isNotEmpty()) {
                Text("一键清空", color = cs.error,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.CenterEnd)
                        .clickable { onClear() }.padding(horizontal = 8.dp))
            }
        }
        if (notices.isEmpty()) {
            // A232：统一空/错误状态视图；无数据不臆造原因，只如实说明来源。
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                AppStateView(
                    glyph = "◷",
                    title = "暂无执行记录",
                    reason = "云端任务执行后会在这里留下记录；可下拉刷新获取最新动态"
                )
            }
        } else {
            // LazyColumn 只组合可见项：19+ 张卡不再一次性构造，切 tab 回来首帧大幅提速。
            val listState = rememberLazyListState()
            LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = PaddingValues(horizontal = 16.dp)) {
                items(notices, key = { it.id }) { n ->
                    // A232：稳定 key + animateItem → 通知增删有过渡，不闪跳。
                    androidx.compose.foundation.layout.Box(Modifier.animateItem()) {
                        SwipeableNoticeCard(n, onDismiss, onOpen)
                    }
                }
            }
        }
    }
}

/** 可左右甩出删除的通知卡片 + 首次出现弹出动画。 */
@Composable
internal fun SwipeableNoticeCard(
    n: NoticeRow,
    onDismiss: (NoticeRow) -> Unit,
    onOpen: (NoticeRow) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val density = LocalDensity.current
    // 2026-11-28：执行动态页在 5 页 Pager 里，需区分「想左右滑切页」与「甩出删除」。
    // 删除门槛收紧为：滑够远(96dp) 或 短距离(48dp)但快速甩动(>0.8px/ms)。
    // 轻慢横滑（想切页）达不到任一条件 → 回弹不删，避免误删通知。
    val threshold = with(density) { 96.dp.toPx() }
    val shortThreshold = with(density) { 48.dp.toPx() }
    val velocityThreshold = 0.8f
    // 拖动位移用普通 State 直接更新（非 suspend、零协程延迟，最跟手）；
    // 回弹/飞出动画才用 Animatable 驱动这个 State。
    var offsetX by remember { mutableStateOf(0f) }
    val scope = rememberCoroutineScope()
    // 入场淡入动画已移除：切 tab 重建时会重播 19 次 tween，是切换掉帧的放大源。
    // 甩出删除手势完整保留；卡片本身即时可见，无首帧空白。

    Box(
        Modifier
            .fillMaxWidth()
            .padding(bottom = 8.dp)
            .offset { IntOffset(offsetX.roundToInt(), 0) }
            .pointerInput(n.id) {
                // 速度状态保存在手势协程内，跨回调共享且重组不丢失。
                var lastTime = 0L
                var lastVelocity = 0f
                detectHorizontalDragGestures(
                    onDragStart = { lastTime = 0L; lastVelocity = 0f },
                    onDragEnd = {
                        val dist = kotlin.math.abs(offsetX)
                        val fastFlick = kotlin.math.abs(lastVelocity) > velocityThreshold
                        // 滑够远 或 短距离快速甩出 → 删除；轻慢横滑 → 回弹（让位切页意图）。
                        val shouldDismiss = dist > threshold || (dist > shortThreshold && fastFlick)
                        scope.launch {
                            val target = if (shouldDismiss) {
                                val dir = if (offsetX >= 0f) 1f else -1f
                                with(density) { 1000.dp.toPx() } * dir
                            } else 0f
                            Animatable(offsetX).animateTo(target, tween(150)) { offsetX = value }
                            if (shouldDismiss) onDismiss(n)
                        }
                    }
                ) { _, dragAmount ->
                    val now = System.currentTimeMillis()
                    if (lastTime > 0L) {
                        val dt = (now - lastTime).coerceAtLeast(1)
                        lastVelocity = dragAmount / dt
                    }
                    lastTime = now
                    // 直接改 State，手势协程内立即可见，拖动完全跟手。
                    offsetX += dragAmount
                }
            }
    ) {
        Card(
            Modifier.fillMaxWidth().clickable { onOpen(n) },
            colors = CardDefaults.cardColors(containerColor = cs.surface),
            shape = RoundedCornerShape(12.dp)
        ) {
            Column(Modifier.padding(14.dp)) {
                Row {
                    Text(if (n.level == "error") "⚠ " else "• ", color = if (n.level == "error") cs.error else cs.primary)
                    Text(n.title, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                }
                Spacer(Modifier.height(4.dp))
                Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            }
        }
    }
}

// A79：返程不再独立 tab，但 REPORT_KEYS/labels 仍保留 flight_return 作为「数据源」——
// 机票监控页按任务启用状态在 flight / flight_return 之间动态切换 activeKey，
// WebView 池据此预热两份报告；labels[3] 只供 ReportPage 取标题，TabRow 只渲染前 3 个。
internal val REPORT_KEYS = arrayOf("weather", "etf", "flight", "flight_return")
internal val REPORT_LABELS = arrayOf("天气日报", "ETF 看板", "机票监控", "机票监控·返程")

/**
 * 报告页横向切页辅助：dir=-1 上一页、+1 下一页。
 * A178：执行动态页已无入口，clamp 到 1..4（天气/ETF/机票/云端），用户滑不回页0。
 * 只做相邻单页切换，避免一次滑多页导致 WebView 预热不及。
 */
internal fun swiftPageBy(
    pagerState: androidx.compose.foundation.pager.PagerState,
    scope: kotlinx.coroutines.CoroutineScope,
    page: Int,
    dir: Int
) {
    val target = (page + dir).coerceIn(1, 3)
    if (target != page) scope.launch { pagerState.animateScrollToPage(target) }
}

/**
 * 单页报告（天气/ETF/机票之一）：由外层 5 页 Pager 按 key 组合，自身不再嵌套 Pager。
 *
 * 根治"切 tab 迟滞 + 每切一次泄漏一个 WebView"：
 *  - 三个 WebView 由 [pool] 持有、各 loadUrl 一次；切页只是 attach/detach，不再重复加载 482KB。
 *  - 外层 AndroidView 用固定 key（无 key），update 里只增删子 View，绝不 loadUrl。
 *  - Pager 懒组合：只有当前页 + 相邻页在组合内，屏幕外的 WebView 不接收触摸，
 *    杜绝多原生 WebView 争抢滑动手势（历史 6f883ff 的坑）。
 *
 * 【P0 手势仲裁 2026-11-28】报告页是原生 WebView，外层 Pager 已关内置手势(userScrollEnabled=false)。
 * 这里用严格方向锁定手势接管：手指移动超过 touchSlop 时判定主方向——
 *  纵向占优 → 完全不消费事件，垂直滑动 100% 放行给 WebView（用户能正常下滑看报告）；
 *  横向占优(|dx|>|dy|*1.3) → 才消费事件（阻止 WebView 横向晃动），松手位移够大才切页。
 * 关键：判定方向前不消费任何事件，杜绝"斜向下滑被误判横向、页面左右晃动卡死"。
 */
@Composable
internal fun ReportPage(
    activeKey: String,
    reports: Map<String, String>,
    pool: WebViewPool,
    onSwipePage: (Int) -> Unit,
    refreshing: Boolean = false,
    refreshEnabled: Boolean = true,
    onRefresh: () -> Unit = {},
    onForceRefresh: () -> Unit = {},
    firstFrame: Boolean = false
) {
    // 下拉刷新：手指下拉距离(px) 与是否正在拖拽。刷新 indicator 只在真正拖拽时显示，
    // 松手/刷新中由 refreshing 状态接管转圈。用 mutableFloatStateOf 避免每帧分配。
    var pullOffset by remember { mutableFloatStateOf(0f) }
    // A301（2026-12-21 用户实机）：天气/ETF 恢复下拉圆圈转圈动效。A299 删除页内
    // indicator 时三页共用 ReportPage，把天气/ETF 一并删掉——用户当时只要求去掉机票
    // 同屏多余的转圈。本次按页区分：weather/etf 保留 indicator，flight/flight_return
    // 仍只有顶部进度条（A300），不重复出现转圈。
    var isPulling by remember { mutableStateOf(false) }
    // pointerInput 的 key 是 activeKey；refreshing/onRefresh 会在不换页时变化，
    // 必须 rememberUpdatedState 才能在 lambda 里读到最新值（否则松手时拿到旧 refreshing）。
    val currentRefreshing by rememberUpdatedState(refreshing)
    val currentOnRefresh by rememberUpdatedState(onRefresh)
    val currentRefreshEnabled by rememberUpdatedState(refreshEnabled)
    // A179 首屏优先：先只加载当前报告；首帧回调到达后再预热其余页。
    // A126「快速横滑不空档」由首帧后 0ms 预热保证；658KB 并发不再压在首帧路径。
    // 仍走协程、composable 离开自动取消，杜绝销毁后 loadUrl 闪退。
    LaunchedEffect(reports, activeKey) {
        reports[activeKey]?.let { pool.get(activeKey, it) }
    }
    // A332：首帧后延迟串行预热其余报告。原实现 delay(0L) 一次性并发 loadUrl 4 份大 HTML
    // （ETF 466KB + 两份机票 247KB），冷启动首次进结果页会触发 Chromium tile 内存超限、
    // 首屏长时间白屏；当前页已在上方优先加载，不受延迟影响。
    val latestReports by rememberUpdatedState(reports)
    LaunchedEffect(firstFrame, pool) {
        if (!firstFrame) return@LaunchedEffect
        delay(800L)
        pool.preloadSerial(REPORT_KEYS.mapNotNull { k -> latestReports[k]?.let { k to it } }, intervalMs = 400L)
    }
    val label = REPORT_LABELS[REPORT_KEYS.indexOf(activeKey).coerceIn(0, 3)]
    // A47 报告来源可观测：刷新完成后重读来源/戳，降级（缓存/内置版）必须让用户看见。
    // 用 refreshingKeys/reports 作为触发 key，拉取完成后 state 更新即重组合。
    var reportMetaState by remember { mutableStateOf(CloudData.reportMeta(activeKey)) }
    // A271：渠道降级信号（机票页强制重抓按钮显示条件）。降级横幅在 HTML 内部，
    // Compose 层通过 CloudData 读缓存文件里的降级标记判定；只机票页关心。
    var channelDegraded by remember { mutableStateOf(false) }
    val localCtx = LocalContext.current
    // A272：去程页与返程页都显示。flight_both 一次 dispatch 并行重抓两程，
    // 两页报告同时更新（返程不再「重抓去程、返程不变」）。
    val isFlightPage = activeKey == "flight" || activeKey == "flight_return"
    // A47 补漏：file:// URI 不变时 reports Map 相同，单靠它做 key 会让降级横幅停在旧值。
    // metaEpoch 每次来源/戳变化都递增，确保横幅立刻刷新。
    val metaEpoch = CloudData.metaEpoch()
    LaunchedEffect(reports, refreshing, metaEpoch) {
        reportMetaState = CloudData.reportMeta(activeKey)
        channelDegraded = isFlightPage && CloudData.channelDegraded(localCtx, activeKey)
    }
    // A266：真坐标配置已收敛到首页「本机真值设置」独立页，本页不再持有配置状态。
    // 阈值 dp 化：不同 density 设备手感一致（硬编码 px 在 mdpi=16dp、xxhdpi=5dp 差异过大）。
    val density = LocalDensity.current
    // 判定点 16dp：手指移动 16dp 后主方向已明确；过早(如 6dp)判定会因手抖误判方向。
    val directionSlopPx = with(density) { 16.dp.toPx() }
    val pageSwipePx = with(density) { 34.dp.toPx() }     // 松手切页最小横向位移
    val pullStartPx = with(density) { 12.dp.toPx() }     // 顶部下拉超过此距离才认作刷新意图
    val pullMaxPx = with(density) { 88.dp.toPx() }       // 下拉最大位移（阻尼后）
    val pullTriggerPx = with(density) { 56.dp.toPx() }   // 松手触发刷新的最小位移
    // 严格方向锁定横向手势：纵向占优放行给 WebView，横向占优才消费并切页。
    // 【下拉刷新 2026-11-28】纵向分支里额外判"顶部下拉(dy>0 且 scrollY<=0)"：
    //  - 下滑看内容(dy<0) 完全不碰，v10 已验证的垂直滚动行为零改变；
    //  - 顶部手指往下拉(dy>0 overscroll) 才消费并累积 pullOffset，松手过阈值触发刷新。
    val swipeModifier = Modifier.pointerInput(activeKey) {
        // pointerInput 的 key 是 activeKey，切页重组合时重建——此处缓存的 WebView 引用
        // 必属当前页，无需在每次 move 里重复 pool.get（减少一帧滞后 + 无谓查找）。
        val webAtStart = pool.get(activeKey, "")
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            // 【ETF 放大图拖拽修复 2026-11-28】ETF 9 张图点开放大 modal 后，横向拖拽是
            // Chart.js pan（看曲线细节），不是切页。此时必须把整段手势完整放行给 WebView：
            // 不 consume、不切页，否则用户想平移图表却切到天气/机票页。
            // 只在 ETF 页查 DOM（天气/机票无 modal，零开销、已验证手势路径不变）。
            // 注意：pointerInput 的协程是受限挂起作用域（RestrictedSuspensionScope），
            // 不能调用 withTimeoutOrNull / suspendCancellableCoroutine 这类顶层挂起函数
            // （CI 编译会直接报 "Restricted suspending functions..."）。
            // 故走纯异步：down 时发起 evaluateJavascript，AtomicBoolean 承接回调，
            // 手势 move / 松手时读当前值；回调晚到也会更新，松手读到的就是最终态，零手感滞后。
            val modalOpen = AtomicBoolean(false)
            if (activeKey == "etf") {
                runCatching {
                    webAtStart.evaluateJavascript("!!document.querySelector('.modal.open')") { v ->
                        modalOpen.set(v?.equals("true", ignoreCase = true) == true)
                    }
                }
            }
            var totalX = 0f
            var horizontalLocked: Boolean? = null // null=方向未定, true=横向, false=纵向
            var pulling = false
            // A87（2026-12-01 二次修复）：回退 A82 的 scrollY 缓存 + pullOffset 节流。
            // 实测 A82 让卡顿「更严重」——atTopCached 在纵向锁定首帧就定格，
            // 若那一刻 WebView 因惯性还没到顶（scrollY>0），整个手势再也不进下拉分支；
            // pullOffset 节流又让 indicator 跟手 discontinuous。
            // A299 后 indicator 已整体移除，手势回到已验证的 v38 行为；顶部进度条
            // 由 ResultsScreen 单一状态驱动，不再有每帧重排 WebView 的绘制层。
            do {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                val change = event.changes.firstOrNull { it.id == down.id } ?: break
                if (!change.pressed) break
                val dx = change.position.x - down.position.x
                val dy = change.position.y - down.position.y
                if (horizontalLocked == null && (abs(dx) > directionSlopPx || abs(dy) > directionSlopPx)) {
                    // 判定点已后移到 16dp（方向明确），此处用主流 ViewPager 经验值 1.3 倍：
                    // 横滑时 dx 远大于 dy(手抖) → 锁横向；斜向下滑 dy 远大于 dx → 锁纵向放行。
                    horizontalLocked = abs(dx) > abs(dy) * 1.3f
                }
                if (horizontalLocked == true) {
                    // modal 打开时绝不 consume（放行给 Chart.js pan）；普通报告页保持
                    // B12 已验证行为：消费事件，杜绝 WebView 跟着左右晃。
                    if (!modalOpen.get()) {
                        change.consume()
                        totalX = dx
                    }
                } else if (horizontalLocked == false && dy > 0f && currentRefreshEnabled) {
                    // 纵向 + 手指往下：检查 WebView 是否在顶部（顶部才允许下拉刷新）。
                    // 在顶部时 WebView 已无内容可向上滚，overscroll 本就无效，consume 不伤滚动。
                    // A87：回到 v38 已验证行为——每帧读真实 scrollY、每帧写 pullOffset，
                    // 不再用 atTopCached 定格（惯性滚动时首帧未到顶会让下拉完全失效）。
                    // A299 后 indicator 不再绘制，手势侧只需保持已验证的判定与阈值。
                    val atTop = webAtStart.scrollY <= 0
                    if (atTop && dy > pullStartPx) {
                        if (!pulling) { pulling = true; isPulling = true }
                        change.consume()
                        // 阻尼 0.5：拉 100px 只显示 50px，手感"越拉越沉"。
                        pullOffset = (dy * 0.5f).coerceAtMost(pullMaxPx)
                    }
                }
                // horizontalLocked==false 且非顶部下拉：不 consume，事件完整穿透给原生 WebView 滚动。
            } while (true)
            // 松手：横向位移够大切页；否则若是顶部下拉且过阈值则触发刷新。
            if (horizontalLocked == true && abs(totalX) > pageSwipePx && !modalOpen.get()) {
                onSwipePage(if (totalX > 0f) -1 else 1)
            } else if (pulling && pullOffset >= pullTriggerPx && !currentRefreshing) {
                currentOnRefresh()
            }
            pullOffset = 0f
            isPulling = false
        }
    }
    Box(Modifier.fillMaxSize().then(swipeModifier)) {
        // A47：来源横幅只在降级时显示（云端最新不打扰）；红色警示告诉用户"看到的不是最新"。
        // 放在 Box 内顶部、pointerInput 之下，只 display 不 consume 触摸，手势路径零改变。
        if (reportMetaState.source.contains("失败")) {
            Surface(
                color = MaterialTheme.colorScheme.errorContainer,
                shape = RoundedCornerShape(8.dp),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp)
            ) {
                Text(
                    "⚠ ${reportMetaState.source}${if (reportMetaState.stamp.isNotBlank()) " · 数据戳 ${reportMetaState.stamp}" else ""} · 下拉重试或稍后自动恢复",
                    color = MaterialTheme.colorScheme.onErrorContainer,
                    style = MaterialTheme.typography.labelSmall,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                )
            }
        }
        if (reports[activeKey].isNullOrBlank()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("$label 报告尚未生成，等待云端任务执行后自动出现",
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            ReportHost(pool = pool, activeKey = activeKey)
        }
        // A271：渠道降级时「↻ 重抓报价（强制）」——只机票页 + 降级时出现（决策3）。
        // 必须后于 ReportHost 声明：AndroidView/WebView 会盖住先声明的 Compose 元素（真机验证）。
        // 冷银描边按钮，沿用主按钮语言，不引入日盈青绿。点按走 MainActivity 的
        // 双保险避让 → dispatch --force → 轮询（B13 不发信、A119 不双写）。
        if (channelDegraded && isFlightPage) {
            ForceRefreshCard(refreshing = refreshing, onClick = onForceRefresh,
                modifier = Modifier.align(Alignment.TopCenter))
        }
        // A266：天气页真坐标入口已收敛到首页「本机真值设置」独立页，此处不再放小字热区，
        // 避免浏览报告时误触。配置逻辑保留在独立页，复用 LiveWeatherConfig 同一套 API。
        // A301：天气/ETF 恢复下拉圆圈转圈动效（手指下拉跟手显示，松手后 refreshing
        // 期间持续转）。机票页（flight/flight_return）不显示——A299 已把机票刷新态
        // 收敛为 ResultsScreen 顶部 LinearProgressIndicator，避免同屏多个转圈。
        // 白名单按 activeKey 判定，天气/ETF 与机票各自独立，互不影响。
        val showIndicator = (isPulling || refreshing) &&
            (activeKey == "weather" || activeKey == "etf")
        if (showIndicator) {
            // A87 卡顿根治：graphicsLayer 是绘制阶段惰性读 state——lambda 里直接读
            // pullOffset，Compose 不重组父布局，只重画这一层，WebView 内容零重排。
            Box(
                Modifier
                    .align(Alignment.TopCenter)
                    .padding(top = 10.dp)
                    .graphicsLayer {
                        translationY = if (refreshing) 0f else pullOffset
                        alpha = if (refreshing) 1f
                                else (pullOffset / pullTriggerPx).coerceIn(0.35f, 1f)
                    },
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    shape = RoundedCornerShape(24.dp),
                    color = MaterialTheme.colorScheme.surface.copy(alpha = 0.95f),
                    shadowElevation = 4.dp
                ) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).size(20.dp),
                        strokeWidth = 2.dp
                    )
                }
            }
        }
    }
}

/**
 * A271 机票渠道降级「↻ 重抓报价（强制）」卡片——独立抽出供报告页与真预览快照共用（真代码同源）。
 * 冷银描边、沿用主按钮语言，不引入日盈青绿。仅降级时显示；refreshing 时禁用点击，
 * 但不再画转圈（A299：刷新态只由 ResultsScreen 顶部进度条 + 文案表达）。
 */
@Composable
internal fun ForceRefreshCard(
    refreshing: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Card(
        modifier = modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 2.dp)
            .clickable(enabled = !refreshing) { onClick() },
        shape = RoundedCornerShape(10.dp),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.94f)),
        border = CardDefaults.outlinedCardBorder()
    ) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 9.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("↻", fontSize = 17.sp, fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(9.dp))
            Column(Modifier.weight(1f)) {
                Text("重抓报价（强制）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurface)
                Text("渠道降级时立刻重新抓取五家官网，避开定时抓取窗口后生效",
                    fontSize = 10.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

/**
 * 唯一 WebView 宿主：factory 建一个空 FrameLayout 容器；update 把当前 key 的 WebView
 * attach 进来。因为 AndroidView 没有随 tab 变化的 key，Compose 不会重建它。
 */
@Composable
internal fun ReportHost(pool: WebViewPool, activeKey: String) {
    AndroidView(
        factory = { ctx ->
            FrameLayout(ctx).apply {
                layoutParams = ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        },
        modifier = Modifier.fillMaxSize(),
        update = { container ->
            container.removeAllViews() // detach 上一个 tab 的 WebView（不 destroy，留在池里复用）
            val web = pool.get(activeKey, "") // uri 已在预热逻辑(LaunchedEffect)加载，这里只取视图
            // P0 修复：快速切 tab 时 web 可能仍挂在旧 FrameLayout 上，直接 addView 会抛
            // "child already has a parent" 闪退。先从任意旧 parent 摘除再 attach，
            // 并整段兜底——任何 View 操作失败只允许退化为空容器，绝不让异常上抛主线程。
            runCatching {
                (web.parent as? ViewGroup)?.removeView(web)
                container.addView(
                    web,
                    ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                )
            }
        }
    )
}
