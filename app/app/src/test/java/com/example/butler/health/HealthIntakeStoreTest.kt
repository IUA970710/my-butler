package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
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

    private fun newCalibrated(txn: String, now: Long = 9000L): MealEntry {
        val pending = MealEntry(HealthIntakeRules.mealIdForTxn(txn), 5000L, txn, "shop|总账新餐", "新精校餐", NutritionFacts(), NutritionPrecision.ESTIMATED)
        return HealthIntakeRules.calibrate(pending, calibratedDraft(), now).value!!
    }

    @Test fun createCalibratedMealAddsOneRealTxnRowAndPreservesOthersButNeverDuplicatesTxn() {
        seed(est)
        val created = newCalibrated("tx-new")
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, created))
        assertEquals(listOf(est, created), HealthStore.mealEntries(ctx))
        assertEquals(created, HealthStore.calibratedMealFor(ctx, created.dishKey))
        // 同交易已有事实时不允许换ID再记一遍，即使原事实不是精校也拒绝静默覆盖/双计。
        val sameTxnOtherId = newCalibrated("tx-new", 10000L).copy(id = "another-id")
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, sameTxnOtherId))
        assertEquals(listOf(est, created), HealthStore.mealEntries(ctx))
        // 已存在本交易但来源ID不同：只能UI绑定后原位编辑，不走create。
        val existingForTxn2 = est.copy(id = "estimate-2", txnId = "tx-existing")
        seed(existingForTxn2)
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, newCalibrated("tx-existing")))
        assertEquals(3, HealthStore.mealEntries(ctx).size)
    }

    @Test fun createRejectsForgedIdentityInvalidNutritionAndMissingCalibrationTime() {
        val v = newCalibrated("tx-new")
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(txnId = null)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(txnId = "other")))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(calibratedAt = null)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(calibratedAt = 0L)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(facts = NutritionFacts(kcal = Double.NaN))))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(facts = NutritionFacts())))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(ctx, v.copy(precision = NutritionPrecision.ESTIMATED)))
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
    }

    @Test fun createCommitFailureRollsBackAndCapacityLimitDoesNotEvictOldEntries() {
        val failing = newCalibrated("tx-fail")
        assertEquals(HealthWriteResult.FAILED, HealthStore.createCalibratedMeal(FailingWriteContext(ctx), failing))
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        val ok = newCalibrated("tx-ok")
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, ok))
        assertEquals(listOf(ok), HealthStore.mealEntries(ctx))
        seed(est)
        val entries = (0 until 1998).map { i -> MealEntry("old$i", 100L + i, null, "k$i", "旧餐$i", NutritionFacts(kcal = 100.0), NutritionPrecision.ESTIMATED) }
        // 现有 ok + est + 1998 = 2000。用底层旧入口预置不会淘汰，但会 takeLast；这里确保恰满。
        for (m in entries) HealthStore.addMeal(ctx, m)
        val before = HealthStore.mealEntries(ctx)
        assertEquals(2000, before.size)
        assertEquals(HealthWriteResult.LIMIT_REACHED, HealthStore.createCalibratedMeal(ctx, newCalibrated("tx-over")))
        assertEquals(before, HealthStore.mealEntries(ctx))
        assertTrue(HealthStore.mealEntries(ctx).any { it.id == "old0" })
        assertTrue(HealthStore.mealEntries(ctx).none { it.txnId == "tx-over" })
    }

    @Test fun removeCalibratedMealOnlyRemovesThatFactKeepsFinanceSourceAndAllowsCleanRecalibration() {
        val created = newCalibrated("tx-new")
        seed(est)
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, created))
        assertEquals(HealthWriteResult.OK, HealthStore.removeCalibratedMeal(ctx, created.id))
        assertEquals(listOf(est), HealthStore.mealEntries(ctx))
        assertNull(HealthStore.calibratedMealFor(ctx, created.dishKey))
        // 撤销的是营养事实，不是财务流水；真实交易仍可作为新精校来源。
        assertEquals(created.txnId, "tx-new")
        val again = newCalibrated("tx-new", 20000L)
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, again))
        assertEquals(listOf(est, again), HealthStore.mealEntries(ctx))
    }

    @Test fun removeCalibratedMealNeverDeletesUnknownEstimateOrUnknownId() {
        seed(est, other)
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, est.id))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, "ghost"))
        val created = newCalibrated("tx-new")
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, created))
        val before = HealthStore.mealEntries(ctx)
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, "ghost"))
        assertEquals(before, HealthStore.mealEntries(ctx))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, created))
        assertEquals(before, HealthStore.mealEntries(ctx))
    }

    @Test fun removeCalibratedCommitFailureRestoresFactAndLaterWriteDoesNotLeakDeletion() {
        val created = newCalibrated("tx-new")
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, created))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(FailingWriteContext(ctx), created.id))
        assertEquals(listOf(created), HealthStore.mealEntries(ctx))
        val after = newCalibrated("tx-after")
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, after))
        assertEquals(listOf(created, after), HealthStore.mealEntries(ctx))
    }

    @Test fun publicEstimateStoresOnlyConfirmedEstimatedFactsAndNeverClaimsCalibrated() {
        val facts = NutritionFacts(carbG = 21.0, proteinG = 9.0, fatG = 6.0, kcal = 168.0)
        val e = MealEntry("meal-txn-tx-public", 3000L, "tx-public", "店|鸡蛋", "鸡蛋", facts, NutritionPrecision.ESTIMATED)
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(precision = NutritionPrecision.CALIBRATED)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(facts = facts.copy(kcal = Double.NaN))))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(facts = NutritionFacts())))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(id = "wrong")))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(txnId = " tx-public ")))
        assertEquals(HealthWriteResult.OK, HealthStore.createEstimatedMeal(ctx, e))
        assertEquals(listOf(e), HealthStore.mealEntries(ctx))
        assertEquals(HealthWriteResult.FAILED, HealthStore.createEstimatedMeal(ctx, e.copy(facts = facts.copy(kcal = 200.0)))) // 同交易已有事实不得重复新增
        val edit = e.copy(facts = facts.copy(kcal = 175.0))
        assertEquals(HealthWriteResult.OK, HealthStore.saveEstimatedMeal(ctx, edit))
        assertEquals(listOf(edit), HealthStore.mealEntries(ctx))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveEstimatedMeal(ctx, edit.copy(precision = NutritionPrecision.CALIBRATED)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, e.id))
        assertEquals(listOf(edit), HealthStore.mealEntries(ctx))
        assertEquals(HealthWriteResult.OK, HealthStore.removeEstimatedMeal(ctx, e.id))
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
    }

    private fun rawRows(rows: List<List<String>>): String = rows.joinToString("\u0001") { it.joinToString("\u0002") }
    private fun storeRaw(rows: List<List<String>>) { assertTrue(prefs.edit().putString(HealthStore.KEY_MEAL_ENTRIES, rawRows(rows)).commit()) }

    @Test fun storedMissingColumnOrBlankMacroBecomesExcludedUnknownNeverZero() {
        storeRaw(listOf(
            listOf("bad-macro", "1000", "tx-bad", "k", "坏行", "50", "20", "", "350", "CALIBRATED", "1000"),
            listOf("ten-cols", "1000", "tx-ten", "k", "旧十列", "50", "20", "10", "350", "CALIBRATED"),
            listOf("short", "1000")
        ))
        val entries = HealthStore.mealEntries(ctx)
        assertEquals(3, entries.size)
        assertFalse(HealthIntakeRules.isUsable(entries[0])); assertTrue(HealthIntakeRules.isUsable(entries[1])); assertFalse(HealthIntakeRules.isUsable(entries[2]))
        assertTrue(entries[0].facts.fatG.isNaN()); assertNull(entries[1].calibratedAt) // 十列是追加calibratedAt前旧格式：营养齐全仍可统计，不崩
        val s = HealthIntakeRules.summarize("1970-01-01", entries, DailyTargets(kcalMin = 1800.0, enabled = true))
        assertEquals(2, s.excludedCount); assertEquals(NutritionFacts(50.0, 20.0, 10.0, 350.0), s.totals); assertEquals(NutrientBand.UNKNOWN, s.band("kcal")); assertFalse(s.hasActiveVerdict)
        // 缺宏量坏行身份可识别时允许用户精校原位修复；修好后总账不再因它未知。
        assertEquals(HealthWriteResult.OK, HealthStore.saveCalibratedMeal(ctx, newCalibrated("tx-bad").copy(id = "bad-macro", ts = 1000L, txnId = "tx-bad", dishKey = "k", name = "坏行")))
        val repaired = HealthIntakeRules.summarize("1970-01-01", HealthStore.mealEntries(ctx), DailyTargets(kcalMin = 1800.0, enabled = true))
        assertEquals(1, repaired.excludedCount); assertNotNull(repaired.totals); assertEquals(45.5 + 50.0, repaired.totals!!.carbG, 1e-9); assertEquals(NutrientBand.UNKNOWN, repaired.band("kcal")) // 剩余短坏行仍使判决未知，修复的只是坏宏量行
    }

    @Test fun leadingShortRowWithSameIdCannotRedirectSaveOrDeleteToWrongRawIndex() {
        val valid = newCalibrated("tx-good")
        val short = listOf(valid.id, "500", "tx-good") // 前导短坏行同ID；旧实现index命中短行、old命中合法行，错位双计/假删
        storeRaw(listOf(short, listOf(valid.id, valid.ts.toString(), valid.txnId!!, valid.dishKey, valid.name, "50.0", "20.0", "10.0", "350.0", "CALIBRATED", valid.calibratedAt.toString())))
        val rawBefore = prefs.getString(HealthStore.KEY_MEAL_ENTRIES, "")
        val edit = newCalibrated("tx-good", 20000L).copy(name = valid.name)
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, edit))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, valid.id))
        assertEquals("歧义行必须原样不动", rawBefore, prefs.getString(HealthStore.KEY_MEAL_ENTRIES, ""))
    }

    @Test fun duplicateValidRowsSameIdRejectSaveAndDeleteWithoutPartialMutation() {
        val a = newCalibrated("tx-dupe")
        val b = a.copy(name = a.name, calibratedAt = 19000L)
        storeRaw(listOf(listOf(a.id, a.ts.toString(), a.txnId!!, a.dishKey, a.name, "50.0", "20.0", "10.0", "350.0", "CALIBRATED", a.calibratedAt.toString()),
            listOf(b.id, b.ts.toString(), b.txnId!!, b.dishKey, b.name, "60.0", "20.0", "10.0", "400.0", "CALIBRATED", b.calibratedAt.toString())))
        val rawBefore = prefs.getString(HealthStore.KEY_MEAL_ENTRIES, "")
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveCalibratedMeal(ctx, newCalibrated("tx-dupe", 30000L).copy(name = a.name)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeCalibratedMeal(ctx, a.id))
        assertEquals(rawBefore, prefs.getString(HealthStore.KEY_MEAL_ENTRIES, ""))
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

    @Test fun quickOwnFoodAddsIndependentMealInCurrentLedgerAndCanRemoveWithoutTouchingLibrary() {
        val food = FoodItem("f1", "自制面包", NutritionFacts(45.0, 12.0, 8.0, 300.0), 1L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, food))
        assertEquals(HealthWriteResult.OK, HealthStore.quickLogFood(ctx, "f1", 5000L))
        assertEquals(HealthWriteResult.OK, HealthStore.quickLogFood(ctx, "f1", 6000L))
        val rows = HealthStore.mealEntries(ctx)
        assertEquals(2, rows.size); assertEquals(2, rows.map { it.id }.distinct().size)
        assertTrue(rows.all { it.txnId == null && it.dishKey == "food:f1" && it.precision == NutritionPrecision.CALIBRATED && it.name == "自制面包" })
        assertEquals(listOf(5000L, 6000L), rows.map { it.ts }.sorted())
        assertEquals(HealthWriteResult.OK, HealthStore.removeCalibratedMeal(ctx, rows.first().id))
        assertEquals(1, HealthStore.mealEntries(ctx).size); assertEquals(1, HealthStore.foodLibrary(ctx).size)
        assertEquals(HealthWriteResult.FAILED, HealthStore.quickLogFood(ctx, "missing", 7000L))
        assertEquals(1, HealthStore.mealEntries(ctx).size)
    }
}