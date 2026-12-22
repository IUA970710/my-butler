package com.example.butler.ui

import android.view.ViewGroup
import android.webkit.WebView
import android.widget.FrameLayout
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import java.util.Locale
import com.example.butler.autobook.AutoBookStore
import com.example.butler.data.AssetStore
import com.example.butler.data.CloudData
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.math.abs

// 文字统一走预览稿字体链；非弹层字号按屏宽缩放，弹层内走绝对值对齐目标预览。
@Composable
private fun fs(base: TextUnit): TextUnit =
    FinanceTokens.scaled(base, LocalConfiguration.current.screenWidthDp)

@Composable
private fun FTxt(text: String, size: TextUnit, color: Color, weight: FontWeight = FontWeight.Normal, modifier: Modifier = Modifier) {
    Text(text, modifier = modifier, color = color, fontSize = size, fontWeight = weight, fontFamily = FinanceTokens.Font)
}

// 预览稿 netpad / asof / grp 只画 border-bottom；整圈 .border 会多画出左右上边（用户圈出的框）。
internal fun Modifier.bottomBorder(color: Color): Modifier = drawBehind {
    val stroke = 1.dp.toPx()
    drawLine(color, Offset(0f, size.height), Offset(size.width, size.height), stroke)
}

// P1 财务统计独立入口（不碰 5 页 Pager/通知）；资产本机录入、净值云端报告；A125 两页横滑、A126 预热 WebView+下拉 5s 超时。
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun FinanceScreen(
    onBack: () -> Unit,
    // A253：与结果页共用 AppRoot 提升的 WebView 池，进出页面不再重建 WebView。
    hoistedWebPool: WebViewPool? = null,
    hoistedFirstFrame: Boolean = false
) {
    val dark = com.example.butler.LocalAppDark.current
    val t = FinanceTokens.palette(dark)
    val ctx = LocalContext.current
    // A128：删除编辑模式——明细金额直接点开数字键盘改值，不需要 editing 开关。
    val pagerState = rememberPagerState(initialPage = 0, pageCount = { 2 })
    val scope = rememberCoroutineScope()
    val tab = pagerState.currentPage
    // A129：弹层提根层绕开 Pager 手势（点金额不弹键盘根因）；items/asOf 只存本机（A6）。
    var assetItems by remember { mutableStateOf(AssetStore.load(ctx)) }
    var assetAsOf by remember { mutableStateOf(AssetStore.asOf(ctx)) }
    // 自动记账在后台修正余额后，回到财务页即按 revision 变化读回最新快照（不改动既有存储键）。
    var autoBookRevision by remember { mutableIntStateOf(AutoBookStore.revision(ctx)) }
    // 观察者必须用 rememberUpdatedState 读当前 revision：否则闭包钉死在首次值，
    // 每次 ON_RESUME 都误判「有新落账」重载 assetItems，换掉对象引用并丢掉正在编辑的金额。
    val revisionNow = rememberUpdatedState(autoBookRevision)
    // 手动账户名单随 revision 重算：弹窗内切「自动/手动」后立刻重组显示，且设置页改动同步可见。
    val manualNames = remember(autoBookRevision) { AutoBookStore.manualAccounts(ctx) }
    val financeLifecycle = LocalLifecycleOwner.current
    DisposableEffect(financeLifecycle) {
        val obs = LifecycleEventObserver { _, e ->
            if (e == Lifecycle.Event.ON_RESUME) {
                val rev = AutoBookStore.revision(ctx)
                if (rev != revisionNow.value) {
                    autoBookRevision = rev
                    assetItems = AssetStore.load(ctx)
                    assetAsOf = AssetStore.asOf(ctx)
                }
            }
        }
        financeLifecycle.lifecycle.addObserver(obs)
        onDispose { financeLifecycle.lifecycle.removeObserver(obs) }
    }
    var editingAmount by remember { mutableStateOf<AssetStore.Item?>(null) }
    var addingAccount by remember { mutableStateOf(false) }
    // 同步写 SharedPreferences.apply()（几十字节，主线程无感），杜绝异步 IO 期间 ON_RESUME
    // 读到旧值或用户立刻切走导致手动改值丢失。
    fun persist(next: List<AssetStore.Item>, nextAsOf: String = assetAsOf) {
        AssetStore.save(ctx, next); AssetStore.saveAsOf(ctx, nextAsOf)
        assetItems = next; assetAsOf = nextAsOf
    }
    var firstFrameReady by remember { mutableStateOf(false) } // WebView 池页面级；onFirstFrame 收骨架（结果页不传）
    val pool = remember { WebViewPool(ctx, onFirstFrame = { key -> if (key == "finance") firstFrameReady = true }) }
    val activePool = hoistedWebPool ?: pool
    DisposableEffect(pool) { onDispose { pool.destroyAll() } }
    // AppRoot 池首帧态透传，财务骨架照旧在首帧后收起。
    LaunchedEffect(hoistedFirstFrame) { if (hoistedFirstFrame) firstFrameReady = true }
    var reportUri by remember { mutableStateOf(CloudData.cachedReportUri(ctx, "finance")) } // A126：本地缓存同步可得，不等云端 loadUrl
    var refreshing by remember { mutableStateOf(false) }
    var reportMetaState by remember { mutableStateOf(CloudData.reportMeta("finance")) } // A127：来源含"失败"才显示；metaEpoch 即时重组合
    // A261 本机真数据：是否已有用户从本机导入的真报告（只存本机，永不上传公开仓库）。
    var localImported by remember { mutableStateOf(CloudData.hasLocalReport(ctx, "finance")) }
    val metaEpoch = CloudData.metaEpoch()
    LaunchedEffect(metaEpoch, refreshing) {
        reportMetaState = CloudData.reportMeta("finance")
        localImported = CloudData.hasLocalReport(ctx, "finance")
    }
    // A266：财务真数据入口与导入已收敛到首页「本机真值设置」独立页。
    LaunchedEffect(dark) { activePool.configureDark(dark) }
    LaunchedEffect(Unit) { activePool.get("finance", reportUri) }
    LaunchedEffect(Unit) {
        val uri = withContext(Dispatchers.IO) { CloudData.loadReportHtml(ctx, "finance") }
        if (uri.isNotBlank() && uri != reportUri) {
            reportUri = uri
            activePool.get("finance", uri)
        }
    }
    val refreshReport: () -> Unit = {
        if (!refreshing) {
            refreshing = true
            scope.launch {
                val uri = withContext(Dispatchers.IO) {
                    // 5s 兜底回缓存；degraded=true 标记来源，metaEpoch 即时重组合。
                    withTimeoutOrNull(5_000L) { CloudData.loadReportHtml(ctx, "finance") }
                        ?: CloudData.cachedReportUri(ctx, "finance", degraded = true)
                }
                reportUri = uri; activePool.get("finance", uri); refreshing = false
            }
        }
    }
    Column(Modifier.fillMaxSize().background(t.Card)) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            AppBackButton(onBack = onBack, isDarkSurface = true)
            Spacer(Modifier.weight(1f))
            FTxt("财务统计", fs(t.TitleSp), t.Txt, FontWeight.Bold)
            Spacer(Modifier.weight(1f))
            Spacer(Modifier.width(AppChrome.MIN_HIT_DP.dp))
        }
        TabRow(
            selectedTabIndex = tab,
            containerColor = t.Card,
            contentColor = t.Acc
        ) {
            listOf("资产总览", "投资净值").forEachIndexed { i, label ->
                Tab(
                    selected = tab == i,
                    onClick = { scope.launch { pagerState.animateScrollToPage(i) } },
                    text = { FTxt(label, fs(t.SmallSp), if (tab == i) t.Acc else t.Sub) },
                    selectedContentColor = t.Acc,
                    unselectedContentColor = t.Sub
                )
            }
        }
        // 同结果页 Pager：Tab animateScrollToPage、横滑 settledPage 反推；报告页关内置手势改严格方向锁；相邻页提前组合。
        val reportPageNow = pagerState.settledPage == 1
        Box(Modifier.fillMaxSize()) {
            HorizontalPager(
                state = pagerState,
                modifier = Modifier.fillMaxSize(),
                userScrollEnabled = !reportPageNow,
                beyondViewportPageCount = 1
            ) { page ->
                when (page) {
                    0 -> AssetOverviewScreen(
                        dark = dark,
                        items = assetItems,
                        asOf = assetAsOf,
                        onAsOfChange = { v ->
                            assetAsOf = v
                            scope.launch { withContext(Dispatchers.IO) { AssetStore.saveAsOf(ctx, v) } }
                        },
                        onEditAmount = { editingAmount = it },
                        onAddAccount = { addingAccount = true }
                    )
                    1 -> FinanceReportScreen(
                        dark = dark,
                        pool = activePool,
                        refreshing = refreshing,
                        onRefresh = refreshReport,
                        firstFrameReady = firstFrameReady,
                        degradeSource = reportMetaState.source,
                        onSwipePage = { dir ->
                            val target = (page + dir).coerceIn(0, 1)
                            if (target != page) scope.launch { pagerState.animateScrollToPage(target) }
                        }
                    )
                }
            }
        }
    }
    editingAmount?.let { item ->
        // 自动记账账户手动改值会被目标页校准覆盖；弹窗内直接提供「自动/手动」切换，
        // 与自动记账设置页共用同一份 manualAccounts 名单，切到手动后手动编辑立即生效。
        AmountEditorDialog(
            dark = dark,
            item = item,
            manual = item.name in manualNames,
            onToggleManual = {
                val next = if (item.name in manualNames) manualNames - item.name else manualNames + item.name
                AutoBookStore.setManualAccounts(ctx, next)
                autoBookRevision = AutoBookStore.revision(ctx)
            },
            onDismiss = { editingAmount = null },
            onConfirm = { value ->
                // A130：数值没变就不写本机、不刷截止日（避免"只点确定"也改数据截至）。
                // 按账户名匹配而非对象引用：ON_RESUME 重载列表后对象引用会变，=== 会让保存静默失效。
                if (value != item.amount) {
                    persist(assetItems.map { if (it.name == item.name) it.copy(amount = value) else it }, AssetStore.today())
                }
                editingAmount = null
            },
            onRename = { name ->
                persist(assetItems.map { if (it.name == item.name) it.copy(name = name) else it }, AssetStore.today())
                editingAmount = null
            },
            onDelete = {
                persist(assetItems.filterNot { it.name == item.name }, AssetStore.today())
                editingAmount = null
            }
        )
    }
    if (addingAccount) {
        AddAccountDialog(
            dark = dark,
            onDismiss = { addingAccount = false },
            onConfirm = { name, group, amount ->
                persist(assetItems + AssetStore.Item(name, amount, group), AssetStore.today())
                addingAccount = false
            }
        )
    }
}

