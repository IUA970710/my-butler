package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** P2：精校只改真实已有餐次四项营养；失败不得新增幽灵餐或带出失败值供总账累加。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HealthIntakeStoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)

    @Before fun reset() { prefs.edit().clear().commit() }

    private val est = MealEntry("m1", 1000L, "tx1", "shop|dish", "外卖A", NutritionFacts(kcal = 300.0, carbG = 30.0, proteinG = 10.0, fatG = 8.0), NutritionPrecision.ESTIMATED)
    private val other = MealEntry("m2", 2000L, "tx2", "shop|other", "外卖B", NutritionFacts(kcal = 400.0, carbG = 40.0, proteinG = 20.0, fatG = 12.0), NutritionPrecision.ESTIMATED)

    private fun calibratedDraft() = FoodDraft("ignored", "45.5", "25.0", "14.0", "420.0")
    private fun seed(vararg entries: MealEntry) { for (m in entries) HealthStore.addMeal(ctx, m) }

    @Test fun checkedCalibrationPersistsSameIdentityAndPositionAndDoesNotOverwriteOtherMeals() {
        seed(est, other)
        val updated = HealthIntakeRules.calibrate(est, calibratedDraft(), 5000L).value!!
        assertEquals(HealthWriteResult.OK, HealthStore.saveCalibratedMeal(ctx, updated))
        assertEquals(listOf(updated, other), HealthStore.mealEntries(ctx))
        assertEquals(NutritionPrecision.CALIBRATED, HealthStore.calibratedMealFor(ctx, "shop|dish")!!.precision)
        assertEquals(updated, HealthStore.calibratedMealFor(ctx, "shop|dish"))
        assertEquals(HealthStore.mealEntries(ctx)[0].txnId, "tx1")
        assertFalse(ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).contains(HealthStore.KEY_MEAL_ENTRIES))
    }

    @Test fun unknownIdOrInvalidCalibrationNeverCreatesOrChangesRows() {
        seed(est)
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, est.copy(id = "ghost", precision = NutritionPrecision.CALIBRATED, calibratedAt = 10L)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, est.copy(facts = NutritionFacts(kcal = -1.0), precision = NutritionPrecision.CALIBRATED)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, est.copy(precision = NutritionPrecision.CALIBRATED))) // ESTIMATED事实不能改个标签冒充精校
        assertEquals(listOf(est), HealthStore.mealEntries(ctx))
    }

    @Test fun cannotRepointIdentityViaCalibratedMeal() {
        seed(est)
        val changed = HealthIntakeRules.calibrate(est, calibratedDraft(), 5000L).value!!.copy(txnId = "someone-else")
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, changed))
        assertEquals(listOf(est), HealthStore.mealEntries(ctx))
    }

    @Test fun commitFailureRestoresPreCalibrationDataAndLaterWriteDoesNotLeakFailedValue() {
        seed(est)
        val pending = HealthIntakeRules.calibrate(est, calibratedDraft(), 5000L).value!!
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(FailingWriteContext(ctx), pending))
        assertEquals(listOf(est), HealthStore.mealEntries(ctx))
        assertNull(HealthStore.calibratedMealFor(ctx, "shop|dish"))
        val after = MealEntry("m3", 3000L, "tx3", "shop|third", "外卖C", NutritionFacts(kcal = 100.0, proteinG = 5.0))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, after.copy(precision = NutritionPrecision.CALIBRATED))) // 不存在id不能新增
        HealthStore.addMeal(ctx, after)
        assertEquals(listOf(est, after), HealthStore.mealEntries(ctx))
    }

    @Test fun editingAtLimitKeepsExistingAndDoesNotEvictOthers() {
        val entries = (0 until 2000).map { i -> MealEntry("m" + i.toString().padStart(4, '0'), 1000L + i, null, "k$i", "餐$i", NutritionFacts(kcal = 100.0 + i, proteinG = 1.0), NutritionPrecision.ESTIMATED) }
        for (m in entries) HealthStore.addMeal(ctx, m) // 旧兼容入口满额前不淘汰
        val last = entries.last()
        assertEquals(HealthWriteResult.OK, HealthStore.saveCalibratedMeal(ctx, HealthIntakeRules.calibrate(last, calibratedDraft(), 8000L).value!!))
        val after = HealthStore.mealEntries(ctx)
        assertEquals(2000, after.size)
        assertEquals(entries.dropLast(1), after.dropLast(1))
        assertEquals("m1999", after.last().id)
        assertEquals(NutritionPrecision.CALIBRATED, after.last().precision)
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase: Context = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences =
            FailingWritePreferences(realBase.getSharedPreferences(name, mode))
    }
    private class FailingWritePreferences(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key, value); return this }
                override fun commit(): Boolean { real.commit(); return false }
            }
        }
    }
}
