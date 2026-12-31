package com.example.butler.health

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.util.Calendar

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class WorkoutPlanStoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    @Before fun reset() { prefs.edit().clear().commit() }
    private val doneNow: Long get() = Calendar.getInstance().apply { set(2026, Calendar.JANUARY, 5, 12, 0, 0); set(Calendar.MILLISECOND, 0) }.timeInMillis
    private fun plan(id: String = "p1", type: WorkoutType = WorkoutType.BODYWEIGHT, weight: Double? = null, days: String = "5,1", updated: Long = 100L, name: String = " 我的训练 ") = WorkoutPlan(id, name, type, 3, 10, weight, days, " 自选计划 ", updated)

    @Test fun checkedPlanCreateEditKeepsIdentityAndDoesNotAcceptInvalidOrDuplicateRows() {
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveWorkoutPlanChecked(ctx, plan(days="1,1")))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveWorkoutPlanChecked(ctx, plan(type = WorkoutType.WEIGHTED, weight = 0.0)))
        assertTrue(HealthStore.workoutPlans(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan()))
        val first = HealthStore.workoutPlans(ctx).single()
        assertEquals("我的训练", first.name); assertEquals("1,5", first.targetDays); assertEquals("自选计划", first.note)
        val other = plan(id="p2", type=WorkoutType.WEIGHTED, weight=20.0, updated=101L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, other))
        val edit = first.copy(name="调整后", reps=12, targetDays="2,4,6", updatedAt=200L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, edit))
        assertEquals(listOf(edit, other.copy(name="我的训练", targetDays="1,5", note="自选计划")), HealthStore.workoutPlans(ctx))
    }

    @Test fun completionIsIdempotentScheduledOnlySnapshotsPlanAndUndoLeavesOthers() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan(days="1,3,5")))
        // 2025-12-30周二（已过去）不在用户计划内，不记。
        assertEquals(HealthWriteResult.FAILED, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2025-12-30", doneNow))
        assertEquals(HealthWriteResult.FAILED, HealthStore.completeWorkoutPlanChecked(ctx, "missing", "2026-01-05", doneNow))
        assertEquals("计划日但未来还未发生不得预打卡", HealthWriteResult.FAILED, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-07", doneNow))
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-05", doneNow))
        val only = HealthStore.workoutLogs(ctx).single()
        assertEquals("plan:p1:2026-01-05", only.id); assertEquals(3, only.sets); assertEquals(10, only.reps); assertNull(only.kcal); assertEquals("PLAN", only.source); assertNull(only.weightKg)
        assertEquals(HealthWriteResult.OK, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-05", doneNow + 1000L))
        assertEquals(listOf(only), HealthStore.workoutLogs(ctx))
        val manual = WorkoutLog("manual-rice", 500L, WorkoutType.CYCLING, kcal=123.0, source="IGPSPORT")
        HealthStore.addWorkoutLog(ctx, manual)
        // 调整计划不回写已完成快照。
        val edited = plan(days="1,3,5", updated=300L).copy(name="升级计划", sets=5, reps=8)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, edited))
        assertEquals(only, HealthStore.workoutLogs(ctx).first { it.id == only.id })
        assertEquals(HealthWriteResult.OK, HealthStore.undoWorkoutPlanChecked(ctx, "p1", "2026-01-05"))
        assertEquals(listOf(manual), HealthStore.workoutLogs(ctx))
        assertEquals(0, HealthStore.workoutLogs(ctx).count { it.id == WorkoutPlanRules.logId("p1", "2026-01-05") })
        assertEquals(HealthWriteResult.FAILED, HealthStore.undoWorkoutPlanChecked(ctx, "p1", "2026-01-05"))
    }

    @Test fun deletingPlanDoesNotEraseCompletedHistoryAndRepeatDeleteFails() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan(days="1")))
        assertEquals(HealthWriteResult.OK, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-05", doneNow))
        val done = HealthStore.workoutLogs(ctx).single()
        assertEquals(HealthWriteResult.OK, HealthStore.deleteWorkoutPlanChecked(ctx, "p1"))
        assertTrue(HealthStore.workoutPlans(ctx).isEmpty()); assertEquals(listOf(done), HealthStore.workoutLogs(ctx))
        assertEquals(HealthWriteResult.FAILED, HealthStore.deleteWorkoutPlanChecked(ctx, "p1"))
        assertEquals(HealthWriteResult.FAILED, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-12", doneNow))
        assertEquals(HealthWriteResult.OK, HealthStore.undoWorkoutPlanChecked(ctx, "p1", "2026-01-05"))
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }
    @Test fun estimateAttachesOnlyToOwnedPlanCheckinAndMissingInputsOrUndoNeverLeaveBogusCalories() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan(type=WorkoutType.WEIGHTED, weight=20.0, days="1")))
        // 未打卡不能凭计划直接写估算日志。
        assertEquals(HealthWriteResult.FAILED, HealthStore.estimateCompletedWorkoutChecked(ctx, "p1", "2026-01-05", 80.0, 45.0))
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.completeWorkoutPlanChecked(ctx, "p1", "2026-01-05", doneNow))
        val base = HealthStore.workoutLogs(ctx).single(); assertNull(base.kcal); assertEquals("PLAN", base.source)
        for ((w, m) in listOf<Pair<Double?, Double?>>(null to 45.0, 0.0 to 45.0, 80.0 to null, 80.0 to 0.0, Double.NaN to 45.0, 80.0 to 1440.1)) {
            assertEquals(HealthWriteResult.FAILED, HealthStore.estimateCompletedWorkoutChecked(ctx, "p1", "2026-01-05", w, m))
            assertEquals(listOf(base), HealthStore.workoutLogs(ctx))
        }
        assertEquals(HealthWriteResult.FAILED, HealthStore.estimateCompletedWorkoutChecked(ctx, "p1", "2026-01-06", 80.0, 45.0))
        assertEquals(HealthWriteResult.OK, HealthStore.estimateCompletedWorkoutChecked(ctx, "p1", "2026-01-05", 80.0, 45.0))
        val estimated = HealthStore.workoutLogs(ctx).single()
        assertEquals(220.8, estimated.kcal!!, 0.0); assertEquals(45.0, estimated.durationMin!!, 0.0); assertEquals("PLAN_ESTIMATED", estimated.source)
        assertEquals(base.id, estimated.id); assertEquals(base.sets, estimated.sets); assertEquals(base.reps, estimated.reps); assertEquals(20.0, estimated.weightKg!!, 0.0)
        // 用户纠正时长：原位重算，仍保留同计划和快照组次。
        assertEquals(HealthWriteResult.OK, HealthStore.estimateCompletedWorkoutChecked(ctx, "p1", "2026-01-05", 80.0, 60.0))
        val corrected = HealthStore.workoutLogs(ctx).single(); assertEquals(294.3, corrected.kcal!!, 0.0); assertEquals(60.0, corrected.durationMin!!, 0.0)
        assertEquals(HealthWriteResult.OK, HealthStore.undoWorkoutPlanChecked(ctx, "p1", "2026-01-05"))
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }
}