// 报告页横滑+下拉刷新：严格方向锁定（同结果页），横向 16dp/1.3 倍/34dp 触发，纵向放行。
@Composable
private fun financeReportSwipeModifier(
    web: WebView,
    onSwipePage: (Int) -> Unit,
    onPullRefresh: () -> Unit,
    refreshing: Boolean,
    pullOffset: MutableState<Float>,
    isPulling: MutableState<Boolean>
): Modifier {
    val density = LocalDensity.current
    val directionSlopPx = with(density) { 16.dp.toPx() }
    val pageSwipePx = with(density) { 34.dp.toPx() }
    val pullStartPx = with(density) { 12.dp.toPx() }
    val pullMaxPx = with(density) { 88.dp.toPx() }
    val pullTriggerPx = with(density) { 56.dp.toPx() }
    val currentOnRefresh by rememberUpdatedState(onPullRefresh)
    val currentRefreshing by rememberUpdatedState(refreshing)
    return Modifier.pointerInput(Unit) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            var totalX = 0f
            var horizontalLocked: Boolean? = null
            var pulling = false
            do {
                val event = awaitPointerEvent(PointerEventPass.Initial)
                val change = event.changes.firstOrNull { it.id == down.id } ?: break
                if (!change.pressed) break
                val dx = change.position.x - down.position.x
                val dy = change.position.y - down.position.y
                if (horizontalLocked == null && (abs(dx) > directionSlopPx || abs(dy) > directionSlopPx)) {
                    horizontalLocked = abs(dx) > abs(dy) * 1.3f
                }
                if (horizontalLocked == true) {
                    change.consume()
                    totalX = dx
                } else if (horizontalLocked == false && dy > 0f && !currentRefreshing) {
                    if (web.scrollY <= 0 && dy > pullStartPx) {
                        if (!pulling) { pulling = true; isPulling.value = true }
                        change.consume()
                        pullOffset.value = (dy * 0.5f).coerceAtMost(pullMaxPx)
                    }
                }
            } while (true)
            if (horizontalLocked == true && abs(totalX) > pageSwipePx) {
                onSwipePage(if (totalX > 0f) -1 else 1)
            } else if (pulling && pullOffset.value >= pullTriggerPx && !currentRefreshing) {
                currentOnRefresh()
            }
            pulling = false
            isPulling.value = false
            pullOffset.value = 0f
        }
    }
}

