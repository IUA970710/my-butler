package com.example.butler.gesture

import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.hypot

/** 手势判定结果（只识别握拳 / 张手，其余一律 NONE）。 */
enum class Gesture { NONE, FIST, OPEN_PALM }

/** 状态机输出：截图与投送是两个独立动作。 */
enum class GestureEvent { NONE, CAPTURE, SEND }

/**
 * 指尖/掌指到腕距离比规则法，独立于相机分辨率与手距。
 * MediaPipe 21 点：0=腕；5/9/13/17=四指掌指；8/12/16/20=四指指尖。
 */
object GestureRule {
    private const val WRIST = 0
    private val TIPS = intArrayOf(8, 12, 16, 20)
    private val MCPS = intArrayOf(5, 9, 13, 17)
    const val FIST_MAX_RATIO = 1.15f
    const val FIST_HARD_MAX_RATIO = 1.30f
    const val OPEN_MIN_RATIO = 1.30f
    const val OPEN_HARD_MIN_RATIO = 1.22f
    /** 真机 14:18/14:22 误判 OPEN_PALM palm=0.045-0.137，有效张手 palm>=0.23；仅约束张手，不约束握拳。 */
    const val OPEN_MIN_PALM = 0.20f
    private const val MIN_PALM = 0.02f

    /** 近距尺度诊断：仅回报 palm/minEdge，不再阻塞清晰手势（对齐 GrabDrop）。 */
    data class HandScale(val palm: Float, val minEdge: Float, val tooClose: Boolean = false)

    fun handScale(points: List<Pair<Float, Float>>): HandScale {
        if (points.size < 21) return HandScale(0f, 1f, false)
        val palm = dist(points[0], points[9])
        var minEdge = 1f
        for (p in points) {
            minEdge = minOf(minEdge, p.first, 1f - p.first, p.second, 1f - p.second)
        }
        return HandScale(palm, minEdge, false)
    }

    /** 四指「指尖到腕 / 掌指到腕」距离比；供判定与真机诊断日志共用。 */
    fun ratios(points: List<Pair<Float, Float>>): List<Float> {
        if (points.size < 21) return emptyList()
        val wrist = points[WRIST]
        return TIPS.indices.map { i ->
            val mcp = dist(wrist, points[MCPS[i]])
            if (mcp < 1e-4f) Float.NaN else dist(wrist, points[TIPS[i]]) / mcp
        }
    }

    fun classify(points: List<Pair<Float, Float>>): Gesture {
        if (points.size < 21) return Gesture.NONE
        val wrist = points[WRIST]
        val palm = dist(wrist, points[9])
        if (palm < MIN_PALM) return Gesture.NONE
        val rs = ratios(points)
        if (rs.size != 4 || rs.any { it.isNaN() }) return Gesture.NONE
        // 3/4 多数决 + 滞回：容忍单指过渡态，但任一指越过硬边界即不判，避免半张手误触
        val fist = rs.count { it <= FIST_MAX_RATIO }
        val open = rs.count { it >= OPEN_MIN_RATIO }
        return when {
            fist >= 3 && rs.maxOrNull()!! <= FIST_HARD_MAX_RATIO -> Gesture.FIST
            open >= 3 && rs.minOrNull()!! >= OPEN_HARD_MIN_RATIO && palm >= OPEN_MIN_PALM -> Gesture.OPEN_PALM
            else -> Gesture.NONE
        }
    }

    private fun dist(a: Pair<Float, Float>, b: Pair<Float, Float>): Float =
        hypot(a.first - b.first, a.second - b.second)
}

/**
 * 两阶段姿态转换状态机（对齐 GrabDrop）：连续 2 帧有效 OPEN_PALM 才就位，仅 armed && FIST 保持 150ms 触发 CAPTURE；
 * CAPTURE 后冷却 1.0s 且清 armed 防重复截图；SEND 不阻塞后续 CAPTURE，仅抑制同一次张手连发 SEND；
 * NONE 容忍 220ms 丢手抖动，armed 持续 NONE 220ms 过期；CAPTURE 后 ≥250ms 出现不同手势立即解锁；
 * 冷却到期即清 latched，持续同手势由 suppressGesture 抑制防重复触发。
 */
