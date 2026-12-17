package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.dp
import com.example.butler.DarkColors
import com.example.butler.LocalAppDark
import com.example.butler.data.GoldMarket
import com.example.butler.data.GoldMarket.Bar
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

// A188 真预览：直接调用生产绘制函数 drawCandles，注入确定性 K 线数据，
// 验证时间轴 + MA/BOLL 指标由真实代码渲染（与实机同一份代码）。
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class GoldChartSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val shots = "../../docs/design/screenshots/"

    private fun fakeBars(): List<Bar> {
        var price = 3800.0
        return (0..59).map { i ->
            val delta = kotlin.math.sin(i * 0.4) * 18 + (if (i % 7 == 0) 22 else -6)
            val open = price
            val close = price + delta
            val high = maxOf(open, close) + 8
            val low = minOf(open, close) - 8
            price = close
            // 连续 60 小时：从 12-08 00:00 起每根 +1h，反映真机 1h 周期的刻度间距。
            val epoch = 1765142400L + i * 3600L // 2026-12-08 00:00 北京时间
            val fmt = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.CHINA)
                .apply { timeZone = java.util.TimeZone.getTimeZone("Asia/Shanghai") }
            Bar(
                time = fmt.format(java.util.Date(epoch * 1000L)),
                epochSec = epoch,
                open = open, high = high, low = low, close = close,
                volume = 200.0 + (i % 11) * 40 // 模拟期货真实量级，验证副图柱渲染
            )
        }
    }

    @Composable
    private fun ChartCanvas(
        period: GoldMarket.Period, indicator: GoldIndicator,
        selected: Int? = null, crosshairY: Float = Float.NaN
    ) {
        val bars = fakeBars()
        val dark = LocalAppDark.current
        val up = if (dark) GoldTokens.UpDark else GoldTokens.UpLight
        val down = if (dark) GoldTokens.DownDark else androidx.compose.ui.graphics.Color(0xFF1F9D6B)
        val grid = if (dark) GoldTokens.GridDark else GoldTokens.GridLight
        val text = MaterialTheme.colorScheme.onSurfaceVariant
        val lines = listOf(
            GoldMaLine(5, true, 0), GoldMaLine(10, true, 1), GoldMaLine(20, true, 2),
            GoldMaLine(160, true, 3), GoldMaLine(50, true, 4)
        )
        androidx.compose.foundation.Canvas(
            Modifier.fillMaxWidth().height(320.dp).background(MaterialTheme.colorScheme.background)
        ) {
            drawCandles(this, bars, up, down, grid, text, bars.last().close, up,
                period, indicator, lines, bars, 0,
                selectedBarIndex = selected, crosshairYPx = crosshairY)
        }
    }

    @Test
    fun goldChartTimeAxisMa_renderedFromRealCode() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                        ChartCanvas(GoldMarket.Period.H1, GoldIndicator.MA)
                    }
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}GoldChart_timeAxis_MA.png")
    }

    @Test
    fun goldChartBoll_renderedFromRealCode() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                        ChartCanvas(GoldMarket.Period.DAY, GoldIndicator.BOLL)
                    }
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}GoldChart_boll.png")
    }

    @Test
    fun priceRangeAtInitialZoomMatchesVisibleHighLow() {
        val (minP, maxP) = boundedGoldPriceRange(3690.0, 3640.0, GoldZoomLimits.MinPriceZoom)
        assertTrue(kotlin.math.abs(minP - 3640.0) < 0.0001)
        assertTrue(kotlin.math.abs(maxP - 3690.0) < 0.0001)
    }

    @Test
    fun priceRangeNeverDriftsFarBeyondVisibleHighLow() {
        val rawHigh = 3690.0
        val rawLow = 3640.0
        val (minP, maxP) = boundedGoldPriceRange(rawHigh, rawLow, 8f)
        val allowedPadding = (rawHigh - rawLow) * GoldZoomLimits.MaxPaddingRatio
        assertTrue("上限不得高于最高价 + 20% 原始波幅", maxP <= rawHigh + allowedPadding + 0.0001)
        assertTrue("下限不得低于最低价 - 20% 原始波幅", minP >= rawLow - allowedPadding - 0.0001)
        assertTrue("总区间不得超过 1.4 倍原始波幅", maxP - minP <= (rawHigh - rawLow) * 1.4 + 0.0001)
    }

    @Test
    fun axisScaleCoeffFollowsTradingViewDirectionAndBuffer() {
        val startY = 120f
        val height = 400
        val down = goldAxisScaleCoeff(startY, 220f, height)
        val up = goldAxisScaleCoeff(startY, 20f, height)
        assertTrue("向下拖应扩大区间", down > 1f)
        assertTrue("向上拖应缩小区间", up < 1f)
        assertTrue("极端拖拽仍保留 TradingView 0.1 下限", goldAxisScaleCoeff(startY, 10_000f, height) >= 0.1f)
    }

    @Test
    fun magnetPriceSnapsToNearestOhlc() {
        // 价格区间 3640..3690，高 400px；手指 y=4 → 手指价=3689.5，最近的是最高价 3690。
        val bar = Bar("2026-12-11 10:00", 0L, 3680.0, 3690.0, 3675.0, 3682.0, 100.0)
        val snapped = goldMagnetPrice(4f, 400f, 3640.0, 50.0, bar)
        assertTrue("磁吸应吸附到最接近手指价的最高价 3690，实得 $snapped", snapped == 3690.0)
        // 手指 y=396 → 手指价≈3640.5，最近的是四价里最低的 3675。
        val snappedLow = goldMagnetPrice(396f, 400f, 3640.0, 50.0, bar)
        assertTrue("低位磁吸应落在四价之一的最低价 3675，实得 $snappedLow", snappedLow == 3675.0)
        // 手指 y=40 → 手指价=3685，最近的是收盘 3682（距离 3，比最高价 3690 的 5 更近）。
        val snappedClose = goldMagnetPrice(40f, 400f, 3640.0, 50.0, bar)
        assertTrue("中间价磁吸应吸附到最近的收盘 3682，实得 $snappedClose", snappedClose == 3682.0)
    }

    @Test
    fun anchorZoomKeepsFingerBarAtSameScreenX() {
        // 200 根、chartW=600。缩放前可见 60 根(cw=10)，双指中心 x=300 → 锚点局部索引 30。
        // 假设 oldStart=100，则锚点全局 K 线 = 130。
        val oldN = 60
        val newN = 120
        val oldStart = 100
        val chartW = 600f
        val centroidX = 300f
        val pan = goldAnchorPan(200, oldN, newN, oldStart, centroidX, chartW)
        val cwNew = chartW / newN
        val newStart = 200 - pan.toInt() - newN
        // 锚点全局 130 在新可见区的位置应仍≈centroidX
        val anchorScreenX = (130 - newStart) * cwNew
        assertTrue("锚点 K 线应停在双指中心 300px 附近，实得 $anchorScreenX",
            kotlin.math.abs(anchorScreenX - centroidX) <= cwNew)
    }

    @Test
    fun anchorPanStaysInLegalRange() {
        val pan = goldAnchorPan(40, 60, 12, 0, 5000f, 600f)
        assertTrue("pan 不得为负", pan >= 0f)
        assertTrue("pan 不得超过 总数-可见", pan <= (40 - 12).toFloat())
    }

    // A212 审稿预览：注入选中 K 线，展示放大后的 OHLC 浮层（标签小/数字大）+ 现价标签避让成交量。
    @Test
    fun goldChartCrosshairTooltip_renderedFromRealCode() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                        ChartCanvas(GoldMarket.Period.H1, GoldIndicator.MA,
                            selected = 40, crosshairY = 150f)
                    }
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}GoldChart_crosshair_tooltip.png")
    }
}