@Composable
private fun AssetOverviewScreen(
    dark: Boolean,
    items: List<AssetStore.Item>,
    asOf: String,
    onAsOfChange: (String) -> Unit,
    onEditAmount: (AssetStore.Item) -> Unit,
    onAddAccount: () -> Unit
) {
    val t = FinanceTokens.palette(dark)
    val ctx = LocalContext.current
    // A132：折叠组从本机读回（A6 不上云），再次进入仍折叠。
    val collapsed = remember {
        mutableStateMapOf<String, Boolean>().apply {
            AssetStore.loadCollapsed(ctx).forEach { this[it] = true }
        }
    }
    val (net, assets, debts) = AssetStore.totals(items)

    Box(Modifier.fillMaxSize().background(t.Card)) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Column(
            Modifier.fillMaxWidth().padding(horizontal = 18.dp, vertical = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            // A129：净资产表头加大加粗置顶。
            FTxt("净资产", fs(t.TitleSp), t.Sub, FontWeight.Bold)
            Spacer(Modifier.height(2.dp))
            FTxt(t.money(net), fs(t.BigSp), t.Txt, FontWeight.Bold)
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(26.dp)) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    FTxt("总资产", fs(t.RowSp), t.Sub)
                    FTxt(t.money(assets), fs(t.RowValueSp), t.Txt, FontWeight.Bold)
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    FTxt("总负债", fs(t.RowSp), t.Sub)
                    FTxt(t.money(debts), fs(t.RowValueSp), t.Down, FontWeight.Bold)
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically
        ) {
            FTxt("数据截至", fs(t.AsofSp), t.Sub)
            Spacer(Modifier.width(8.dp))
            Box(
                Modifier.width(t.AsOfInputWidth).background(t.Item, RoundedCornerShape(t.InputRadius))
                    .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius))
                    .padding(horizontal = 8.dp, vertical = 5.dp)
            ) {
                BasicTextField(
                    value = asOf,
                    onValueChange = onAsOfChange,
                    singleLine = true,
                    textStyle = TextStyle(color = t.Txt, fontSize = fs(t.AsofSp), fontFamily = t.Font, textAlign = TextAlign.Center)
                )
            }
        }
        for (group in AssetStore.GROUPS) {
            val groupItems = items.filter { it.group == group }
            val subtotal = groupItems.sumOf { it.amount }
            val isCollapsed = collapsed[group] == true
            Column(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp)
                    .bottomBorder(t.Line)
            ) {
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 48.dp)
                        .clickable {
                            val next = !isCollapsed
                            collapsed[group] = next
                            // A132：即时写回本机；只存折叠组名，展开组不写。
                            AssetStore.saveCollapsed(
                                ctx, collapsed.filter { it.value }.keys.toSet()
                            )
                        }
                        .padding(vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    FTxt(if (isCollapsed) "▸" else "▾", fs(t.ArrowSp), t.Acc, FontWeight.Bold)
                    Spacer(Modifier.width(8.dp))
                    FTxt(group, fs(t.SummarySp), t.Sub, modifier = Modifier.weight(1f))
                    FTxt(
                        t.money(subtotal), fs(t.SummaryValueSp),
                        if (subtotal < 0) t.Down else t.Txt, FontWeight.Bold
                    )
                }
                if (!isCollapsed) {
                    groupItems.forEach { item ->
                        Row(
                            // A129：整行 48dp 热区可点——不再只点数字那一小块；删除金额下绿线。
                            Modifier.fillMaxWidth().heightIn(min = 48.dp)
                                .clickable { onEditAmount(item) }
                                .padding(bottom = 5.dp)
                                .background(t.Item, RoundedCornerShape(t.CardRadius))
                                .border(t.Border, t.Line, RoundedCornerShape(t.CardRadius))
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            FTxt(item.name, fs(t.ItemSp), t.Sub)
                            FTxt(
                                t.money(item.amount), fs(t.ItemSp),
                                if (item.amount < 0) t.Down else t.Txt, FontWeight.Bold
                            )
                        }
                    }
                }
            }
        }
        FinanceButton(
            "＋ 新增账户", t.ActionBg, t.Acc, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)
        ) { onAddAccount() }
        FinanceButton(
            "自动记账 · 流水与余额联动", t.ActionBg, t.Acc, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 0.dp)
        ) {
            ctx.startActivity(android.content.Intent(ctx, AutoBookSettingsActivity::class.java))
        }
        FTxt(
            "点金额可修改 · 资产明细只存本机，不上传云端（A6）。", fs(t.AsofSp), t.Sub,
            modifier = Modifier.padding(16.dp)
        )
    }
    } // Box
}

