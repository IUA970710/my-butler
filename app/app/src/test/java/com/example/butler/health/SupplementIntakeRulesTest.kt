package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class SupplementIntakeRulesTest {
    private val mg = SupplementItem("s1", "镁", 200.0, "mg", 400.0, 1L)
    private val noTarget = SupplementItem("s2", "维C", 100.0, "mg", 0.0, 2L)
    private val log = SupplementLog("2026-12-31", "s1", 1000L, 200.0)

    @Test fun checkInUsesOwnDosageAndValidDateFinitePositiveTimeNeverInventsRecommendedDose() {
        val l = SupplementIntakeRules.checkIn(mg, "2026-12-31", 123L)!!
        assertEquals(SupplementLog("2026-12-31", "s1", 123L, 200.0), l)
        for (bad in listOf(mg.copy(dosage = 0.0), mg.copy(dosage = -1.0), mg.copy(dosage = Double.NaN), mg.copy(unit = ""), mg.copy(id = ""), mg.copy(targetAmount = -1.0))) assertNull(SupplementIntakeRules.checkIn(bad, "2026-12-31", 1L))
        for ((date, ts) in listOf("2026-13-1" to 1L, "2026-12-31 " to 1L, "" to 1L, "2026-12-31" to 0L, "2026-12-31" to -5L)) assertNull(SupplementIntakeRules.checkIn(mg, date, ts))
    }

    @Test fun sameSupplementProgressOnlyComparesSameUnitDoseToOptionalTarget() {
        val below = SupplementIntakeRules.summarize("2026-12-31", listOf(mg), listOf(log)).rows.single()
        assertEquals(SupplementCheckState.BELOW, below.state); assertEquals(200.0, below.totalDose!!, 0.0)
        val reached = SupplementIntakeRules.summarize("2026-12-31", listOf(mg), listOf(log, log.copy(takenAt = 2000L, dose = 250.0))).rows.single()
        assertEquals(SupplementCheckState.ACHIEVED, reached.state); assertEquals(450.0, reached.totalDose!!, 0.0)
        val no = SupplementIntakeRules.summarize("2026-12-31", listOf(noTarget), listOf(SupplementLog("2026-12-31", "s2", 1L, 100.0))).rows.single()
        assertEquals(SupplementCheckState.TAKEN_NO_TARGET, no.state); assertEquals(100.0, no.totalDose!!, 0.0)
    }

    @Test fun notTakenMissingOtherDayAndUnknownSupplementAreDistinctNoFalseAchievement() {
        val s = SupplementIntakeRules.summarize("2026-12-31", listOf(mg, noTarget), listOf(log.copy(date = "2026-12-30"), SupplementLog("2026-12-31", "deleted", 2L, 5.0)))
        assertEquals(2, s.rows.size); assertTrue(s.rows.all { it.state == SupplementCheckState.NOT_TAKEN })
        assertEquals(1, s.unlinkedLogCount); assertEquals(0, s.count(SupplementCheckState.ACHIEVED))
        val txt = SupplementIntakeRules.dailySummary("2026-12-31", listOf(mg, noTarget), listOf(log.copy(date = "2026-12-30"), SupplementLog("2026-12-31", "deleted", 2L, 5.0)))
        assertTrue(txt.contains("未打卡 2")); assertTrue(txt.contains("已删除补剂的旧打卡 1"))
        assertFalse(txt.contains("达到自设目标"))
    }

    @Test fun corruptedLogsOrInvalidItemsOrTargetsBecomeUnknownNotAchieved() {
        for (bad in listOf(log.copy(dose = 0.0), log.copy(dose = Double.NaN), log.copy(dose = -1.0), log.copy(takenAt = 0L))) {
            val s = SupplementIntakeRules.summarize("2026-12-31", listOf(mg), listOf(bad))
            assertEquals(SupplementCheckState.UNKNOWN, s.rows.single().state); assertNull(s.rows.single().totalDose); assertTrue(s.hasUnknown)
        }
        val badItem = SupplementIntakeRules.summarize("2026-12-31", listOf(mg.copy(targetAmount = Double.POSITIVE_INFINITY)), listOf(log))
        assertEquals(SupplementCheckState.UNKNOWN, badItem.rows.single().state)
        assertEquals("日期无效：无法汇总补剂打卡", SupplementIntakeRules.dailySummary("bad", listOf(mg), emptyList()))
        assertTrue(SupplementIntakeRules.dailySummary("2026-12-31", emptyList(), emptyList()).contains("没有可打卡项目"))
    }

    @Test fun overflowedDoseSumBecomesUnknownAndZeroTargetIsNeverAchieved() {
        val huge = log.copy(dose = Double.MAX_VALUE)
        val s = SupplementIntakeRules.summarize("2026-12-31", listOf(mg), listOf(huge, huge.copy(takenAt = 2L)))
        assertEquals(SupplementCheckState.UNKNOWN, s.rows.single().state); assertNull(s.rows.single().totalDose)
        assertNotEquals(SupplementCheckState.ACHIEVED, s.rows.single().state)
    }
}
