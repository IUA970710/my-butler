package com.example.butler.health

import android.content.Context
import com.example.butler.autobook.AutoBookStore
import com.example.butler.autobook.DeliveryPhase

/**
 * 「实际到手」确认编排：补剂提醒按订单真正送达（DELIVERED/COMPLETED）触发，而不是只等 ETA 估算。
 *
 * 证据来源唯一：AutoBookStore.loadEta(ctx)——本机已落盘的最近一笔订单记录，含 phase/orderKey/etaAtMs。
 * 只读：不 commit 流水、不改订单、不清缓存、不写自动记账任何键；本机没有记录就当作没有证据，不判断。
 * 投递复用既有真实通道 SupplementReminderScheduler：权限校验 → 先落 firedAt 证据 → 再发通知；失败不谎报。
 *
 * 已知边界：本机只保存最近一笔订单记录，新单会覆盖旧单证据；因此这里只能确认「当前记录的那一笔」，
 * 不能对历史多单批量补发。本文件不含任何调度/闹钟/通知实现细节，只做读证据 + 调既有能力。
 */
object SupplementDeliveryConfirm {
    /** 本机读到的订单证据快照。 */
    data class Evidence(val phase: DeliveryEvidencePhase, val orderKey: String, val etaAtMs: Long)

    /** 确认结论；delivered=true 才表示通知已真实发出。 */
    data class Outcome(
        val decision: DeliveryConfirmDecision,
        val timing: DeliveryTiming = DeliveryTiming.AT_PLAN,
        val dedupKey: String = "",
        val delivered: Boolean = false
    )

    /** 把自动记账的送达阶段映射为纯规则阶段（只读映射，不改上游枚举）。 */
    fun evidencePhase(phase: DeliveryPhase): DeliveryEvidencePhase = when (phase) {
        DeliveryPhase.SCHEDULED -> DeliveryEvidencePhase.SCHEDULED
        DeliveryPhase.DELIVERED -> DeliveryEvidencePhase.DELIVERED
        DeliveryPhase.COMPLETED -> DeliveryEvidencePhase.COMPLETED
        DeliveryPhase.CANCELED -> DeliveryEvidencePhase.CANCELED
    }

    /** 只读取本机已保存的订单记录；读不到返回 null（缺证据，不判断）。 */
    fun loadEvidence(ctx: Context): Evidence? {
        val eta = try { AutoBookStore.loadEta(ctx) } catch (_: Exception) { null } ?: return null
        return Evidence(evidencePhase(eta.phase), eta.orderKey, eta.etaAtMs)
    }

    /**
     * 送达终态确认并投递：同一 capture 至多一次。
     * 提前到手（早于 ETA+30）证据到达即投；延后到手证据到达也投；ETA 计划若已先触发则本路径不再打扰。
     */
    fun confirmAndDeliver(ctx: Context, nowMs: Long): Outcome {
        if (!HealthStore.supplementReminderEnabled(ctx)) return Outcome(DeliveryConfirmDecision.SKIP_DISABLED)
        val evidence = loadEvidence(ctx) ?: return Outcome(DeliveryConfirmDecision.SKIP_NO_EVIDENCE)
        val states = try { HealthStore.reminderStates(ctx) } catch (_: Exception) { emptyList() }
        val res = SupplementDeliveryRules.confirm(states, evidence.orderKey, evidence.phase, nowMs)
        if (res.decision != DeliveryConfirmDecision.DELIVER) return Outcome(res.decision, res.timing)
        val ok = try { SupplementReminderScheduler.deliverOnReceived(ctx, res.dedupKey, nowMs) } catch (_: Exception) { false }
        return if (ok) Outcome(DeliveryConfirmDecision.DELIVER, res.timing, res.dedupKey, true)
        else Outcome(DeliveryConfirmDecision.SKIP_DELIVERY_FAILED, res.timing, res.dedupKey, false)
    }
}