@Composable
private fun FinanceButton(label: String, bg: Color, fg: Color, modifier: Modifier = Modifier,
    size: TextUnit = FinanceTokens.BtnSp, weight: FontWeight = FontWeight.Normal,
    padV: androidx.compose.ui.unit.Dp = 8.dp, border: Color? = null, scale: Boolean = true,
    textOffsetY: androidx.compose.ui.unit.Dp = 0.dp, onLongClick: (() -> Unit)? = null,
    vertical: Boolean = false, onClick: () -> Unit) {
    val t = FinanceTokens
    val risePx = with(LocalDensity.current) { textOffsetY.toPx() }
    val longClick by rememberUpdatedState(onLongClick)
    val click by rememberUpdatedState(onClick); val scope = rememberCoroutineScope()
    // A141：长按仅退格键使用——1s 到点清空输入；短按仍走原 onClick（删一位）；拖动取消。
    val clickMod = if (onLongClick == null) Modifier.clickable(onClick = onClick) else Modifier.pointerInput(Unit) {
        awaitEachGesture {
            val down = awaitFirstDown(requireUnconsumed = false)
            var fired = false; var tap = false
            val timer = scope.launch { delay(t.EditorLongPressClearMs); fired = true; longClick?.invoke() }
            do {
                val c = awaitPointerEvent(PointerEventPass.Initial).changes.firstOrNull { it.id == down.id } ?: break
                if (!c.pressed) { tap = true; break }
                if ((c.position - down.position).getDistance() > 16f) break
            } while (true)
            timer.cancel(); if (!fired && tap) click()
        }
    }
    Box(
        modifier.clip(RoundedCornerShape(t.BtnRadius)).background(bg)
            .then(if (border != null) Modifier.border(t.Border, border, RoundedCornerShape(t.BtnRadius)) else Modifier)
            .then(clickMod).padding(horizontal = 8.dp, vertical = padV),
        contentAlignment = Alignment.Center
    ) {
        FTxt(if (vertical) "确\n定" else label, if (scale) fs(size) else size, fg, weight,
            Modifier.graphicsLayer { translationY = -risePx })
    }
}

