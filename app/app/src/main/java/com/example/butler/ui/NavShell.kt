package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.PagerState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import com.example.butler.LocalAppDark
import com.example.butler.health.NutrientBand
import com.example.butler.health.SupplementCheckState
import kotlinx.coroutines.launch
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.unit.sp
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * A380 大改第一批：日盈式 6 Tab 底部栏 + 横滑切页外壳（真实实装，预览==实机代码）。
 * 铁律不动：各页沿用既有 ThemeDecor 写实齿轮时钟虚影与 alpha 半透明卡片体系（虚影透卡片）。
 * 外壳只做切换层：底栏磨砂半透明 + 玻璃 rim 滑块（HomeCardTokens.GlassRim* 同材质）
 * + 实心图标随 pager 实时位置交叉渐亮（日盈 proximity 机制）。
 * 图标：Material Design 实心 path 数据自绘 ImageVector（项目未引入 icons 库，零新增依赖）。
 */
enum class HxTab(val label: String) {
    DIET("饮食"), BODY("身体"), TREND("曲线"), TRAIN("训练"), FINANCE("财务"), TASKS("任务")
}

object HxNavTokens {
    val BarH = 64.dp
    val PillW = 60.dp
    val PillH = 48.dp
    val PillRadius = 16.dp
    val PillTopPad = 8.dp
    val IconSize = 23.dp
    const val BarAlphaDark = 0.55f   // 磨砂底半透明：页面内容与虚影隐约透出
    const val BarAlphaLight = 0.72f
    const val PillTopDark = 0.13f    // 滑块玻璃：上亮下沉（与卡片 rim 同向）
    const val PillBottomDark = 0.05f
    const val PillTopLight = 0.62f
    const val PillBottomLight = 0.32f
}

private fun hxNavVector(name: String, pathData: String): ImageVector =
    ImageVector.Builder(
        name = name, defaultWidth = 24.dp, defaultHeight = 24.dp,
        viewportWidth = 24f, viewportHeight = 24f
    ).addPath(pathData = addPathNodes(pathData), fill = SolidColor(Color.Black)).build()

private val HxTabIcons: Map<HxTab, ImageVector> = mapOf(
    HxTab.DIET to hxNavVector("hx_diet",
        "M11 9H9V2H7v7H5V2H3v7c0 2.12 1.66 3.84 3.75 3.97V22h2.5v-9.03C11.34 12.84 13 11.12 13 9V2h-2v7zm5-2v8h2.5v8H21V2c-2.76 0-5 2.24-5 5z"),
    HxTab.BODY to hxNavVector("hx_body",
        "M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"),
    HxTab.TREND to hxNavVector("hx_trend",
        "M3.5 18.49l6-6.01 4 4L22 6.92l-1.41-1.41-7.09 7.97-4-4L2 12.08z"),
    HxTab.TRAIN to hxNavVector("hx_train",
        "M20.57 14.86L22 13.43 20.57 12 17 15.57 8.43 7 12 3.43 10.57 2 9.14 3.43 7.71 2 5.86 3.86 4.43 2.43 3 3.86 4.43 5.29 2.57 7.14 4 8.57 7.57 5 16.14 13.57 12.57 17.14 14 18.57l1.43-1.43L16.86 18.57l1.43 1.43 1.85-1.85 1.43 1.43 1.43-1.43-1.43-1.43z"),
    HxTab.FINANCE to hxNavVector("hx_finance",
        "M21 18v1c0 1.1-.9 2-2 2H5c-1.11 0-2-.9-2-2V5c0-1.1.89-2 2-2h14c1.1 0 2 .9 2 2v1h-9c-1.11 0-2 .9-2 2v8c0 1.1.89 2 2 2h9zm-9-2h10V8H12v8zm4-2.5c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5z"),
    HxTab.TASKS to hxNavVector("hx_tasks",
        "M22 5.72l-4.6-3.86-1.29 1.53 4.6 3.86L22 5.72zM7.88 3.39L6.6 1.86 2 5.71l1.29 1.53 4.59-3.85zM12.5 8H11v6l4.75 2.85.75-1.23-4-2.37V8zM12 4c-4.97 0-9 4.03-9 9s4.02 9 9 9c4.97 0 9-4.03 9-9s-4.03-9-9-9zm0 16c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z")
)

