package com.example.butler.health

/**
 * 「实际到手」纯规则：补剂提醒应基于订单真正送达（DELIVERED/COMPLETED 终态），不是 ETA 估算。
 *
 * 纯 JVM 规则：不引入 android 包、Context、SharedPreferences、Http、AlarmManager、NotificationManager、HealthHooks，
 * 也不读任何系统服务；证据只由调用方以「本机已记录的送达阶段」形式传入，读不到记录一律不判断。
 */

/** 本机订单记录里可观测的送达阶段；UNKNOWN=读不到记录（缺证据，既不等于已到手也不等于未到手）。 */
enum class DeliveryEvidencePhase { SCHEDULED, DELIVERED, COMPLETED, CANCELED, UNKNOWN }

/** 证据到达相对「ETA+30」计划时刻的关系；只用于如实说明，不作为放行门槛。 */
enum class DeliveryTiming { BEFORE_PLAN, AT_PLAN, AFTER_PLAN }

/** 「实际到手确认」的判定结论。 */
enum class DeliveryConfirmDecision {
    /** 证据成立且该 capture 还有未投递计划：可按实际到手投递。 */
    DELIVER,
    /** 读不到本机订单记录：缺证据，不判断、不投递，也不推造「已到手」。 */
    SKIP_NO_EVIDENCE,
    /** 有记录但不是送达终态（SCHEDULED/CANCELED/UNKNOWN）：不算实际到手。 */
    SKIP_NOT_RECEIVED,
    /** 没有该 capture 的补剂提醒计划。 */
    SKIP_NO_PLAN,
    /** 该 capture 已触发或已确认：幂等，不重复投递。 */
    SKIP_ALREADY_HANDLED,
    /** 补剂提醒未开启（由编排层判定）。 */
    SKIP_DISABLED,
    /** 证据成立但真实通道投递失败（如通知权限被拒）：不谎报已送达。 */
    SKIP_DELIVERY_FAILED
}

/** 判定结果：结论 + 如实的时间关系 + 命中的计划键。 */
data class DeliveryConfirmResult(
    val decision: DeliveryConfirmDecision,
    val timing: DeliveryTiming = DeliveryTiming.AT_PLAN,
    val dedupKey: String = "",
    val plannedAt: Long = 0L
)

object SupplementDeliveryRules {
    /** 只有 DELIVERED / COMPLETED 算「实际到手」；CANCELED/SCHEDULED/UNKNOWN/读不到都不算。 */
    fun isReceivedPhase(phase: DeliveryEvidencePhase?): Boolean =
        phase == DeliveryEvidencePhase.DELIVERED || phase == DeliveryEvidencePhase.COMPLETED

    /** 同一 capture 的补剂计划（dedupKey 形如 supplement:<captureId>:<remindAt>）。 */
    fun plans(states: List<ReminderState>, captureId: String): List<ReminderState> {
        if (captureId.isBlank()) return emptyList()
        val prefix = SupplementReminderRules.prefix(captureId)
        return states.filter { it.type == ReminderType.SUPPLEMENT && it.dedupKey.startsWith(prefix) }
    }

    /** 该 capture 当前唯一可投递的未触发计划；没有则 null。 */
    fun pendingPlan(states: List<ReminderState>, captureId: String): ReminderState? =
        plans(states, captureId).firstOrNull { it.firedAt == null && it.ackedAt == null }

    /** 某条计划此刻是否可直接投递（未触发、未确认、键与计划时刻有效）。 */
    fun isDeliverableState(state: ReminderState?, expectedDedupKey: String): Boolean =
        state != null && state.type == ReminderType.SUPPLEMENT && state.dedupKey == expectedDedupKey &&
            state.firedAt == null && state.ackedAt == null && state.scheduledAt > 0L

    /** 证据相对计划时刻早晚；只如实说明，不影响放行。 */
    fun timingOf(plannedAt: Long, nowMs: Long): DeliveryTiming = when {
        nowMs < plannedAt -> DeliveryTiming.BEFORE_PLAN
        nowMs == plannedAt -> DeliveryTiming.AT_PLAN
        else -> DeliveryTiming.AFTER_PLAN
    }

    /**
     * 综合判定：送达证据 + 该 capture 的待投递计划。
     *
     * phase 为 null 表示读不到本机记录（缺证据）；非 null 但不是送达终态表示确实还没到手。
     * 提前到手与延后到手都只以证据为准：不因早于 ETA+30 拦下，也不因晚于计划时刻（含超出 MAX_LATE 窗口）丢弃。
     */
    fun confirm(states: List<ReminderState>, captureId: String, phase: DeliveryEvidencePhase?, nowMs: Long): DeliveryConfirmResult {
        if (phase == null) return DeliveryConfirmResult(DeliveryConfirmDecision.SKIP_NO_EVIDENCE)
        if (!isReceivedPhase(phase)) return DeliveryConfirmResult(DeliveryConfirmDecision.SKIP_NOT_RECEIVED)
        if (captureId.isBlank()) return DeliveryConfirmResult(DeliveryConfirmDecision.SKIP_NO_PLAN)
        val mine = plans(states, captureId)
        if (mine.isEmpty()) return DeliveryConfirmResult(DeliveryConfirmDecision.SKIP_NO_PLAN)
        val pending = mine.firstOrNull { it.firedAt == null && it.ackedAt == null }
            ?: return DeliveryConfirmResult(DeliveryConfirmDecision.SKIP_ALREADY_HANDLED)
        return DeliveryConfirmResult(DeliveryConfirmDecision.DELIVER, timingOf(pending.scheduledAt, nowMs), pending.dedupKey, pending.scheduledAt)
    }
}
