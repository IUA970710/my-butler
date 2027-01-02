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
import androidx.compose.ui.unit.Dp
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.text.style.TextOverflow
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
    val IconSize = 24.dp
    const val BarAlphaDark = 0.55f   // 磨砂底半透明：页面内容与虚影隐约透出
    const val BarAlphaLight = 0.72f
    const val PillTopDark = 0.13f    // 滑块玻璃：上亮下沉（与卡片 rim 同向）
    const val PillBottomDark = 0.05f
    const val PillTopLight = 0.62f
    const val PillBottomLight = 0.32f
}

// A380 贴主题图标 S3（用户选定）：底栏六 Tab 用 Iconoir Line 细线图标，着色仍随 pager 位置交叉渐亮。
private val HxTabIcons: Map<HxTab, ImageVector> = mapOf(
    HxTab.DIET to HxIcons.diet,
    HxTab.BODY to HxIcons.body,
    HxTab.TREND to HxIcons.trend,
    HxTab.TRAIN to HxIcons.train,
    HxTab.FINANCE to HxIcons.finance,
    HxTab.TASKS to HxIcons.tasks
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
                        tint = lerp(
                            if (dark) Color(0xFF79838C) else cs.onSurfaceVariant,
                            if (dark) Color(0xFFF4F7F8) else cs.onSurface,
                            proximity
                        )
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

/* =========================================================================================
 * A380 · 对齐稿 v4 真码版式（1:1 复刻工作区《预览-衡序大改重构-v4-对齐稿.html》的 CSS/结构）
 * 颜色/字号/间距/卡片/胶囊/勾圈数值均取自该对齐稿 CSS；数据来自真实控制器；缺数据显「—」不冒算。
 * ========================================================================================= */

internal val LocalHxTopReserve = androidx.compose.runtime.compositionLocalOf<androidx.compose.ui.unit.Dp> { 0.dp }

private data class HxDPal(
    val txt: Color, val txt2: Color, val cell: Color, val sub: Color, val muted: Color, val faint: Color,
    val green: Color, val amber: Color, val red: Color, val accent: Color,
    val card: Color, val onAccent: Color,
    val edgeA: Color, val edgeB: Color, val edgeC: Color,
    val rowLine: Color, val colLine: Color, val chipEdge: Color,
    val tickEdge: Color, val tickBg: Color, val tickEdgeOn: Color,
    val freqText: Color, val freqEdge: Color, val track: Color, val sil: Color, val mz: Color, val hit: Color
)

private fun hxPal(dark: Boolean): HxDPal = if (dark) HxDPal(
    txt = Color(0xFFEEF2F4), txt2 = Color(0xFFE8ECEF), cell = Color(0xFFDFE5E9), sub = Color(0xFF9AA4AC), muted = Color(0xFF8F99A1), faint = Color(0xFF6B757E),
    green = Color(0xFF8FBF9A), amber = Color(0xFFE3C06B), red = Color(0xFFCE6B79), accent = Color(0xFFCFD5D9),
    card = Color(0xFF16181C), onAccent = Color(0xFF101215),
    edgeA = Color(0x42FFFFFF), edgeB = Color(0x0DFFFFFF), edgeC = Color(0x26FFFFFF),
    rowLine = Color(0x0DFFFFFF), colLine = Color(0x0FFFFFFF), chipEdge = Color(0x1AFFFFFF),
    tickEdge = Color(0xFF4A525B), tickBg = Color(0x298FBF9A), tickEdgeOn = Color(0x998FBF9A),
    freqText = Color(0xFF8FA3B0), freqEdge = Color(0x598FA3B0), track = Color(0x17FFFFFF),
    sil = Color(0xFF262B30), mz = Color(0xFF2C3138), hit = Color(0xFFD97C8C)
) else HxDPal(
    txt = Color(0xFF171D21), txt2 = Color(0xFF171D21), cell = Color(0xFF232B31), sub = Color(0xFF616A70), muted = Color(0xFF616A70), faint = Color(0xFF7A838A),
    green = Color(0xFF3F7F5A), amber = Color(0xFF8A6A12), red = Color(0xFFC0554A), accent = Color(0xFF2E363B),
    card = Color(0xFFFFFFFF), onAccent = Color(0xFFFFFFFF),
    edgeA = Color(0x33000000), edgeB = Color(0x0D000000), edgeC = Color(0x22000000),
    rowLine = Color(0x14000000), colLine = Color(0x14000000), chipEdge = Color(0x22000000),
    tickEdge = Color(0xFF9AA39A), tickBg = Color(0x333F7F5A), tickEdgeOn = Color(0x993F7F5A),
    freqText = Color(0xFF4E6674), freqEdge = Color(0x554E6674), track = Color(0x14000000),
    sil = Color(0xFFD9DEE1), mz = Color(0xFFC2CAD0), hit = Color(0xFFC96B7C)
)

private fun Modifier.hxCard(p: HxDPal, radius: Dp = 16.dp): Modifier =
    this.clip(RoundedCornerShape(radius)).background(p.card)
        .border(1.dp, Brush.linearGradient(listOf(p.edgeA, p.edgeB, p.edgeC)), RoundedCornerShape(radius))

@Composable
private fun hxClickable(onClick: () -> Unit): Modifier =
    Modifier.clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onClick)

@Composable
private fun HxChip(p: HxDPal, text: String, on: Boolean, onClick: () -> Unit = {}) {
    Text(
        text, fontSize = 12.5.sp,
        fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
        color = if (on) p.onAccent else p.sub,
        modifier = Modifier.clip(RoundedCornerShape(99.dp))
            .background(if (on) p.accent else Color.Transparent)
            .border(1.dp, if (on) p.accent else p.chipEdge, RoundedCornerShape(99.dp))
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 6.dp)
    )
}

