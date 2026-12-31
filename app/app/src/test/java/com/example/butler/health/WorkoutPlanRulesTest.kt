package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class WorkoutPlanRulesTest {
    private fun plan(type: WorkoutType = WorkoutType.BODYWEIGHT, sets: Int = 3, reps: Int = 10, weight: Double? = null, days: String = "1,3,5", name: String = " 自重训练 ", note: String = " 自选 ") = WorkoutPlan("p1", name, type, sets, reps, weight, days, note, 100L)

    @Test fun weekdaysAreCanonicalAndUserChosenOnly() {
        assertEquals("1", WorkoutPlanRules.canonicalDays(" 1 ")); assertEquals("1,3,5", WorkoutPlanRules.canonicalDays("5,1,3"))
        for (bad in listOf("", "0", "8", "1,1", "Mon", "1,,2x", "１")) assertNull(bad, WorkoutPlanRules.canonicalDays(bad))
        assertEquals(1, WorkoutPlanRules.weekday("2026-01-05")); assertEquals(7, WorkoutPlanRules.weekday("2026-01-11")); assertNull(WorkoutPlanRules.weekday("2026-02-30")); assertNull(WorkoutPlanRules.weekday("2026-1-5"))
        val p = plan(days = "1,3,5")
        assertTrue(WorkoutPlanRules.appliesOn(p, "2026-01-05")); assertFalse(WorkoutPlanRules.appliesOn(p, "2026-01-06")); assertFalse(WorkoutPlanRules.appliesOn(p, "bad"))
    }

    @Test fun validationDoesNotTruncateOrInventIncompatibleLoads() {
        assertEquals(emptyMap<String, String>(), WorkoutPlanRules.validate(plan()))
        for (bad in listOf(plan(name="   "), plan(sets=0), plan(sets=101), plan(reps=0), plan(reps=1001), plan(weight=10.0), plan(days="1,1"), plan(name="x".repeat(61)), plan(note="x".repeat(301)))) {
            assertTrue(WorkoutPlanRules.validate(bad).isNotEmpty())
        }
        assertTrue(WorkoutPlanRules.validate(plan(WorkoutType.WEIGHTED, weight = null)).containsKey("weightKg"))
        assertTrue(WorkoutPlanRules.validate(plan(WorkoutType.WEIGHTED, weight = Double.NaN)).containsKey("weightKg"))
        assertTrue(WorkoutPlanRules.validate(plan(WorkoutType.WEIGHTED, weight = 0.0)).containsKey("weightKg"))
        assertTrue(WorkoutPlanRules.validate(plan(WorkoutType.CYCLING)).containsKey("type"))
        assertNotNull(WorkoutPlanRules.normalize(plan(WorkoutType.WEIGHTED, weight = 20.0)))
        val clean = WorkoutPlanRules.normalize(plan())!!
        assertEquals("自重训练", clean.name); assertEquals("自选", clean.note); assertEquals("1,3,5", clean.targetDays)
    }

    @Test fun completionSnapshotIsStableAndDoesNotPretendCaloriesEstimated() {
        val p = plan(WorkoutType.WEIGHTED, sets=4, reps=8, weight=20.0, days="1,3")
        val log = WorkoutPlanRules.snapshot(p, "2026-01-05")!!
        assertEquals("plan:p1:2026-01-05", log.id); assertEquals("PLAN", log.source); assertNull(log.kcal); assertEquals(4, log.sets); assertEquals(8, log.reps); assertEquals(20.0, log.weightKg!!, 0.0); assertEquals(WorkoutType.WEIGHTED, log.type)
        assertEquals(log.id, WorkoutPlanRules.snapshot(p.copy(name="后来改名"), "2026-01-05")!!.id)
        assertNull(WorkoutPlanRules.snapshot(p, "2026-01-06")); assertNull(WorkoutPlanRules.snapshot(plan(sets=0), "2026-01-05")); assertNull(WorkoutPlanRules.snapshot(p, "bad"))
    }
}
