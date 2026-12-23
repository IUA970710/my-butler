package com.example.butler.health

import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** P1 预埋契约单测：数据模型、本机存储往返、同款精校复用、可插拔接口 NO-OP 与只读钩子。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HealthContractsTest {

    private val ctx get() = ApplicationProvider.getApplicationContext<android.content.Context>()

    @Before
    fun resetHealthPrefs() {
        ctx.getSharedPreferences("butler_health_v1", android.content.Context.MODE_PRIVATE).edit().clear().commit()
    }

    @Test
    fun nutritionFactsSumAndBmi() {
        val total = NutritionFacts.sum(listOf(
            NutritionFacts(30.0, 20.0, 10.0, 300.0),
            NutritionFacts(10.0, 5.0, 2.0, 120.0)
        ))
        assertEquals(40.0, total.carbG, 0.001)
        assertEquals(25.0, total.proteinG, 0.001)
        assertEquals(12.0, total.fatG, 0.001)
        assertEquals(420.0, total.kcal, 0.001)
        val profile = BodyProfile(age = 30, heightCm = 175.0, weightKg = 70.0)
        assertEquals(22.86, profile.bmi()!!, 0.01)
        assertNull(BodyProfile().bmi())
    }

    @Test
    fun dishKeyNormalization() {
        assertEquals(
            HealthKeys.dishKey("示例汤粉店（一分店）", "【老店自选双拼】招牌汤粉"),
            HealthKeys.dishKey(" 示例汤粉店 一分店 ", "老店自选双拼 招牌汤粉")
        )
    }

    @Test
    fun targetsVerdictForOvereatAndUndereat() {
        val targets = DailyTargets(kcalMin = 1500.0, kcalMax = 2200.0, enabled = true)
        assertNull(targets.verdictFor(NutritionFacts(kcal = 1800.0)))
        assertEquals(ReminderType.OVEREAT, targets.verdictFor(NutritionFacts(kcal = 2400.0)))
        assertEquals(ReminderType.UNDEREAT, targets.verdictFor(NutritionFacts(kcal = 1200.0)))
        assertNull(DailyTargets(kcalMax = 100.0, enabled = false).verdictFor(NutritionFacts(kcal = 999.0)))
    }

    @Test
    fun healthStoreRoundTripAndLocalIsolation() {
        val food = FoodItem("f1", "全麦面包|加餐", NutritionFacts(45.0, 9.0, 3.0, 240.0), 1000L)
        HealthStore.upsertFood(ctx, food)
        assertEquals(listOf(food), HealthStore.foodLibrary(ctx))
        HealthStore.upsertFood(ctx, food.copy(facts = NutritionFacts(50.0, 10.0, 3.0, 260.0)))
        assertEquals(1, HealthStore.foodLibrary(ctx).size)
        assertEquals(50.0, HealthStore.foodLibrary(ctx)[0].facts.carbG, 0.001)
        HealthStore.deleteFood(ctx, "f1")
        assertTrue(HealthStore.foodLibrary(ctx).isEmpty())

        val supp = SupplementItem("s1", "肌酸", 5.0, "g", 5.0, 1000L)
        HealthStore.upsertSupplement(ctx, supp)
        assertEquals(listOf(supp), HealthStore.supplementLibrary(ctx))

        HealthStore.saveBodyProfile(ctx, BodyProfile(30, 175.0, 70.0, null, 1000L))
        assertEquals(70.0, HealthStore.bodyProfile(ctx).weightKg!!, 0.001)
        assertNull(HealthStore.bodyProfile(ctx).bodyFatPct)

        HealthStore.saveDailyTargets(ctx, DailyTargets(1500.0, 2200.0, enabled = true))
        assertTrue(HealthStore.dailyTargets(ctx).enabled)
        assertEquals(2200.0, HealthStore.dailyTargets(ctx).kcalMax, 0.001)

        val day = HealthStore.dayKey(1000L)
        HealthStore.markSupplementTaken(ctx, SupplementLog(day, "s1", 1000L, 5.0))
        assertEquals(setOf("s1"), HealthStore.takenSupplementIds(ctx, day))

        val plan = WorkoutPlan("p1", "推胸", WorkoutType.WEIGHTED, 4, 10, 40.0, "一三五", "", 1000L)
        HealthStore.upsertWorkoutPlan(ctx, plan)
        assertEquals(plan, HealthStore.workoutPlans(ctx).first())
        HealthStore.addWorkoutLog(ctx, WorkoutLog("w1", 1000L, WorkoutType.CYCLING, 0, 0, null, 33.9, 15.18, 548.0, "IGPSPORT"))
        assertEquals(548.0, HealthStore.workoutLogs(ctx).first().kcal!!, 0.001)
        HealthStore.saveDeviceVitals(ctx, DeviceVitals("XIAOMI_BAND", 72.0, 420.0, null, 1000L))
        assertEquals(420.0, HealthStore.deviceVitals(ctx)!!.sleepMinutes!!, 0.001)
        HealthStore.saveReminderState(ctx, ReminderState(ReminderType.SUPPLEMENT, 1000L, dedupKey = "s1|1000"))
        assertEquals(1, HealthStore.reminderStates(ctx).size)

        // 独立文件，不污染财务本机存储
        assertTrue(ctx.getSharedPreferences("butler_health_v1", android.content.Context.MODE_PRIVATE)
            .contains(HealthStore.KEY_BODY_PROFILE))
        assertFalse(ctx.getSharedPreferences("butler_autobook_v1", android.content.Context.MODE_PRIVATE)
            .contains(HealthStore.KEY_FOOD_LIBRARY))
    }

    @Test
    fun calibratedMealReuseAndEstimateCache() {
        val key = HealthKeys.dishKey("示例汤粉店", "招牌汤粉")
        HealthStore.addMeal(ctx, MealEntry("m1", 1000L, "t1", key, "招牌汤粉",
            NutritionFacts(60.0, 25.0, 12.0, 450.0), NutritionPrecision.ESTIMATED))
        assertNull(HealthStore.calibratedMealFor(ctx, key))
        HealthStore.addMeal(ctx, MealEntry("m2", 2000L, "t2", key, "招牌汤粉",
            NutritionFacts(55.0, 28.0, 10.0, 430.0), NutritionPrecision.CALIBRATED, 2000L))
        val reused = HealthStore.calibratedMealFor(ctx, key)
        assertNotNull(reused)
        assertEquals(430.0, reused!!.facts.kcal, 0.001)
        assertEquals(2, HealthStore.mealsForDay(ctx, HealthStore.dayKey(1000L)).size)

        val cached = HealthStore.CachedEstimate(NutritionFacts(60.0, 20.0, 10.0, 420.0), 0.6f, "on-device", 1000L)
        HealthStore.putEstimateCache(ctx, key, cached)
        HealthStore.putEstimateCache(ctx, key, cached.copy(confidence = 0.8f))
        assertEquals(0.8f, HealthStore.cachedEstimate(ctx, key)!!.confidence, 0.001f)
    }

    @Test
    fun noOpContractsAndReadOnlyHooksHaveZeroSideEffects() {
        val est = HealthHooks.nutritionEstimator.estimate("k", "dish", ctx)
        assertNull(est.facts)
        assertEquals("NONE", est.source)
        assertEquals(548.0, HealthHooks.workoutCalorieEstimator.estimate(
            WorkoutDraft(WorkoutType.CYCLING, reportedKcal = 548.0), 70.0)!!, 0.001)
        HealthHooks.reminderSink.schedule(ReminderType.SUPPLEMENT, 1000L, "k")

        var fired = 0
        HealthHooks.mealDetectedListener = { fired++ }
        HealthHooks.expenseCommittedListener = { fired++ }
        HealthHooks.onMealDetected("店", "菜", 1000L, "com.sankuai.meituan.takeoutnew")
        HealthHooks.onExpenseCommitted("t1", "com.sankuai.meituan.takeoutnew", 10.19, "店")
        assertEquals(2, fired)
        assertEquals(1000L + 30 * 60_000L, HealthHooks.supplementReminderAt(1000L))
        // 复位，避免污染同进程其他测试
        HealthHooks.mealDetectedListener = null
        HealthHooks.expenseCommittedListener = null
    }

    @Test
    fun bodyProfileBirthDateRoundTripAndLegacyFiveFields() {
        // 旧 5 字段记录必须可读且 birthDate 为 null（零迁移）。
        val fs = "\u0002"
        ctx.getSharedPreferences("butler_health_v1", android.content.Context.MODE_PRIVATE)
            .edit().putString("body_profile", listOf("30", "175.0", "70.0", "", "1000").joinToString(fs)).commit()
        val legacy = HealthStore.bodyProfile(ctx)
        assertEquals(30, legacy.age)
        assertNull(legacy.birthDate)

        HealthStore.saveBodyProfile(ctx, BodyProfile(null, 175.0, 70.0, null, 2000L, "1998-06-15"))
        val saved = HealthStore.bodyProfile(ctx)
        assertEquals("1998-06-15", saved.birthDate)
        assertEquals(70.0, saved.weightKg!!, 0.001)
        val today = java.util.Calendar.getInstance().apply { clear(); set(2026, 11, 23) }
        assertEquals(28, BodyMetrics.ageAt(saved.birthDate, today))
    }
}