@Composable
private fun HxDHeader(p: HxDPal, title: String, rightText: String? = null) {
    Row(Modifier.fillMaxWidth().padding(bottom = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = p.txt, fontSize = 21.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.weight(1f))
        if (!rightText.isNullOrEmpty()) {
            Text(rightText, color = p.muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Spacer(Modifier.width(6.dp))
        }
        Spacer(Modifier.width(LocalHxTopReserve.current))
    }
}

@Composable
private fun HxDSection(p: HxDPal, title: String, action: String? = null, onAction: () -> Unit = {}) {
    Row(Modifier.fillMaxWidth().padding(top = 4.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(title, color = p.faint, fontSize = 11.sp, letterSpacing = 1.sp, fontWeight = FontWeight.Bold)
        if (action != null) {
            Spacer(Modifier.weight(1f))
            Text(action, color = p.muted, fontSize = 12.sp, modifier = hxClickable(onAction))
        }
    }
}

@Composable
private fun HxDTick(p: HxDPal, on: Boolean) {
    Box(
        Modifier.size(22.dp).clip(RoundedCornerShape(99.dp))
            .background(if (on) p.tickBg else Color.Transparent)
            .border(1.5.dp, if (on) p.tickEdgeOn else p.tickEdge, RoundedCornerShape(99.dp)),
        contentAlignment = Alignment.Center
    ) {
        if (on) Text("✓", color = p.green, fontSize = 12.sp, fontWeight = FontWeight.Bold)
    }
}

private fun hxNum(v: Double): String =
    if (v >= 100.0 || v == kotlin.math.round(v)) v.roundToInt().toString()
    else String.format(java.util.Locale.CHINA, "%.1f", v)

private fun hxTrim(v: Double): String =
    if (v == kotlin.math.round(v)) v.roundToInt().toString()
    else String.format(java.util.Locale.CHINA, "%.2f", v).trimEnd('0').trimEnd('.')

@Composable
private fun HxBar(p: HxDPal, frac: Float?, color: Color) {
    Box(Modifier.fillMaxWidth().padding(top = 8.dp).height(4.dp).clip(RoundedCornerShape(2.dp)).background(p.track)) {
        if (frac != null) {
            Box(Modifier.fillMaxWidth(frac.coerceIn(0f, 1f)).fillMaxHeight().clip(RoundedCornerShape(2.dp)).background(color))
        }
    }
}

/** 曲线页（A380 对齐稿 v4 版式）：指标胶囊 + 大数值/绿色变化量 + 绿色主趋势面积 + 图下周期胶囊 + 记录时间。 */
@Composable
fun HxTrendPage(
    metricIndex: Int, onMetric: (Int) -> Unit = {},
    metrics: List<String> = listOf("体重", "体脂率"),
    ranges: List<String> = listOf("7 天", "30 天", "90 天", "一年"),
    rangeIndex: Int = 1, onRange: (Int) -> Unit = {},
    series: List<Float>, records: List<String>,
    valueText: String, deltaText: String, unitSuffix: String = "",
    deltaColor: Color? = null
) {
    val dark = LocalAppDark.current
    val p = hxPal(dark)
    val cs = MaterialTheme.colorScheme
    var selIdx by remember { mutableStateOf(-1) }
    LaunchedEffect(series.size, metricIndex, rangeIndex) { selIdx = -1 }
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(18.dp))
            HxDHeader(p, "变化曲线")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                metrics.forEachIndexed { i, m -> HxChip(p, m, i == metricIndex) { onMetric(i) } }
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Row {
                    Text(valueText, color = p.txt, fontSize = 26.sp, fontWeight = FontWeight.Bold, modifier = Modifier.alignByBaseline())
                    Spacer(Modifier.width(10.dp))
                    Text(deltaText, color = deltaColor ?: p.green, fontSize = 12.5.sp, modifier = Modifier.alignByBaseline())
                }
                Spacer(Modifier.height(8.dp))
                Canvas(
                    Modifier.fillMaxWidth().height(120.dp).pointerInput(series, metricIndex, rangeIndex) {
                        detectTapGestures { off ->
                            if (series.size >= 2) {
                                val w = size.width.toFloat()
                                val px0 = w * 10f / 340f
                                val usable = w - 2f * px0
                                val idx = (((off.x - px0) / usable) * (series.size - 1)).roundToInt().coerceIn(0, series.size - 1)
                                selIdx = if (selIdx == idx) -1 else idx
                            }
                        }
                    }
                ) {
                    val green = Color(0xFF8FBF9A)
                    if (series.size >= 2) {
                        val w = size.width
                        val h = size.height
                        val padX = w * 10f / 340f
                        val topY = h * 30f / 120f
                        val botY = h * 92f / 120f
                        val fillBotY = h * 115f / 120f
                        val lo = series.min()
                        val hi = series.max()
                        val span = max(hi - lo, 0.001f)
                        fun xOf(i: Int): Float = padX + (w - 2f * padX) * i / (series.size - 1)
                        fun yOf(v: Float): Float = topY + (hi - v) / span * (botY - topY)
                        val line = Path()
                        val fill = Path()
                        series.forEachIndexed { i, v ->
                            val x = xOf(i)
                            val y = yOf(v)
                            if (i == 0) { line.moveTo(x, y); fill.moveTo(x, y) } else { line.lineTo(x, y); fill.lineTo(x, y) }
                        }
                        fill.lineTo(xOf(series.size - 1), fillBotY)
                        fill.lineTo(xOf(0), fillBotY)
                        fill.close()
                        drawPath(fill, green.copy(alpha = 0.08f))
                        drawPath(line, green, style = Stroke(width = 2.5.dp.toPx(), join = androidx.compose.ui.graphics.StrokeJoin.Round))
                        drawCircle(green, radius = 4.dp.toPx(), center = Offset(xOf(series.size - 1), yOf(series.last())))
                        if (selIdx in series.indices) {
                            val sx = xOf(selIdx)
                            drawLine(green.copy(alpha = 0.35f), Offset(sx, topY * 0.4f), Offset(sx, fillBotY), strokeWidth = 1.dp.toPx())
                            drawCircle(green, radius = 5.dp.toPx(), center = Offset(sx, yOf(series[selIdx])))
                        }
                    }
                }
                Spacer(Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ranges.forEachIndexed { i, r -> HxChip(p, r, i == rangeIndex) { onRange(i) } }
                }
                if (selIdx in series.indices) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        (records.getOrNull(selIdx) ?: "") + " · " + String.format(java.util.Locale.CHINA, "%.1f", series[selIdx]) + unitSuffix,
                        color = p.green, fontSize = 11.5.sp
                    )
                }
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Text("记录时间", color = p.sub, fontSize = 12.5.sp)
                Spacer(Modifier.height(4.dp))
                Text(if (records.isEmpty()) "暂无记录" else records.joinToString(" · "), color = p.txt2, fontSize = 13.5.sp)
            }
            Spacer(Modifier.height(96.dp))
        }
    }
}

/** 仅预览用的曲线示例（真机一律走真实控制器）。 */
data class HxTrendDemo(
    val metrics: List<String> = listOf("体重", "体脂率", "心率", "睡眠"),
    val metricIndex: Int = 1,
    val valueText: String, val deltaText: String, val series: List<Float>, val records: List<String>,
    val ranges: List<String> = listOf("7 天", "30 天", "90 天", "一年"),
    val rangeIndex: Int = 1, val unitSuffix: String = "%", val deltaColor: Color? = null
)

