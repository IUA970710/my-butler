package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

/**
 * 「实际到手」纯规则行为验证：只认本机订单的送达终态证据，不按 ETA 估算；缺证据不判断、不推造已到手。
 * 纯 JVM：不依赖 Android/Context/存储/通知。
 */
class SupplementDeliveryRulesTest {
    private val eta = 10_000_000L
    private val plannedAt = eta + SupplementReminderRules.DELAY_MS
    private val capture = "pkg|order-1"

    private fun plan(
        captureId: String = capture,
        at: Long = plannedAt,
        firedAt: Long? = null,
        ackedAt: Long? = null
    ) = ReminderState(
        ReminderType.SUPPLEMENT, at, firedAt = firedAt, ackedAt = ackedAt,
        dedupKey = SupplementReminderRules.dedupKey(captureId, at)
    )

    @Test fun onlyDeliveredOrCompletedPhaseCountsAsActuallyReceived() {
        assertTrue(SupplementDeliveryRules.isReceivedPhase(DeliveryEvidencePhase.DELIVERED))
        assertTrue(SupplementDeliveryRules.isReceivedPhase(DeliveryEvidencePhase.COMPLETED))
        assertFalse(SupplementDeliveryRules.isReceivedPhase(DeliveryEvidencePhase.SCHEDULED))
        assertFalse(SupplementDeliveryRules.isReceivedPhase(DeliveryEvidencePhase.CANCELED))
        assertFalse(SupplementDeliveryRules.isReceivedPhase(DeliveryEvidencePhase.UNKNOWN))
        assertFalse("读不到记录就是没有证据，不能算到手", SupplementDeliveryRules.isReceivedPhase(null))
    }

    @Test fun canceledScheduledUnknownOrMissingEvidenceNeverProducesDeliverDecision() {
        val states = listOf(plan())
        for (phase in listOf(DeliveryEvidencePhase.CANCELED, DeliveryEvidencePhase.SCHEDULED, DeliveryEvidencePhase.UNKNOWN)) {
            val res = SupplementDeliveryRules.confirm(states, capture, phase, plannedAt)
            assertEquals(DeliveryConfirmDecision.SKIP_NOT_RECEIVED, res.decision)
            assertEquals("未到手不得留下可投递的键", "", res.dedupKey)
        }
        val missing = SupplementDeliveryRules.confirm(states, capture, null, plannedAt)
        assertEquals(DeliveryConfirmDecision.SKIP_NO_EVIDENCE, missing.decision)
        assertEquals("", missing.dedupKey)
        assertFalse("缺证据不得推出已到手", missing.decision == DeliveryConfirmDecision.DELIVER)
    }

    @Test fun deliveredEvidenceMakesOwnPendingPlanDeliverableAndNeverTouchesOtherCapture() {
        val other = plan(captureId = "pkg|order-10")
        val states = listOf(plan(), other)
        val res = SupplementDeliveryRules.confirm(states, capture, DeliveryEvidencePhase.DELIVERED, plannedAt)
        assertEquals(DeliveryConfirmDecision.DELIVER, res.decision)
        assertEquals(SupplementReminderRules.dedupKey(capture, plannedAt), res.dedupKey)
        assertEquals(plannedAt, res.plannedAt)
        assertEquals(DeliveryTiming.AT_PLAN, res.timing)
        assertEquals("别的单不能被同前缀误命中", 1, SupplementDeliveryRules.plans(states, capture).size)
        assertEquals("空 capture 不能命中任何计划", 0, SupplementDeliveryRules.plans(states, "").size)
        assertEquals("纯规则不改任何状态，触发证据由真实通道写", listOf(plan(), other), states)
    }

    @Test fun secondConfirmationForSameCaptureIsIdempotentAndNeverDeliversAgain() {
        val fired = plan(firedAt = plannedAt + 5)
        val acked = plan(firedAt = plannedAt + 5, ackedAt = plannedAt + 60)
        for (done in listOf(fired, acked)) {
            val res = SupplementDeliveryRules.confirm(listOf(done), capture, DeliveryEvidencePhase.DELIVERED, plannedAt + 100)
            assertEquals(DeliveryConfirmDecision.SKIP_ALREADY_HANDLED, res.decision)
            assertNull(SupplementDeliveryRules.pendingPlan(listOf(done), capture))
        }
        // 同一 capture 二次确认：第一次可投，第二次因已有触发证据而跳过，不重复打扰。
        val first = SupplementDeliveryRules.confirm(listOf(plan()), capture, DeliveryEvidencePhase.DELIVERED, plannedAt + 100)
        assertEquals(DeliveryConfirmDecision.DELIVER, first.decision)
        val again = SupplementDeliveryRules.confirm(listOf(plan(firedAt = plannedAt + 100)), capture, DeliveryEvidencePhase.DELIVERED, plannedAt + 200)
        assertEquals(DeliveryConfirmDecision.SKIP_ALREADY_HANDLED, again.decision)
    }

    @Test fun earlyReceiptBeforeEtaPlusThirtyAndLateReceiptBeyondMaxLateWindowBothRemainDeliverable() {
        val states = listOf(plan())
        val earlyNow = eta + 60_000L
        assertTrue("提前到手的证据时刻早于 ETA+30 计划时刻", earlyNow < plannedAt)
        val early = SupplementDeliveryRules.confirm(states, capture, DeliveryEvidencePhase.DELIVERED, earlyNow)
        assertEquals(DeliveryConfirmDecision.DELIVER, early.decision)
        assertEquals(DeliveryTiming.BEFORE_PLAN, early.timing)
        val lateNow = plannedAt + SupplementReminderRules.MAX_LATE_MS + 60_000L
        val late = SupplementDeliveryRules.confirm(states, capture, DeliveryEvidencePhase.COMPLETED, lateNow)
        assertEquals("延后到手证据到达也照常投递", DeliveryConfirmDecision.DELIVER, late.decision)
        assertEquals(DeliveryTiming.AFTER_PLAN, late.timing)
        // 对照：ETA 计划路径对同一超时窗口仍按既有语义拒绝，不因新增通路被改写。
        assertEquals(ReminderFireDecision.SKIP_STALE, SupplementReminderRules.shouldFire(states.single(), states.single().dedupKey, lateNow))
        assertEquals(ReminderFireDecision.DELIVER, SupplementReminderRules.shouldFire(states.single(), states.single().dedupKey, plannedAt))
    }

    @Test fun missingPlanForCaptureNeverDeliversEvenWithRealDeliveryEvidence() {
        val res = SupplementDeliveryRules.confirm(listOf(plan(captureId = "pkg|order-other")), capture, DeliveryEvidencePhase.DELIVERED, plannedAt)
        assertEquals(DeliveryConfirmDecision.SKIP_NO_PLAN, res.decision)
        assertEquals("", res.dedupKey)
        assertFalse(SupplementDeliveryRules.isDeliverableState(null, "supplement:x:1"))
        assertTrue(SupplementDeliveryRules.isDeliverableState(plan(), SupplementReminderRules.dedupKey(capture, plannedAt)))
        assertFalse(SupplementDeliveryRules.isDeliverableState(plan(firedAt = plannedAt + 1), SupplementReminderRules.dedupKey(capture, plannedAt)))
    }
}
