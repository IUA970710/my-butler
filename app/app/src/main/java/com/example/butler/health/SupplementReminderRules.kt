package com.example.butler.health

/** 补剂提醒只做“计划/取消/一次性到点”纯规则；实际AlarmManager/通知接线必须另验，不代表提醒已启用。 */
data class ReminderTransition(val upserts: List<ReminderState>, val removeKeys: Set<String>, val schedule: Boolean)

enum class ReminderFireDecision { DELIVER, SKIP_DUPLICATE, SKIP_CANCELLED, SKIP_NOT_DUE, SKIP_STALE }

object SupplementReminderRules {
    const val DELAY_MS = 30 * 60_000L
    /** 到点后最多允许延迟投递的窗口；超过只能标记错过，不假装准点弹出。 */
    const val MAX_LATE_MS = 2 * 60 * 60_000L
    fun prefix(captureId: String): String = "supplement:" + captureId + ":"
    fun dedupKey(captureId: String, remindAt: Long): String = prefix(captureId) + remindAt
    fun remindAt(etaAtMs: Long): Long? {
        if (etaAtMs <= 0L || etaAtMs > Long.MAX_VALUE - DELAY_MS) return null
        return etaAtMs + DELAY_MS
    }
    private fun mine(states: List<ReminderState>, captureId: String) = states.filter { it.type == ReminderType.SUPPLEMENT && it.dedupKey.startsWith(prefix(captureId)) }
    private fun pending(s: ReminderState) = s.firedAt == null && s.ackedAt == null

    /** 同一/新ETA：已有真实触发或确认的捕获不因迟到读屏再响；仅替换同捕获未触发旧计划。 */
    fun onDetected(states: List<ReminderState>, captureId: String, etaAtMs: Long, nowMs: Long): ReminderTransition {
        if (captureId.isBlank() || nowMs < 0L) return ReminderTransition(emptyList(), emptySet(), false)
        val old = mine(states, captureId)
        if (old.any { !pending(it) }) return ReminderTransition(emptyList(), emptySet(), false)
        val remove = old.map { it.dedupKey }.toSet()
        val at = remindAt(etaAtMs) ?: return ReminderTransition(emptyList(), remove, false)
        val key = dedupKey(captureId, at)
        if (old.any { it.dedupKey == key && it.scheduledAt == at }) return ReminderTransition(emptyList(), emptySet(), false)
        if (at <= nowMs) return ReminderTransition(emptyList(), remove, false)
        return ReminderTransition(listOf(ReminderState(ReminderType.SUPPLEMENT, at, dedupKey = key)), remove, true)
    }

    /** 订单取消/捕获失效：只撤未触发计划；已触发/已确认保留幂等，迟到重复取消不再处理。 */
    fun onCancelled(states: List<ReminderState>, captureId: String): ReminderTransition {
        if (captureId.isBlank()) return ReminderTransition(emptyList(), emptySet(), false)
        val remove = mine(states, captureId).filter(::pending).map { it.dedupKey }.toSet()
        return ReminderTransition(emptyList(), remove, false)
    }

    fun shouldFire(current: ReminderState?, expectedDedupKey: String, nowMs: Long): ReminderFireDecision {
        if (current == null || current.type != ReminderType.SUPPLEMENT || current.dedupKey != expectedDedupKey) return ReminderFireDecision.SKIP_CANCELLED
        if (current.firedAt != null || current.ackedAt != null) return ReminderFireDecision.SKIP_DUPLICATE
        if (nowMs < current.scheduledAt) return ReminderFireDecision.SKIP_NOT_DUE
        if (nowMs - current.scheduledAt > MAX_LATE_MS) return ReminderFireDecision.SKIP_STALE
        return ReminderFireDecision.DELIVER
    }

    /** 只有决策为DELIVER时才能写firedAt，避免取消/重复/过晚仍伪报已触发。 */
    fun markFired(current: ReminderState?, expectedDedupKey: String, nowMs: Long): ReminderState? =
        if (shouldFire(current, expectedDedupKey, nowMs) == ReminderFireDecision.DELIVER) current!!.copy(firedAt = nowMs) else null

    fun markAcked(current: ReminderState?, expectedDedupKey: String, nowMs: Long): ReminderState? {
        if (current == null || current.type != ReminderType.SUPPLEMENT || current.dedupKey != expectedDedupKey) return null
        if (current.firedAt == null || current.ackedAt != null || nowMs < current.firedAt) return null
        return current.copy(ackedAt = nowMs)
    }
}