/** 仅预览用的曲线示例（对齐稿 v4 的 10 点形态）。 */
internal fun hxTrendDemo(): HxTrendDemo = HxTrendDemo(
    valueText = "18.4%", deltaText = "↓ 1.2% / 30 天",
    series = listOf(19.6f, 19.2f, 19.3f, 19.0f, 19.0f, 18.8f, 18.8f, 18.6f, 18.6f, 18.4f),
    records = listOf("01-02 07:10", "01-01 07:22", "12-31 07:31", "12-30 07:18", "12-29 07:26", "12-28 07:15"),
    unitSuffix = "%", metricIndex = 1, rangeIndex = 1
)
/** 曲线页数据装配：体重/体脂率来自 HealthBodyController 真实样本；心率/睡眠来自训练页授权的小米健康界面采集（默认关闭）。 */
@Composable
fun HxBodyTrendTab(demo: HxTrendDemo? = null) {
    if (demo != null) {
        HxTrendPage(
            metricIndex = demo.metricIndex, onMetric = {}, metrics = demo.metrics,
            ranges = demo.ranges, rangeIndex = demo.rangeIndex, onRange = {},
            series = demo.series, records = demo.records, valueText = demo.valueText, deltaText = demo.deltaText,
            unitSuffix = demo.unitSuffix, deltaColor = demo.deltaColor
        )
        return
    }
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val controller = remember { com.example.butler.presentation.health.HealthBodyController(ctx) }
    var metric by remember { mutableStateOf(1) } // 0 体重 / 1 体脂率 / 2 心率 / 3 睡眠
    var rangeIdx by remember { mutableStateOf(1) }
    val metrics = listOf("体重", "体脂率", "心率", "睡眠")
    val ranges = listOf("7 天", "30 天", "90 天", "一年")
    val rangeDays = listOf(7, 30, 90, 365)
    val cutoff = java.time.LocalDate.now().minusDays((rangeDays[rangeIdx] - 1).toLong()).toString()
    val pts: List<Pair<String, Float>> = when (metric) {
        0 -> controller.orderedSamples.filter { it.date >= cutoff }.mapNotNull { s -> s.weightKg?.let { s.date to it.toFloat() } }
        1 -> controller.orderedSamples.filter { it.date >= cutoff }.mapNotNull { s -> s.bodyFatPct?.let { s.date to it.toFloat() } }
        2 -> controller.heartSeries(rangeDays[rangeIdx])
        else -> controller.sleepSeries(rangeDays[rangeIdx])
    }
    val series = pts.map { it.second }
    val records = pts.map { it.first }
    val suffix = when (metric) { 0 -> " kg"; 1 -> "%"; 2 -> " bpm"; else -> " 分" }
    val valueText = series.lastOrNull()?.let { v ->
        when (metric) {
            0 -> String.format(java.util.Locale.CHINA, "%.1f", v) + " kg"
            1 -> String.format(java.util.Locale.CHINA, "%.1f", v) + "%"
            2 -> v.roundToInt().toString() + " bpm"
            else -> "${v.roundToInt() / 60} 小时 ${v.roundToInt() % 60} 分"
        }
    } ?: "—"
    val deltaColor: Color
    val deltaText: String
    if (series.size >= 2) {
        val d = series.last() - series.first()
        val arrow = if (d < 0f) "↓" else if (d > 0f) "↑" else "→"
        deltaColor = if (d <= 0f) Color(0xFF8FBF9A) else Color(0xFFE3C06B)
        deltaText = when (metric) {
            0 -> "$arrow " + String.format(java.util.Locale.CHINA, "%.1f", abs(d)) + " kg / ${ranges[rangeIdx]}"
            1 -> "$arrow " + String.format(java.util.Locale.CHINA, "%.1f", abs(d)) + "% / ${ranges[rangeIdx]}"
            2 -> "$arrow " + abs(d).roundToInt() + " bpm / ${ranges[rangeIdx]}"
            else -> "$arrow " + abs(d).roundToInt() + " 分 / ${ranges[rangeIdx]}"
        }
    } else {
        deltaColor = Color(0xFF8F99A1)
        deltaText = if (metric <= 1) "暂无足够记录 · 至少两次样本后显示变化" else "暂无记录 · 训练页开启读取后积累"
    }
    HxTrendPage(
        metricIndex = metric, onMetric = { metric = it },
        metrics = metrics,
        ranges = ranges, rangeIndex = rangeIdx, onRange = { rangeIdx = it },
        series = series, records = records, valueText = valueText, deltaText = deltaText,
        unitSuffix = suffix, deltaColor = deltaColor
    )
}

/** 仅预览用的身体页示例（真机一律走真实控制器）。 */
data class HxBodyDemo(
    val recent: String, val cols: List<String>, val values: List<String>,
    val fatValue: String, val fatFrac: Float?, val fatNote: String,
    val heartValue: String, val heartFrac: Float?, val heartNote: String,
    val sleepValue: String, val sleepNote: String,
    val bmiValue: String, val bmiLabel: String, val bmi: Double?
)

/** 仅预览用的身体页示例（对齐稿 v4 数值）。 */
internal fun hxBodyDemo(): HxBodyDemo = HxBodyDemo(
    recent = "最近记录 01-02",
    cols = listOf("性别", "年龄", "身高", "体重"),
    values = listOf("男", "30", "176 cm", "72.5 kg"),
    fatValue = "18.4%", fatFrac = 0.55f, fatNote = "健康区间内",
    heartValue = "62", heartFrac = 0.40f, heartNote = "bpm · 优秀",
    sleepValue = "7 小时 12 分", sleepNote = "23:41 入睡 · 07:05 醒 · 深睡 1h38m",
    bmiValue = "23.4", bmiLabel = "正常", bmi = 23.4
)
@Composable
private fun hxBodyLive(): HxBodyDemo {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val c = remember { com.example.butler.presentation.health.HealthBodyController(ctx) }
    val profile = c.profile
    val fat = profile.bodyFatPct ?: c.orderedSamples.lastOrNull()?.bodyFatPct
    val heart = c.latestHeart
    val sleep = c.latestSleep
    return HxBodyDemo(
        recent = c.updatedText.let { if (it == "未记录") "未记录" else "最近记录 " + it.drop(5).take(5) },
        cols = listOf("性别", "年龄", "身高", "体重"),
        values = listOf(
            profile.sex?.takeIf { it.isNotBlank() } ?: "未设置",
            c.ageText,
            profile.heightCm?.let { hxNum(it) + " cm" } ?: "—",
            profile.weightKg?.let { hxNum(it) + " kg" } ?: "—"
        ),
        fatValue = fat?.let { String.format(java.util.Locale.CHINA, "%.1f", it) + "%" } ?: "—",
        fatFrac = fat?.let { (it.toFloat() / 40f).coerceIn(0f, 1f) },
        fatNote = if (fat == null) "未记录 · 手动填写或样本" else c.bodyFatSource,
        heartValue = heart?.restingBpm?.toString() ?: "—",
        heartFrac = heart?.let { (it.restingBpm.toFloat() / 120f).coerceIn(0f, 1f) },
        heartNote = heart?.let { "bpm · " + it.measuredAtLabel } ?: "暂无记录",
        sleepValue = sleep?.let { "${it.totalMinutes / 60} 小时 ${it.totalMinutes % 60} 分" } ?: "—",
        sleepNote = sleep?.let { "深睡 ${it.deepMinutes / 60}h${it.deepMinutes % 60}m · 浅睡 ${it.lightMinutes / 60}h${it.lightMinutes % 60}m · 效率 ${it.efficiencyPercent}%" } ?: "暂无记录",
        bmiValue = c.bmi?.let { String.format(java.util.Locale.CHINA, "%.1f", it) } ?: "—",
        bmiLabel = if (c.bmi == null) "" else c.bmiLabel,
        bmi = c.bmi
    )
}