private fun plainAmount(v: Double): String {
    val a = kotlin.math.abs(v)
    if (a == 0.0) return ""
    return String.format(Locale.US, "%.2f", a)
}

private fun cleanAmountText(s: String): String {
    var dot = false
    val sb = StringBuilder()
    for (ch in s) {
        when {
            ch in '0'..'9' -> sb.append(ch)
            ch == '.' && !dot -> { sb.append('.'); dot = true }
        }
    }
    return sb.toString()
}

// A158：金额输入行抽成真实共享组件，光标截图测试与实机调用同一份代码。
@Composable
internal fun AmountInputRow(
    field: TextFieldValue,
    negative: Boolean,
    focusRequester: FocusRequester,
    keyboard: androidx.compose.ui.platform.SoftwareKeyboardController?,
    onValueChange: (TextFieldValue) -> Unit,
    dark: Boolean = true  // A282：默认深色保持快照基线；APP 弹层显式传当前主题
) {
    val t = FinanceTokens.palette(dark)
    Row(
        Modifier.fillMaxWidth().height(t.EditorInputHeight)
            .background(t.Item, RoundedCornerShape(t.EditorInputRadius))
            .border(t.Border, t.Line, RoundedCornerShape(t.EditorInputRadius))
            .padding(horizontal = 12.dp, vertical = t.EditorInputPadV),
        verticalAlignment = Alignment.CenterVertically
    ) {
        // A147：金额三处文字统一上移，抵消行高盒居中造成的视觉下沉。
        val amountRise = with(LocalDensity.current) { t.EditorAmountTextOffsetY.toPx() }
        FTxt(if (negative) "−" else "+", t.BigSp, if (negative) t.Down else t.Txt, FontWeight.Normal,
            Modifier.graphicsLayer { translationY = -amountRise })
        Spacer(Modifier.width(8.dp))
        Box(Modifier.weight(1f)) {
            if (field.text.isEmpty()) {
                FTxt("0", t.BigSp, t.Sub.copy(alpha = 0.55f), FontWeight.Bold,
                    Modifier.graphicsLayer { translationY = -amountRise })
            }
            BasicTextField(
                value = field,
                onValueChange = { nv ->
                    val cleaned = cleanAmountText(nv.text)
                    val s = nv.selection.start.coerceIn(0, cleaned.length)
                    val e = nv.selection.end.coerceIn(0, cleaned.length)
                    onValueChange(TextFieldValue(cleaned, TextRange(s, e)))
                },
                singleLine = true,
                // A157：渐变裁剪覆盖数字字形高，避免光标短于白色数字。
                cursorBrush = Brush.verticalGradient(
                    0f to Color.Transparent, t.EditorCursorTopTransparent to Color.Transparent,
                    t.EditorCursorTopTransparent to t.Acc, t.EditorCursorBottomTransparent to t.Acc,
                    t.EditorCursorBottomTransparent to Color.Transparent, 1f to Color.Transparent),
                textStyle = TextStyle(color = t.Txt, fontSize = t.BigSp, fontFamily = t.Font, fontWeight = FontWeight.Bold),
                modifier = Modifier.fillMaxWidth().focusRequester(focusRequester)
                    .graphicsLayer { translationY = -amountRise }
                    .onFocusChanged { if (it.isFocused) keyboard?.hide() }
            )
        }
    }
}