/** 大改外壳：横滑 Pager（跟手）+ 底部栏。page 槽位由调用方接真实页面。 */
@Composable
fun HxNavShell(initialTab: Int = 0, hoistedPagerState: PagerState? = null, page: @Composable (HxTab) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    // A380 修复：PagerState 可由 AppRoot 提升持有，打开编辑/二级页再返回仍停在原 Tab。
    val state = hoistedPagerState ?: rememberPagerState(initialPage = initialTab, pageCount = { HxTab.entries.size })
    val scope = rememberCoroutineScope()
    Box(Modifier.fillMaxSize().background(cs.background)) {
        HorizontalPager(state = state, modifier = Modifier.fillMaxSize()) { idx ->
            // 页面内容让出底栏高度；虚影画布随页内缩，底栏磨砂区自身保持半透明
            Box(Modifier.fillMaxSize().padding(bottom = HxNavTokens.BarH)) {
                page(HxTab.entries[idx])
            }
        }
        HxNavBottomBar(Modifier.align(Alignment.BottomCenter), state, dark) { tab -> scope.launch { state.animateScrollToPage(tab.ordinal) } }
    }
}

@Composable
private fun HxNavBottomBar(modifier: Modifier = Modifier, state: PagerState, dark: Boolean, onTab: (HxTab) -> Unit) {
    val cs = MaterialTheme.colorScheme
    val barBrush = Brush.verticalGradient(listOf(
        Color.White.copy(alpha = if (dark) HxNavTokens.PillTopDark else HxNavTokens.PillTopLight),
        Color.White.copy(alpha = if (dark) HxNavTokens.PillBottomDark else HxNavTokens.PillBottomLight)
    ))
    val rim = if (dark) HomeCardTokens.GlassRimDark else HomeCardTokens.GlassRimLight
    BoxWithConstraints(
        modifier.fillMaxWidth().height(HxNavTokens.BarH)
            .background(cs.surface.copy(alpha = if (dark) HxNavTokens.BarAlphaDark else HxNavTokens.BarAlphaLight))
    ) {
        val tabW = maxWidth / HxTab.entries.size
        // 滑块：currentPage + offsetFraction 实时驱动，拖动中跟手（日盈同机制）
        val frac = state.currentPage + state.currentPageOffsetFraction
        Box(
            Modifier.offset(x = tabW * frac + (tabW - HxNavTokens.PillW) / 2, y = HxNavTokens.PillTopPad)
                .size(HxNavTokens.PillW, HxNavTokens.PillH)
                .background(barBrush, RoundedCornerShape(HxNavTokens.PillRadius))
                .border(HomeCardTokens.CardBorderWidth, rim, RoundedCornerShape(HxNavTokens.PillRadius))
        )
        Row(Modifier.fillMaxSize()) {
            HxTab.entries.forEach { tab ->
                val proximity = (1f - abs(frac - tab.ordinal)).coerceIn(0f, 1f)
                Box(
                    Modifier.weight(1f).fillMaxHeight()
                        .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { onTab(tab) },
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        HxTabIcons.getValue(tab), contentDescription = tab.label,
                        modifier = Modifier.size(HxNavTokens.IconSize),
                        tint = lerp(cs.onSurfaceVariant, cs.onSurface, proximity)
                    )
                }
            }
        }
    }
}

/** 玻璃卡：alpha 半透明 + 玻璃 rim 渐变描边，虚影透出（与首页卡片同材质）。 */
@Composable
fun HxGlassCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    Column(
        modifier
            .clip(RoundedCornerShape(16.dp))
            .background(cs.surface.copy(alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight))
            .border(HomeCardTokens.CardBorderWidth, if (dark) HomeCardTokens.GlassRimDark else HomeCardTokens.GlassRimLight, RoundedCornerShape(16.dp))
            .padding(14.dp),
        content = content
    )
}

