package com.example.butler.gesture

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

class GestureProtocolTest {
    private fun landmarks(tipY: Float): List<Pair<Float, Float>> {
        val pts = MutableList(21) { 0.5f to 0.6f }
        pts[0] = 0.5f to 0.90f // wrist
        val mcpX = floatArrayOf(0.35f, 0.45f, 0.55f, 0.65f)
        val tipX = floatArrayOf(0.33f, 0.45f, 0.55f, 0.67f)
        for (i in 0..3) {
            pts[intArrayOf(5, 9, 13, 17)[i]] = mcpX[i] to 0.65f
            pts[intArrayOf(8, 12, 16, 20)[i]] = tipX[i] to tipY
        }
        return pts
    }

    @Test
    fun classifyFistOpenAndAmbiguous() {
        assertEquals(Gesture.FIST, GestureRule.classify(landmarks(0.72f)))
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(landmarks(0.20f)))
        assertEquals(Gesture.NONE, GestureRule.classify(landmarks(0.61f)))
        assertEquals(Gesture.NONE, GestureRule.classify(emptyList()))
    }

    @Test
    fun holdCooldownAndLatch() {
        val sm = GestureStateMachine()
        for (t in 0L..300L step 100L) assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 400L))
        // 持续握拳 + 冷却期内不得重复触发
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 1900L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 2000L))
        // 张手 400ms 触发投送
        for (t in 2100L..2400L step 100L) sm.onFrame(Gesture.OPEN_PALM, t)
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 2500L))
    }

    @Test
    fun twentyConsecutiveCyclesProduceExactlyTwentyEvents() {
        val sm = GestureStateMachine()
        var t = 0L
        var captures = 0
        var sends = 0
        repeat(20) {
            for (k in 0..3) {
                assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
                t += 100L
            }
            assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, t))
            captures++
            t += 1600L
            sm.onFrame(Gesture.NONE, t) // 松手解锁
            t += 100L
            for (k in 0..3) {
                assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, t))
                t += 100L
            }
            assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, t))
            sends++
            t += 1600L
            sm.onFrame(Gesture.NONE, t)
            t += 100L
        }
        assertEquals(20, captures)
        assertEquals(20, sends)
    }

    @Test
    fun ratiosAndDebugStateExposeDiagnostics() {
        val rs = GestureRule.ratios(landmarks(0.20f))
        assertEquals(4, rs.size)
        assertTrue(rs.all { it > GestureRule.OPEN_MIN_RATIO })
        val sm = GestureStateMachine()
        sm.onFrame(Gesture.FIST, 1000L)
        val s = sm.debugState(1300L)
        assertTrue(s.contains("candidate=FIST"))
        assertTrue(s.contains("holdMs=300"))
        assertTrue(s.contains("latched=false"))
    }

    @Test
    fun frameIsBigEndianLengthPrefixPlusPng() {
        val png = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x01, 0x02)
        val frame = GrabDropProtocol.frame(png)
        assertEquals(4 + png.size, frame.size)
        assertEquals(png.size, ByteBuffer.wrap(frame).order(ByteOrder.BIG_ENDIAN).int)
        assertEquals(png[0], frame[4])
    }

    @Test
    fun grabDropMessagesMatchContract() {
        val ready = GrabDropProtocol.screenshotReadyJson("A1B2C3D4", "Note 11T", 43210, 12345, 1766622000L)
        assertTrue(ready.contains("\"type\":\"SCREENSHOT_READY\""))
        assertTrue(ready.contains("\"sender_id\":\"A1B2C3D4\""))
        assertTrue(ready.contains("\"tcp_port\":43210"))
        assertTrue(ready.contains("\"file_size\":12345"))
        val release = GrabDropProtocol.screenshotReleaseJson("A1B2C3D4", 1766622001L)
        assertTrue(release.contains("\"type\":\"SCREENSHOT_RELEASE\""))
        assertFalse(release.contains("SCREENSHOT_READY"))
        val hb = GrabDropProtocol.heartbeatJson("A1B2C3D4", "Note 11T", 43210, 1766622003L)
        assertTrue(hb.contains("\"type\":\"HEARTBEAT\""))
    }
}