@Composable
private fun AmountEditorDialog(
    dark: Boolean,
    item: AssetStore.Item,
    manual: Boolean,
    onToggleManual: () -> Unit,
    onDismiss: () -> Unit,
    onConfirm: (Double) -> Unit,
    onRename: (String) -> Unit,
    onDelete: () -> Unit
) {
    val t = FinanceTokens.palette(dark)
    val initial = plainAmount(item.amount)
    var field by remember(item) { mutableStateOf(TextFieldValue(initial, TextRange(initial.length))) }
    var negative by remember(item) { mutableStateOf(item.amount < 0) }
    val focusRequester = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    val focusManager = LocalFocusManager.current
    fun refocus() { focusRequester.requestFocus(); keyboard?.hide() }
    LaunchedEffect(Unit) {
        // A148：先收起日期框等外部输入唤起的系统键盘，再聚焦金额框，杜绝系统与自绘双键盘并存。
        focusManager.clearFocus()
        keyboard?.hide()
        delay(60)
        refocus()
    }
    var renameMode by remember { mutableStateOf(false) }
    // A133：金额态禁系统键盘（光标仍显示），改名态放行打中文，切换/销毁清 flag 并收键盘。
    val w = generateSequence(LocalContext.current) { (it as? android.content.ContextWrapper)?.baseContext }.filterIsInstance<android.app.Activity>().firstOrNull()?.window
    DisposableEffect(renameMode) {
        if (renameMode) w?.clearFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM) else w?.addFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM)
        onDispose { w?.clearFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM); keyboard?.hide() }
    }
    var name by remember { mutableStateOf(item.name) }
    var confirmDelete by remember { mutableStateOf(false) }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { FTxt("删除账户", t.EditorTitleSp, t.Txt, FontWeight.Bold) },
            text = { FTxt("确定删除「${item.name}」吗？删除后不可恢复，该账户金额将从净资产中移除。", t.ItemSp, t.Sub) },
            confirmButton = { TextButton(onClick = { confirmDelete = false; onDelete() }) { FTxt("确认删除", t.BtnSp, t.EditorDeleteFg, FontWeight.Medium) } },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { FTxt("取消", t.BtnSp, t.Sub) } },
            containerColor = t.EditorSheetBg
        )
    }
    Box(
        Modifier.fillMaxSize().background(Color(0x99000000))
            .clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() },
                indication = null) { onDismiss() },
        contentAlignment = t.EditorSheetAlign
    ) {
        // A134：贴底 + 限高 58% 屏，绝不遮全屏；行高与 v60 逐行一致。
        Column(Modifier.fillMaxWidth().heightIn(max = (LocalConfiguration.current.screenHeightDp * t.EDITOR_SHEET_MAX_H_FRACTION).dp)
                .background(t.EditorSheetBg)
                .border(t.Border, t.Line, RoundedCornerShape(topStart = t.EditorSheetRadius, topEnd = t.EditorSheetRadius))
                .clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() },
                    indication = null) { }
                .padding(horizontal = t.EditorPadH, vertical = 14.dp)
        ) {
            FTxt("修改金额 · ${item.name}", t.EditorTitleSp, t.Txt, FontWeight.Bold)
            Spacer(Modifier.height(10.dp))
            if (renameMode) {
                BasicTextField(
                    value = name, onValueChange = { name = it }, singleLine = true,
                    modifier = Modifier.fillMaxWidth().background(t.Item, RoundedCornerShape(t.EditorInputRadius))
                        .border(t.Border, t.Line, RoundedCornerShape(t.EditorInputRadius))
                        .padding(horizontal = 12.dp, vertical = 10.dp),
                    textStyle = TextStyle(color = t.Txt, fontSize = t.ItemSp, fontFamily = t.Font)
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FinanceButton("取消", t.NeutralBg, t.Sub, Modifier.weight(1f), t.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false) { renameMode = false }
                    FinanceButton("保存名称", t.ActionBg, t.Acc, Modifier.weight(1f), t.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false) {
                        if (name.isNotBlank()) onRename(name.trim()) else renameMode = false
                    }
                }
            } else {
                fun press(k: String) {
                    val cur = field
                    val s0 = cur.selection.start.coerceIn(0, cur.text.length)
                    val e0 = cur.selection.end.coerceIn(0, cur.text.length)
                    val before = cur.text.substring(0, s0)
                    val after = cur.text.substring(e0)
                    var next: String
                    var caret: Int
                    when (k) {
                        "⌫" -> {
                            next = if (s0 == e0) {
                                if (s0 > 0) cur.text.removeRange(s0 - 1, s0) else cur.text
                            } else cur.text.removeRange(s0, e0)
                            caret = if (s0 == e0 && s0 > 0) s0 - 1 else s0
                        }
                        "." -> {
                            val hasDot = cur.text.contains('.')
                            next = if (hasDot) cur.text else "$before.$after"
                            caret = if (hasDot) s0 else s0 + 1
                        }
                        else -> {
                            val isSingleZero = cur.text == "0" // 显式 0 再按数字直接替代，不留前导零
                            val b = if (isSingleZero) "" else before
                            val a = if (isSingleZero) "" else after
                            val replaced = if (isSingleZero) "" else cur.text.substring(s0, e0)
                            next = b + replaced + k + a
                            caret = b.length + replaced.length + 1
                        }
                    }
                    field = TextFieldValue(next, TextRange(caret.coerceIn(0, next.length)))
                    refocus() // 按键抢焦点后立刻还输入框，光标不消失
                }
                AmountInputRow(
                    field = field,
                    negative = negative,
                    focusRequester = focusRequester,
                    keyboard = keyboard,
                    onValueChange = { field = it },
                    dark = dark
                )
                Spacer(Modifier.height(8.dp))
                Row(
                    Modifier.fillMaxWidth()
                        .background(t.Item, RoundedCornerShape(t.InputRadius))
                        .padding(horizontal = 10.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(if (manual) "手动账户 · 不会被自动校准覆盖" else "自动账户 · 目标页会校准余额",
                            color = if (manual) t.Warn else t.Acc, fontSize = 11.sp, fontFamily = t.Font)
                        Text(if (manual) "此账户由你手动编辑" else "想自己改余额？先切到「手动」",
                            color = t.Sub, fontSize = 10.sp, fontFamily = t.Font)
                    }
                    Text(if (manual) "改为自动 ›" else "改为手动 ›",
                        color = t.Acc, fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold,
                        modifier = Modifier.clickable { onToggleManual() }.padding(start = 8.dp))
                }
                Spacer(Modifier.height(8.dp))
                // A142 方案A：键盘3列 + 右侧竖跨确定键（拇指零位移）。
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        val keys = listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫")
                        keys.chunked(3).forEach { row ->
                            Row(Modifier.fillMaxWidth().height(t.EditorKeyHeight), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                row.forEach { k ->
                                    FinanceButton(k, t.EditorKeyBg, t.Txt, Modifier.weight(1f).fillMaxHeight(), t.EditorKeySp, t.EditorKeyWeight,
                                        t.EditorKeyPadV, t.EditorKeyBorder, false,
                                        onLongClick = if (k == "⌫") { { field = TextFieldValue("", TextRange(0)); refocus() } } else null) { press(k) }
                                }
                            }
                        }
                    }
                    FinanceButton("确定", t.ActionBg, t.Acc,
                        Modifier.width(t.EditorConfirmWidth).height(t.EditorConfirmHeight),
                        t.EditorConfirmSp, t.EditorConfirmWeight, t.EditorConfirmPadV,
                        t.EditorConfirmBorder, false, vertical = true) {
                        val raw = field.text
                        val v = if (raw.isBlank()) null else raw.toDoubleOrNull()
                        // A130（D2）：空/无效保持原值，真清零须显式输 0。
                        if (v == null) onConfirm(item.amount)
                        else onConfirm(if (negative) -kotlin.math.abs(v) else kotlin.math.abs(v))
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(Modifier.height(t.EditorFnHeight), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    FinanceButton("+/−", t.SignBg, t.Txt, Modifier.weight(1f),
                        t.EditorSignSp, t.EditorSignWeight, t.EditorFnPadV, null, false, t.EditorFnTextOffsetY) { negative = !negative; refocus() }
                    FinanceButton("改名", t.NeutralBg, t.Sub, Modifier.weight(1f),
                        t.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false, t.EditorFnTextOffsetY) { renameMode = true }
                    FinanceButton("删除此账户", t.DangerBg, t.EditorDeleteFg, Modifier.weight(1f),
                        t.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false, t.EditorFnTextOffsetY) { confirmDelete = true }
                }
            }
        }
    }
}

