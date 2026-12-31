package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class DailyEnergyRulesTest {
    private val day="2026-01-05"
    private fun intake(kcal: Double?=500.0, bad: Boolean=false): DailyIntakeSummary {
        val rows=mutableListOf<MealEntry>()
        if (kcal!=null) rows += MealEntry("m1",1000L,null,"k","餐",NutritionFacts(50.0,20.0,10.0,kcal))
        if (bad) rows += MealEntry("bad",2000L,null,"k2","坏行",NutritionFacts(Double.NaN,1.0,1.0,300.0))
        return HealthIntakeRules.summarize(day,rows,DailyTargets())
    }
    private fun log(id:String="w1", kcal:Double?=300.0, source:String="IGPSPORT", type:WorkoutType=WorkoutType.CYCLING)=WorkoutLog(id,1000L,type,3,10,null,30.0,null,kcal,source)

    @Test fun emptyIntakeOrActivityIsUnknownNotZeroAndMissingPartsNeverYieldBalance() {
        val noIntake=DailyEnergyRules.summarize(day,intake(null),emptyList())
        assertEquals(EnergyRecordStatus.NO_RECORDS,noIntake.intakeStatus); assertNull(noIntake.recordedIntakeKcal)
        assertEquals(EnergyRecordStatus.NO_RECORDS,noIntake.activityStatus); assertNull(noIntake.recordedActivityKcal); assertNull(noIntake.intakeMinusRecordedActivityKcal)
        val noActivity=DailyEnergyRules.summarize(day,intake(),emptyList())
        assertEquals(EnergyRecordStatus.KNOWN,noActivity.intakeStatus); assertEquals(500.0,noActivity.recordedIntakeKcal!!,0.0)
        assertEquals(EnergyRecordStatus.NO_RECORDS,noActivity.activityStatus); assertNull(noActivity.recordedActivityKcal); assertNull(noActivity.intakeMinusRecordedActivityKcal)
        for (bad in listOf(log(kcal=null),log(kcal=0.0),log(kcal=-10.0),log(kcal=Double.NaN),log(kcal=100000.1),log(kcal=300.0,source="MYSTERY"))) {
            val r=DailyEnergyRules.summarize(day,intake(),listOf(log(kcal=200.0),bad))
            assertEquals("有缺值不得冒充完整总和",EnergyRecordStatus.INCOMPLETE,r.activityStatus); assertNull(r.recordedActivityKcal); assertNull(r.intakeMinusRecordedActivityKcal); assertEquals(1,r.missingActivityKcalCount)
        }
        val badIntake=DailyEnergyRules.summarize(day,intake(bad=true),listOf(log()))
        assertEquals(EnergyRecordStatus.INCOMPLETE,badIntake.intakeStatus); assertNull(badIntake.recordedIntakeKcal); assertNull(badIntake.intakeMinusRecordedActivityKcal)
        assertEquals(EnergyRecordStatus.KNOWN,badIntake.activityStatus); assertEquals(300.0,badIntake.recordedActivityKcal!!,0.0)
        assertTrue(noIntake.note.contains("未计算基础代谢")); assertTrue(noIntake.note.contains("不是医学结论"))
    }

    @Test fun knownRecordsSeparateReportedAndEstimatedAndDifferenceIsOnlyRecordedArithmetic() {
        val r=DailyEnergyRules.summarize(day,intake(kcal=500.0),listOf(log(id="ride",kcal=300.25,source="IGPSPORT"),log(id="manual",kcal=100.05,source="MANUAL")))
        assertEquals(EnergyRecordStatus.KNOWN,r.activityStatus); assertEquals(400.3,r.recordedActivityKcal!!,0.0); assertEquals(400.3,r.reportedActivityKcal,0.0); assertEquals(0.0,r.estimatedActivityKcal,0.0); assertEquals(0,r.estimatedActivityCount); assertEquals(99.7,r.intakeMinusRecordedActivityKcal!!,0.0)
        val mixed=DailyEnergyRules.summarize(day,intake(kcal=500.0),listOf(log(id="ride",kcal=300.25,source="IGPSPORT"),log(id="estimated",kcal=139.7,source="PLAN_ESTIMATED",type=WorkoutType.BODYWEIGHT)))
        assertEquals(EnergyRecordStatus.KNOWN,mixed.activityStatus); assertEquals(440.0,mixed.recordedActivityKcal!!,0.0); assertEquals(300.3,mixed.reportedActivityKcal,0.0); assertEquals(139.7,mixed.estimatedActivityKcal,0.0); assertEquals(1,mixed.estimatedActivityCount); assertEquals(60.0,mixed.intakeMinusRecordedActivityKcal!!,0.0)
        // 这不是“吃少/消耗多”的判定或医疗建议；摄入本身可大于/小于记录。
        val negative=DailyEnergyRules.summarize(day,intake(kcal=100.0),listOf(log(kcal=548.0,source="MANUAL")))
        assertEquals(-448.0,negative.intakeMinusRecordedActivityKcal!!,0.0)
    }

    @Test fun unknownActivitySourcesAndZeroValidRecordsStayIncomplete() {
        val weird=DailyEnergyRules.summarize(day,intake(),listOf(log(id="w",kcal=100.0,source="MYSTERY")))
        assertEquals(EnergyRecordStatus.INCOMPLETE,weird.activityStatus); assertNull(weird.recordedActivityKcal); assertEquals(1,weird.missingActivityKcalCount); assertEquals(0.0,weird.reportedActivityKcal,0.0)
        assertTrue(DailyEnergyRules.sumActivity(emptyList()).status==EnergyRecordStatus.NO_RECORDS)
        assertEquals(WorkoutEnergySourceKind.ESTIMATED,DailyEnergyRules.sourceKind("PLAN_ESTIMATED")); assertEquals(WorkoutEnergySourceKind.ESTIMATED,DailyEnergyRules.sourceKind("ESTIMATED")); assertEquals(WorkoutEnergySourceKind.REPORTED_DEVICE,DailyEnergyRules.sourceKind("IGPSPORT")); assertEquals(WorkoutEnergySourceKind.USER_REPORTED,DailyEnergyRules.sourceKind("MANUAL")); assertEquals(WorkoutEnergySourceKind.UNRECOGNIZED,DailyEnergyRules.sourceKind("OTHER"))
    }
}
