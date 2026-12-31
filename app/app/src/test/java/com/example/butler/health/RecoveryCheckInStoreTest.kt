package com.example.butler.health

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class RecoveryCheckInStoreTest {
    private val ctx get()=ApplicationProvider.getApplicationContext<Context>()
    private val prefs get()=ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
    @Before fun reset(){prefs.edit().clear().commit()}
    @Test fun missingOrBadScoresNeverBecomeZeroAndPartialEntriesKeepMissingNull(){
        val onlyFatigue=RecoveryCheckIn("2026-01-05",null,6,"  刚练完腿  ",1000L)
        assertEquals(emptyMap<String,String>(),RecoveryCheckInRules.validate(onlyFatigue))
        assertEquals("刚练完腿",RecoveryCheckInRules.normalize(onlyFatigue)!!.note)
        assertEquals(null to 6,RecoveryCheckInRules.inputFor(onlyFatigue))
        assertEquals(null to null,RecoveryCheckInRules.inputFor(null))
        assertEquals(HealthWriteResult.OK,HealthStore.saveRecoveryCheckInChecked(ctx,onlyFatigue))
        val saved=HealthStore.recoveryCheckInFor(ctx,"2026-01-05")!!; assertNull(saved.consecutiveTrainingDays); assertEquals(6,saved.fatigueScore); assertEquals("刚练完腿",saved.note)
        for (bad in listOf(onlyFatigue.copy(consecutiveTrainingDays=-1),onlyFatigue.copy(consecutiveTrainingDays=366),onlyFatigue.copy(fatigueScore=11),onlyFatigue.copy(fatigueScore=-1),onlyFatigue.copy(fatigueScore=5,consecutiveTrainingDays=null).copy(fatigueScore=null),onlyFatigue.copy(day="2026-02-30"),onlyFatigue.copy(day="2026-1-5"),onlyFatigue.copy(note="x".repeat(141)),onlyFatigue.copy(updatedAt=0L))) {
            assertTrue(RecoveryCheckInRules.validate(bad).isNotEmpty()); assertEquals(HealthWriteResult.FAILED,HealthStore.saveRecoveryCheckInChecked(ctx,bad))
        }
        assertEquals(listOf(saved),HealthStore.recoveryCheckIns(ctx))
    }
    @Test fun savingSameDayUpdatesInPlaceAndDoesNotAlterConfigTargetsOrOtherDays(){
        val config=HealthReminderConfig(overeatEnabled=true,inactivityEnabled=true); HealthStore.saveHealthReminderConfig(ctx,config)
        val targets=DailyTargets(kcalMax=2000.0,enabled=true); HealthStore.saveNutritionTargets(ctx,targets)
        val other=RecoveryCheckIn("2026-01-04",2,4,"",500L); HealthStore.saveRecoveryCheckInChecked(ctx,other)
        val first=RecoveryCheckIn("2026-01-05",3,7,"",1000L); assertEquals(HealthWriteResult.OK,HealthStore.saveRecoveryCheckInChecked(ctx,first))
        val edit=RecoveryCheckIn("2026-01-05",5,8," 修正 ",2000L); assertEquals(HealthWriteResult.OK,HealthStore.saveRecoveryCheckInChecked(ctx,edit))
        val list=HealthStore.recoveryCheckIns(ctx); assertEquals(2,list.size); assertEquals(other,list[0]); assertEquals("修正",list[1].note); assertEquals(5,list[1].consecutiveTrainingDays); assertEquals(8,list[1].fatigueScore)
        assertEquals(config,HealthStore.healthReminderConfig(ctx)); assertEquals(targets,HealthStore.dailyTargets(ctx)); assertTrue(HealthStore.workoutLogs(ctx).isEmpty()); assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK,HealthStore.removeRecoveryCheckInChecked(ctx,"2026-01-05")); assertEquals(listOf(other),HealthStore.recoveryCheckIns(ctx)); assertEquals(HealthWriteResult.FAILED,HealthStore.removeRecoveryCheckInChecked(ctx,"2026-01-05"))
    }
    @Test fun malformedStoredRowsAreIgnoredNotCoercedToZeroAndRulesActuallyGateInsufficientData(){
        val fs = 2.toChar().toString(); val rs = 1.toChar().toString()
        prefs.edit().putString(HealthStore.KEY_RECOVERY_CHECKINS, listOf(listOf("2026-01-05","5","","bad").joinToString(fs), "short").joinToString(rs)).commit()
        assertTrue(HealthStore.recoveryCheckIns(ctx).isEmpty())
        val c=HealthReminderConfig(recoveryEnabled=true,quietEnabled=false)
        val i=HealthReminderInput(10000000000L,720,"2026-01-05",null,DailyTargets(),null,null,null)
        for (pair in listOf<Pair<Int?,Int?>>(null to null,3 to null,null to 8,2 to 10,5 to 6)) {
            val d=HealthReminderRules.evaluate(c,i.copy(consecutiveTrainingDays=pair.first,fatigueScore=pair.second)).single{it.type==ReminderType.REST_DUE}
            assertTrue(d.status!=ReminderDecisionStatus.SEND)
        }
        assertTrue(HealthReminderRules.evaluate(c,i.copy(consecutiveTrainingDays=4,fatigueScore=8)).single{it.type==ReminderType.REST_DUE}.status==ReminderDecisionStatus.SEND)
    }
}
