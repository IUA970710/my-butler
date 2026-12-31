package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class HealthReminderRulesTest {
    private val targets = DailyTargets(kcalMin=1500.0, kcalMax=2200.0, enabled=true)
    private val now = 10_000_000_000L
    private val noon = 12*60
    private fun input(intake: NutritionFacts? = NutritionFacts(kcal=2000.0), targets: DailyTargets = this.targets, nowMinute: Int = noon, lastWorkoutAtMs: Long? = now-86_400_000L, days: Int? = 1, fatigue: Int? = 3, last: Map<ReminderType,Long> = emptyMap(), today: Map<ReminderType,Int> = emptyMap()) = HealthReminderInput(now, nowMinute, "2026-01-05", intake, targets, lastWorkoutAtMs, days, fatigue, last, today)
    private fun allOn(c: HealthReminderConfig = HealthReminderConfig()) = c.copy(overeatEnabled=true, undereatEnabled=true, inactivityEnabled=true, recoveryEnabled=true)
    private fun d(c: HealthReminderConfig, i: HealthReminderInput, t: ReminderType) = HealthReminderRules.evaluate(c,i).single { it.type==t }

    @Test fun defaultsAreAllOffAndInvalidSettingsNeverSend() {
        val c = HealthReminderConfig()
        assertFalse(c.overeatEnabled); assertFalse(c.undereatEnabled); assertFalse(c.inactivityEnabled); assertFalse(c.recoveryEnabled)
        assertEquals(emptyList<String>(), HealthReminderRules.validate(c)); assertTrue(HealthReminderConfig.EXPLANATION.contains("默认全部关闭")); assertTrue(HealthReminderConfig.EXPLANATION.contains("可恢复默认"))
        val i = input(lastWorkoutAtMs=null, days=null, fatigue=null)
        assertTrue(HealthReminderRules.evaluate(c,i).all { it.status==ReminderDecisionStatus.SKIP_DISABLED })
        for (bad in listOf(c.copy(undereatAfterMinute=1440), c.copy(quietEnabled=true,quietStartMinute=60,quietEndMinute=60), c.copy(inactivityDays=0), c.copy(recoveryLoadDays=1), c.copy(recoveryFatigueThreshold=11), c.copy(cooldownMinutes=-1), c.copy(maxPerTypePerDay=0))) {
            assertTrue(HealthReminderRules.validate(bad).isNotEmpty()); assertTrue(HealthReminderRules.evaluate(allOn(bad), input(intake=NutritionFacts(kcal=9000.0))).all { it.status==ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA })
        }
    }

    @Test fun overeatingUsesOnlyKnownIntakeAndUsersUpperLimitStrictBoundary() {
        val c = allOn().copy(undereatEnabled=false,inactivityEnabled=false,recoveryEnabled=false)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(intake=NutritionFacts(kcal=2200.0)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=NutritionFacts(kcal=2200.01)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(intake=null),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(intake=NutritionFacts(kcal=Double.NaN)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_NO_TARGET, d(c,input(intake=NutritionFacts(kcal=9999.0),targets=targets.copy(enabled=false)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_NO_TARGET, d(c,input(intake=NutritionFacts(kcal=9999.0),targets=targets.copy(kcalMax=0.0)),ReminderType.OVEREAT).status)
        assertTrue(d(c,input(intake=NutritionFacts(kcal=9999.0)),ReminderType.OVEREAT).reason.contains("不是疾病判断"))
    }

    @Test fun undereatingWaitsForUserCheckTimeAndNeverJudgesUnknownOrZeroTarget() {
        val c = allOn().copy(overeatEnabled=false,inactivityEnabled=false,recoveryEnabled=false,undereatAfterMinute=21*60)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(intake=NutritionFacts(kcal=100.0),nowMinute=20*60+59),ReminderType.UNDEREAT).status)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=NutritionFacts(kcal=1499.9),nowMinute=21*60),ReminderType.UNDEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(intake=NutritionFacts(kcal=1500.0),nowMinute=21*60),ReminderType.UNDEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(intake=null,nowMinute=22*60),ReminderType.UNDEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_NO_TARGET, d(c,input(intake=NutritionFacts(kcal=1000.0),targets=targets.copy(kcalMin=0.0),nowMinute=22*60),ReminderType.UNDEREAT).status)
        // 同样到了时刻但静默先于发送；边界22:00开始静默，早于07:00仍静默，07:00恢复。
        assertTrue(HealthReminderRules.inQuietHours(HealthReminderConfig(),22*60)); assertTrue(HealthReminderRules.inQuietHours(HealthReminderConfig(),6*60+59)); assertFalse(HealthReminderRules.inQuietHours(HealthReminderConfig(),7*60)); assertFalse(HealthReminderRules.inQuietHours(HealthReminderConfig(),21*60+59))
        assertEquals(ReminderDecisionStatus.SKIP_QUIET, d(allOn(HealthReminderConfig()).copy(undereatAfterMinute=22*60,undereatEnabled=true,overeatEnabled=false,inactivityEnabled=false,recoveryEnabled=false),input(intake=NutritionFacts(kcal=100.0),nowMinute=22*60),ReminderType.UNDEREAT).status)
    }

    @Test fun cooldownAndDailyCapArePerTypeAndBoundaryAware() {
        val c = allOn().copy(overeatEnabled=true,undereatEnabled=false,inactivityEnabled=false,recoveryEnabled=false,cooldownMinutes=180,maxPerTypePerDay=2)
        val intake = NutritionFacts(kcal=2300.0)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=intake),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_COOLDOWN, d(c,input(intake=intake,last=mapOf(ReminderType.OVEREAT to now-179*60_000L)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=intake,last=mapOf(ReminderType.OVEREAT to now-180*60_000L)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(intake=intake,last=mapOf(ReminderType.OVEREAT to now+1)),ReminderType.OVEREAT).status)
        // 其它类型的冷却/计数不应串扰本类型。
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=intake,last=mapOf(ReminderType.REST_DUE to now),today=mapOf(ReminderType.REST_DUE to 99)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(intake=intake,today=mapOf(ReminderType.OVEREAT to 1)),ReminderType.OVEREAT).status)
        assertEquals(ReminderDecisionStatus.SKIP_DAILY_CAP, d(c,input(intake=intake,today=mapOf(ReminderType.OVEREAT to 2)),ReminderType.OVEREAT).status)
    }

    @Test fun inactivityNeedsARealLastWorkoutAndUsesUserDayThreshold() {
        val c = allOn().copy(overeatEnabled=false,undereatEnabled=false,recoveryEnabled=false,inactivityDays=7)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(lastWorkoutAtMs=null),ReminderType.EXERCISE_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(lastWorkoutAtMs=0L),ReminderType.EXERCISE_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(lastWorkoutAtMs=now+1),ReminderType.EXERCISE_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(lastWorkoutAtMs=now-(7*86_400_000L)+1),ReminderType.EXERCISE_DUE).status)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(lastWorkoutAtMs=now-7*86_400_000L),ReminderType.EXERCISE_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c.copy(inactivityDays=10),input(lastWorkoutAtMs=now-7*86_400_000L),ReminderType.EXERCISE_DUE).status)
    }

    @Test fun recoveryRequiresBothConsecutiveLoadAndSubjectiveFatigueAtUserThresholds() {
        val c = allOn().copy(overeatEnabled=false,undereatEnabled=false,inactivityEnabled=false,recoveryLoadDays=3,recoveryFatigueThreshold=7)
        assertEquals(ReminderDecisionStatus.SEND, d(c,input(days=3,fatigue=7),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(days=3,fatigue=6),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c,input(days=2,fatigue=10),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(days=null,fatigue=10),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(days=5,fatigue=null),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(days=-1,fatigue=10),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA, d(c,input(days=3,fatigue=11),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c.copy(recoveryLoadDays=4,recoveryFatigueThreshold=8),input(days=3,fatigue=10),ReminderType.REST_DUE).status)
        assertEquals(ReminderDecisionStatus.SKIP_NOT_DUE, d(c.copy(recoveryLoadDays=4,recoveryFatigueThreshold=8),input(days=10,fatigue=7),ReminderType.REST_DUE).status)
        assertTrue(d(c,input(days=3,fatigue=7),ReminderType.REST_DUE).reason.contains("不是医疗诊断"))
    }
}