@Composable
private fun AddAccountDialog(
    dark: Boolean,
    onDismiss: () -> Unit,
    onConfirm: (String, String, Double) -> Unit
) {
    val t = FinanceTokens.palette(dark)
    var name by remember { mutableStateOf("") }
    var group by remember { mutableStateOf(AssetStore.GROUPS.first()) }
    var amount by remember { mutableStateOf("0.00") }
    Box(
        Modifier.fillMaxSize().background(Color(0x99000000))
            .clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() },
                indication = null) { onDismiss() },
        contentAlignment = Alignment.BottomCenter
    ) {
        Column(
            Modifier.fillMaxWidth().background(t.Card)
                .border(t.Border, t.Line, RoundedCornerShape(topStart = t.CardRadius, topEnd = t.CardRadius))
                .clickable(interactionSource = remember { androidx.compose.foundation.interaction.MutableInteractionSource() },
                    indication = null) { }
                .padding(horizontal = 16.dp, vertical = 14.dp)
                .verticalScroll(rememberScrollState())
        ) {
            FTxt("新增账户", fs(t.SummarySp), t.Txt, FontWeight.Bold)
            Spacer(Modifier.height(10.dp))
            FTxt("账户名称", fs(t.AsofSp), t.Sub)
            BasicTextField(
                value = name, onValueChange = { name = it }, singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)
                    .background(t.Item, RoundedCornerShape(t.InputRadius))
                    .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius))
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                textStyle = TextStyle(color = t.Txt, fontSize = fs(t.ItemSp), fontFamily = t.Font)
            )
            Spacer(Modifier.height(8.dp))
            FTxt("加入类别", fs(t.AsofSp), t.Sub)
            AssetStore.GROUPS.forEach { g ->
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 3.dp)
                        .background(if (g == group) t.ActionBg else t.Item, RoundedCornerShape(t.InputRadius))
                        .border(t.Border, if (g == group) t.Acc else t.Line, RoundedCornerShape(t.InputRadius))
                        .heightIn(min = AppChrome.MIN_HIT_DP.dp)
                        .clickable { group = g }.padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    FTxt(if (g == group) "● " else "○ ", fs(t.ItemSp), if (g == group) t.Acc else t.Sub)
                    FTxt(g, fs(t.ItemSp), if (g == group) t.Txt else t.Sub)
                }
            }
            Spacer(Modifier.height(8.dp))
            FTxt("初始金额（负数=负债）", fs(t.AsofSp), t.Sub)
            BasicTextField(
                value = amount, onValueChange = { amount = it }, singleLine = true,
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)
                    .background(t.Item, RoundedCornerShape(t.InputRadius))
                    .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius))
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                textStyle = TextStyle(color = t.Txt, fontSize = fs(t.ItemSp), fontFamily = t.Font)
            )
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FinanceButton("取消", t.NeutralBg, t.Sub, Modifier.weight(1f)) { onDismiss() }
                FinanceButton("确定新增", t.ActionBg, t.Acc, Modifier.weight(1f)) {
                    if (name.isNotBlank()) onConfirm(name.trim(), group, amount.toDoubleOrNull() ?: 0.0)
                }
            }
        }
    }
}

