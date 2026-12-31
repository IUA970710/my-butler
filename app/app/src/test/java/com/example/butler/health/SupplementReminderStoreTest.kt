package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class) @Config(sdk = [35])
class SupplementReminderStoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val eta = 10_000_000L
    private val now = eta + 1000L
    @Before fun reset() { prefs.edit().clear().commit() }

    @Test fun detectedTransitionPersistsExactlyOnePendingAndSameFrameDoesNotDuplicate() {
        val tr = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), "c1", eta, now)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, tr))
        assertEquals(tr.upserts, HealthStore.reminderStates(ctx))
        val again = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), "c1", eta, now + 1)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, again))
        assertEquals(1, HealthStore.reminderStates(ctx).size)
    }

    @Test fun etaChangeAtomicallyRemovesOwnStaleAndUpsertsNewWhileOtherTypesSurvive() {
        val other = ReminderState(ReminderType.EXERCISE_DUE, eta + 5L, dedupKey = "exercise:c9")
        HealthStore.saveReminderState(ctx, other)
        val first = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), "c1", eta, now)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, first))
        val newEta = eta + 600_000L
        val change = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), "c1", newEta, now)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, change))
        val states = HealthStore.reminderStates(ctx)
        assertEquals(2, states.size); assertTrue(other in states)
        val pending = states.single { it.type == ReminderType.SUPPLEMENT }
        assertEquals(newEta + SupplementReminderRules.DELAY_MS, pending.scheduledAt)
        assertFalse(states.any { it.dedupKey == first.upserts.single().dedupKey })
        // 取消只撤pending，已发证据留下。
        val fired = SupplementReminderRules.markFired(pending, pending.dedupKey, pending.scheduledAt + 1)!!
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(fired), emptySet(), false)))
        val cancel = SupplementReminderRules.onCancelled(HealthStore.reminderStates(ctx), "c1")
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, cancel))
        assertEquals(fired, HealthStore.reminderStates(ctx).single { it.type == ReminderType.SUPPLEMENT })
        // 取消/确认后迟到重复转换不清证据。
        val repeated = SupplementReminderRules.onCancelled(HealthStore.reminderStates(ctx), "c1")
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, repeated))
        assertEquals(fired, HealthStore.reminderStates(ctx).single { it.type == ReminderType.SUPPLEMENT })
        val ack = SupplementReminderRules.markAcked(fired, fired.dedupKey, fired.firedAt!! + 10)!!
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(ack), emptySet(), false)))
        assertEquals(ack, HealthStore.reminderStates(ctx).single { it.type == ReminderType.SUPPLEMENT })
    }

    @Test fun invalidStatesRejectedBeforeAnyCommitAndFailedCommitRestoresWholeOldList() {
        val valid = SupplementReminderRules.onDetected(emptyList(), "c1", eta, now)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, valid))
        val before = HealthStore.reminderStates(ctx)
        val p = before.single()
        val invalid = listOf(p.copy(type = ReminderType.EXERCISE_DUE), p.copy(scheduledAt = 0L), p.copy(firedAt = 0L), p.copy(firedAt = p.scheduledAt, ackedAt = p.scheduledAt - 1), p.copy(dedupKey = "other"), p.copy(ackedAt = p.scheduledAt + 1))
        for (bad in invalid) assertEquals(HealthWriteResult.FAILED, HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(bad), emptySet(), false)))
        assertEquals(before, HealthStore.reminderStates(ctx))
        val change = SupplementReminderRules.onDetected(before, "c1", eta + 600_000L, now)
        assertEquals(HealthWriteResult.FAILED, HealthStore.applyReminderChanges(FailingWriteContext(ctx), change))
        assertEquals(before, HealthStore.reminderStates(ctx))
        val next = SupplementReminderRules.onDetected(HealthStore.reminderStates(ctx), "c1", eta + 600_000L, now)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, next))
        assertEquals(next.upserts.single(), HealthStore.reminderStates(ctx).single())
    }

    @Test fun maxCapacityRejectsNewButEditingExistingStillWorks() {
        val p = SupplementReminderRules.onDetected(emptyList(), "c1", eta, now).upserts.single()
        val fs = ""
        val rows = (0 until 2000).map { i -> listOf("SUPPLEMENT", p.scheduledAt.toString(), "", "", if (i == 0) p.dedupKey else "supplement:old$i:1") }
        prefs.edit().putString(HealthStore.KEY_REMINDER_STATE, rows.joinToString("") { it.joinToString(fs) }).commit()
        val fresh = SupplementReminderRules.onDetected(emptyList(), "new", eta, now)
        assertEquals(HealthWriteResult.LIMIT_REACHED, HealthStore.applyReminderChanges(ctx, fresh))
        assertEquals(2000, HealthStore.reminderStates(ctx).size)
        val acked = SupplementReminderRules.markFired(p, p.dedupKey, p.scheduledAt + 1)!!
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(ctx, ReminderTransition(listOf(acked), emptySet(), false)))
        assertEquals(2000, HealthStore.reminderStates(ctx).size)
        assertEquals(acked, HealthStore.reminderStates(ctx).first())
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences = FailingPrefs(realBase.getSharedPreferences(name, mode))
    }
    private class FailingPrefs(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor { val real = base.edit(); return object : SharedPreferences.Editor by real {
            override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key, value); return this }
            override fun commit(): Boolean { real.commit(); return false }
        } }
    }
}