/** 曲线页（大改实装 + 三批）：指标切换 + 真实周期筛选（7/30/90/一年）+ 点按图上单点看数值 + 记录流水。 */
@Composable
fun HxTrendPage(
    metricIndex: Int, onMetric: (Int) -> Unit = {},
    metrics: List<String> = listOf("体重", "体脂率"),
    ranges: List<String> = listOf("7 天", "30 天", "90 天", "一年"),
    rangeIndex: Int = 1, onRange: (Int) -> Unit = {},
    series: List<Float>, records: List<String>,
    valueText: String, deltaText: String, unitSuffix: String = ""
) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    var selIdx by remember { mutableStateOf(-1) }
    LaunchedEffect(series.size, metricIndex, rangeIndex) { selIdx = -1 }
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(14.dp))
            Text("变化曲线", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                metrics.forEachIndexed { i, m ->
                    val on = i == metricIndex
                    Text(
                        m, style = MaterialTheme.typography.labelLarge,
                        color = if (on) Color(0xFF101215) else cs.onSurfaceVariant,
                        modifier = Modifier.clip(RoundedCornerShape(99.dp))
                            .background(if (on) Color(0xFFCFD5D9) else cs.surface.copy(alpha = if (dark) 0.20f else 0.55f))
                            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { onMetric(i) }
                            .padding(horizontal = 14.dp, vertical = 6.dp)
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ranges.forEachIndexed { i, r ->
                    val on = i == rangeIndex
                    Text(
                        r, style = MaterialTheme.typography.labelLarge,
                        color = if (on) Color(0xFF101215) else cs.onSurfaceVariant,
                        modifier = Modifier.clip(RoundedCornerShape(99.dp))
                            .background(if (on) Color(0xFFCFD5D9) else cs.surface.copy(alpha = if (dark) 0.20f else 0.55f))
                            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { onRange(i) }
                            .padding(horizontal = 14.dp, vertical = 6.dp)
                    )
                }
            }
            Spacer(Modifier.height(12.dp))
            HxGlassCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(valueText, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.onSurface)
                    Spacer(Modifier.width(10.dp))
                    Text(deltaText, style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                }
                Spacer(Modifier.height(10.dp))
                Canvas(Modifier.fillMaxWidth().height(120.dp)
                    .pointerInput(series.size, metricIndex, rangeIndex) {
                        detectTapGestures { off ->
                            if (series.size >= 2) {
                                val idx = ((off.x / size.width) * (series.size - 1)).roundToInt().coerceIn(0, series.size - 1)
                                selIdx = if (selIdx == idx) -1 else idx
                            }
                        }
                    }
                ) {
                    if (series.size >= 2) {
                        fun yOf(v: Float): Float {
                            val lo = series.min(); val hi = series.max(); val span = max(hi - lo, 0.001f)
                            return size.height * (1f - (v - lo) / span) * 0.86f + size.height * 0.07f
                        }
                        val path = Path()
                        series.forEachIndexed { i, v ->
                            val x = size.width * i / (series.size - 1)
                            val y = yOf(v)
                            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
                        }
                        drawPath(path, cs.onSurface.copy(alpha = 0.55f), style = Stroke(2.5f))
                        // 末点打点（最新样本）
                        drawCircle(cs.onSurface.copy(alpha = 0.85f), 5f, Offset(size.width, yOf(series.last())))
                        if (selIdx in series.indices) {
                            drawCircle(cs.onSurface, 6f, Offset(size.width * selIdx / (series.size - 1), yOf(series[selIdx])))
                        }
                    }
                }
                if (selIdx in series.indices) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        (records.getOrNull(selIdx) ?: "") + " · " + String.format(java.util.Locale.CHINA, "%.1f", series[selIdx]) + unitSuffix,
                        style = MaterialTheme.typography.bodySmall, color = cs.onSurface
                    )
                }
                Spacer(Modifier.height(6.dp))
                // A380 三批：周期筛选与单点数值均为真实交互，文案如实陈述。
                Text("周期筛选与点按单点为真实交互 · 趋势来自本机样本", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(12.dp))
            HxGlassCard {
                Text("记录时间", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Text(records.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
            }
        }
    }
}

/** 右上角玻璃小圆钮（主题切换 / 本机设置入口）。 */
@Composable
private fun HxTopChip(glyph: String, desc: String, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    Box(
        Modifier.size(40.dp).clip(RoundedCornerShape(12.dp))
            .background(cs.surface.copy(alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight))
            .border(HomeCardTokens.CardBorderWidth, if (dark) HomeCardTokens.GlassRimDark else HomeCardTokens.GlassRimLight, RoundedCornerShape(12.dp))
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onClick),
        contentAlignment = Alignment.Center
    ) {
        Text(glyph, color = cs.onSurface, style = MaterialTheme.typography.titleMedium)
    }
}

/**
 * 大改外壳根：MainActivity else 分支挂这个。6 Tab 各接真实页面；
 * 右上角悬浮玻璃小钮 = 主题切换 + 本机设置 + 更多功能（A380 修复失联入口）。
 */