// 投资净值：复用页面级 WebViewPool（进页即预热）只 attach 已渲染视图；刷新改顶部下拉（同结果页）。
@Composable
private fun FinanceReportScreen(
    dark: Boolean,
    pool: WebViewPool,
    refreshing: Boolean,
    onRefresh: () -> Unit,
    onSwipePage: (Int) -> Unit,
    firstFrameReady: Boolean,
    degradeSource: String
) {
    val t = FinanceTokens.palette(dark)
    val web = pool.get("finance", "") // uri 已在页面级预热，这里只取视图，绝不 loadUrl
    val pullOffset = remember { mutableStateOf(0f) }
    val isPulling = remember { mutableStateOf(false) }
    val pullTriggerPx = with(LocalDensity.current) { 56.dp.toPx() }
    Box(
        Modifier.fillMaxSize().then(
            financeReportSwipeModifier(web, onSwipePage, onRefresh, refreshing, pullOffset, isPulling)
        )
    ) {
        AndroidView(
            factory = {
                FrameLayout(it).apply { layoutParams = ViewGroup.LayoutParams(-1, -1) }
            },
            update = { container ->
                (web.parent as? ViewGroup)?.removeView(web)
                try {
                    container.addView(web, ViewGroup.LayoutParams(-1, -1))
                } catch (_: Exception) {
                }
            },
            modifier = Modifier.fillMaxSize()
        )
        // A266：右上真数据入口已移除，收敛到独立页，避免浏览时误触。
        // A127 骨架：首帧前盖同报告色骨架消除白屏；onFirstFrame 到即撤，无人为 delay。
        if (!firstFrameReady) {
            Box(Modifier.fillMaxSize().background(t.Bg)) {
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 28.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp)
                ) {
                    Box(Modifier.fillMaxWidth(0.5f).height(20.dp).background(t.Item, RoundedCornerShape(6.dp)))
                    repeat(6) {
                        Box(Modifier.fillMaxWidth().height(14.dp).background(t.Item, RoundedCornerShape(6.dp)))
                    }
                }
            }
        }
        if (degradeSource.contains("失败")) {
            Surface(
                shape = RoundedCornerShape(8.dp),
                color = t.WarnBg,
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp)
            ) {
                FTxt(
                    "⚠ 使用本地缓存 · 下拉重试", fs(t.SmallSp), t.Warn,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                )
            }
        }
        // 下拉刷新 indicator：graphicsLayer 惰性读 state，WebView 不重排、下拉不卡顿。
        if (isPulling.value || refreshing) {
            Box(
                Modifier.align(Alignment.TopCenter).padding(top = 10.dp)
                    .graphicsLayer {
                        translationY = if (refreshing) 0f else pullOffset.value
                        alpha = if (refreshing) 1f
                                else (pullOffset.value / pullTriggerPx).coerceIn(0.35f, 1f)
                    },
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    shape = RoundedCornerShape(24.dp),
                    color = t.Card.copy(alpha = 0.95f),
                    shadowElevation = 4.dp
                ) {
                    CircularProgressIndicator(
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).size(20.dp),
                        strokeWidth = 2.dp,
                        color = t.Acc
                    )
                }
            }
        }
    }
}
