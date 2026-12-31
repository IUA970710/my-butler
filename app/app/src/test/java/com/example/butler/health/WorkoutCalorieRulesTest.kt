package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class WorkoutCalorieRulesTest {
    private fun bw(sets: Int = 3, reps: Int = 10, minutes: Double? = 30.0, reported: Double? = null) = WorkoutDraft(WorkoutType.BODYWEIGHT, sets, reps, null, minutes, reportedKcal = reported)
    private fun wt(load: Double? = 20.0, sets: Int = 4, reps: Int = 8, minutes: Double? = 45.0, reported: Double? = null) = WorkoutDraft(WorkoutType.WEIGHTED, sets, reps, load, minutes, reportedKcal = reported)

    @Test fun reportedValueIsPassedThroughAndNeverMislabeledAsFormulaEstimate() {
        val r = WorkoutCalorieRules.estimate(bw(reported = 548.0), null)
        assertEquals(WorkoutEnergyBasis.REPORTED, r.basis); assertEquals(548.0, r.kcal!!, 0.0); assertNull(r.met); assertFalse(r.reason.contains("MET ×"))
        assertEquals("BODYWEIGHT:REPORTED", r.source)
        // 即使有体重也优先使用明确上报值。
        assertEquals(WorkoutEnergyBasis.REPORTED, WorkoutCalorieRules.estimate(wt(reported = 250.0, minutes = null), 80.0).basis)
    }

    @Test fun bodyweightAndWeightedUseDocumentedMetWeightAndActualDurationOnly() {
        val body = WorkoutCalorieRules.estimate(bw(), 70.0)
        assertEquals(WorkoutEnergyBasis.ESTIMATED, body.basis); assertEquals(3.8, body.met!!, 0.0); assertEquals(70.0, body.weightKg!!, 0.0); assertEquals(30.0, body.minutes!!, 0.0)
        assertEquals("COMPENDIUM_2024:02022", body.source); assertTrue(body.reason.contains("不是实测消耗")); assertEquals(139.7, body.kcal!!, 0.0)
        // 同一体重时长，组数次数变化不偷造精确增量；快照仍校验并保存这些事实。
        assertEquals(body.kcal!!, WorkoutCalorieRules.estimate(bw(sets=5,reps=20), 70.0).kcal!!, 0.0)
        val weighted = WorkoutCalorieRules.estimate(wt(), 80.0)
        assertEquals(WorkoutEnergyBasis.ESTIMATED, weighted.basis); assertEquals(3.5, weighted.met!!, 0.0); assertEquals("COMPENDIUM_2024:02054", weighted.source); assertEquals(220.8, weighted.kcal!!, 0.0)
        // P1：额外负重参与透明外功项，仍不是已实测的机械功/消耗。
        assertTrue(WorkoutCalorieRules.estimate(wt(load=40.0), 80.0).kcal!! > weighted.kcal!!)
        assertEquals(640.0, weighted.volumeLoadKg!!, 0.0); assertTrue(weighted.extraWorkKcal!! > 0.0)
        assertTrue(weighted.reason.contains("外功估算") && weighted.reason.contains("0.5m"))
    }

    @Test fun missingOrInvalidWeightSetsRepsLoadDurationReportedNeverDefaultOrInvent() {
        val badWeights: List<Double?> = listOf(null, Double.NaN, Double.POSITIVE_INFINITY, 0.0, -1.0, 500.1)
        for (w in badWeights) {
            val r = WorkoutCalorieRules.estimate(bw(), w); assertEquals(WorkoutEnergyBasis.UNAVAILABLE, r.basis); assertNull(r.kcal); assertTrue(r.reason.contains("不默认体重"))
        }
        for (m in listOf<Double?>(null, Double.NaN, 0.0, -2.0, 0.05, 1440.1)) {
            val r = WorkoutCalorieRules.estimate(bw(minutes=m), 70.0); assertEquals(WorkoutEnergyBasis.UNAVAILABLE, r.basis); assertNull(r.kcal); assertTrue(r.reason.contains("不用组数猜时长"))
        }
        for (d in listOf(bw(sets=0), bw(reps=0), wt(sets=-1), wt(reps=1001), wt(load=null), wt(load=0.0), wt(load=Double.NaN), wt(load=1000.1))) {
            assertEquals(WorkoutEnergyBasis.UNAVAILABLE, WorkoutCalorieRules.estimate(d, 70.0).basis)
        }
        // 徒手带额外负重是矛盾输入，不悄悄忽略重量或套用负重MET。
        val mismatch = WorkoutDraft(WorkoutType.BODYWEIGHT, 3, 10, 10.0, 30.0)
        assertEquals(WorkoutEnergyBasis.UNAVAILABLE, WorkoutCalorieRules.estimate(mismatch, 70.0).basis)
        for (v in listOf(0.0, -5.0, Double.NaN, Double.POSITIVE_INFINITY, 100001.0)) {
            val r = WorkoutCalorieRules.estimate(bw(reported=v), 70.0); assertEquals(WorkoutEnergyBasis.UNAVAILABLE, r.basis); assertNull(r.kcal); assertTrue(r.reason.contains("上报热量"))
        }
    }

    @Test fun cyclingWithoutReportedOrPlanNeverPretendsMetEstimate() {
        val cycling = WorkoutDraft(WorkoutType.CYCLING, durationMin=30.0, distanceKm=15.0)
        assertEquals(WorkoutEnergyBasis.UNAVAILABLE, WorkoutCalorieRules.estimate(cycling, 70.0).basis)
        assertEquals(WorkoutEnergyBasis.UNAVAILABLE, WorkoutCalorieRules.estimate(WorkoutDraft(WorkoutType.PLAN, 3, 10, durationMin=30.0), 70.0).basis)
        // 骑行有上报卡路里按报告值保留。
        val reported = WorkoutDraft(WorkoutType.CYCLING, durationMin=33.9, distanceKm=15.18, reportedKcal=548.0)
        assertEquals(WorkoutEnergyBasis.REPORTED, WorkoutCalorieRules.estimate(reported, 70.0).basis)
    }
}
