package com.example.butler.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.LocalAppDark
import com.example.butler.data.GoldMarket
import com.example.butler.data.GoldMarket.Bar
import com.example.butler.data.Preferences
import kotlin.math.max
import kotlin.math.abs
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

// 黄金行情设计令牌：红涨绿跌（中国习惯），跟随 C 冷银深浅主题。
internal object GoldTokens {
    val UpDark = Color(0xFFE5484D)
    val UpLight = Color(0xFFD93038)
    val DownDark = Color(0xFF2FB89A)
    val GridDark = Color(0xFF2A3136)
    val GridLight = Color(0xFFDDE2E4)
    val ActionSp = 18.sp
    val MaPalette = listOf(
        Color(0xFFE0A83C), Color(0xFF2FB89A), Color(0xFF5B9BD5),
        Color(0xFFAAB4BB), Color(0xFFD27B87), Color(0xFF7FB069)
    )
}

// A188：一条 MA 的参数（周期 1-999 / 开关 / 颜色序号）。
data class GoldMaLine(val period: Int, val enabled: Boolean, val colorIndex: Int)

private fun defaultMaLines(): List<GoldMaLine> = listOf(
    GoldMaLine(5, true, 0), GoldMaLine(10, true, 1), GoldMaLine(20, true, 2),
    GoldMaLine(160, true, 3), GoldMaLine(50, true, 4)
)

// 序列化 "周期:开关:色号,..."；本地偏好保存，解析失败回默认。
private fun encodeMaLines(lines: List<GoldMaLine>): String =
    lines.joinToString(",") { "${it.period}:${if (it.enabled) 1 else 0}:${it.colorIndex}" }

private fun decodeMaLines(spec: String): List<GoldMaLine> {
    if (spec.isBlank()) return defaultMaLines()
    val parsed = spec.split(",").mapNotNull { part ->
        val f = part.split(":")
        if (f.size != 3) null else runCatching {
            val p = f[0].toInt().coerceIn(1, 999)
            GoldMaLine(p, f[1] == "1", f[2].toInt().coerceIn(0, GoldTokens.MaPalette.lastIndex))
        }.getOrNull()
    }
    return if (parsed.size == 5) parsed else defaultMaLines()
}

// A199：价格轴缩放边界。价格区间最多围绕可见区最高/最低价各留 20% 原始波幅，
// 防止继续下拉把 K 线压成一条线（用户截图日线 48 美元波幅被放到上万）。
internal object GoldZoomLimits {
    const val InitialVisible = 60f
    const val MinPriceZoom = 1f
    const val MaxPriceZoom = 1.4f
    const val MaxPaddingRatio = 0.20
}

/** A210：按住超过此时长后锁定「跟手扫过 K 线」模式，横滑不再转为平移（保留 A202 长按能力）。 */
internal const val A210_HOLD_MS = 300L
// A216：最新 K 线与右侧边缘之间允许的最大留白（根）。双击右侧纵轴 pan 归零贴紧。
internal const val GOLD_RIGHT_BLANK_MAX = 12

/** 以可见区高低点为边界计算价格区间；zoom 再大也不超过有限留白。 */
internal fun boundedGoldPriceRange(rawHigh: Double, rawLow: Double, priceZoom: Float): Pair<Double, Double> {
    val high = if (rawHigh.isFinite()) rawHigh else 0.0
    val low = if (rawLow.isFinite()) rawLow else high
    val top = maxOf(high, low)
    val bottom = minOf(high, low)
    val rawSpan = (top - bottom).coerceAtLeast(0.01)
    val scale = priceZoom.coerceIn(GoldZoomLimits.MinPriceZoom, GoldZoomLimits.MaxPriceZoom)
    // 上下各 MaxPaddingRatio 原始波幅：显示区间最多 1 + 2×padding 倍。
    val maxSpan = rawSpan * (1.0 + 2.0 * GoldZoomLimits.MaxPaddingRatio)
    val shownSpan = minOf(rawSpan * scale, maxSpan)
    val center = (top + bottom) / 2.0
    return (center - shownSpan / 2.0) to (center + shownSpan / 2.0)
}

// A199：移植 TradingView Lightweight Charts 价格轴原生缩放算法（src/model/price-scale.ts）。
// 起点/当前点都换算成"自底部向上"坐标，加 20% 高度缓冲防边缘过敏；
// 缩放锚点是快照区间中心，不是逐帧累加，避免长拖漂移。
internal fun goldAxisScaleCoeff(startY: Float, currentY: Float, height: Int): Float {
    val h = height.toFloat()
    val buffer = (height - 1f) * 0.20f
    val startFromBottom = (h - startY.coerceIn(0f, h)).coerceAtLeast(0f)
    val currentFromBottom = (h - currentY.coerceIn(0f, h)).coerceAtLeast(0f)
    return ((startFromBottom + buffer) / (currentFromBottom + buffer)).coerceAtLeast(0.1f)
}

// A213：对齐 TradingView 移动端 Cross 实线——深底近白、浅底深灰，高对比易跟踪。
// 主题由 grid 亮度反推（不改 drawCandles 签名，避免波及调用点与守卫）；淡网格=深色主题。
internal fun goldCrosshairColor(grid: Color): Color {
    val lum = grid.red * 0.299f + grid.green * 0.587f + grid.blue * 0.114f
    return if (lum < 0.5f) Color(0xFFF2F5F4) else Color(0xFF37413F)
}

// A204：TradingView Magnet Mode——十字光标横线吸附到该根 K 线最接近手指价的 OHLC 位。
// 手指 y 先按价格轴映射成价格，再在 开/高/低/收 里取最近者；返回价格供 yOf 使用。
internal fun goldMagnetPrice(fingerY: Float, priceH: Float, minP: Double, span: Double, bar: Bar): Double {
    val fingerPrice = minP + ((priceH - fingerY.coerceIn(0f, priceH)) / priceH) * span
    return listOf(bar.open, bar.high, bar.low, bar.close).minByOrNull { abs(it - fingerPrice) } ?: bar.close
}