/** 身体页（A380 对齐稿 v4 版式）：紧凑四列档案 + 体脂率/静息心率双卡 + 昨晚睡眠 + BMI。 */
@Composable
fun HxBodyTab(demo: HxBodyDemo? = null) {
    val dark = LocalAppDark.current
    val p = hxPal(dark)
    val cs = MaterialTheme.colorScheme
    val ui = demo ?: hxBodyLive()
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(18.dp))
            HxDHeader(p, "身体数据", ui.recent)
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp)) {
                    ui.cols.forEach { Text(it, Modifier.weight(1f), color = p.faint, fontSize = 11.sp, fontWeight = FontWeight.SemiBold) }
                }
                Box(Modifier.padding(horizontal = 6.dp).fillMaxWidth().height(1.dp).background(p.colLine))
                Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 5.dp)) {
                    ui.values.forEach { Text(it, Modifier.weight(1f), color = p.cell, fontSize = 13.sp) }
                }
                Box(Modifier.padding(horizontal = 6.dp).fillMaxWidth().height(1.dp).background(p.colLine))
            }
            Spacer(Modifier.height(12.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(1f).hxCard(p).padding(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("体脂率", color = p.sub, fontSize = 12.5.sp)
                    Spacer(Modifier.height(2.dp))
                    Text(ui.fatValue, color = p.txt, fontSize = 26.sp, fontWeight = FontWeight.Bold)
                    if (ui.fatFrac != null) HxBar(p, ui.fatFrac, Color(0xFFCE6B79))
                    Spacer(Modifier.height(3.dp))
                    Text(ui.fatNote, color = p.sub, fontSize = 12.5.sp, textAlign = TextAlign.Center)
                }
                Column(Modifier.weight(1f).hxCard(p).padding(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("静息心率", color = p.sub, fontSize = 12.5.sp)
                    Spacer(Modifier.height(2.dp))
                    Text(ui.heartValue, color = p.txt, fontSize = 26.sp, fontWeight = FontWeight.Bold)
                    if (ui.heartFrac != null) HxBar(p, ui.heartFrac, Color(0xFF8FBF9A))
                    Spacer(Modifier.height(3.dp))
                    Text(ui.heartNote, color = p.sub, fontSize = 12.5.sp, textAlign = TextAlign.Center)
                }
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Text("昨晚睡眠", color = p.sub, fontSize = 12.5.sp)
                Spacer(Modifier.height(2.dp))
                Text(ui.sleepValue, color = p.txt, fontSize = 26.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.height(3.dp))
                Text(ui.sleepNote, color = p.sub, fontSize = 12.5.sp)
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                // A380 对齐稿 v4 追加（用户 2027-01-02 反馈「BMI 要有区间」）：BMI 四区间刻度条 + 当前位置标记 + 区间图例。
                // 阈值与 BodyMetrics.bmiLabel 同源：偏瘦 <18.5 / 正常 18.5–23.9 / 偏重 24.0–27.9 / 肥胖 ≥28.0。
                Text("BMI", color = p.sub, fontSize = 12.5.sp)
                Spacer(Modifier.height(2.dp))
                val underCol = if (dark) Color(0xFF7FB7D9) else Color(0xFF3F86A8)
                val zones = listOf(
                    Triple("偏瘦", "<18.5", 4.5f),
                    Triple("正常", "18.5–23.9", 5.5f),
                    Triple("偏重", "24.0–27.9", 4.0f),
                    Triple("肥胖", "≥28.0", 4.0f)
                )
                val zoneCols = listOf(underCol, p.green, p.amber, p.red)
                val bmiNow = ui.bmi?.takeIf { it > 0.0 }
                val activeZone = when {
                    bmiNow == null -> -1
                    bmiNow < 18.5 -> 0
                    bmiNow < 24.0 -> 1
                    bmiNow < 28.0 -> 2
                    else -> 3
                }
                Row {
                    Text(ui.bmiValue, color = p.txt, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.alignByBaseline())
                    if (ui.bmiLabel.isNotBlank()) {
                        Spacer(Modifier.width(6.dp))
                        Text(ui.bmiLabel, color = if (activeZone >= 0) zoneCols[activeZone] else p.sub, fontSize = 12.5.sp, fontWeight = if (activeZone >= 0) FontWeight.SemiBold else FontWeight.Normal, modifier = Modifier.alignByBaseline())
                    }
                }
                Spacer(Modifier.height(10.dp))
                BoxWithConstraints(Modifier.fillMaxWidth().height(16.dp)) {
                    val fullW = maxWidth
                    Row(Modifier.fillMaxWidth().height(8.dp).align(Alignment.CenterStart).clip(RoundedCornerShape(99.dp)).background(p.track)) {
                        zones.forEachIndexed { i, z ->
                            Box(Modifier.weight(z.third).fillMaxHeight().background(zoneCols[i].copy(alpha = if (i == activeZone) 0.95f else 0.34f)))
                        }
                    }
                    if (bmiNow != null) {
                        val frac = ((bmiNow - 14.0) / 18.0).coerceIn(0.0, 1.0).toFloat()
                        Box(
                            Modifier.align(Alignment.CenterStart).offset(x = (fullW - 12.dp) * frac).size(12.dp).clip(CircleShape)
                                .background(p.txt).border(2.dp, p.card, CircleShape)
                        )
                    }
                }
                Spacer(Modifier.height(6.dp))
                Row(Modifier.fillMaxWidth()) {
                    zones.forEachIndexed { i, z ->
                        Column(Modifier.weight(z.third)) {
                            Text(z.first, color = if (i == activeZone) zoneCols[i] else p.sub, fontSize = 11.5.sp, fontWeight = if (i == activeZone) FontWeight.Bold else FontWeight.Normal)
                            Spacer(Modifier.height(1.dp))
                            Text(z.second, color = if (i == activeZone) p.txt2 else p.faint, fontSize = 10.5.sp, fontWeight = if (i == activeZone) FontWeight.SemiBold else FontWeight.Normal)
                        }
                    }
                }
                if (bmiNow == null) {
                    Spacer(Modifier.height(6.dp))
                    Text("暂无 BMI 数据", color = p.sub, fontSize = 11.5.sp)
                }
            }
            Spacer(Modifier.height(96.dp))
        }
    }
}

data class HxDietMetric(val label: String, val plan: String, val eaten: String, val pct: String, val tone: Int)
data class HxDietDetail(val name: String, val micro: String, val kcal: String, val checked: Boolean, val pending: Boolean)
data class HxDietSupp(val id: String, val name: String, val pill: String, val time: String, val state: Int)
data class HxDietDemo(
    val date: String, val metrics: List<HxDietMetric>, val barFrac: Float?, val barCaption: String,
    val details: List<HxDietDetail>, val supps: List<HxDietSupp>
)

/** 仅预览用的饮食页示例（真机一律走真实控制器）。 */
internal fun hxDietDemo(): HxDietDemo = HxDietDemo(
    date = "2027-01-02",
    metrics = listOf(
        HxDietMetric("碳水 g", "250", "123", "49%", 1),
        HxDietMetric("蛋白质 g", "130", "49", "38%", 1),
        HxDietMetric("脂肪 g", "60", "12", "20%", 1),
        HxDietMetric("热量 kcal", "2100", "835", "40%", 1)
    ),
    barFrac = 0.40f,
    barCaption = "全天进度 40% · 剩余 1265 kcal",
    details = listOf(
        HxDietDetail("燕麦牛奶粥", "碳 45 · 蛋 12 · 脂 8", "320", true, false),
        HxDietDetail("水煮鸡胸肉", "碳 0 · 蛋 31 · 脂 3", "165", true, false),
        HxDietDetail("米饭一拳", "碳 78 · 蛋 6 · 脂 1", "350", false, false)
    ),
    supps = listOf(
        HxDietSupp("s1", "蛋白粉 30g", "每天", "07:30", 1),
        HxDietSupp("s2", "鱼油 2 粒", "每天", "早餐", 1),
        HxDietSupp("s3", "维生素 D", "一周 3 次", "周一三五", 0),
        HxDietSupp("s4", "肌酸 5g", "训练日", "练前", 0)
    )
)