class GestureStateMachine(
    private val holdMs: Long = 150L,
    private val cooldownMs: Long = 1000L,
    private val noneToleranceMs: Long = 220L,
    private val armedNoneTimeoutMs: Long = 220L
) {
    private var candidate = Gesture.NONE
    private var candidateSinceMs = 0L
    private var noneSinceMs = 0L
    private var cooldownUntilMs = 0L
    private var latched = false
    private var latchedGesture = Gesture.NONE
    private var suppressGesture = Gesture.NONE
    private var lastCaptureAtMs = -1L
    private var lastEvent = GestureEvent.NONE
    private var armed = false
    private var openFrames = 0
    private var armedNoneSinceMs = 0L

    fun onFrame(gesture: Gesture, nowMs: Long): GestureEvent {
        // 姿态转换门控：连续 2 帧有效 OPEN_PALM 才就位，持续 NONE 220ms 清就位，避免单帧半张手/陈旧就位误触
        if (gesture == Gesture.OPEN_PALM) {
            openFrames++
            if (openFrames >= 2) armed = true
            armedNoneSinceMs = 0L
        } else {
            openFrames = 0
            if (gesture == Gesture.NONE && armed) {
                if (armedNoneSinceMs == 0L) armedNoneSinceMs = nowMs
                else if (nowMs - armedNoneSinceMs >= armedNoneTimeoutMs) {
                    armed = false
                    armedNoneSinceMs = 0L
                }
            } else {
                armedNoneSinceMs = 0L
            }
        }
        // 冷却到期自动清 latched：不再依赖必须出现另一个手势，避免 candidate=NONE 时永久死锁
        if (cooldownUntilMs > 0L && nowMs >= cooldownUntilMs) {
            cooldownUntilMs = 0L
            latched = false
            suppressGesture = latchedGesture
            lastEvent = GestureEvent.NONE
        }
        if (nowMs < cooldownUntilMs) {
            // 冷却分层：CAPTURE 后 >=250ms 出现张手立即解锁；SEND 冷却已清零，不会进此分支
            if (lastEvent == GestureEvent.CAPTURE && gesture != Gesture.NONE &&
                gesture != latchedGesture && nowMs - lastCaptureAtMs >= 250L
            ) {
                cooldownUntilMs = 0L
                latched = false
                suppressGesture = Gesture.NONE
                lastEvent = GestureEvent.NONE
                candidate = gesture
                candidateSinceMs = nowMs
                noneSinceMs = 0L
            } else {
                if (gesture == Gesture.NONE) {
                    candidate = Gesture.NONE
                    noneSinceMs = 0L
                    latched = false
                }
                return GestureEvent.NONE
            }
        }
        if (gesture == Gesture.NONE) {
            suppressGesture = Gesture.NONE
            // 兜底：candidate=NONE 且 latched 滞留时超时清锁
            if (latched && nowMs - candidateSinceMs > 500L) latched = false
            if (candidate == Gesture.NONE) return GestureEvent.NONE
            if (noneSinceMs == 0L) noneSinceMs = nowMs
            if (nowMs - noneSinceMs >= noneToleranceMs) {
                candidate = Gesture.NONE
                noneSinceMs = 0L
                latched = false
            }
            return GestureEvent.NONE
        }
        noneSinceMs = 0L
        if (latched || gesture == suppressGesture) return GestureEvent.NONE
        if (gesture != candidate) {
            candidate = gesture
            candidateSinceMs = nowMs
            return GestureEvent.NONE
        }
        if (nowMs - candidateSinceMs >= holdMs) {
            // 未先张手就位的握拳（自然蜷手/手持遮挡）一律不截图
            if (gesture == Gesture.FIST && !armed) return GestureEvent.NONE
            latched = true
            latchedGesture = gesture
            candidate = Gesture.NONE
            lastEvent = if (gesture == Gesture.FIST) GestureEvent.CAPTURE else GestureEvent.SEND
            if (lastEvent == GestureEvent.CAPTURE) {
                lastCaptureAtMs = nowMs
                cooldownUntilMs = nowMs + cooldownMs
                armed = false
                openFrames = 0
            } else {
                // v245：SEND 不阻塞后续 CAPTURE，仅抑制同一次张手连发 SEND
                cooldownUntilMs = 0L
                latched = false
                suppressGesture = Gesture.OPEN_PALM
            }
            return lastEvent
        }
        return GestureEvent.NONE
    }

    fun reset() {
        candidate = Gesture.NONE
        candidateSinceMs = 0L
        noneSinceMs = 0L
        cooldownUntilMs = 0L
        latched = false
        latchedGesture = Gesture.NONE
        suppressGesture = Gesture.NONE
        lastCaptureAtMs = -1L
        lastEvent = GestureEvent.NONE
        openFrames = 0
        armedNoneSinceMs = 0L
        armed = false
    }

    /** 真机诊断日志：candidate / holdMs / latched / armed / cooldownMs / sinceCaptureMs。 */
    fun debugState(nowMs: Long): String =
        "state candidate=$candidate holdMs=${if (candidate == Gesture.NONE) 0L else nowMs - candidateSinceMs} " +
            "latched=$latched armed=$armed cooldownMs=${(cooldownUntilMs - nowMs).coerceAtLeast(0L)} " +
            "sinceCaptureMs=${if (lastCaptureAtMs < 0L) -1L else nowMs - lastCaptureAtMs}"
}

