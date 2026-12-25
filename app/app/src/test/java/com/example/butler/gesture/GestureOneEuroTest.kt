package com.example.butler.gesture

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class GestureOneEuroTest {
    @Test
    fun staticSignalConvergesWithoutOscillation() {
        val f = OneEuroFilter()
        var y = f.filter(0.5f, 1f / 30f)
        repeat(40) { y = f.filter(0.5f, 1f / 30f) }
        assertEquals(0.5f, y, 0.01f)
    }

    @Test
    fun fastMotionHasLowerLagThanStaticSmoothing() {
        val fast = OneEuroFilter(minCutoff = 1.0f, beta = 0.05f)
        val slow = OneEuroFilter(minCutoff = 1.0f, beta = 0.0f)
        fast.filter(0.2f, 1f / 30f)
        slow.filter(0.2f, 1f / 30f)
        val yFast = fast.filter(0.8f, 1f / 30f)
        val ySlow = slow.filter(0.8f, 1f / 30f)
        assertTrue("fast=$yFast slow=$ySlow", yFast > ySlow)
    }

    @Test
    fun zeroOrNegativeDeltaTimeIsSafeAndResetClearsState() {
        val f = OneEuroFilter()
        assertEquals(0.3f, f.filter(0.3f, 0f), 1e-6f)
        assertFalse(f.filter(0.9f, -0.01f).isNaN())
        f.reset()
        assertEquals(0.7f, f.filter(0.7f, 1f / 30f), 1e-6f)
    }

    @Test
    fun landmarkFilterKeeps21PointsAndResetsOnHandLoss() {
        val lf = GestureLandmarkFilter()
        val pts = List(21) { 0.4f to 0.6f }
        repeat(10) { lf.filter(pts, 1000L + it * 33L) }
        val out = lf.filter(pts, 1400L)
        assertEquals(21, out.size)
        assertTrue(out.all { abs(it.first - 0.4f) < 0.05f && abs(it.second - 0.6f) < 0.05f })
        lf.reset()
        val fresh = lf.filter(List(21) { 0.8f to 0.2f }, 2000L)
        assertEquals(0.8f, fresh[0].first, 1e-6f)
        assertEquals(0.2f, fresh[0].second, 1e-6f)
    }

    @Test
    fun defaultFilterTracksFastGestureWithLowLag() {
        // v241 默认 minCutoff=4.0 beta=0.15（tau≈40ms），单帧 33ms 即可跟上快速动作
        val lf = GestureLandmarkFilter()
        val start = List(21) { 0.4f to 0.6f }
        val end = List(21) { 0.4f to 0.2f }
        lf.filter(start, 1000L)
        val out = lf.filter(end, 1033L)
        assertTrue("fast response y=${out[0].second}", out[0].second < 0.45f)
    }
}