/** 饮食页（A380 对齐稿 v4 版式）：计划/已吃/达成四列直览 + 全天进度 + 明细 + 补剂划掉（真实打卡写库）。 */
@Composable
fun HxDietTab(onManage: () -> Unit = {}, onRecord: () -> Unit = {}, demo: HxDietDemo? = null) {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val intake = remember { com.example.butler.presentation.health.HealthIntakeController(ctx) }
    val supp = remember { com.example.butler.presentation.health.SupplementIntakeController(ctx) }
    val dark = LocalAppDark.current
    val p = hxPal(dark)
    if (demo != null) {
        HxDietScreen(p, dark, demo, onManage, onRecord, {}, false, null)
        return
    }
    val s = intake.summary
    val rowsToday = intake.dayRows
    val metrics = listOf("carb" to "碳水 g", "protein" to "蛋白质 g", "fat" to "脂肪 g", "kcal" to "热量 kcal").map { (key, label) ->
        val lo = when (key) { "carb" -> s.targets.carbMin; "protein" -> s.targets.proteinMin; "fat" -> s.targets.fatMin; else -> s.targets.kcalMin }
        val hi = when (key) { "carb" -> s.targets.carbMax; "protein" -> s.targets.proteinMax; "fat" -> s.targets.fatMax; else -> s.targets.kcalMax }
        val e = s.totals?.let { tt -> when (key) { "carb" -> tt.carbG; "protein" -> tt.proteinG; "fat" -> tt.fatG; else -> tt.kcal } }
        val band = s.band(key)
        val plan = when { lo <= 0.0 && hi <= 0.0 -> "—"; hi > lo -> hxNum(lo) + "–" + hxNum(hi); hi > 0.0 -> hxNum(hi); else -> hxNum(lo) }
        val pct = if (e != null && lo > 0.0 && band != NutrientBand.UNKNOWN) ((e / lo) * 100.0).roundToInt() else null
        val tone = when (band) { NutrientBand.WITHIN -> 0; NutrientBand.BELOW -> 1; NutrientBand.ABOVE -> 2; else -> 3 }
        HxDietMetric(label, plan, e?.let { hxNum(it) } ?: "—", pct?.let { "$it%" } ?: "—", tone)
    }
    val kcalE = s.totals?.takeIf { s.isComplete }?.kcal
    val kcalTarget = s.targets.kcalMax.takeIf { it > 0.0 } ?: s.targets.kcalMin.takeIf { it > 0.0 }
    val barFrac = if (kcalE != null && kcalTarget != null) (kcalE / kcalTarget).toFloat().coerceIn(0f, 1f) else null
    val barCaption = when {
        kcalE == null -> "今天还没有摄入记录"
        kcalTarget == null -> "全天进度 — · 未设置目标"
        kcalE > kcalTarget -> "全天进度 " + ((kcalE / kcalTarget) * 100).roundToInt() + "% · 超出 " + hxNum(kcalE - kcalTarget) + " kcal"
        else -> "全天进度 " + ((kcalE / kcalTarget) * 100).roundToInt() + "% · 剩余 " + hxNum(kcalTarget - kcalE) + " kcal"
    }
    val details = rowsToday.map { row ->
        val e = row.entry
        if (e != null) HxDietDetail(
            e.name.ifBlank { row.order.dishName },
            "碳 ${hxNum(e.facts.carbG)} · 蛋 ${hxNum(e.facts.proteinG)} · 脂 ${hxNum(e.facts.fatG)}",
            hxNum(e.facts.kcal), true, false
        ) else HxDietDetail(row.order.dishName, "待精校 · 精校后才计入总账", "", false, true)
    }
    val supps = supp.summary.rows.map { r ->
        val done = r.state == SupplementCheckState.ACHIEVED || r.state == SupplementCheckState.TAKEN_NO_TARGET
        val takenAt = if (done) supp.logs.filter { it.date == supp.day && it.supplementId == r.item.id }.maxOfOrNull { it.takenAt } else null
        HxDietSupp(
            id = r.item.id, name = r.item.name,
            pill = if (r.item.components.isNotEmpty()) "${r.item.components.size} 种成分" else if (r.item.dosage > 0.0) "${hxNum(r.item.dosage)}${r.item.unit}" else "",
            time = takenAt?.let { java.text.SimpleDateFormat("HH:mm", java.util.Locale.CHINA).format(java.util.Date(it)) } ?: "",
            state = when { done -> 1; r.state == SupplementCheckState.BELOW -> 2; r.state == SupplementCheckState.NOT_TAKEN -> 0; else -> 3 }
        )
    }
    HxDietScreen(
        p, dark,
        HxDietDemo(intake.selectedDay, metrics, barFrac, barCaption, details, supps),
        onManage,
        onRecord,
        { d ->
            val r = supp.summary.rows.firstOrNull { it.item.id == d.id }
            if (r != null) {
                if (d.state == 1) supp.removeTaken(r.item.id) else supp.logTaken(r.item.id)
            }
        },
        true, supp.notice
    )
}