// A204：双指缩放锚点——保持双指中心下的那根 K 线在缩放前后停在同一屏幕 x。
// 缩放前锚点全局索引 = start + centroidX/cwOld；缩放后目标 start' = anchor - centroidX/cwNew，
// 再反推 pan' = bars.size - start' - newN，钳到合法区间。
internal fun goldAnchorPan(
    barsSize: Int, oldN: Int, newN: Int, oldStart: Int, centroidX: Float, chartW: Float
): Float {
    val total = barsSize.coerceAtLeast(newN)
    val cwOld = chartW / oldN.coerceAtLeast(1)
    val cwNew = chartW / newN.coerceAtLeast(1)
    val anchorGlobal = oldStart + (centroidX / cwOld)
    val targetStart = (anchorGlobal - centroidX / cwNew).toInt().coerceIn(0, total - newN)
    return (total - targetStart - newN).toFloat().coerceIn(0f, (total - newN).toFloat().coerceAtLeast(0f))
}

// 无涟漪点击 Modifier（普通函数，避免扩展接收者触发重复定义守卫）。
@Composable
private fun noRipple(onClick: () -> Unit): Modifier = Modifier.clickable(
    interactionSource = remember { MutableInteractionSource() }, indication = null,
    onClick = onClick
)

// 现货黄金实时行情独立页。
// 约束：不复用结果页 5 页 Pager（A186 教训），独立 showGold 状态，零回归面；
// 实时价 1 秒轮询、末根 K 线随价跳动；K 线切周期拉取、30 秒补拉；
// 红涨绿跌；任何失败只降级不崩溃（P0）。A188：时间轴 + MA/BOLL + 可配置均线。
@Composable
fun GoldScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val dark = LocalAppDark.current
    val bg = MaterialTheme.colorScheme.background
    val surface = MaterialTheme.colorScheme.surface
    val ink = MaterialTheme.colorScheme.onBackground
    val sub = MaterialTheme.colorScheme.onSurfaceVariant
    val up = if (dark) GoldTokens.UpDark else GoldTokens.UpLight
    val down = if (dark) GoldTokens.DownDark else Color(0xFF1F9D6B)
    val grid = if (dark) GoldTokens.GridDark else GoldTokens.GridLight

    var period by remember { mutableStateOf(GoldMarket.Period.H1) }
    var quote by remember { mutableStateOf<GoldMarket.Quote?>(null) }
    var bars by remember { mutableStateOf<List<Bar>?>(null) }
    // A205：网络兜底是否已尝试完成。失败文案只在「K 线确实没数据且网络已试过」时显示，
    // 不再拿现价是否到达去推断 K 线状态（现价 1s 到、K 线慢 → 旧逻辑闪失败页）。
    var barsAttempted by remember { mutableStateOf(false) }
    var lastSync by remember { mutableStateOf("--:--:--") }
    var indicator by remember { mutableStateOf(GoldIndicator.MA) }
    var maLines by remember { mutableStateOf(decodeMaLines(Preferences.getGoldMaLines(ctx))) }
    var showMaSettings by remember { mutableStateOf(false) }

    // 实时价 1 秒轮询；离页自动取消。
    LaunchedEffect(Unit) {
        while (true) {
            val q = GoldMarket.fetchQuote()
            if (q != null) { quote = q; lastSync = clockNow() }
            kotlinx.coroutines.delay(1_000L)
        }
    }
    // A205：K 线加载分两阶段——①首帧同步读本地缓存/种子（毫秒级）立即出图，
    // 杜绝进入页面「现价先到、K 线未到」时闪现的失败页；②后台拉网络兜底，回来自动覆盖。
    LaunchedEffect(period) {
        // 切周期先清空上一周期数据，避免旧 K 线在新周期短暂残留；本地快读随即毫秒级补上。
        bars = null; barsAttempted = false
        val fast = GoldMarket.fetchBarsLocalFast(period, ctx)
        if (!fast.bars.isNullOrEmpty()) {
            bars = fast.bars
        }
        while (true) {
            val r = GoldMarket.fetchBarsWithFallback(period, ctx)
            bars = r.bars
            barsAttempted = true
            kotlinx.coroutines.delay(30_000L)
        }
    }

    val change = quote?.change ?: 0.0
    val pct = quote?.changePct ?: 0.0
    val tone = if (change >= 0.0) up else down

    Box(Modifier.fillMaxSize().background(bg)) {
        Column(Modifier.fillMaxSize().systemBarsPadding().padding(horizontal = 16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text(
                    "‹ 返回", color = sub,
                    fontSize = GoldTokens.ActionSp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.padding(vertical = 12.dp).then(noRipple(onBack))
                )
                Spacer(Modifier.weight(1f))
                Text("现货黄金 XAU/USD", color = ink, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.weight(1f))
                Text(" ", fontSize = GoldTokens.ActionSp)
            }

            Column(Modifier.fillMaxWidth().padding(top = 8.dp)) {
                Text("伦敦金 · 美元/盎司", color = sub, fontSize = 12.sp)
                Row(verticalAlignment = Alignment.Bottom, modifier = Modifier.padding(top = 2.dp)) {
                    Text(
                        quote?.price?.let { String.format(Locale.US, "%.2f", it) } ?: "--.--",
                        color = if (quote == null) sub else tone,
                        fontSize = 40.sp, fontWeight = FontWeight.Bold
                    )
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.padding(bottom = 6.dp)) {
                        Text(
                            (if (change >= 0) "+" else "") + String.format(Locale.US, "%.2f", change),
                            color = tone, fontSize = 15.sp, fontWeight = FontWeight.SemiBold
                        )
                        Text(
                            (if (pct >= 0) "+" else "") + String.format(Locale.US, "%.2f", pct) + "%",
                            color = tone, fontSize = 15.sp, fontWeight = FontWeight.SemiBold
                        )
                    }
                }
                Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                    val q = quote
                    listOf("今开" to q?.open, "最高" to q?.high, "最低" to q?.low, "昨收" to q?.prevClose)
                        .forEach { (k, v) ->
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(k, color = sub, fontSize = 11.sp)
                                Text(
                                    v?.let { String.format(Locale.US, "%.2f", it) } ?: "--",
                                    color = ink, fontSize = 13.sp, fontWeight = FontWeight.Medium
                                )
                            }
                        }
                }
                Text(
                    "数据时刻 ${quote?.timeText ?: "--:--:--"} · ${quote?.source ?: "连接中"} · 本机刷新 $lastSync",
                    color = sub, fontSize = 11.sp, modifier = Modifier.padding(top = 6.dp)
                )
            }

            Spacer(Modifier.height(12.dp))

            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                GoldMarket.Period.entries.forEach { p ->
                    val sel = p == period
                    Box(
                        Modifier.weight(1f)
                            .background(
                                if (sel) MaterialTheme.colorScheme.secondary.copy(alpha = 0.18f) else surface,
                                RoundedCornerShape(6.dp)
                            )
                            .then(noRipple { period = p })
                            .padding(vertical = 8.dp), contentAlignment = Alignment.Center
                    ) {
                        Text(
                            p.label, fontSize = 12.sp,
                            color = if (sel) MaterialTheme.colorScheme.onSurface else sub,
                            fontWeight = if (sel) FontWeight.Bold else FontWeight.Normal
                        )
                    }
                }
            }

            Spacer(Modifier.height(8.dp))

            // 指标切换 + 数值行 + 设置入口。
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                GoldIndicator.entries.forEach { ind ->
                    val sel = ind == indicator
                    Text(
                        ind.label, fontSize = 13.sp,
                        color = if (sel) MaterialTheme.colorScheme.onSurface else sub,
                        fontWeight = if (sel) FontWeight.Bold else FontWeight.Normal,
                        modifier = Modifier.padding(end = 12.dp).then(noRipple { indicator = ind })
                    )
                }
                Text(
                    "设置", color = sub, fontSize = 11.sp,
                    modifier = Modifier.padding(start = 4.dp).then(noRipple { showMaSettings = true })
                )
            }
            val live = liveBars(bars, quote?.price)
            Text(
                indicatorValues(live, indicator, maLines),
                fontSize = 11.sp, maxLines = 1,
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)
            )

            Box(Modifier.fillMaxWidth().weight(1f)) {
                if (live.isNullOrEmpty()) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text(
                            // A205：K 线没数据 ≠ 加载失败。本地快读未命中且网络兜底还在跑时，
                            // 一律显示"行情连接中"，绝不拿现价是否到达推断 K 线状态（闪帧根因）。
                            if (!barsAttempted) "行情连接中…"
                            else if (period.need合成) "小时线数据源暂不可用\n请切换日线，或稍后重试（现价仍实时）"
                            else "K 线加载失败，请重试",
                            color = sub, fontSize = 13.sp, textAlign = TextAlign.Center
                        )
                    }
                } else {
                    // A206：key(period) 让六周期各自独立持有 visible/pan/十字光标/缩放状态。
                    // 切周期时残留上一周期的 pan/visible/crosshairMode 会超出新周期合法区间，
                    // 造成「H4 光标消失、日/周/月跟手异常」——加 key 后每周期统一从初始值开始。
                    androidx.compose.runtime.key(period) {
                        GoldCandleChart(live, up, down, grid, sub, quote?.price, tone, period, indicator, maLines)
                    }
                }
            }

        }

        if (showMaSettings) {
            MaSettingsPanel(
                lines = maLines, ink = ink, sub = sub, surface = surface, grid = grid,
                onClose = { showMaSettings = false },
                onSave = { updated ->
                    maLines = updated
                    Preferences.setGoldMaLines(ctx, encodeMaLines(updated))
                    showMaSettings = false
                }
            )
        }
    }
}

