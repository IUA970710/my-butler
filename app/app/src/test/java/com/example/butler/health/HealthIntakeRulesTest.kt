package com.example.butler.health

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class HealthIntakeRulesTest {
    private val meal = MealEntry("m1", 1000L, "tx1", "shop|dish", "外卖A", NutritionFacts(50.0, 20.0, 10.0, 350.0))
    private val targets = DailyTargets(1800.0, 2200.0, 200.0, 300.0, 90.0, 150.0, 40.0, 80.0, true)

    @Test fun calibrationRequiresAllFourNonNegativeFiniteAndNotAllZero() {
        for (d in listOf(
            FoodDraft("", "", "", "", ""),
            FoodDraft("x", "-1", "2", "3", "4"),
            FoodDraft("x", "NaN", "2", "3", "4"),
            FoodDraft("x", "1", "Infinity", "3", "4"),
            FoodDraft("x", "0", "0", "0", "0")
        )) {
            val r = HealthIntakeRules.calibrate(meal, d, now = 2000L)
            assertFalse(r.isValid)
            assertNull(r.value)
        }
    }

    @Test fun calibrationProducesCalibratedSameMealIdentityWithRawTextPrecision() {
        val r = HealthIntakeRules.calibrate(meal, FoodDraft("ignored", "50.125", "20.25", "10.0", "350.5"), now = 2000L)
        assertTrue(r.isValid)
        val v = r.value!!
        assertEquals("m1", v.id); assertEquals(1000L, v.ts); assertEquals("tx1", v.txnId)
        assertEquals("shop|dish", v.dishKey); assertEquals("外卖A", v.name)
        assertEquals(NutritionPrecision.CALIBRATED, v.precision); assertEquals(2000L, v.calibratedAt)
        assertEquals(NutritionFacts(50.125, 20.25, 10.0, 350.5), v.facts)
    }

    @Test fun calibrationDraftRoundTripsExistingCalibratedValues() {
        val calibrated = meal.copy(facts = NutritionFacts(12.5, 3.0, 0.0, 77.0), precision = NutritionPrecision.CALIBRATED, calibratedAt = 1500L)
        val d = HealthIntakeRules.calibrationDraft(calibrated)
        assertEquals("12.5", d.carb); assertEquals("3", d.protein); assertEquals("0", d.fat); assertEquals("77", d.kcal)
        assertEquals(calibrated, HealthIntakeRules.calibrate(calibrated, d, now = 3000L).value!!.copy(calibratedAt = 1500L))
    }

    @Test fun estimatesAreNeverPresentedAsCalibratedMeasurements() {
        val estimated = meal.copy(facts = NutritionFacts(1.0, 1.0, 1.0, 17.0), precision = NutritionPrecision.ESTIMATED)
        assertTrue(HealthIntakeRules.isUsable(estimated))
        assertFalse(HealthIntakeRules.isCalibrated(estimated))
        assertEquals("ESTIMATED", HealthIntakeRules.precisionLabel(estimated.precision))
        assertEquals("CALIBRATED", HealthIntakeRules.precisionLabel(NutritionPrecision.CALIBRATED))
    }

    @Test fun ledgerSumsEveryMealAndKeepsPerEntryValues() {
        val second = MealEntry("m2", 2000L, "tx2", "shop|other", "外卖B", NutritionFacts(carbG = 30.0, proteinG = 10.0, fatG = 5.0, kcal = 205.0))
        val s = HealthIntakeRules.summarize("2026-12-31", listOf(meal, second), targets)
        assertNotNull(s.totals); assertEquals(2, s.validEntries.size); assertEquals(0, s.excludedCount)
        assertEquals(NutritionFacts(80.0, 30.0, 15.0, 555.0), s.totals!!)
        assertEquals(NutrientBand.BELOW, s.band("carb")); assertEquals(NutrientBand.BELOW, s.band("protein")); assertEquals(NutrientBand.BELOW, s.band("fat")); assertEquals(NutrientBand.BELOW, s.band("kcal"))
        assertEquals(listOf("m1", "m2"), s.validEntries.map { it.id })
    }

    @Test fun boundsAreInclusiveAndZeroMeansNoLimitOnThatSide() {
        val exactly = DailyTargets(carbMin = 10.0, carbMax = 10.0, proteinMin = 5.0, proteinMax = 0.0, enabled = true)
        val s = HealthIntakeRules.summarize("d", listOf(meal.copy(facts = NutritionFacts(10.0, 999.0, 0.0, 0.0))), exactly)
        assertEquals(NutrientBand.WITHIN, s.band("carb")); assertEquals(NutrientBand.WITHIN, s.band("protein")); assertEquals(NutrientBand.NO_TARGET, s.band("fat")); assertEquals(NutrientBand.NO_TARGET, s.band("kcal"))
    }

    @Test fun disabledTargetsNeverEmitAchievementOrMedicalJudgement() {
        val s = HealthIntakeRules.summarize("d", listOf(meal), targets.copy(enabled = false))
        for (k in listOf("carb", "protein", "fat", "kcal")) assertEquals(NutrientBand.DISABLED, s.band(k))
        assertFalse(s.hasActiveVerdict)
        assertEquals(NutritionFacts(50.0, 20.0, 10.0, 350.0), s.totals)
    }

    @Test fun emptyDayIsUnknownNotZeroConsumption() {
        val s = HealthIntakeRules.summarize("d", emptyList(), targets)
        assertNull(s.totals); assertEquals(0, s.validEntries.size); assertFalse(s.isComplete)
        for (k in listOf("carb", "protein", "fat", "kcal")) assertEquals(NutrientBand.UNKNOWN, s.band(k))
    }

    @Test fun malformedOrAllZeroRowsAreExcludedAndFlagPartialSoNoFalseOverUnderVerdict() {
        val badNeg = meal.copy(id = "bad1", facts = NutritionFacts(-1.0, 2.0, 3.0, 4.0))
        val badNaN = meal.copy(id = "bad2", facts = NutritionFacts(Double.NaN, 2.0, 3.0, 4.0))
        val allZero = meal.copy(id = "bad3", facts = NutritionFacts(0.0, 0.0, 0.0, 0.0))
        val blank = meal.copy(id = "bad4", name = "   ")
        val s = HealthIntakeRules.summarize("d", listOf(meal, badNeg, badNaN, allZero, blank), targets)
        assertEquals(1, s.validEntries.size); assertEquals(4, s.excludedCount); assertFalse(s.isComplete)
        assertEquals(NutritionFacts(50.0, 20.0, 10.0, 350.0), s.totals)
        for (k in listOf("carb", "protein", "fat", "kcal")) assertEquals(NutrientBand.UNKNOWN, s.band(k))
    }

    @Test fun legacyReversedBoundsAreNotEvaluatedAsAchievement() {
        val invalid = targets.copy(carbMin = 300.0, carbMax = 200.0)
        val s = HealthIntakeRules.summarize("d", listOf(meal), invalid)
        assertEquals(NutrientBand.UNKNOWN, s.band("carb")); assertTrue(s.invalidTargetKeys.contains("carb"))
        assertEquals(NutrientBand.BELOW, s.band("kcal")) // independent other row still valid
    }

    @Test fun extremesOverflowingFiniteInputsBecomeUnknownRatherThanInfinityTotals() {
        val huge = meal.copy(id = "huge", facts = NutritionFacts(Double.MAX_VALUE, 0.0, 0.0, 0.0))
        val s = HealthIntakeRules.summarize("d", listOf(meal, huge), targets)
        assertFalse(s.isComplete); assertNull(s.totals)
        assertEquals(2, s.excludedCount)
        assertEquals(NutrientBand.UNKNOWN, s.band("carb"))
    }
}