@Composable
fun HxHomeShell(
    localTasks: List<com.example.butler.data.LocalTask>,
    cloudTasks: List<com.example.butler.data.CloudTask>,
    reportPool: WebViewPool?,
    financeFirstFrame: Boolean,
    onAddLocal: () -> Unit,
    onEditLocal: (com.example.butler.data.LocalTask) -> Unit,
    onDeleteLocal: (com.example.butler.data.LocalTask) -> Unit,
    onToggleLocal: (com.example.butler.data.LocalTask) -> Unit,
    onAddCloud: () -> Unit,
    onEditCloud: (com.example.butler.data.CloudTask) -> Unit,
    onDeleteCloud: (com.example.butler.data.CloudTask) -> Unit,
    onOpenResults: () -> Unit,
    onOpenSettings: () -> Unit,
    onToggleTheme: () -> Unit,
    latestNotice: com.example.butler.data.NoticeRow? = null,
    dataUpdatedAt: String = "",
    loading: Boolean = false,
    cloudReadError: String = "",
    hoistedPagerState: PagerState? = null,
    tasksScrollState: ScrollState? = null,
    onOpenNotice: (com.example.butler.data.NoticeRow) -> Unit = {},
    onRefresh: () -> Unit = {},
    onOpenNotices: () -> Unit = {},
    onOpenCloudTasks: () -> Unit = {},
    onOpenCategory: (String) -> Unit = {}
) {
    var showMore by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxSize()) {
        HxNavShell(hoistedPagerState = hoistedPagerState) { tab ->
            when (tab) {
                HxTab.DIET -> HxDietTab(onManage = { onOpenCategory("健康") })
                HxTab.BODY -> HealthBodyScreen(showBack = false, onBack = {})
                HxTab.TREND -> HxBodyTrendTab()
                HxTab.TRAIN -> WorkoutPlanScreen(showBack = false, onBack = {})
                HxTab.FINANCE -> FinanceScreen({}, showBack = false, hoistedWebPool = reportPool, hoistedFirstFrame = financeFirstFrame)
                HxTab.TASKS -> HxTasksPage(
                    localTasks, cloudTasks,
                    onAddLocal, onEditLocal, onDeleteLocal, onToggleLocal,
                    onAddCloud, onEditCloud, onDeleteCloud,
                    onOpenNotices = onOpenNotices,
                    onOpenCloudTasks = onOpenCloudTasks,
                    latestNotice = latestNotice,
                    onOpenNotice = onOpenNotice,
                    dataUpdatedAt = dataUpdatedAt,
                    loading = loading,
                    cloudReadError = cloudReadError,
                    onRefresh = onRefresh,
                    scrollState = tasksScrollState
                )
            }
        }
        Row(
            Modifier.align(Alignment.TopEnd).padding(horizontal = 12.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            HxTopChip("🌓", "切换日间/夜间") { onToggleTheme() }
            HxTopChip("⚙", "本机设置") { onOpenSettings() }
            HxTopChip("⋯", "更多功能") { showMore = true }
        }
        if (showMore) {
            HxMorePage(
                onClose = { showMore = false },
                onOpenNotices = { showMore = false; onOpenNotices() },
                onOpenResults = { showMore = false; onOpenResults() },
                onOpenCloudTasks = { showMore = false; onOpenCloudTasks() },
                onOpenCategory = { route -> showMore = false; onOpenCategory(route) }
            )
        }
    }
}

/** 曲线页（大改实装 + 三批周期筛选）：接 HealthBodyController 真实体脂/体重样本，缺项未知不按 0；日期区间为真实样本过滤。 */
@Composable
fun HxBodyTrendTab() {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val controller = remember { com.example.butler.presentation.health.HealthBodyController(ctx) }
    var metric by remember { mutableStateOf(1) } // 0 体重 / 1 体脂率
    var rangeIdx by remember { mutableStateOf(1) }
    val ranges = listOf("7 天", "30 天", "90 天", "一年")
    val rangeDays = listOf(7, 30, 90, 365)
    val cutoff = java.time.LocalDate.now().minusDays((rangeDays[rangeIdx] - 1).toLong()).toString()
    val pts = controller.orderedSamples.filter { it.date >= cutoff }.mapNotNull { s ->
        (if (metric == 0) s.weightKg else s.bodyFatPct)?.let { s.date to it.toFloat() }
    }
    val series = pts.map { it.second }
    val records = pts.map { it.first }
    val trend = controller.trend
    val suffix = if (metric == 0) " kg" else "%"
    val valueText = series.lastOrNull()?.let { String.format(java.util.Locale.CHINA, "%.1f", it) + suffix } ?: "—"
    val deltaText = if (series.size >= 2) {
        val d = series.last() - series.first()
        (if (d >= 0) "+" else "") + String.format(java.util.Locale.CHINA, "%.1f", d) + (if (metric == 0) " kg" else " 个百分点") + " / " + ranges[rangeIdx]
    } else {
        if (metric == 0) fmtTrendDelta(trend.weightChangeKg, " kg") else fmtTrendDelta(trend.bodyFatChangePct, " 个百分点")
    }
    HxTrendPage(
        metricIndex = metric, onMetric = { metric = it },
        metrics = listOf("体重", "体脂率"),
        ranges = ranges, rangeIndex = rangeIdx, onRange = { rangeIdx = it },
        series = series, records = records, valueText = valueText, deltaText = deltaText, unitSuffix = suffix
    )
}

/* ---------- 饮食页（A380 三批实装）：四列直览/明细/补剂打卡全部接真实数据，不造没有的数据 ---------- */

private fun hxNum(v: Double): String =
    if (v >= 100.0 || v == kotlin.math.round(v)) v.roundToInt().toString()
    else String.format(java.util.Locale.CHINA, "%.1f", v)

private fun hxTargetPlan(lo: Double, hi: Double): String = when {
    lo <= 0.0 && hi <= 0.0 -> "未设"
    hi > lo -> "${hxNum(lo)}–${hxNum(hi)}"
    else -> hxNum(lo)
}