internal enum class GoldIndicator(val label: String) { MA("MA"), BOLL("BOLL") }

// 指标数值行：金十样式——每条均线名称+点位用各自颜色直接标注；BOLL 上/中/下轨同理。
private fun indicatorValues(
    bars: List<Bar>?, indicator: GoldIndicator, lines: List<GoldMaLine>
): AnnotatedString = buildAnnotatedString {
    if (bars.isNullOrEmpty()) { append("--"); return@buildAnnotatedString }
    val closes = bars.map { it.close }
    if (indicator == GoldIndicator.MA) {
        val active = lines.filter { it.enabled && it.period <= closes.size }
        if (active.isEmpty()) { append("--"); return@buildAnnotatedString }
        active.forEachIndexed { idx, line ->
            val v = GoldMarket.ma(closes, line.period).lastOrNull()
            val txt = "MA${line.period} ${v?.let { String.format(Locale.US, "%.2f", it) } ?: "--"}"
            withStyle(SpanStyle(color = GoldTokens.MaPalette[line.colorIndex], fontWeight = FontWeight.Bold)) {
                append(txt)
            }
            if (idx < active.lastIndex) append("  ")
        }
    } else {
        val b = GoldMarket.boll(closes)
        fun fmt(v: Double?) = v?.let { String.format(Locale.US, "%.2f", it) } ?: "--"
        val triples = listOf(
            "BOLL U ${fmt(b.up.lastOrNull())}" to Color(0xFFD27B87),
            "M ${fmt(b.mid.lastOrNull())}" to Color(0xFFE0A83C),
            "L ${fmt(b.low.lastOrNull())}" to Color(0xFF5B9BD5)
        )
        triples.forEachIndexed { idx, (txt, color) ->
            withStyle(SpanStyle(color = color, fontWeight = FontWeight.Bold)) { append(txt) }
            if (idx < triples.lastIndex) append("  ")
        }
    }
}