@Composable
private fun HxDietScreen(p: HxDPal, dark: Boolean, ui: HxDietDemo, onManage: () -> Unit, onRecord: () -> Unit, onToggleSupp: (HxDietSupp) -> Unit, interactive: Boolean, notice: String?) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(18.dp))
            HxDHeader(p, "饮食", ui.date)
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp)) {
                    Text("", Modifier.weight(1.25f), fontSize = 11.sp)
                    listOf("计划", "已吃", "达成").forEach { Text(it, Modifier.weight(1f), color = p.faint, fontSize = 11.sp, fontWeight = FontWeight.SemiBold) }
                }
                ui.metrics.forEach { m ->
                    Box(Modifier.padding(horizontal = 6.dp).fillMaxWidth().height(1.dp).background(p.colLine))
                    Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(m.label, Modifier.weight(1.25f), color = p.sub, fontSize = 13.sp)
                        Text(m.plan, Modifier.weight(1f), color = p.cell, fontSize = 13.sp)
                        Text(m.eaten, Modifier.weight(1f), color = p.cell, fontSize = 13.sp)
                        Text(m.pct, Modifier.weight(1f), color = when (m.tone) { 0 -> p.green; 1 -> p.amber; 2 -> p.red; else -> p.muted }, fontSize = 13.sp, fontWeight = if (m.tone <= 2) FontWeight.Bold else FontWeight.Normal)
                    }
                }
                Box(Modifier.padding(horizontal = 6.dp).fillMaxWidth().height(1.dp).background(p.colLine))
                HxBar(p, ui.barFrac, p.accent)
                Spacer(Modifier.height(3.dp))
                Text(ui.barCaption, color = p.sub, fontSize = 12.5.sp)
            }
            HxDSection(p, "今天吃了什么", "＋ 记录", onRecord)
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                if (ui.details.isEmpty()) Text("今天还没有摄入记录", color = p.sub, fontSize = 12.5.sp)
                ui.details.forEachIndexed { i, d ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(d.name, color = p.txt2, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold)
                            Spacer(Modifier.height(2.dp))
                            Text(d.micro, color = if (d.pending) p.amber else p.sub, fontSize = 12.sp)
                        }
                        if (d.kcal.isNotEmpty()) {
                            Row(verticalAlignment = Alignment.Bottom) {
                                Text(d.kcal, color = p.txt, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                                Spacer(Modifier.width(4.dp))
                                Text("kcal", color = p.muted, fontSize = 11.sp)
                            }
                        }
                        Spacer(Modifier.width(10.dp))
                        HxDTick(p, d.checked)
                    }
                    if (i < ui.details.lastIndex) Box(Modifier.fillMaxWidth().height(1.dp).background(p.rowLine))
                }
            }
            Row(Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("补剂", color = p.faint, fontSize = 11.sp, letterSpacing = 1.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.weight(1f))
                Text("管理", color = p.muted, fontSize = 12.sp, modifier = Modifier.clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onManage))
            }
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                if (ui.supps.isEmpty()) Text("还没有补剂", color = p.sub, fontSize = 12.5.sp)
                ui.supps.forEachIndexed { i, d ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            d.name, color = if (d.state == 1) p.faint else p.txt2, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold,
                            textDecoration = if (d.state == 1) TextDecoration.LineThrough else null,
                            maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false)
                        )
                        if (d.pill.isNotBlank()) {
                            Spacer(Modifier.width(8.dp))
                            Text(d.pill, color = p.freqText, fontSize = 10.5.sp, maxLines = 1, modifier = Modifier.clip(RoundedCornerShape(99.dp)).border(1.dp, p.freqEdge, RoundedCornerShape(99.dp)).padding(horizontal = 8.dp, vertical = 2.dp))
                        }
                        if (d.time.isNotBlank()) {
                            Spacer(Modifier.width(8.dp))
                            Text(d.time, color = p.muted, fontSize = 11.5.sp, maxLines = 1)
                        }
                        Spacer(Modifier.width(10.dp))
                        when {
                            d.state == 1 -> Box(
                                Modifier.size(AppChrome.MIN_HIT_DP.dp).clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { if (interactive) onToggleSupp(d) },
                                contentAlignment = Alignment.Center
                            ) { HxDTick(p, true) }
                            d.state == 2 -> Text("部分", color = p.amber, fontSize = 11.sp)
                            d.state == 0 -> Box(
                                Modifier.size(AppChrome.MIN_HIT_DP.dp).clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { if (interactive) onToggleSupp(d) },
                                contentAlignment = Alignment.Center
                            ) { HxDTick(p, false) }
                            else -> Text("—", color = p.faint, fontSize = 12.sp)
                        }
                    }
                    if (i < ui.supps.lastIndex) Box(Modifier.fillMaxWidth().height(1.dp).background(p.rowLine))
                }
                if (!notice.isNullOrBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(notice, color = p.amber, fontSize = 11.5.sp)
                }
            }
            Spacer(Modifier.height(96.dp))
        }
    }
}

data class HxTrainRowUi(val name: String, val sub: String, val stat: String, val status: String, val tone: Int)
data class HxTrainDemo(val headNote: String, val rows: List<HxTrainRowUi>)

/** 仅预览用的训练页示例（真机一律走真实控制器）。 */
internal fun hxTrainDemo(): HxTrainDemo = HxTrainDemo(
    headNote = "今日 · 推胸日",
    rows = listOf(
        HxTrainRowUi("杠铃卧推", "杠铃 · 上胸 30°", "60kg × 8 × 4", "✓ 全部完成", 0),
        HxTrainRowUi("上斜哑铃推", "哑铃", "22.5kg × 10 × 3", "✓ 全部完成", 0),
        HxTrainRowUi("绳索夹胸", "龙门架", "15kg × 12 × 3", "2/3 组", 1),
        HxTrainRowUi("双杠臂屈伸", "自重", "× 12 × 3", "待开始", 2)
    )
)

private val HxParts = listOf("胸", "背", "腿", "肩", "手臂")
/** 部位胶囊 → M-new 肌群分区模型的 canonical 肌群 ID（react-body-highlighter 的 MuscleType key）。 */
private val HxPartMuscles: Map<String, List<String>> = mapOf(
    "胸" to listOf("CHEST"),
    "背" to listOf("TRAPEZIUS", "UPPER_BACK", "LOWER_BACK"),
    "腿" to listOf("QUADRICEPS", "HAMSTRING", "GLUTEAL", "CALVES", "LEFT_SOLEUS", "RIGHT_SOLEUS", "ABDUCTOR", "ABDUCTORS"),
    "肩" to listOf("FRONT_DELTOIDS", "BACK_DELTOIDS"),
    "手臂" to listOf("BICEPS", "TRICEPS", "FOREARM")
)
private val HxPartTitles: Map<String, String> = mapOf(
    "胸" to "胸大肌 · 双侧",
    "背" to "斜方肌 · 背阔肌 · 竖脊肌",
    "腿" to "股四头 · 腘绳肌 · 臀 · 小腿",
    "肩" to "三角肌 · 前束/后束",
    "手臂" to "肱二头 · 肱三头 · 前臂"
)
/** 部位级「今日相关动作」关键词提示（启发式：按动作名匹配，不代表实测肌电激活）。 */
private val HxPartKeywords: Map<String, List<String>> = mapOf(
    "胸" to listOf("卧推", "推胸", "飞鸟", "俯卧撑", "夹胸", "哑铃推", "臂屈伸"),
    "背" to listOf("引体", "划船", "下拉", "硬拉", "背"),
    "腿" to listOf("深蹲", "腿举", "弓步", "蹲", "腿弯举", "提踵", "腿"),
    "肩" to listOf("推举", "平举", "飞鸟", "肩"),
    "手臂" to listOf("弯举", "臂屈伸", "三头", "二头", "臂", "下压")
)
/** 单个肌群被点选时的相关动作关键词（同样只是启发式匹配）。 */
private val HxGroupKeywords: Map<String, List<String>> = mapOf(
    "CHEST" to listOf("卧推", "推胸", "飞鸟", "俯卧撑", "夹胸", "哑铃推"),
    "TRICEPS" to listOf("臂屈伸", "三头", "下压", "窄距"),
    "BICEPS" to listOf("弯举", "二头"),
    "FOREARM" to listOf("腕", "握", "前臂"),
    "FRONT_DELTOIDS" to listOf("推举", "平举", "卧推", "肩"),
    "BACK_DELTOIDS" to listOf("飞鸟", "划船", "面拉", "肩"),
    "TRAPEZIUS" to listOf("耸肩", "划船", "硬拉"),
    "UPPER_BACK" to listOf("引体", "划船", "下拉", "背"),
    "LOWER_BACK" to listOf("硬拉", "挺身", "背起", "深蹲"),
    "ABS" to listOf("卷腹", "平板", "仰卧", "腹"),
    "OBLIQUES" to listOf("侧屈", "转体", "腹"),
    "QUADRICEPS" to listOf("深蹲", "腿举", "弓步", "蹲", "腿屈伸"),
    "HAMSTRING" to listOf("腿弯举", "腘", "硬拉"),
    "GLUTEAL" to listOf("臀", "臀桥", "硬拉"),
    "CALVES" to listOf("提踵", "小腿"),
    "LEFT_SOLEUS" to listOf("提踵", "小腿"),
    "RIGHT_SOLEUS" to listOf("提踵", "小腿"),
    "ABDUCTOR" to listOf("内收", "夹腿"),
    "ABDUCTORS" to listOf("外展", "臀"),
    "NECK" to listOf("颈", "耸肩"),
    "HEAD" to listOf("颈", "拉伸"),
    "KNEES" to listOf("蹲", "腿")
)

