package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoBookOcrImageEnhanceTest {
    private fun gray(v: Int): Int = (0xFF shl 24) or (v shl 16) or (v shl 8) or v

    /** 90% 背景 + 10% 淡/亮字，模拟整屏 UI 的文字面积远小于底色。 */
    private fun screen(bg: Int, ink: Int, inkCount: Int = 100): IntArray =
        IntArray(1000) { if (it < inkCount) gray(ink) else gray(bg) }

    @Test
    fun normalLightPagePassesThroughUntouched() {
        val px = screen(250, 20)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertFalse(plan.invert)
        assertFalse(plan.stretch)
        assertFalse(plan.active)
        assertNull("浅底正常对比不做无意义转换，仍喂原彩色截图", AutoBookOcrImageEnhance.prepare(px, 100, 10))
    }

    @Test
    fun darkPageIsInvertedToDarkTextOnBrightBackgroundAndContrastStretched() {
        val px = screen(20, 240)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertTrue(plan.invert)
        assertTrue(plan.stretch)
        assertEquals(15, plan.low)
        assertEquals(235, plan.high)
        val prep = AutoBookOcrImageEnhance.prepare(px, 100, 10)
        assertNotNull(prep)
        val enhanced = prep!!
        assertEquals(100, enhanced.width)
        assertEquals(10, enhanced.height)
        // 原白字变深字、原深底变浅底，保留灰阶抗锯齿而不做硬二值阈值。
        assertEquals(gray(0), enhanced.pixels[0])
        assertEquals(gray(255), enhanced.pixels[500])
        // 中间灰阶线性拉伸，不是只留纯黑白两档。
        val mid = plan.apply(130)
        assertTrue("中间调应保留灰阶，实际=$mid", mid in 1..254)
    }

    @Test
    fun weakContrastGrayTextOnLightBackgroundIsStretched() {
        val px = screen(250, 170)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertFalse(plan.invert)
        assertTrue("淡灰字最暗5%仍>150，应增强", plan.stretch)
        val prep = AutoBookOcrImageEnhance.prepare(px, 100, 10)!!
        assertEquals(gray(0), prep.pixels[0])
        assertEquals(gray(255), prep.pixels[500])
    }

    @Test
    fun darkModeLowContrastTextStillStretchesAfterInversion() {
        val px = screen(25, 90)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertTrue(plan.invert)
        assertTrue(plan.stretch)
        val prep = AutoBookOcrImageEnhance.prepare(px, 100, 10)!!
        assertEquals(gray(0), prep.pixels[0])
        assertEquals(gray(255), prep.pixels[500])
        val mid = plan.apply(60)
        assertTrue("暗底弱对比反色拉伸后中间调仍为灰阶，实际=$mid", mid in 1..254)
    }

    @Test
    fun sparseDarkTextOnNormalLightPageNeverTriggersStretch() {
        // 3% 正常黑字：旧p5误落在亮背景上；新门控以全图最暗像素判定，正常浅底绝不改写。
        val px = screen(250, 20, inkCount = 30)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertFalse(plan.invert)
        assertFalse(plan.stretch)
        assertNull(AutoBookOcrImageEnhance.prepare(px, 100, 10))
    }

    @Test
    fun sparseWeakContrastGrayStillStretchesUsingTrueDarkest() {
        val px = screen(250, 170, inkCount = 10)
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertTrue(plan.stretch)
        assertEquals(170, plan.low)
        assertEquals(250, plan.high)
        val prep = AutoBookOcrImageEnhance.prepare(px, 100, 10)!!
        assertEquals(gray(0), prep.pixels[0])
        assertEquals(gray(255), prep.pixels[500])
    }

    @Test
    fun mixedDarkImageAndLightTextPanelIsNeverWholeScreenInverted() {
        val px = IntArray(1000) { i ->
            when {
                i < 630 -> gray(20)       // 大幅深色商品图
                i < 660 -> gray(20)       // 浅底区域里的正常深色字
                else -> gray(250)         // 浅色文字面板/大面积底
            }
        }
        val plan = AutoBookOcrImageEnhance.plan(px)
        assertFalse("仅66%暗像素，不足85%整屏暗色门槛", plan.invert)
        assertFalse("含正常深色字，不属于全图弱对比", plan.stretch)
        assertNull(AutoBookOcrImageEnhance.prepare(px, 100, 10))
    }

    @Test
    fun translucentInputIsRefusedInsteadOfInventingOpaqueBackground() {
        val px = IntArray(1000) { i -> if (i < 100) gray(240) else (0x7F shl 24) or (20 shl 16) or (20 shl 8) or 20 }
        assertNull("非不透明像素不能按RGB猜底色后强制涂不透明", AutoBookOcrImageEnhance.prepare(px, 100, 10))
    }

    @Test
    fun luminanceUsesPerceptualWeightsAndBadInputIsHonestNoOp() {
        assertEquals(0, AutoBookOcrImageEnhance.luma(0xFF000000.toInt()))
        assertEquals(255, AutoBookOcrImageEnhance.luma(0xFFFFFFFF.toInt()))
        // 权重和 256，右移 8 位；按实际整数近似断言，不拿浮点 0.299 期望冒充整数输出。
        assertEquals(76, AutoBookOcrImageEnhance.luma(0xFFFF0000.toInt()))
        assertEquals(149, AutoBookOcrImageEnhance.luma(0xFF00FF00.toInt()))
        assertEquals(28, AutoBookOcrImageEnhance.luma(0xFF0000FF.toInt()))
        assertNull(AutoBookOcrImageEnhance.prepare(IntArray(0), 0, 0))
        assertNull(AutoBookOcrImageEnhance.prepare(IntArray(9), 100, 10))
        assertEquals(AutoBookOcrImageEnhance.NO_OP, AutoBookOcrImageEnhance.plan(IntArray(0)))
    }
}