// MA 设置面板：周期 1-999、开关、颜色循环，重置 + 保存本地。
@Composable
private fun MaSettingsPanel(
    lines: List<GoldMaLine>, ink: Color, sub: Color, surface: Color, grid: Color,
    onClose: () -> Unit, onSave: (List<GoldMaLine>) -> Unit
) {
    var draft by remember { mutableStateOf(lines) }
    Box(
        Modifier.fillMaxSize().background(Color(0x99000000)).clickable(enabled = true) { }
            .padding(horizontal = 24.dp, vertical = 80.dp),
        contentAlignment = Alignment.Center
    ) {
        Column(
            Modifier.fillMaxWidth().background(surface, RoundedCornerShape(12.dp))
                .border(1.dp, grid, RoundedCornerShape(12.dp)).padding(16.dp)
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("MA 均线设置", color = ink, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.weight(1f))
                Text("重置", color = sub, fontSize = 12.sp, modifier = Modifier.then(noRipple {
                    draft = defaultMaLines()
                }))
                Spacer(Modifier.width(12.dp))
                Text("关闭", color = sub, fontSize = 12.sp, modifier = Modifier.then(noRipple(onClose)))
            }
            Text("均线参数设置 · 范围 1–999", color = sub, fontSize = 11.sp, modifier = Modifier.padding(top = 4.dp))
            LazyColumn(Modifier.fillMaxWidth().weight(1f, fill = false).padding(top = 8.dp)) {
                items(draft.size) { idx ->
                    val line = draft[idx]
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 7.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            "MA${idx + 1} ${if (line.enabled) "启用" else "关闭"}",
                            color = if (line.enabled) ink else sub, fontSize = 12.sp,
                            modifier = Modifier.width(72.dp).then(noRipple {
                                draft = draft.toMutableList().also { it[idx] = line.copy(enabled = !line.enabled) }
                            })
                        )
                        Spacer(Modifier.width(8.dp))
                        Text("−", color = sub, fontSize = 18.sp, modifier = Modifier.then(noRipple {
                            draft = draft.toMutableList().also {
                                it[idx] = line.copy(period = (line.period - 1).coerceIn(1, 999))
                            }
                        }))
                        Text(
                            "${line.period}", color = ink, fontSize = 14.sp,
                            modifier = Modifier.width(48.dp), textAlign = TextAlign.Center
                        )
                        Text("+", color = sub, fontSize = 18.sp, modifier = Modifier.then(noRipple {
                            draft = draft.toMutableList().also {
                                it[idx] = line.copy(period = (line.period + 1).coerceIn(1, 999))
                            }
                        }))
                        Spacer(Modifier.weight(1f))
                        Box(
                            Modifier.size(22.dp).background(
                                GoldTokens.MaPalette[line.colorIndex], RoundedCornerShape(50)
                            ).then(noRipple {
                                val next = (line.colorIndex + 1) % GoldTokens.MaPalette.size
                                draft = draft.toMutableList().also { it[idx] = line.copy(colorIndex = next) }
                            })
                        )
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
            Box(
                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.secondary, RoundedCornerShape(8.dp))
                    .then(noRipple { onSave(draft) }).padding(vertical = 12.dp),
                contentAlignment = Alignment.Center
            ) { Text("确定", color = MaterialTheme.colorScheme.onSurface, fontSize = 14.sp) }
        }
    }
}

/** 实时价覆盖末根 K 线实现秒级跳动。 */
private fun liveBars(bars: List<Bar>?, price: Double?): List<Bar>? {
    if (bars == null) return null
    if (price == null || bars.isEmpty()) return bars
    return bars.dropLast(1) + bars.last().let {
        it.copy(close = price, high = max(it.high, price), low = minOf(it.low, price))
    }
}

private fun clockNow(): String = SimpleDateFormat("HH:mm:ss", Locale.US)
    .apply { timeZone = TimeZone.getTimeZone("Asia/Shanghai") }.format(Date())