/**
 * M-new · 目标肌肉示意假人（用户选定）：开源 react-body-highlighter 肌群分区多边形模型。
 * viewBox 100×200 → 82dp×164dp；前视 13 组 / 后视 14 组，共用 33+33 个多边形。
 * 绘制：底灰 p.mz、选中肌群玫红 p.hit、缝线 p.card；点按：射线法命中多边形回调其 canonical 肌群 ID。
 */
@Composable
private fun HxMuscleFigure(p: HxDPal, polys: List<HxMusclePoly>, active: List<String>, onPick: (String) -> Unit, modifier: Modifier = Modifier) {
    Canvas(
        modifier.size(width = 82.dp, height = 164.dp).pointerInput(polys) {
            detectTapGestures { off ->
                val vx = off.x / size.width * 100f
                val vy = off.y / size.height * 200f
                val hit = polys.lastOrNull { HxMuscleData.hit(it, vx, vy) }
                if (hit != null) onPick(hit.group)
            }
        }
    ) {
        val sx = size.width / 100f
        val sy = size.height / 200f
        val seam = Stroke(width = 0.3.dp.toPx(), join = androidx.compose.ui.graphics.StrokeJoin.Round)
        polys.forEach { poly ->
            val pts = poly.pts
            val path = Path()
            path.moveTo(pts[0] * sx, pts[1] * sy)
            var i = 2
            while (i < pts.size) {
                path.lineTo(pts[i] * sx, pts[i + 1] * sy)
                i += 2
            }
            path.close()
            drawPath(path, if (poly.group in active) p.hit else p.mz)
            drawPath(path, p.card, style = seam)
        }
    }
}

