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
    const val FIST_MAX_RATIO = 1.12f
    const val OPEN_MIN_RATIO = 1.28f
    private const val MIN_PALM = 0.02f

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
        val fist = rs.count { it <= FIST_MAX_RATIO }
        val open = rs.count { it >= OPEN_MIN_RATIO }
        return when {
            fist == 4 -> Gesture.FIST
            open == 4 -> Gesture.OPEN_PALM
            else -> Gesture.NONE
        }
    }

    private fun dist(a: Pair<Float, Float>, b: Pair<Float, Float>): Float =
        hypot(a.first - b.first, a.second - b.second)
}

/**
 * 纯时间驱动状态机：握拳/张手各保持 400ms 触发，触发后冷却 1.5s；
 * 触发后必须回到 NONE（松开或换手势）才允许下一次触发，防止持续握拳连续截图。
 */
class GestureStateMachine(
    private val holdMs: Long = 400L,
    private val cooldownMs: Long = 1500L
) {
    private var candidate = Gesture.NONE
    private var candidateSinceMs = 0L
    private var cooldownUntilMs = 0L
    private var latched = false

    fun onFrame(gesture: Gesture, nowMs: Long): GestureEvent {
        if (nowMs < cooldownUntilMs) return GestureEvent.NONE
        if (gesture == Gesture.NONE) {
            candidate = Gesture.NONE
            latched = false
            return GestureEvent.NONE
        }
        if (latched) return GestureEvent.NONE
        if (gesture != candidate) {
            candidate = gesture
            candidateSinceMs = nowMs
            return GestureEvent.NONE
        }
        if (nowMs - candidateSinceMs >= holdMs) {
            latched = true
            candidate = Gesture.NONE
            cooldownUntilMs = nowMs + cooldownMs
            return if (gesture == Gesture.FIST) GestureEvent.CAPTURE else GestureEvent.SEND
        }
        return GestureEvent.NONE
    }

    fun reset() {
        candidate = Gesture.NONE
        candidateSinceMs = 0L
        cooldownUntilMs = 0L
        latched = false
    }

    /** 真机诊断日志：candidate / holdMs / latched / cooldownMs。 */
    fun debugState(nowMs: Long): String =
        "state candidate=$candidate holdMs=${if (candidate == Gesture.NONE) 0L else nowMs - candidateSinceMs} " +
            "latched=$latched cooldownMs=${(cooldownUntilMs - nowMs).coerceAtLeast(0L)}"
}

/** GrabDrop v1.0 手机端消息与 TCP 帧协议。 */
object GrabDropProtocol {
    const val MULTICAST_GROUP = "239.255.77.88"
    const val BROADCAST_ADDRESS = "255.255.255.255"
    const val DISCOVERY_PORT = 9877
    const val OFFER_TTL_MS = 10_000L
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
        senderId: String, senderName: String, tcpPort: Int, fileSize: Int, ts: Long = nowSec()
    ): String =
        "{\"type\":\"SCREENSHOT_READY\",\"sender_id\":\"$senderId\",\"sender_name\":\"${esc(senderName)}\"," +
            "\"tcp_port\":$tcpPort,\"file_size\":$fileSize,\"timestamp\":$ts}"

    fun screenshotReleaseJson(senderId: String, ts: Long = nowSec()): String =
        "{\"type\":\"SCREENSHOT_RELEASE\",\"sender_id\":\"$senderId\",\"timestamp\":$ts}"

    /** TCP 连接收到 GET\n 后回 [4字节大端长度][PNG 原始字节]。 */
    fun frame(png: ByteArray): ByteArray {
        require(png.isNotEmpty()) { "empty png" }
        return ByteBuffer.allocate(4 + png.size).order(ByteOrder.BIG_ENDIAN)
            .putInt(png.size).put(png).array()
    }
}