/** 蜡烛图 + 成交量副图 + 底部时间轴：双指缩放根数、横向拖动看历史、当前价虚线。 */
@Composable
private fun GoldCandleChart(
    bars: List<Bar>, up: Color, down: Color, grid: Color,
    text: Color, current: Double?, tone: Color, period: GoldMarket.Period,
    indicator: GoldIndicator, maLines: List<GoldMaLine>
) {
    var visible by remember { mutableFloatStateOf(GoldZoomLimits.InitialVisible) }
    var pan by remember { mutableFloatStateOf(0f) }
    // A196/A199：右侧价格轴纵向缩放倍数。1=自动，越大区间越宽、K线越矮；
    // A199 上限收窄为 1.4，并由 boundedGoldPriceRange 限制在可见高低点附近。
    var priceZoom by remember { mutableFloatStateOf(GoldZoomLimits.MinPriceZoom) }
    // A199：拖拽快照（TradingView 原生做法），NaN 表示未在拖拽中。
    var axisDragStartY by remember { mutableFloatStateOf(Float.NaN) }
    var axisDragStartZoom by remember { mutableFloatStateOf(GoldZoomLimits.MinPriceZoom) }
    var axisDragTotalY by remember { mutableFloatStateOf(0f) }
    // A200：十字光标选中的 K 线索引（TradingView 浮动 OHLC 提示的移动端形态）。
    var selectedBarIndex by remember { mutableStateOf<Int?>(null) }
    // A204：手指在图表上的原始 y（px），供 Magnet Mode 把横线吸附到最近 OHLC 位。
    var crosshairYPx by remember { mutableFloatStateOf(Float.NaN) }
    // A202：测量模式生命周期对齐 TradingView v30 long-press floating tooltip——
    // 只有「长按」激活；激活期间单指滑动光标跟手、图表不平移；「松手」立即退出回到平移。
    // 关键：横滑（短按拖动）永远判为平移，不进入测量模式，杜绝横滑与光标跟手冲突。
    var crosshairMode by remember { mutableStateOf(false) }
    // A210：横滑转平移的位移阈值，在 @Composable 上下文算好，供 pointerInput lambda 读取。
    val crosshairSlopPx = with(androidx.compose.ui.platform.LocalDensity.current) { 10.dp.toPx() }
    // A196 闪退修复：bars 可能不足 12 根（新浪源年线聚合后仅 1~6 根）。
    // coerceIn(min, max) 在 min>max 时抛 IllegalArgumentException（组合期无 try-catch → 闪退），
    // 故先把区间钳到合法（min<=max）再 clamp，杜绝年线路径崩溃。
    val minVis = minOf(12, bars.size).coerceAtLeast(1)
    // A201：不再硬卡 160 根，上限放到全部根数——双指/纵轴缩小可一直看到全部 K 线。
    // 下限仍钳到合法区间，年线少根数路径不回归 A196 闪退。
    val maxVis = bars.size.coerceAtLeast(minVis)
    val n = visible.toInt().coerceIn(minVis, maxVis)
    // A216：pan>0 往历史看；pan<0 = 最新 K 线被拉离右边缘（右侧留白）。
    // 留白量 = -pan，钳到 [0, min(上限, n-1)]，保证至少 1 根真实 K 线。
    // logicalEnd 是含留白的逻辑右边界；realEnd 钳到真实末尾；slice 只取真实 K 线。
    val rightBlank = (-pan).toInt().coerceIn(0, minOf(GOLD_RIGHT_BLANK_MAX, n - 1).coerceAtLeast(0))
    val logicalEnd = bars.size - pan.toInt()
    val realEnd = logicalEnd.coerceAtMost(bars.size).coerceAtLeast(1)
    val start = (logicalEnd - n).coerceAtLeast(0).coerceAtMost(realEnd - 1)
    val slice = bars.subList(start, realEnd)

    Column(Modifier.fillMaxSize()) {
        Box(Modifier.fillMaxWidth().weight(1f)) {
            Canvas(Modifier.fillMaxSize()
                // A206：手势 key 用稳定 Unit，禁止用 bars.size——data 每 30s 刷新若根数变化
                // 会重建 pointerInput、中断正在进行的长按/拖动，导致某些周期光标时有时无。
                // 回调内 bars.size 仍是重组时的最新值，改 key 不影响计算，只消除重建中断。
                .pointerInput(Unit) {
                    // A203：跟手逻辑不再挂在这里。detectTapGestures 的 onLongPress 触发时会
                    // consume 事件，令 detectTransformGestures 判定 canceled 提前退出——
                    // 这正是「长按后横滑光标定格」的根因。跟手已迁到下方
                    // PointerEventPass.Initial 通道，在事件被消费之前读原始指针位置。
                    detectTransformGestures { centroid, panDelta, zoom, _ ->
                        val curMinVis = minOf(12, bars.size).coerceAtLeast(1)
                        val curMaxVis = bars.size.coerceAtLeast(curMinVis)
                        val isZoom = zoom > 1.01f || zoom < 0.99f
                        val chartW = (size.width - 52).toFloat().coerceAtLeast(1f)
                        if (isZoom) {
                            // A204：以双指中心为锚缩放，锚点 K 线在缩放前后停在同一屏幕 x。
                            val oldN = visible.toInt().coerceIn(curMinVis, curMaxVis)
                            val oldEnd = (bars.size - pan.toInt()).coerceIn(oldN, bars.size)
                            val oldStart = oldEnd - oldN
                            visible = (visible / zoom).coerceIn(curMinVis.toFloat(), curMaxVis.toFloat())
                            val newN = visible.toInt().coerceIn(curMinVis, curMaxVis)
                            pan = goldAnchorPan(bars.size, oldN, newN, oldStart, centroid.x, chartW)
                        } else {
                            val curN = visible.toInt().coerceIn(curMinVis, curMaxVis)
                            val curBarsPx = chartW / curN
                            // 测量模式下单指滑动不平移图表，光标才能真正跟手扫过每根 K 线；
                            // 导航模式单指拖动仍平移看历史。
                            if (!crosshairMode) {
                                // A216：pan 下限放宽到 -GOLD_RIGHT_BLANK_MAX——负值表示最新 K 线
                                // 被拉离右边缘（右侧留白），可像 TradingView 一样把最新 K 线拖到中间观察。
                                pan = (pan + panDelta.x / curBarsPx).coerceIn(
                                    -GOLD_RIGHT_BLANK_MAX.toFloat(), (bars.size - curN).toFloat())
                            }
                        }
                    }
                }
                // A210：旧的 detectTapGestures(onTap/onLongPress) 入口已删除——它的 onTap 在抬手时
                // 会重设 crosshairMode、与「按下即跟手」新逻辑打架（横滑转平移后被 onTap 重新干扰）。
                // 现在光标入口唯一，全部由下方 Initial pass 手势统一管理。
                // A210（用户拍板「按下即跟手」，TradingView 同款）：按下瞬间即显示光标并跟手，
                // 彻底消除 A200~A203 长按判定导致的「偶发不跟手」(手指按下微动就触发不了长按)。
                // 三种意图靠位移/时长区分，互不冲突：
                //  ① 按下即跟手：down 时立刻选中该根 K 线并显示 OHLC 浮层 → 光标必现，不再偶发；
                //  ② 横滑平移：横向位移超阈值(10dp)且未长按 → 退出跟手，交回 detectTransformGestures 平移（A202 语义保留）；
                //  ③ 长按扫过：按住超过 A210_HOLD_MS 后锁定跟手 → 手指横扫可逐根看 OHLC（A202 长按能力保留）。
                // 多指缩放一律退出跟手，避免双指中心点把光标带偏。本 pass 只读不 consume，与其它手势解耦。
                .pointerInput(Unit) {
                    // A210：阈值在 pointerInput 外算好传入——LocalDensity.current 是 @Composable，
                    // 不能在 pointerInput 的普通 lambda 内调用（编译期报错）。
                    val slopPx = crosshairSlopPx
                    awaitEachGesture {
                        val downEvent = awaitFirstDown(requireUnconsumed = false)
                        val startX = downEvent.position.x
                        val downAt = android.os.SystemClock.uptimeMillis()
                        // ① 按下即选中 + 跟手，光标必现。
                        crosshairMode = true
                        fun locate(x: Float, y: Float) {
                            val curMinVis = minOf(12, bars.size).coerceAtLeast(1)
                            val curMaxVis = bars.size.coerceAtLeast(curMinVis)
                            val curN = visible.toInt().coerceIn(curMinVis, curMaxVis)
                            val chartW = (size.width - 52).toFloat().coerceAtLeast(1f)
                            // A216：与绘制层同口径——右侧留白也占槽位，x 落在留白区时夹到最后一根真实 K 线。
                            val curRightBlank = (-pan).toInt().coerceIn(
                                0, minOf(GOLD_RIGHT_BLANK_MAX, curN - 1).coerceAtLeast(0))
                            val curSliceSize = curN - curRightBlank
                            val slot = (x / (chartW / curN)).toInt().coerceIn(0, curN - 1)
                            val localIdx = slot.coerceAtMost((curSliceSize - 1).coerceAtLeast(0))
                            val curLogicalEnd = bars.size - pan.toInt()
                            val curRealEnd = curLogicalEnd.coerceAtMost(bars.size).coerceAtLeast(1)
                            val curStart = (curLogicalEnd - curN).coerceAtLeast(0)
                                .coerceAtMost(curRealEnd - 1)
                            selectedBarIndex = curStart + localIdx
                            crosshairYPx = y
                        }
                        locate(downEvent.position.x, downEvent.position.y)
                        var locked = false // 长按锁定跟手后，横滑不再转平移
                        do {
                            val event = awaitPointerEvent(PointerEventPass.Initial)
                            val touches = event.changes.filter { it.pressed }
                            if (touches.size == 1) {
                                val p = touches[0].position
                                if (!locked && android.os.SystemClock.uptimeMillis() - downAt >= A210_HOLD_MS) {
                                    locked = true // ③ 长按锁定
                                }
                                if (!locked && kotlin.math.abs(p.x - startX) > slopPx) {
                                    // ② 横滑超阈值 → 转平移，退出跟手（A202 横滑语义）
                                    if (crosshairMode) {
                                        crosshairMode = false
                                        selectedBarIndex = null
                                    }
                                }
                                if (crosshairMode) locate(p.x, p.y)
                            } else if (touches.size > 1) {
                                crosshairMode = false // 多指缩放退出跟手
                                locked = true
                            }
                        } while (event.changes.any { it.pressed })
                        crosshairMode = false // 松手退出（TradingView tooltip 结束）
                    }
                }) {
                drawCandles(this, slice, up, down, grid, text, current, tone, period,
                    indicator, maLines, bars, start, priceZoom, selectedBarIndex, crosshairYPx,
                    rightBlank)
            }
            // A196：价格轴独立纵向缩放手势，与画布主手势物理分区、互不干扰。
            // 向下拖(dy>0) → priceZoom↑ → 价格区间变宽 + K线变矮 + 刻度变密（"缩小"）。
            // 覆盖层仅占右侧价格标签区，不遮挡 K 线区域的左右拖动与双指缩放。
            Box(
                Modifier.align(Alignment.CenterEnd).fillMaxHeight().width(52.dp)
                    // A199：双击纵轴恢复 autoScale（等价于 TradingView axisDoubleClickReset），
                    // 保留当前横向位置，不跳到别的时间段。
                    // A216：同时把横向 pan 归零——用户双击右侧纵轴即还原「最新 K 线贴紧右边缘」。
                    .pointerInput(Unit) {
                        detectTapGestures(onDoubleTap = {
                            priceZoom = GoldZoomLimits.MinPriceZoom
                            visible = GoldZoomLimits.InitialVisible
                            pan = 0f
                            crosshairMode = false
                            selectedBarIndex = null
                            axisDragStartY = Float.NaN
                            axisDragTotalY = 0f
                            axisDragStartZoom = GoldZoomLimits.MinPriceZoom
                        })
                    }
                    .pointerInput(Unit) {
                        detectDragGestures(
                            onDragStart = {
                                axisDragStartY = Float.NaN
                                axisDragTotalY = 0f
                            },
                            onDragEnd = {
                                axisDragStartY = Float.NaN
                                axisDragTotalY = 0f
                            },
                            onDragCancel = {
                                axisDragStartY = Float.NaN
                                axisDragTotalY = 0f
                            }
                        ) { change, dragAmount ->
                            change.consume()
                            // A199：复用 TradingView 价格轴原生算法——
                            // ① 拖拽开始时快照 zoom；② 用 start/current + 20% 高度缓冲算比例；
                            // ③ 围绕快照区间中心缩放，不逐帧累加。向下拖 dy>0 = 区间变宽 + K线变矮。
                            // A216（用户拍板）：纵轴只缩放价格区间，不再联动横向可见根数——横轴保持不动。
                            if (axisDragStartY.isNaN()) {
                                axisDragStartY = change.position.y - dragAmount.y
                                axisDragStartZoom = priceZoom
                            }
                            axisDragTotalY += dragAmount.y
                            val scaleCoeff = goldAxisScaleCoeff(
                                axisDragStartY, axisDragStartY + axisDragTotalY, size.height
                            )
                            priceZoom = (axisDragStartZoom * scaleCoeff).coerceIn(
                                GoldZoomLimits.MinPriceZoom, GoldZoomLimits.MaxPriceZoom
                            )
                            // A216：已删除纵轴拖拽对横向可见根数的联动（横轴保持不动）。
                        }
                    }
            )
            // A200：时间轴双击复位（TradingView axisDoubleClickReset.time），
            // 只占底部时间标签条，不与主图左右拖动、纵轴拖拽冲突。
            Box(
                Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(22.dp)
                    .pointerInput(Unit) {
                        detectTapGestures(onDoubleTap = {
                            pan = 0f
                            visible = GoldZoomLimits.InitialVisible
                            priceZoom = GoldZoomLimits.MinPriceZoom
                            crosshairMode = false
                            selectedBarIndex = null
                            axisDragStartY = Float.NaN
                            axisDragTotalY = 0f
                        })
                    }
            )
        }
    }
}