/** 训练页（A380 对齐稿 v4 版式 + S3 图标 + M-new 肌群分区假人）：部位胶囊联动肌群高亮 + 今日动作行（点行打卡/撤销）+ 肌肉区域示意。 */
@Composable
fun HxTrainTab(demo: HxTrainDemo? = null) {
    val dark = LocalAppDark.current
    val p = hxPal(dark)
    val cs = MaterialTheme.colorScheme
    val ctx = androidx.compose.ui.platform.LocalContext.current
    val scope = rememberCoroutineScope()
    val c = remember { com.example.butler.presentation.health.WorkoutPlanController(ctx, scope) }
    var partIdx by remember { mutableStateOf(0) }
    var picked by remember { mutableStateOf<String?>(null) }
    val scheduled = if (demo != null) emptyList() else c.plans.mapNotNull { plan -> c.normalized(plan)?.takeIf { c.scheduled(it) } }
    val headNote = demo?.headNote ?: if (scheduled.isEmpty()) "今日 · 无计划日动作" else "今日 · " + scheduled.joinToString(" · ") { it.name.ifBlank { "未命名计划" } }
    val rows: List<HxTrainRowUi> = demo?.rows ?: scheduled.map { clean ->
        val stat = clean.weightKg?.takeIf { it > 0.0 }?.let { hxTrim(it) + "kg × " + clean.reps + " × " + clean.sets } ?: ("× " + clean.reps + " × " + clean.sets)
        val sub = clean.note.ifBlank { if (clean.type == com.example.butler.health.WorkoutType.WEIGHTED) "负重训练" else "徒手训练" }
        val done = c.completed(clean.id)
        HxTrainRowUi(clean.name.ifBlank { "未命名计划" }, sub, stat, if (done) "✓ 已完成" else "待开始", if (done) 0 else 2)
    }
    val names = rows.map { it.name }
    val active: List<String> = picked?.let { listOf(it) } ?: HxPartMuscles[HxParts[partIdx]] ?: emptyList()
    val pk = picked
    val kws = if (pk != null) HxGroupKeywords[pk] ?: emptyList() else HxPartKeywords[HxParts[partIdx]] ?: emptyList()
    val related = names.filter { n -> kws.any { n.contains(it) } }
    val title = if (pk != null) HxMuscleData.nameOf(pk) + " · 已选中" else HxPartTitles[HxParts[partIdx]] ?: HxParts[partIdx]
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(18.dp))
            HxDHeader(p, "力量训练", headNote)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                HxParts.forEachIndexed { i, part -> HxChip(p, part, partIdx == i) { partIdx = i; picked = null } }
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(horizontal = 14.dp, vertical = 12.dp)) {
                Text("今日动作", color = p.faint, fontSize = 11.sp, letterSpacing = 1.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(bottom = 2.dp))
                if (rows.isEmpty()) Text("今天没有训练计划", color = p.sub, fontSize = 12.5.sp, modifier = Modifier.padding(vertical = 8.dp))
                rows.forEachIndexed { i, r ->
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 9.dp)
                            .then(if (demo == null) Modifier.clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { scheduled.getOrNull(i)?.let { c.toggleComplete(it) } } else Modifier),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(r.name, color = p.txt2, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold)
                            Spacer(Modifier.height(2.dp))
                            Text(r.sub, color = p.sub, fontSize = 12.sp)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(r.stat, color = p.txt, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                            Spacer(Modifier.height(2.dp))
                            Text(r.status, color = when (r.tone) { 0 -> p.green; 1 -> p.amber; 2 -> p.faint; else -> p.sub }, fontSize = 11.sp)
                        }
                    }
                    if (i < rows.lastIndex) Box(Modifier.fillMaxWidth().height(1.dp).background(p.rowLine))
                }
            }
            Spacer(Modifier.height(12.dp))
            Column(Modifier.fillMaxWidth().hxCard(p).padding(14.dp)) {
                Text("目标肌群", color = p.faint, fontSize = 11.sp, letterSpacing = 1.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(bottom = 6.dp))
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        HxMuscleFigure(p, HxMuscleData.anterior, active, { picked = it })
                        Text("前视", color = p.sub, fontSize = 12.5.sp, modifier = Modifier.padding(top = 4.dp))
                    }
                    Spacer(Modifier.width(14.dp))
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        HxMuscleFigure(p, HxMuscleData.posterior, active, { picked = it })
                        Text("后视", color = p.sub, fontSize = 12.5.sp, modifier = Modifier.padding(top = 4.dp))
                    }
                    Spacer(Modifier.width(14.dp))
                    Column(Modifier.weight(1f)) {
                        Text(title, color = p.txt2, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.height(3.dp))
                        Text(
                            if (rows.isEmpty()) "今日没有计划动作"
                            else if (related.isEmpty()) "今日没有相关动作"
                            else "今日相关：" + related.joinToString(" · "),
                            color = if (related.isEmpty()) p.sub else p.amber, fontSize = 12.5.sp
                        )
                    }
                }
            }
            Spacer(Modifier.height(96.dp))
        }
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
    onOpenCategory: (String) -> Unit = {},
    onOpenGold: () -> Unit = {},
    onOpenAutoBook: () -> Unit = {},
    onCheckUpdate: () -> Unit = {},
    onOpenCredentials: () -> Unit = {},
    onOpenGesture: () -> Unit = {}
) {
    var showMore by remember { mutableStateOf(false) }
    androidx.compose.runtime.CompositionLocalProvider(LocalHxTopReserve provides 140.dp) {
    Box(Modifier.fillMaxSize()) {
        HxNavShell(hoistedPagerState = hoistedPagerState) { tab ->
            when (tab) {
                HxTab.DIET -> HxDietTab(
                    onManage = { onOpenCategory("补剂打卡") },
                    onRecord = { onOpenCategory("摄入总账") }
                )
                HxTab.BODY -> HxBodyTab()
                HxTab.TREND -> HxBodyTrendTab()
                HxTab.TRAIN -> HxTrainTab()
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
            HxTopChip(HxIcons.theme, "切换日间/夜间") { onToggleTheme() }
            HxTopChip(HxIcons.settings, "本机设置") { onOpenSettings() }
            HxTopChip(HxIcons.more, "更多功能") { showMore = true }
        }
        if (showMore) {
            HxMorePage(
                onClose = { showMore = false },
                onOpenResults = { showMore = false; onOpenResults() },
                onOpenGold = { showMore = false; onOpenGold() },
                onOpenAutoBook = { showMore = false; onOpenAutoBook() },
                onCheckUpdate = { showMore = false; onCheckUpdate() },
                onOpenCredentials = { showMore = false; onOpenCredentials() },
                onOpenGesture = { showMore = false; onOpenGesture() },
                onOpenCategory = { route -> showMore = false; onOpenCategory(route) }
            )
        }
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
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(HxIcons.tasks, contentDescription = null, tint = cs.onSurface, modifier = Modifier.size(24.dp))
                Spacer(Modifier.width(8.dp))
                Text("定时任务", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            }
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
                        Icon(HxIcons.bell, contentDescription = "最新提醒", tint = cs.secondary, modifier = Modifier.size(19.dp))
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
                Icon(HxIcons.bell, contentDescription = null, tint = cs.onSurfaceVariant, modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(5.dp))
                Text("本地提醒", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                Box(Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                    .pressScale(onClick = onAddLocal).padding(horizontal = 8.dp)) {
                    Icon(HxIcons.add, contentDescription = "新建本地提醒", tint = cs.secondary, modifier = Modifier.size(21.dp))
                }
            }
            Spacer(Modifier.height(6.dp))
            if (localTasks.isEmpty()) {
                Text("还没有本地提醒", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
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
                Icon(HxIcons.cloud, contentDescription = null, tint = cs.onSurfaceVariant, modifier = Modifier.size(14.dp))
                Spacer(Modifier.width(5.dp))
                Text("云端任务", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                TextButton(onClick = onOpenNotices) {
                    Text("执行动态 ›", style = MaterialTheme.typography.labelMedium, color = cs.primary)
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
                    // A380 修复：云端卡片点按进入编辑（与本地卡一致），不再误跳天气页；列表本身即管理入口。
                    Box(Modifier.pressScale(onClick = { onEditCloud(t) })) { CloudTaskCard(t, onEditCloud, onDeleteCloud) }
                }
            }
            Spacer(Modifier.height(10.dp))
            TextButton(onClick = onAddCloud) {
                Icon(HxIcons.add, contentDescription = null, tint = cs.primary, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(4.dp))
                Text("新建云端任务", color = cs.primary)
            }
            Spacer(Modifier.height(80.dp))
        }
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
            FloatingActionButton(
                onClick = onAddLocal, modifier = Modifier.padding(20.dp),
                containerColor = cs.primary, contentColor = cs.onPrimary
            ) { Icon(HxIcons.add, contentDescription = "新建本地提醒", tint = cs.onPrimary, modifier = Modifier.size(26.dp)) }
        }
    }
}

/** 更多功能（扁平直连）：每个入口只保留一个真实目标，不再经过大类二级页；行内不显示解释小字。 */
@Composable
internal fun HxMorePage(
    onClose: () -> Unit,
    onOpenResults: () -> Unit,
    onOpenGold: () -> Unit,
    onOpenAutoBook: () -> Unit,
    onCheckUpdate: () -> Unit,
    onOpenCredentials: () -> Unit,
    onOpenGesture: () -> Unit,
    onOpenCategory: (String) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    Box(Modifier.fillMaxSize().background(cs.background)) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                HxTopChip(HxIcons.back, "返回") { onClose() }
                Spacer(Modifier.width(12.dp))
                Text("更多功能", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            }
            Spacer(Modifier.height(16.dp))
            HxLinkRow(HxIcons.etf, "数据报告", onOpenResults)
            HxLinkRow(HxIcons.finance, "黄金行情", onOpenGold)
            HxLinkRow(HxIcons.edit, "自动记账设置", onOpenAutoBook)
            Spacer(Modifier.height(10.dp))
            HxLinkRow(HxIcons.tasks, "摄入总账", { onOpenCategory("摄入总账") })
            HxLinkRow(HxIcons.diet, "饮食资料库", { onOpenCategory("饮食资料库") })
            HxLinkRow(HxIcons.receipt, "补剂打卡", { onOpenCategory("补剂打卡") })
            HxLinkRow(HxIcons.train, "训练计划", { onOpenCategory("训练计划") })
            Spacer(Modifier.height(10.dp))
            HxLinkRow(HxIcons.add, "检查更新", onCheckUpdate)
            HxLinkRow(HxIcons.cloud, "云端写入凭据", onOpenCredentials)
            HxLinkRow(HxIcons.settings, "手势投送", onOpenGesture)
            Spacer(Modifier.height(90.dp))
        }
    }
}

@Composable
private fun HxLinkRow(icon: ImageVector, title: String, onClick: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    HxGlassCard(
        Modifier.fillMaxWidth().padding(bottom = 8.dp).heightIn(min = 52.dp)
            .pressScale(onClick = onClick)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(36.dp).clip(RoundedCornerShape(10.dp)).background(cs.primaryContainer),
                contentAlignment = Alignment.Center) {
                Icon(icon, contentDescription = null, tint = cs.onPrimaryContainer, modifier = Modifier.size(20.dp))
            }
            Spacer(Modifier.width(12.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, color = cs.onSurface, modifier = Modifier.weight(1f))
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

/** 右上角玻璃小圆钮（S3 Iconoir 细线图标：主题切换 / 本机设置 / 更多功能；更多页也用作返回）。 */
@Composable
internal fun HxTopChip(icon: ImageVector, desc: String, onClick: () -> Unit) {
    val dark = LocalAppDark.current
    val tint = if (dark) Color(0xFFEEF2F4) else Color(0xFF2E363B)
    // 贴主题：深色为暗色玻璃渐变圆钮（与 S3 候选画廊一致），浅色为磨砂白；不引入任何彩色表情。
    val fill = if (dark) Brush.verticalGradient(listOf(Color(0xD1282E33), Color(0xD1161A1D)))
               else Brush.verticalGradient(listOf(Color(0xFFFFFFFF), Color(0xFFFFFFFF)))
    Box(
        Modifier.size(40.dp).clip(CircleShape)
            .background(fill)
            .border(1.dp, if (dark) Color(0x29FFFFFF) else Color(0x1A000000), CircleShape)
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { onClick() },
        contentAlignment = Alignment.Center
    ) { Icon(icon, contentDescription = desc, tint = tint, modifier = Modifier.size(22.dp)) }
}
