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
@Config(sdk=[35])
class HealthReminderContextBuilderTest {
    private val ctx get()=ApplicationProvider.getApplicationContext<Context>()
    private val prefs get()=ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
    private val noon:Long get()=Calendar.getInstance().apply{set(2026,Calendar.JANUARY,5,12,0,0);set(Calendar.MILLISECOND,0)}.timeInMillis
    @Before fun reset(){prefs.edit().clear().commit()}
    private fun overeatConfig()=HealthReminderConfig(overeatEnabled=true,quietEnabled=false)
    private fun seedIntake(kcal:Double)=HealthStore.addMeal(ctx,MealEntry("m-p5",noon,null,"manual|rice","米饭",NutritionFacts(50.0,15.0,10.0,kcal),NutritionPrecision.CALIBRATED,noon))

    @Test fun missingMealsStayUnknownAndCompleteRealMealCanTriggerUserEnabledOvereatWithCooldownEvidence(){
        val targets=DailyTargets(kcalMax=2200.0,enabled=true); HealthStore.saveNutritionTargets(ctx,targets)
        val config=overeatConfig()
        assertNull("没有餐次不当作0摄入",HealthReminderContextBuilder.build(ctx,noon,config).intake)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA,HealthReminderRules.evaluate(config,HealthReminderContextBuilder.build(ctx,noon,config)).single{it.type==ReminderType.OVEREAT}.status)
        seedIntake(2300.0)
        val input=HealthReminderContextBuilder.build(ctx,noon,config)
        assertEquals(2300.0,input.intake!!.kcal,0.0); assertEquals(720,input.nowMinute); assertEquals(targets,input.targets)
        // 即使有记录，用户没开启时仍不发送。
        assertEquals(ReminderDecisionStatus.SKIP_DISABLED,HealthReminderRules.evaluate(HealthReminderConfig(),input).single{it.type==ReminderType.OVEREAT}.status)
        assertEquals(ReminderDecisionStatus.SEND,HealthReminderRules.evaluate(config,input).single{it.type==ReminderType.OVEREAT}.status)
        // 已触发证据参与同类冷却，不重复打扰；补剂证据不串到饮食提醒。
        HealthStore.saveReminderState(ctx,ReminderState(ReminderType.SUPPLEMENT,noon,noon-1_000L,null,"supplement:x"))
        assertEquals(ReminderDecisionStatus.SEND,HealthReminderRules.evaluate(config,HealthReminderContextBuilder.build(ctx,noon,config)).single{it.type==ReminderType.OVEREAT}.status)
        HealthStore.saveReminderState(ctx,ReminderState(ReminderType.OVEREAT,noon,noon-60*60_000L,null,"overeat:1"))
        val cooling=HealthReminderContextBuilder.build(ctx,noon,config)
        assertEquals(1,cooling.firedCountToday[ReminderType.OVEREAT]); assertEquals(ReminderDecisionStatus.SKIP_COOLDOWN,HealthReminderRules.evaluate(config,cooling).single{it.type==ReminderType.OVEREAT}.status)
        // 新证据改成当天较早时刻：冷却已过且未达用户每日上限，才允许。
        HealthStore.saveReminderState(ctx,ReminderState(ReminderType.OVEREAT,noon,noon-200*60_000L,null,"overeat:1"))
        assertEquals(ReminderDecisionStatus.SEND,HealthReminderRules.evaluate(config,HealthReminderContextBuilder.build(ctx,noon,config)).single{it.type==ReminderType.OVEREAT}.status)
    }

    @Test fun workoutAndRecoveryComeOnlyFromRealLogsAndUserSelfReportNeverFootstepsOrMissingZero(){
        val config=HealthReminderConfig(inactivityEnabled=true,inactivityDays=7,recoveryEnabled=true,recoveryLoadDays=3,recoveryFatigueThreshold=7,quietEnabled=false)
        val empty=HealthReminderContextBuilder.build(ctx,noon,config)
        assertNull(empty.lastWorkoutAtMs); assertNull(empty.consecutiveTrainingDays); assertNull(empty.fatigueScore)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA,HealthReminderRules.evaluate(config,empty).single{it.type==ReminderType.REST_DUE}.status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA,HealthReminderRules.evaluate(config,empty).single{it.type==ReminderType.EXERCISE_DUE}.status)
        HealthStore.addWorkoutLog(ctx,WorkoutLog("old",noon-86_400_000L,WorkoutType.BODYWEIGHT,3,10,source="PLAN"))
        HealthStore.saveRecoveryCheckInChecked(ctx,RecoveryCheckIn(HealthStore.dayKey(noon),5,8,"",noon))
        val input=HealthReminderContextBuilder.build(ctx,noon,config)
        assertEquals(noon-86_400_000L,input.lastWorkoutAtMs); assertEquals(5,input.consecutiveTrainingDays); assertEquals(8,input.fatigueScore)
        assertEquals(ReminderDecisionStatus.SEND,HealthReminderRules.evaluate(config,input).single{it.type==ReminderType.REST_DUE}.status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE,HealthReminderRules.evaluate(config,input).single{it.type==ReminderType.EXERCISE_DUE}.status)
        // 自述属于另一天不能拿来推断今天；训练日志未来时间也不成为上次训练。
        HealthStore.removeRecoveryCheckInChecked(ctx,HealthStore.dayKey(noon)); HealthStore.saveRecoveryCheckInChecked(ctx,RecoveryCheckIn("2026-01-04",5,8,"",noon))
        assertEquals(null,HealthReminderContextBuilder.build(ctx,noon,config).consecutiveTrainingDays)
    }
}