/** 蜡烛 + 指标线 + 成交量 + 时间轴；普通函数接收 DrawScope，规避顶层扩展重复定义。 */
internal fun drawCandles(
    scope: DrawScope, bars: List<Bar>, up: Color, down: Color, grid: Color,
    text: Color, current: Double?, tone: Color, period: GoldMarket.Period,
    indicator: GoldIndicator, maLines: List<GoldMaLine>, allBars: List<Bar>, start: Int,
    priceZoom: Float = 1f, selectedBarIndex: Int? = null, crosshairYPx: Float = Float.NaN,
    rightBlank: Int = 0
) {
    if (bars.isEmpty()) return
    with(scope) {
        val axisH = 22f
        val volTitleH = 16f
        val priceH = (size.height - axisH - volTitleH) * 0.74f
        val volH = (size.height - axisH - volTitleH) * 0.26f
        val volTitleTop = priceH
        val volTop = priceH + volTitleH
        val rawMax = bars.maxOf { it.high }
        val rawMin = bars.minOf { it.low }
        // A196/A199：价格轴纵向缩放。以可见区高低点中点为轴心扩展显示区间；
        // A199：最多只留原始波幅 20% 的上下边距，priceZoom 再大也不会让 K 线压成一条线。
        val (minP, maxP) = boundedGoldPriceRange(rawMax, rawMin, priceZoom)
        val span = (maxP - minP).coerceAtLeast(0.01)
        fun yOf(p: Double) = priceH - ((p - minP) / span).toFloat() * priceH

        val chartW = size.width - 52f
        for (i in 0..4) {
            val y = priceH * i / 4f
            drawLine(grid, Offset(0f, y), Offset(chartW, y), strokeWidth = 1f)
        }
        // A216：总槽位 = 真实 K 线 + 右侧留白。K 线画在左侧槽，右侧空出 rightBlank 槽，
        // 最新 K 线因此被拉离右边缘；rightBlank=0 时等价于原 chartW/bars.size（快照不变）。
        val cw = chartW / (bars.size + rightBlank).coerceAtLeast(1)
        val bodyW = (cw * 0.62f).coerceAtLeast(1f)
        val maxVol = bars.maxOf { it.volume }
        val hasVolume = maxVol > 0.0
        // 成交量副图分隔线 + 标题 + 量源（COMEX 期货真实量代理，现货 OTC 无统一成交量）。
        drawLine(grid, Offset(0f, priceH), Offset(chartW, priceH), strokeWidth = 1f)
        drawTextCompat(this, "成交量", 0f, volTitleTop + 13f, text, leftEdge = true, size = 17f)
        val maxVolLabel = if (hasVolume) fmtVol(maxVol) else "量源暂不可用"
        drawTextCompat(this, maxVolLabel, chartW, volTitleTop + 13f, text, leftEdge = false, size = 17f)
        bars.forEachIndexed { i, b ->
            val cx = i * cw + cw / 2f
            val color = if (b.close >= b.open) up else down
            if (hasVolume && b.volume > 0.0) {
                val vh = (b.volume / maxVol * volH).toFloat().coerceAtLeast(2f)
                // A213：对齐 TradingView「降低成交量视觉重量」——副图柱 55%→40% 透明度。
                drawRect(color.copy(alpha = 0.40f), Offset(cx - bodyW / 2f, volTop + volH - vh), Size(bodyW, vh))
            }
            // A213：影线比实体淡一档（TradingView 成熟做法），突出实体、弱化干扰。
            drawLine(color.copy(alpha = 0.65f), Offset(cx, yOf(b.high)), Offset(cx, yOf(b.low)), strokeWidth = 1f)
            val top = yOf(max(b.open, b.close))
            val bottom = yOf(minOf(b.open, b.close))
            drawRect(color, Offset(cx - bodyW / 2f, top), Size(bodyW, (bottom - top).coerceAtLeast(1.5f)))
        }

        // 主图指标线：用全量序列计算再裁到可视区，保证长周期均线不失真。
        val closes = allBars.map { it.close }
        fun drawLineOf(values: List<Double?>, color: Color) {
            var prev: Offset? = null
            for (i in values.indices) {
                val v = values[i]
                if (v == null || i < start || i >= start + bars.size) { prev = null; continue }
                val point = Offset((i - start) * cw + cw / 2f, yOf(v))
                if (prev != null) drawLine(color, prev, point, strokeWidth = 1.4f)
                prev = point
            }
        }
        if (indicator == GoldIndicator.MA) {
            maLines.filter { it.enabled && it.period <= closes.size }.forEach { line ->
                drawLineOf(GoldMarket.ma(closes, line.period), GoldTokens.MaPalette[line.colorIndex])
            }
        } else {
            val b = GoldMarket.boll(closes)
            drawLineOf(b.up, Color(0xFFD27B87))
            drawLineOf(b.mid, Color(0xFFE0A83C))
            drawLineOf(b.low, Color(0xFF5B9BD5))
        }

        if (current != null && current in minP..maxP) {
            val y = yOf(current)
            drawLine(tone.copy(alpha = 0.7f), Offset(0f, y), Offset(chartW, y), strokeWidth = 1f)
        }
        for (i in 0..4) {
            val p = maxP - span * i / 4.0
            drawTextCompat(this, String.format(Locale.US, "%.0f", p), chartW + 4f, priceH * i / 4f - 6f, text)
        }
        // TradingView 式现价标签：色块贴在纵轴上，数字压在色块里，远距离也能一眼看到。
        // A212：原 clamp 上界 priceH-8f 让标签底边越过 priceH 侵入成交量标题带，
        // 压住右侧「量源暂不可用」。改为整块上移到现价线上方，底边留 13f 余量。
        current?.let {
            if (it in minP..maxP) {
                val y = yOf(it)
                val labelY = (y - 11f).coerceIn(11f, priceH - 24f)
                drawRoundRect(tone, Offset(chartW + 2f, labelY - 11f), Size(48f, 22f), CornerRadius(6f, 6f))
                drawTextCompat(this, String.format(Locale.US, "%.2f", it), chartW + 26f, labelY + 5f,
                    Color.White, true)
            }
        }

        // A200：TradingView 移动端 long-press floating tooltip 的轻量版——点按十字光标 + OHLC 浮层。
        selectedBarIndex?.let { absolute ->
            val local = absolute - start
            if (local in bars.indices) {
                val b = bars[local]
                val cx = local * cw + cw / 2f
                // A204：Magnet Mode——横线吸附到最接近手指价的 OHLC 位，而非固定收盘价。
                val magnetPrice = if (crosshairYPx.isFinite())
                    goldMagnetPrice(crosshairYPx, priceH, minP, span, b) else b.close
                val cy = yOf(magnetPrice)
                // A213：对齐 TradingView Cross 实线——深底近白/浅底深灰、alpha 0.9、线宽 1.3。
                val cross = goldCrosshairColor(grid).copy(alpha = 0.9f)
                drawLine(cross, Offset(0f, cy), Offset(chartW, cy), strokeWidth = 1.3f)
                drawLine(cross, Offset(cx, 0f), Offset(cx, volTop + volH), strokeWidth = 1.3f)
                drawTextCompat(this, String.format(Locale.US, "%.2f", magnetPrice), chartW + 4f,
                    cy - 6f, cross, true)
                // A216：H1/H4 光标时间只显示 HH:mm（用户：不用写哪年哪月哪日）；其它周期保留完整日期。
                val rawTime = if (period == GoldMarket.Period.H1 || period == GoldMarket.Period.H4)
                    GoldMarket.axisLabel(b.time, period)
                    else if (b.time.length >= 16) b.time.takeLast(16) else b.time
                drawTextCompat(this, rawTime, cx, size.height - axisH + 15f, cross,
                    size = 16f)
                // A216：用户澄清「涨跌去掉」= 只去掉「涨跌」两字，数值额/幅要保留（真实值、红涨绿跌）。
                val prevClose = if (absolute > 0 && absolute < allBars.size) allBars[absolute - 1].close else b.open
                val chg = b.close - prevClose
                val chgPct = if (prevClose != 0.0) chg / prevClose * 100.0 else 0.0
                val chgColor = if (chg >= 0) up else down
                val boxW = 228f
                val boxH = 116f
                val left = (cx - boxW / 2f).coerceIn(4f, (chartW - boxW - 4f).coerceAtLeast(4f))
                val top = (cy - boxH - 12f).coerceIn(4f, (priceH - boxH - 4f).coerceAtLeast(4f))
                drawRoundRect(Color(0xE61B2024), Offset(left, top), Size(boxW, boxH), CornerRadius(10f, 10f))
                val tip = Color(0xFFE6EBE9)
                // 小标签 + 大数字两段式：标签用弱化色，数字加粗放大并右对齐列起点。
                fun pair(label: String, value: String, x: Float, y: Float, valueColor: Color = tip) {
                    drawTextCompat(this, label, x, y, tip.copy(alpha = 0.72f), leftEdge = true, size = 14f)
                    drawTextCompat(this, value, x + 20f, y, valueColor, true, true, 20f)
                }
                pair("开", String.format(Locale.US, "%.2f", b.open), left + 12f, top + 26f)
                pair("高", String.format(Locale.US, "%.2f", b.high), left + 120f, top + 26f)
                pair("低", String.format(Locale.US, "%.2f", b.low), left + 12f, top + 52f)
                pair("收", String.format(Locale.US, "%.2f", b.close), left + 120f, top + 52f)
                pair("量", fmtVol(b.volume), left + 12f, top + 78f)
                // A216：涨跌数值行（去掉「涨跌」两字前缀，只留额/幅），红涨绿跌、加粗 18f。
                drawTextCompat(this, String.format(Locale.US, "%+.2f (%+.2f%%)", chg, chgPct),
                    left + 12f, top + 104f, chgColor, true, true, 18f)
            }
        }

        // 底部时间轴：可见区 6 等分刻度（A189 从 3 个加密），随拖动实时刷新。
        // 金十式紧凑标签：1h/4h 同一天只显示 HH:mm、跨天才带 MM-DD，保证 6 刻度不重叠。
        val axisY = size.height - axisH + 15f
        val wantTicks = 6
        val ticks = (0 until wantTicks).map { (it * (bars.size - 1)) / (wantTicks - 1) }.distinct()
        var prevRight = -1f // 上一个已绘制标签的右边界，做像素级防重叠
        ticks.forEachIndexed { idx, i ->
            val x = i * cw + cw / 2f
            drawLine(grid, Offset(x, volTop), Offset(x, volTop + volH), strokeWidth = 1f)
            val label = GoldMarket.axisLabel(bars[i].time, period)
            val leftEdge = idx == 0
            val rightEdge = idx == ticks.lastIndex
            val anchorX = if (rightEdge) (chartW - rightBlank * cw - 2f) else x
            val approxW = label.length * 10f
            val leftBound = if (leftEdge) anchorX else anchorX - approxW / 2f
            // 重叠则跳过该标签（网格线仍保留）；末刻度强制绘制并贴右边界。
            if (rightEdge || leftBound >= prevRight + 4f) {
                drawTextCompat(this, label, anchorX, axisY, text, false, leftEdge, size = 17f)
                prevRight = if (rightEdge) chartW else leftBound + approxW
            }
        }
    }
}

/** 成交量数值缩写：>1万显示 x.x万，否则整数。 */
private fun fmtVol(v: Double): String = if (v >= 10_000.0) String.format(Locale.US, "%.1f万", v / 10_000.0)
else String.format(Locale.US, "%.0f", v)

/** 原生 canvas 画文字，避免 Compose 文本测量开销。 */
private fun drawTextCompat(
    scope: DrawScope, s: String, x: Float, y: Float, color: Color,
    bold: Boolean = false, leftEdge: Boolean = false, size: Float = 20f
) {
    val paint = android.graphics.Paint().apply {
        this.color = color.toArgb()
        textSize = size
        isFakeBoldText = bold
        textAlign = if (leftEdge) android.graphics.Paint.Align.LEFT else android.graphics.Paint.Align.CENTER
    }
    scope.drawContext.canvas.nativeCanvas.drawText(s, x, max(y, 16f), paint)
}