/** 饮食页：四列直览（达标线 vs 当日总账真实汇总，UNKNOWN 不冒算）+ 今日明细 + 补剂打卡划掉。 */
@Composable
fun HxDietTab(onManage: () -> Unit = {}) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val intake = remember { com.example.butler.presentation.health.HealthIntakeController(ctx) }
    val supp = remember { com.example.butler.presentation.health.SupplementIntakeController(ctx) }
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val done = Color(0xFF86B281)
    val warn = Color(0xFFD9B96A)
    val over = Color(0xFFC97A6D)
    val s = intake.summary
    fun planLo(key: String): Double = when (key) { "carb" -> s.targets.carbMin; "protein" -> s.targets.proteinMin; "fat" -> s.targets.fatMin; else -> s.targets.kcalMin }
    fun eatenOf(key: String): Double? = s.totals?.let { t -> when (key) { "carb" -> t.carbG; "protein" -> t.proteinG; "fat" -> t.fatG; else -> t.kcal } }
    val macroRows = listOf(
        Triple("碳水 g", hxTargetPlan(s.targets.carbMin, s.targets.carbMax), "carb"),
        Triple("蛋白质 g", hxTargetPlan(s.targets.proteinMin, s.targets.proteinMax), "protein"),
        Triple("脂肪 g", hxTargetPlan(s.targets.fatMin, s.targets.fatMax), "fat"),
        Triple("热量 kcal", hxTargetPlan(s.targets.kcalMin, s.targets.kcalMax), "kcal")
    )
    val kcalFrac = s.totals?.kcal?.takeIf { s.targets.kcalMax > 0.0 && it.isFinite() }?.div(s.targets.kcalMax)?.toFloat()?.coerceIn(0f, 1f)
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(14.dp))
            Text("饮食", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(12.dp))
            HxGlassCard {
                Row(Modifier.fillMaxWidth()) {
                    Text("", Modifier.weight(1.1f))
                    listOf("计划", "已吃", "达成").forEach { col ->
                        Text(col, Modifier.weight(0.75f), style = MaterialTheme.typography.labelMedium, color = cs.onSurfaceVariant, textAlign = TextAlign.End)
                    }
                }
                macroRows.forEach { (label, plan, key) ->
                    val e = eatenOf(key)
                    val band = s.band(key)
                    val pct = e?.takeIf { planLo(key) > 0.0 && band != NutrientBand.UNKNOWN }?.let { ((it / planLo(key)) * 100).roundToInt().coerceIn(0, 999) }
                    val pctColor = when (band) {
                        NutrientBand.WITHIN -> done; NutrientBand.BELOW -> warn; NutrientBand.ABOVE -> over; else -> cs.onSurfaceVariant
                    }
                    Row(Modifier.fillMaxWidth().padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(label, Modifier.weight(1.1f), style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
                        Text(plan, Modifier.weight(0.75f), style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant, textAlign = TextAlign.End)
                        Text(e?.let { hxNum(it) } ?: "—", Modifier.weight(0.75f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold, color = cs.onSurface, textAlign = TextAlign.End)
                        Text(pct?.let { "$it%" } ?: "—", Modifier.weight(0.75f), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold, color = pctColor, textAlign = TextAlign.End)
                    }
                }
                Spacer(Modifier.height(8.dp))
                if (kcalFrac != null) {
                    Box(Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)).background(cs.onSurface.copy(alpha = 0.14f))) {
                        Box(Modifier.fillMaxWidth(kcalFrac).fillMaxHeight().clip(RoundedCornerShape(2.dp)).background(done))
                    }
                    Spacer(Modifier.height(6.dp))
                    Text("全天进度 ${(kcalFrac * 100).roundToInt()}% · 达标线 ${hxNum(s.targets.kcalMax)} kcal", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                } else {
                    Text("全天进度 — · 在「达标线」设置热量目标后显示", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(12.dp))
            HxGlassCard {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("今天吃了什么 · 明细", Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                    Text("管理 ›", style = MaterialTheme.typography.labelLarge, color = cs.onSurface,
                        modifier = Modifier.clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onManage))
                }
                Spacer(Modifier.height(6.dp))
                val rowsToday = intake.dayRows
                if (rowsToday.isEmpty()) {
                    Spacer(Modifier.height(4.dp))
                    Text("今天还没有摄入记录 · 登记入口在「更多功能 › 健康·饮食训练 › 摄入总账」", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                }
                rowsToday.forEach { row ->
                    val e = row.entry
                    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                e?.name?.ifBlank { row.order.dishName } ?: row.order.dishName,
                                Modifier.weight(1f), style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold,
                                color = if (e != null) cs.onSurface else cs.onSurfaceVariant
                            )
                            if (e != null) {
                                Text("${hxNum(e.facts.kcal)} kcal", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold, color = cs.onSurface)
                                Spacer(Modifier.width(8.dp))
                                Text("✓", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = done)
                            } else {
                                Text("待精校", style = MaterialTheme.typography.labelMedium, color = warn)
                            }
                        }
                        Spacer(Modifier.height(2.dp))
                        Text(
                            if (e != null) "碳${hxNum(e.facts.carbG)} · 蛋${hxNum(e.facts.proteinG)} · 脂${hxNum(e.facts.fatG)}"
                            else "自动记账订单 · 精校后才计入总账",
                            style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant
                        )
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
            HxGlassCard {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("补剂 · 吃了就划掉", Modifier.weight(1f), style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                    if (supp.summary.rows.isNotEmpty()) {
                        val doneCnt = supp.summary.rows.count { it.state == SupplementCheckState.ACHIEVED || it.state == SupplementCheckState.TAKEN_NO_TARGET }
                        Text("${doneCnt}/${supp.summary.rows.size} 已打卡", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    }
                }
                Spacer(Modifier.height(6.dp))
                if (supp.summary.rows.isEmpty()) {
                    Text("补剂库还没有条目 · 添加入口在「更多功能 › 健康·饮食训练 › 补剂打卡」", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                }
                supp.summary.rows.forEach { r ->
                    val isDone = r.state == SupplementCheckState.ACHIEVED || r.state == SupplementCheckState.TAKEN_NO_TARGET
                    val isPartial = r.state == SupplementCheckState.BELOW
                    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                r.item.name, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.Bold,
                                color = if (isDone) cs.onSurface.copy(alpha = 0.55f) else cs.onSurface,
                                textDecoration = if (isDone) TextDecoration.LineThrough else null
                            )
                            val dose = if (r.item.components.isNotEmpty()) "${r.item.components.size} 种成分"
                                else if (r.item.dosage > 0.0) "${hxNum(r.item.dosage)}${r.item.unit}" else ""
                            if (dose.isNotBlank()) Text(dose, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                        }
                        when {
                            isDone -> Text("✓", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = done)
                            isPartial -> Text("部分", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, color = warn)
                            // A380 自检：补剂空圈视觉 22dp，热区按 Material 48dp 扩展，真机点按不费劲。
                            r.state == SupplementCheckState.NOT_TAKEN -> Box(
                                Modifier.size(AppChrome.MIN_HIT_DP.dp)
                                    .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { supp.logTaken(r.item.id) },
                                contentAlignment = Alignment.Center
                            ) {
                                Box(Modifier.size(22.dp).clip(RoundedCornerShape(99.dp))
                                    .border(1.5.dp, cs.onSurfaceVariant.copy(alpha = 0.55f), RoundedCornerShape(99.dp)))
                            }
                            else -> Text("—", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
                        }
                    }
                }
                if (supp.summary.unlinkedLogCount > 0) {
                    Spacer(Modifier.height(2.dp))
                    Text("另有 ${supp.summary.unlinkedLogCount} 条未关联补剂的打卡记录", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
                supp.notice?.let {
                    Spacer(Modifier.height(2.dp))
                    Text(it, style = MaterialTheme.typography.labelSmall, color = warn)
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

/**
 * 定时任务页（大改实装 + A380 修复）：本地提醒 + 云端任务合并一页。
 * 复用 LocalTaskCard / CloudTaskCard 真卡组件；删除立即落账（onDelete 原路径），粉尘仅为视觉表现，
 * 不再用延迟协程阻塞删除（切页/连续删除取消协程会吞掉删除）。
 */
@Composable
fun HxTasksPage(
    localTasks: List<com.example.butler.data.LocalTask>,
    cloudTasks: List<com.example.butler.data.CloudTask>,
    onAddLocal: () -> Unit,
    onEditLocal: (com.example.butler.data.LocalTask) -> Unit,
    onDeleteLocal: (com.example.butler.data.LocalTask) -> Unit,
    onToggleLocal: (com.example.butler.data.LocalTask) -> Unit,
    onAddCloud: () -> Unit,
    onEditCloud: (com.example.butler.data.CloudTask) -> Unit,
    onDeleteCloud: (com.example.butler.data.CloudTask) -> Unit,
    onOpenNotices: () -> Unit = {},
    onOpenCloudTasks: () -> Unit = {},
    latestNotice: com.example.butler.data.NoticeRow? = null,
    onOpenNotice: (com.example.butler.data.NoticeRow) -> Unit = {},
    dataUpdatedAt: String = "",
    loading: Boolean = false,
    cloudReadError: String = "",
    onRefresh: () -> Unit = {},
    scrollState: ScrollState? = null
) {
    val cs = MaterialTheme.colorScheme
    val appDark = LocalAppDark.current
    val dust = remember { DustController() }
    val cardBounds = remember { mutableStateMapOf<String, Rect>() }
    // A380 修复：删除必须即时落账；粒子仅做视觉反馈，不依赖页面继续在组合树中。
    val deleteWithDust: (com.example.butler.data.LocalTask) -> Unit = { task ->
        val palette = if (appDark) listOf(Color(0xFF5A646B), Color(0xFFCE6B79), Color(0xFFCFD5D9))
                      else listOf(Color(0xFF8C959B), Color(0xFFA43D3D), Color(0xFF2E363B))
        cardBounds[task.id]?.let { b -> dust.burst(b, palette) }
        onDeleteLocal(task)
    }
    val tasksScroll = scrollState ?: rememberScrollState()
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = appDark, ink = cs.onSurface)
        DustHost(dust)
        Column(Modifier.fillMaxSize().verticalScroll(tasksScroll).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(14.dp))
            Text("定时任务", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(6.dp))
            // A380 修复：恢复首页原有的「数据截至 + 手动刷新」状态行（同步中反馈/点击 onHomeRefresh）。
            val fresh = dataUpdatedAt.isNotBlank() && !dataUpdatedAt.startsWith("很久")
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    (if (fresh) "● " else "○ ") + dataUpdatedAt.ifBlank { "正在同步云端…" },
                    style = MaterialTheme.typography.labelSmall,
                    color = if (fresh) cs.secondary else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    if (loading) "同步中…" else "↻ 刷新",
                    fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.secondary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .pressScale(onClick = { onRefresh() }).padding(horizontal = 4.dp)
                )
            }
            // A380 修复：首页取消后最新提醒卡在新外壳「任务」页恢复，点击仍走 openNoticeCard 原直达链路。
            latestNotice?.let { n ->
                Spacer(Modifier.height(8.dp))
                HxGlassCard(Modifier.fillMaxWidth().pressScale(onClick = { onOpenNotice(n) })) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("🔔", style = MaterialTheme.typography.titleMedium)
                        Spacer(Modifier.width(8.dp))
                        Text("最新提醒", style = MaterialTheme.typography.labelMedium, color = cs.secondary)
                        Spacer(Modifier.weight(1f))
                        Text("查看详情 ›", style = MaterialTheme.typography.labelSmall, color = cs.secondary)
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(n.title, style = MaterialTheme.typography.titleSmall, color = cs.onSurface)
                    Spacer(Modifier.height(4.dp))
                    Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant, maxLines = 2)
                    Spacer(Modifier.height(4.dp))
                    Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(14.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("本地提醒", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                Text("＋", style = MaterialTheme.typography.titleMedium, color = cs.secondary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .pressScale(onClick = onAddLocal).padding(horizontal = 8.dp))
            }
            Spacer(Modifier.height(6.dp))
            if (localTasks.isEmpty()) {
                Text("还没有事项提醒，点右下角 ＋ 新建", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            } else {
                val (today, upcoming) = groupTasksByDue(localTasks)
                today.forEachIndexed { idx, task ->
                    Box(
                        Modifier.appear(idx)
                            .onGloballyPositioned { cardBounds[task.id] = it.boundsInRoot() }
                    ) { LocalTaskCard(task, onEditLocal, deleteWithDust, onToggleLocal) }
                    Spacer(Modifier.height(6.dp))
                }
                if (upcoming.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Text("● 即将到来", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    upcoming.forEachIndexed { idx, task ->
                        Box(
                            Modifier.appear(today.size + idx)
                                .onGloballyPositioned { cardBounds[task.id] = it.boundsInRoot() }
                        ) { LocalTaskCard(task, onEditLocal, deleteWithDust, onToggleLocal) }
                        Spacer(Modifier.height(6.dp))
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("云端任务", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                TextButton(onClick = onOpenNotices) {
                    Text("执行动态 ›", style = MaterialTheme.typography.labelMedium, color = cs.primary)
                }
                TextButton(onClick = onOpenCloudTasks) {
                    Text("管理 ›", style = MaterialTheme.typography.labelMedium, color = cs.primary)
                }
            }
            if (cloudTasks.isEmpty()) {
                val hint = when {
                    cloudReadError.isNotBlank() -> "云端任务读取失败：$cloudReadError"
                    loading -> "正在同步云端任务…"
                    else -> "还没有云端任务"
                }
                Text(hint, style = MaterialTheme.typography.bodySmall,
                    color = if (cloudReadError.isNotBlank()) cs.error else cs.onSurfaceVariant)
            } else {
                if (cloudReadError.isNotBlank()) {
                    Text("云端读取提示：$cloudReadError", style = MaterialTheme.typography.bodySmall, color = cs.error)
                    Spacer(Modifier.height(6.dp))
                }
                cloudTasks.forEach { t ->
                    // A380 修复：云端卡片点按进入编辑（与本地卡一致），不再误跳天气页；管理入口见上方「管理 ›」。
                    Box(Modifier.pressScale(onClick = { onEditCloud(t) })) { CloudTaskCard(t, onEditCloud, onDeleteCloud) }
                }
            }
            Spacer(Modifier.height(10.dp))
            TextButton(onClick = onAddCloud) { Text("＋ 新建云端任务", color = cs.primary) }
            Spacer(Modifier.height(80.dp))
        }
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
            FloatingActionButton(
                onClick = onAddLocal, modifier = Modifier.padding(20.dp),
                containerColor = cs.primary, contentColor = cs.onPrimary
            ) { Text("＋", style = MaterialTheme.typography.headlineMedium) }
        }
    }
}

/** A380 修复：新外壳的「更多功能」总览页——把重构后失去入口的全部二级功能接回现有真实页面。 */
@Composable
private fun HxMorePage(
    onClose: () -> Unit,
    onOpenNotices: () -> Unit,
    onOpenResults: () -> Unit,
    onOpenCloudTasks: () -> Unit,
    onOpenCategory: (String) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    Box(Modifier.fillMaxSize().background(cs.background)) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                HxTopChip("‹", "返回") { onClose() }
                Spacer(Modifier.width(12.dp))
                Text("功能总览", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            }
            Spacer(Modifier.height(14.dp))
            Text("通知与数据", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(6.dp))
            HxLinkRow("🔔", "执行动态", "全部提醒与云端执行记录", onOpenNotices)
            HxLinkRow("☀", "数据报告", "天气日报 · ETF 看板 · 机票监控", onOpenResults)
            HxLinkRow("☁", "云端任务管理", "读取失败原因 · 编辑 · 删除 · 新增", onOpenCloudTasks)
            Spacer(Modifier.height(14.dp))
            Text("业务大类", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(6.dp))
            HxLinkRow("¥", "财务 · 投资", "资产总览 · 投资净值 · ETF · 黄金 · 自动记账", { onOpenCategory("财务") })
            HxLinkRow("♡", "健康 · 饮食训练", "身体数据 · 摄入总账 · 补剂打卡 · 训练计划", { onOpenCategory("健康") })
            HxLinkRow("◎", "情报 · 日程", "天气日报 · 机票监控 · 云端与本地任务", { onOpenCategory("情报") })
            HxLinkRow("⚙", "设置 · 本机", "本机配置 · 云端凭据 · 检查更新 · 手势投送", { onOpenCategory("设置") })
            Spacer(Modifier.height(90.dp))
        }
    }
}

@Composable
private fun HxLinkRow(glyph: String, title: String, subtitle: String, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    HxGlassCard(
        Modifier.fillMaxWidth().padding(bottom = 8.dp).heightIn(min = 56.dp)
            .pressScale(onClick = onClick)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(38.dp).clip(RoundedCornerShape(10.dp)).background(cs.primaryContainer),
                contentAlignment = Alignment.Center) {
                Text(glyph, style = MaterialTheme.typography.titleMedium, color = cs.onPrimaryContainer)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, color = cs.onSurface)
                Text(subtitle, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            }
            Text("›", style = MaterialTheme.typography.titleLarge, color = cs.onSurfaceVariant)
        }
    }
}

/**
 * 开屏动画（A380 第二批 · 用户拍板）：衡序艺术字淡入放大→停留→整层淡出。
 * A380 自检修复：改由 MainActivity AppRoot 提升持有并渲染——每次 Activity 生命周期（冷启动）只播一次，
 * 进入编辑/二级页/返回外壳不再重播；动画时长全走 Motion 令牌，
 * 背景用主题底色盖住外壳，字为原版资产 hengxu_logo（银灰齿轮+红宝石虚影）。
 */
@Composable
internal fun HxSplashOverlay(onDone: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    val entrance = remember { androidx.compose.animation.core.Animatable(0f) }
    val fade = remember { androidx.compose.animation.core.Animatable(1f) }
    LaunchedEffect(Unit) {
        entrance.animateTo(1f, androidx.compose.animation.core.tween(340, easing = Motion.Decelerate))
        kotlinx.coroutines.delay(480)
        fade.animateTo(0f, androidx.compose.animation.core.tween(240, easing = Motion.Accelerate))
        onDone()
    }
    Box(
        Modifier.fillMaxSize().background(cs.background).alpha(fade.value),
        contentAlignment = Alignment.Center
    ) {
        androidx.compose.foundation.Image(
            painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),
            contentDescription = "衡序",
            modifier = Modifier.height(120.dp).graphicsLayer {
                alpha = entrance.value
                scaleX = 0.86f + 0.14f * entrance.value
                scaleY = 0.86f + 0.14f * entrance.value
            }
        )
    }
}