/** GrabDrop v1.0 手机端消息与 TCP 帧协议。 */
object GrabDropProtocol {
    const val MULTICAST_GROUP = "239.255.77.88"
    const val BROADCAST_ADDRESS = "255.255.255.255"
    const val DISCOVERY_PORT = 9877
    const val OFFER_TTL_MS = 30_000L
    const val HEARTBEAT_INTERVAL_MS = 3_000L

    fun nowSec(): Long = System.currentTimeMillis() / 1000L

    private fun esc(s: String): String = s
        .replace("\\", "\\\\")
        .replace("\"", "\\\"")
        .replace("\n", " ")
        .replace("\r", " ")

    fun heartbeatJson(senderId: String, senderName: String, tcpPort: Int, ts: Long = nowSec()): String =
        "{\"type\":\"HEARTBEAT\",\"sender_id\":\"$senderId\",\"sender_name\":\"${esc(senderName)}\"," +
            "\"tcp_port\":$tcpPort,\"timestamp\":$ts}"

    fun screenshotReadyJson(
        senderId: String, senderName: String, tcpPort: Int, fileSize: Int,
        token: String = "", format: String = "png", ts: Long = nowSec()
    ): String =
        "{\"type\":\"SCREENSHOT_READY\",\"sender_id\":\"$senderId\",\"sender_name\":\"${esc(senderName)}\"," +
            "\"tcp_port\":$tcpPort,\"file_size\":$fileSize,\"token\":\"$token\",\"format\":\"$format\"," +
            "\"timestamp\":$ts}"

    fun screenshotReleaseJson(senderId: String, ts: Long = nowSec()): String =
        "{\"type\":\"SCREENSHOT_RELEASE\",\"sender_id\":\"$senderId\",\"timestamp\":$ts}"

    /** 一次性 token 认证：TCP 仅接受 GET <64位hex token>\n，拒绝无 token 的 GET\n。 */
    fun isAuthorizedGet(line: String?, token: String): Boolean =
        token.length == 64 && line?.trim() == "GET $token"

    /** TCP 连接收 [4字节大端长度][图片原始字节]（PNG/JPEG）。 */
    fun frame(png: ByteArray): ByteArray {
        require(png.isNotEmpty()) { "empty image" }
        return ByteBuffer.allocate(4 + png.size).order(ByteOrder.BIG_ENDIAN)
            .putInt(png.size).put(png).array()
    }
}
