package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class SupplementReminderRulesTest {
    private val eta = 10_000_000L
    private val at = eta + 30 * 60_000L
    private val pending = ReminderState(ReminderType.SUPPLEMENT, at, dedupKey = SupplementReminderRules.dedupKey("c1", at))
    private val now = eta + 1_000L

    @Test fun etaPlusThirtyMinutesMatchesExistingHookAndRejectsInvalidOrOverflow() {
        assertEquals(HealthHooks.supplementReminderAt(eta), SupplementReminderRules.remindAt(eta))
        assertEquals(HealthHooks.supplementReminderAt(eta), at)
        assertNull(SupplementReminderRules.remindAt(0L)); assertNull(SupplementReminderRules.remindAt(-1L)); assertNull(SupplementReminderRules.remindAt(Long.MAX_VALUE - 5L))
    }

    @Test fun detectionSchedulesExactlyOneAndRepeatedSameFrameIsIdempotent() {
        val a = SupplementReminderRules.onDetected(emptyList(), "c1", eta, now)
        assertTrue(a.schedule); assertEquals(listOf(pending), a.upserts); assertTrue(a.removeKeys.isEmpty())
        val b = SupplementReminderRules.onDetected(listOf(pending), "c1", eta, now + 50L)
        assertFalse(b.schedule); assertTrue(b.upserts.isEmpty()); assertTrue(b.removeKeys.isEmpty())
    }

    @Test fun etaChangeReplacesOnlyOwnStalePendingWithNewKeyAndSchedulesNewTime() {
        val other = ReminderState(ReminderType.EXERCISE_DUE, at, dedupKey = "other")
        val newEta = eta + 600_000L; val newAt = newEta + 30 * 60_000L
        val tr = SupplementReminderRules.onDetected(listOf(other, pending), "c1", newEta, now)
        assertTrue(tr.schedule); assertEquals(setOf(pending.dedupKey), tr.removeKeys)
        assertEquals(1, tr.upserts.size); assertEquals(newAt, tr.upserts.single().scheduledAt)
        assertEquals(SupplementReminderRules.dedupKey("c1", newAt), tr.upserts.single().dedupKey)
        assertEquals(ReminderType.SUPPLEMENT, tr.upserts.single().type); assertNull(tr.upserts.single().firedAt)
    }

    @Test fun pastOrOverflowEtaCancelsOldPendingButNeverSchedulesNew() {
        // 送达ETA已过且提醒时刻也不晚于now（或ETA非法/加30min溢出）时不能排到过去/立即假触发。
        for (bad in listOf(now - SupplementReminderRules.DELAY_MS, now - SupplementReminderRules.DELAY_MS - 1L, 0L, Long.MAX_VALUE)) {
            val tr = SupplementReminderRules.onDetected(listOf(pending), "c1", bad, now)
            assertFalse(tr.schedule); assertTrue(tr.upserts.isEmpty()); assertEquals(setOf(pending.dedupKey), tr.removeKeys)
        }
    }

    @Test fun cancellationOnlyWithdrawsPendingAndNeverErasesFiredOrAckedEvidence() {
        val c = SupplementReminderRules.onCancelled(listOf(pending), "c1")
        assertEquals(setOf(pending.dedupKey), c.removeKeys); assertFalse(c.schedule)
        val fired = pending.copy(firedAt = at + 1)
        val acked = fired.copy(ackedAt = at + 2)
        for (done in listOf(fired, acked)) { val r = SupplementReminderRules.onCancelled(listOf(done), "c1"); assertTrue(r.removeKeys.isEmpty()); assertFalse(r.schedule) }
        // 已触发后即使ETA变化/页面迟到重读也不重新安排第二次。
        val again = SupplementReminderRules.onDetected(listOf(fired), "c1", eta + 999_999L, at + 10)
        assertFalse(again.schedule); assertTrue(again.upserts.isEmpty()); assertTrue(again.removeKeys.isEmpty())
    }

    @Test fun fireDecisionHandlesEarlyCancelledDuplicateStaleAndHonestMarkFired() {
        assertNull(SupplementReminderRules.markFired(null, pending.dedupKey, at))
        assertEquals(ReminderFireDecision.SKIP_CANCELLED, SupplementReminderRules.shouldFire(null, pending.dedupKey, at))
        assertEquals(ReminderFireDecision.SKIP_CANCELLED, SupplementReminderRules.shouldFire(pending, pending.dedupKey + "x", at))
        assertEquals(ReminderFireDecision.SKIP_NOT_DUE, SupplementReminderRules.shouldFire(pending, pending.dedupKey, at - 1))
        assertEquals(ReminderFireDecision.DELIVER, SupplementReminderRules.shouldFire(pending, pending.dedupKey, at))
        val fired = SupplementReminderRules.markFired(pending, pending.dedupKey, at + 5)!!
        assertEquals(at + 5, fired.firedAt); assertEquals(ReminderFireDecision.SKIP_DUPLICATE, SupplementReminderRules.shouldFire(fired, pending.dedupKey, at + 6))
        assertNull(SupplementReminderRules.markFired(fired, pending.dedupKey, at + 7))
        assertEquals(ReminderFireDecision.SKIP_STALE, SupplementReminderRules.shouldFire(pending, pending.dedupKey, at + SupplementReminderRules.MAX_LATE_MS + 1))
        assertNull(SupplementReminderRules.markFired(pending, pending.dedupKey, at + SupplementReminderRules.MAX_LATE_MS + 1))
    }

    @Test fun acknowledgementRequiresActuallyFiredAndCannotBeRepeatedOrBackdated() {
        assertNull(SupplementReminderRules.markAcked(pending, pending.dedupKey, at + 1))
        val fired = pending.copy(firedAt = at + 5)
        assertNull(SupplementReminderRules.markAcked(fired, pending.dedupKey, at + 4))
        val ack = SupplementReminderRules.markAcked(fired, pending.dedupKey, at + 6)!!
        assertEquals(at + 6, ack.ackedAt)
        assertNull(SupplementReminderRules.markAcked(ack, pending.dedupKey, at + 7))
    }
}
