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
    const val OPEN_MIN_RATIO = 1.45f
    const val OPEN_HARD_MIN_RATIO = 1.30f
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
        // 3/4 多数决 + 滞回：容忍单指过渡态，但任一指越过硬边界即不判，避免半张手误触
        val fist = rs.count { it <= FIST_MAX_RATIO }
        val open = rs.count { it >= OPEN_MIN_RATIO }
        return when {
            fist >= 3 && rs.maxOrNull()!! <= FIST_HARD_MAX_RATIO -> Gesture.FIST
            open >= 3 && rs.minOrNull()!! >= OPEN_HARD_MIN_RATIO -> Gesture.OPEN_PALM
            else -> Gesture.NONE
        }
    }

    private fun dist(a: Pair<Float, Float>, b: Pair<Float, Float>): Float =
        hypot(a.first - b.first, a.second - b.second)
}

/**
 * 纯时间驱动状态机：握拳/张手各保持 300ms 触发，触发后冷却 1.0s；
 * NONE 容忍 180ms 单帧抖动；冷却到期后换手势自动解锁，同一手势仍保持锁定防连续截图。
 */
class GestureStateMachine(
    private val holdMs: Long = 300L,
    private val cooldownMs: Long = 1000L,
    private val noneToleranceMs: Long = 180L
) {
    private var candidate = Gesture.NONE
    private var candidateSinceMs = 0L
    private var noneSinceMs = 0L
    private var cooldownUntilMs = 0L
    private var latched = false
    private var latchedGesture = Gesture.NONE

    fun onFrame(gesture: Gesture, nowMs: Long): GestureEvent {
        if (nowMs < cooldownUntilMs) {
            if (gesture == Gesture.NONE) {
                candidate = Gesture.NONE
                noneSinceMs = 0L
                latched = false
            }
            return GestureEvent.NONE
        }
        // 冷却到期自动解锁：不同手势无需等长 NONE 即可触发；同一手势继续锁定防重复截图
        if (latched && gesture != Gesture.NONE && gesture != latchedGesture) latched = false
        if (gesture == Gesture.NONE) {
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
        if (latched) return GestureEvent.NONE
        if (gesture != candidate) {
            candidate = gesture
            candidateSinceMs = nowMs
            return GestureEvent.NONE
        }
        if (nowMs - candidateSinceMs >= holdMs) {
            latched = true
            latchedGesture = gesture
            candidate = Gesture.NONE
            cooldownUntilMs = nowMs + cooldownMs
            return if (gesture == Gesture.FIST) GestureEvent.CAPTURE else GestureEvent.SEND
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
