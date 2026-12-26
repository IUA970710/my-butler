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

    private fun arm(sm: GestureStateMachine, startMs: Long = -200L) {
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, startMs))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, startMs + 100L))
    }

    @Test
    fun holdCooldownAndLatch() {
        val sm = GestureStateMachine()
        arm(sm)
        for (t in 0L..100L step 100L) assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 200L))
        // 持续握拳 + 冷却期内不得重复触发
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 1300L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 1400L))
        // 张手 200ms 触发投送
        for (t in 1500L..1600L step 100L) sm.onFrame(Gesture.OPEN_PALM, t)
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 1700L))
    }

    @Test
    fun twentyConsecutiveCyclesProduceExactlyTwentyEvents() {
        val sm = GestureStateMachine()
        var t = 0L
        var captures = 0
        var sends = 0
        repeat(20) {
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, t)) // 连续两帧有效张手才就位
            t += 33L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, t))
            t += 33L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
            t += 150L
            assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, t))
            captures++
            t += 100L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, t)) // 松手解锁冷却
            t += 300L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, t))
            t += 100L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, t))
            t += 100L
            assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, t))
            sends++
            t += 100L
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, t))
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
        assertTrue(s.contains("armed=false"))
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
        val ready = GrabDropProtocol.screenshotReadyJson("A1B2C3D4", "Note 11T", 43210, 12345, ts = 1766622000L)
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

    private fun landmarksByRatios(rs: List<Float>): List<Pair<Float, Float>> {
        val pts = MutableList(21) { 0.4f to 0.6f }
        pts[0] = 0.4f to 0.8f // wrist，掌长 0.15 归一化坐标（近距门控内）
        for (i in 0..3) {
            pts[intArrayOf(5, 9, 13, 17)[i]] = 0.4f to 0.65f
            pts[intArrayOf(8, 12, 16, 20)[i]] = 0.4f to (0.8f - 0.15f * rs[i])
        }
        return pts
    }

    @Test
    fun classifyThreeQuarterMajorityWithHysteresis() {
        // 真机过渡态：食指未完全收拢，其余三指已握拳
        assertEquals(Gesture.FIST, GestureRule.classify(landmarksByRatios(listOf(1.209f, 0.711f, 0.708f, 0.704f))))
        assertEquals(Gesture.FIST, GestureRule.classify(landmarksByRatios(listOf(0.83f, 0.75f, 0.73f, 1.25f))))
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.93f, 2.02f, 2.02f, 1.95f), 0.30f)))
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.93f, 2.02f, 1.50f, 1.33f), 0.30f)))
        // 滞回：任何一指越过硬边界即判 NONE，避免半张手误触
        assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatios(listOf(1.50f, 1.46f, 1.44f, 1.20f))))
        assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatios(listOf(0.85f, 0.90f, 1.25f, 1.31f))))
        assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatios(listOf(1.20f, 1.20f, 1.20f, 1.20f))))
    }

    @Test
    fun stateMachineToleratesJitterAndUnlatchesOnGestureChange() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        // 单帧 NONE 抖动 <220ms：不清零保持计时
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 150L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 300L))
        // 冷却期内张手被吞，但冷却到期后不同手势无需等长 NONE 即可触发
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 500L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 1300L))
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 1600L))
        // 持续握拳只触发一次（防重复截图）
        val sm2 = GestureStateMachine()
        arm(sm2)
        assertEquals(GestureEvent.NONE, sm2.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.NONE, sm2.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.CAPTURE, sm2.onFrame(Gesture.FIST, 150L))
        assertEquals(GestureEvent.NONE, sm2.onFrame(Gesture.FIST, 1150L))
        assertEquals(GestureEvent.NONE, sm2.onFrame(Gesture.FIST, 2000L))
    }

    @Test
    fun tokenAuthRejectsPlainGetAndWrongToken() {
        val token = "a".repeat(64)
        assertFalse(GrabDropProtocol.isAuthorizedGet("GET", token))
        assertFalse(GrabDropProtocol.isAuthorizedGet("GET ", token))
        val wrong = "b".repeat(64)
        assertFalse(GrabDropProtocol.isAuthorizedGet("GET $wrong", token))
        assertFalse(GrabDropProtocol.isAuthorizedGet(null, ""))
        assertTrue(GrabDropProtocol.isAuthorizedGet("GET $token", token))
        assertTrue(GrabDropProtocol.isAuthorizedGet("GET $token\n", token))
    }

    @Test
    fun readyJsonCarriesOneTimeTokenAndFormat() {
        // A349：夹具显式带 TEST_ONLY_ 前缀，避免被凭证形状扫描误认成真实 64 位 hex 密钥。
        val token = "TEST_ONLY_" + "0123456789abcdef".repeat(4)
        val ready = GrabDropProtocol.screenshotReadyJson("A1B2C3D4", "Note 11T", 43210, 300000, token, "jpeg", 1766622000L)
        assertTrue(ready.contains("\"token\":\"$token\""))
        assertTrue(ready.contains("\"format\":\"jpeg\""))
        assertEquals(30_000L, GrabDropProtocol.OFFER_TTL_MS)
    }

    @Test
    fun openThresholdMatchesGrabDropRange() {
        // 真机 OPEN 下限 1.33，对齐 GrabDrop >1.3 且硬边界 1.22
        assertEquals(1.30f, GestureRule.OPEN_MIN_RATIO)
        assertEquals(1.22f, GestureRule.OPEN_HARD_MIN_RATIO)
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.33f, 1.35f, 1.31f, 1.40f), 0.30f)))
        assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatios(listOf(1.25f, 1.30f, 1.35f, 1.28f))))
        assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatios(listOf(1.23f, 1.21f, 1.40f, 1.42f))))
    }

    @Test
    fun nearDistanceDoesNotBlockClearGestures() {
        // v243：真机 21:31:35 握拳 minEdge=-0.032、21:31:38 张手 minEdge=-0.034；
        // 门控曾吞掉 25/25 清晰手势帧（首抓延迟 1.04s + 投放失败），对齐 GrabDrop 不再阻塞
        val fist = landmarksByRatios(listOf(1.020f, 0.995f, 0.955f, 0.947f)).toMutableList()
        fist[1] = -0.032f to 0.30f // 非特征点出画，minEdge=-0.032，四指 ratios 保持真机值
        assertEquals(-0.032f, GestureRule.handScale(fist).minEdge, 1e-6f)
        assertFalse(GestureRule.handScale(fist).tooClose)
        assertEquals(Gesture.FIST, GestureRule.classify(fist))

        val open = landmarksByRatiosAndPalm(listOf(1.855f, 1.900f, 1.907f, 1.868f), 0.30f).toMutableList()
        open[1] = -0.034f to 0.30f
        assertFalse(GestureRule.handScale(open).tooClose)
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(open))

        val extreme = MutableList(21) { 0.5f to 0.5f }
        extreme[0] = 0.5f to 0.99f
        extreme[9] = 0.5f to 0.30f // palm = 0.69
        for (i in 0..3) {
            extreme[intArrayOf(5, 9, 13, 17)[i]] = 0.5f to 0.30f
            extreme[intArrayOf(8, 12, 16, 20)[i]] = 0.5f to (0.99f - 0.69f * 1.95f)
        }
        extreme[1] = -0.20f to 0.30f // minEdge=-0.20 且 palm 极大，清晰张手仍须判出
        assertFalse(GestureRule.handScale(extreme).tooClose)
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(extreme))
    }

    @Test
    fun captureCooldownUnlocksForImmediateOpenPalmButNotRepeatCapture() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 220L))
        assertTrue(sm.debugState(1000L).contains("sinceCaptureMs=780"))
        // CAPTURE 后 <250ms 的张手仍被冷却吞掉
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 300L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 400L))
        // 距上次 CAPTURE >=250ms 出现张手，立即解锁无需等满 1000ms
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 470L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 580L))
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 690L))
        // v245：SEND 不阻塞 CAPTURE，持续张手不连发 SEND（suppressGesture），但握拳立即捕获
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 800L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 900L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 1000L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 1150L))
    }

    @Test
    fun sendDoesNotBlockCaptureWithin200Ms() {
        val sm = GestureStateMachine()
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 33L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 250L))
        // CAPTURE 后 >=250ms 张手立即解锁并触发 SEND
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 500L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 600L))
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 700L))
        // SEND 后 180ms 内立即握拳必须 CAPTURE（v244 曾被 SEND 的 1s 冷却吞掉 1.1–1.37s）
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 730L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 880L))
        assertTrue(sm.debugState(880L).contains("sinceCaptureMs=0"))
    }

    @Test
    fun stateMachineTolerates220MsNoneJitterWith150MsHold() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        // 连续 3 帧 landmarks=0（200ms < 220ms）不清零 candidate
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 100L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 200L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 300L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 350L))
    }

    @Test
    fun normalDistanceOpenPalmIsNotKilledByScaleGate() {
        // 真机正常 30cm 张手：palm=0.43–0.50，ratios=1.80–2.07
        val pts = MutableList(21) { 0.5f to 0.5f }
        pts[0] = 0.5f to 0.97f
        pts[9] = 0.5f to 0.50f // palm = 0.47
        for (i in 0..3) {
            pts[intArrayOf(5, 9, 13, 17)[i]] = 0.5f to 0.50f
            pts[intArrayOf(8, 12, 16, 20)[i]] = 0.5f to (0.97f - 0.47f * 1.95f)
        }
        val scale = GestureRule.handScale(pts)
        assertFalse(scale.tooClose)
        assertEquals(Gesture.OPEN_PALM, GestureRule.classify(pts))
    }

    @Test
    fun latchedDeadlockClearsOnCooldownExpiryAndNoneTimeout() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 150L))
        // 复现真机 66s latched 死锁：CAPTURE 后只有 NONE（张手被 tooClose 吞掉）
        for (t in 1000L..66000L step 500L) {
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, t))
        }
        assertFalse(sm.debugState(66000L).contains("latched=true"))
        // 死锁解除后张手可正常触发 SEND，且持续握拳不会重复截图
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 67000L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 67100L))
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 67200L))
    }

    @Test
    fun staticFistAndLandmarksZeroJumpNeverCaptureWithoutArming() {
        // 真机 22:32 四起误触：landmarks=0 直接跳 FIST，静止自然蜷手不得截图
        val sm = GestureStateMachine()
        var t = 0L
        repeat(50) {
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
            t += 33L
        }
        assertFalse(sm.debugState(t).contains("armed=true"))
        // landmarks=0 抖动后直接 FIST 连续保持同样不触发
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, t))
        t += 33L
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, t))
        t += 33L
        repeat(10) {
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
            t += 33L
        }
    }

    @Test
    fun twoOpenPalmFramesArmBeforeFistCanCapture() {
        val sm = GestureStateMachine()
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 0L))
        assertFalse(sm.debugState(0L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 33L))
        assertTrue(sm.debugState(33L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 250L))
        assertFalse(sm.debugState(250L).contains("armed=true"))
    }

    @Test
    fun sendOpenPalmRearmsNextCaptureWithoutExtraGesture() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 200L))
        // CAPTURE 后 >=250ms OPEN_PALM 触发 SEND，同时重新就位
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 500L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 600L))
        assertEquals(GestureEvent.SEND, sm.onFrame(Gesture.OPEN_PALM, 700L))
        assertTrue(sm.debugState(700L).contains("armed=true"))
        // SEND 不阻塞 CAPTURE：下一次握拳无需等 1s 冷却也无需额外张手
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 800L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 950L))
        assertFalse(sm.debugState(950L).contains("armed=true"))
    }

    @Test
    fun armedExpiresAfter220MsNone() {
        val sm = GestureStateMachine()
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 33L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 100L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 330L))
        assertFalse(sm.debugState(330L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 400L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 550L))
    }

    @Test
    fun captureClearsArmedSoSustainedFistNeverRepeats() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 0L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 200L))
        for (t in 1200L..5000L step 100L) {
            assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, t))
        }
        assertFalse(sm.debugState(5000L).contains("armed=true"))
    }

    @Test
    fun resetClearsArmedStateForPrivacyAndScreenOff() {
        val sm = GestureStateMachine()
        arm(sm)
        assertTrue(sm.debugState(0L).contains("armed=true"))
        sm.reset()
        assertFalse(sm.debugState(0L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 300L))
    }

    @Test
    fun sustainedNoneDisarmsStaleOpenPalm() {
        val sm = GestureStateMachine()
        arm(sm)
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 100L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 350L))
        assertFalse(sm.debugState(350L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 700L))
        assertFalse(sm.debugState(700L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 800L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 950L))
    }

    private fun landmarksByRatiosAndPalm(rs: List<Float>, palm: Float): List<Pair<Float, Float>> {
        val pts = MutableList(21) { 0.4f to 0.65f }
        pts[0] = 0.4f to (0.65f + palm)
        for (i in 0..3) {
            pts[intArrayOf(5, 9, 13, 17)[i]] = 0.4f to 0.65f
            pts[intArrayOf(8, 12, 16, 20)[i]] = 0.4f to (0.65f + palm - palm * rs[i])
        }
        return pts
    }

    @Test
    fun smallPalmHalfOpenPalmNeverClassifiesOrArms() {
        // 真机 14:18/14:22 误判帧：palm=0.045-0.137，ratios 刚过 OPEN 硬边界 1.22
        val falseOpens = listOf(
            listOf(1.663f, 1.641f, 1.480f, 1.307f) to 0.101f,
            listOf(1.459f, 1.405f, 1.349f, 1.256f) to 0.137f,
            listOf(1.312f, 1.333f, 1.365f, 1.340f) to 0.075f,
            listOf(2.037f, 2.021f, 1.398f, 1.225f) to 0.020f
        )
        val sm = GestureStateMachine()
        var t = 0L
        var events = 0
        repeat(3) {
            for ((rs, palm) in falseOpens) {
                assertEquals(Gesture.NONE, GestureRule.classify(landmarksByRatiosAndPalm(rs, palm)))
                if (sm.onFrame(Gesture.NONE, t) != GestureEvent.NONE) events++
                t += 33L
            }
        }
        assertFalse(sm.debugState(t).contains("armed=true"))
        // 自然握拢的真机 FIST 帧（palm=0.107）不得触发截图
        val fist = GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.006f, 0.912f, 0.774f, 0.611f), 0.107f))
        assertEquals(Gesture.FIST, fist)
        repeat(8) { if (sm.onFrame(fist, t + it * 33L) != GestureEvent.NONE) events++ }
        assertEquals(0, events)
    }

    @Test
    fun twoConsecutiveOpenPalmFramesRequiredForArming() {
        val sm = GestureStateMachine()
        // 单帧有效张手不再就位；延迟增量仅 33ms，仍满足 <=250ms
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 0L))
        assertFalse(sm.debugState(0L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 100L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 250L))
        // 连续两帧有效张手才就位
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 400L))
        assertFalse(sm.debugState(400L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 433L))
        assertTrue(sm.debugState(433L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 500L))
        assertEquals(GestureEvent.CAPTURE, sm.onFrame(Gesture.FIST, 650L))
    }

    @Test
    fun staleArmingExpiresAfter220MsNone() {
        val sm = GestureStateMachine()
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 0L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.OPEN_PALM, 33L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 100L))
        assertTrue(sm.debugState(100L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.NONE, 330L))
        assertFalse(sm.debugState(330L).contains("armed=true"))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 400L))
        assertEquals(GestureEvent.NONE, sm.onFrame(Gesture.FIST, 550L))
    }

    @Test
    fun realMistriggerReplayFrom1422ProducesZeroCaptures() {
        // 14:22:19-21 真机误触逐帧回放（33ms 节奏）：半张手 palm=0.101/0.137 + 自然握拢 palm=0.107
        val seq = listOf(
            GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.138f, 0.986f, 0.871f, 0.888f), 0.101f)),
            Gesture.NONE,
            GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.663f, 1.641f, 1.480f, 1.307f), 0.101f)),
            GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.459f, 1.405f, 1.349f, 1.256f), 0.137f)),
            GestureRule.classify(landmarksByRatiosAndPalm(listOf(1.006f, 0.912f, 0.774f, 0.611f), 0.107f))
        )
        assertEquals(listOf(Gesture.FIST, Gesture.NONE, Gesture.NONE, Gesture.NONE, Gesture.FIST), seq)
        val sm = GestureStateMachine()
        var t = 0L
        var events = 0
        repeat(4) {
            for (g in seq) {
                if (sm.onFrame(g, t) != GestureEvent.NONE) events++
                t += 33L
            }
        }
        assertEquals(0, events)
    }
}
