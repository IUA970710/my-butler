package com.example.butler.health

import com.example.butler.autobook.AutoTxn
import com.example.butler.autobook.TxKind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** P2只读财务明细适配：不改AutoTxn/AssetStore；仅真实有效餐饮支出成为可精校餐次。 */
class HealthMealSourcesTest {
    private fun txn(id: String = "t1", kind: TxKind = TxKind.EXPENSE, amount: Double = -32.5, merchant: String = "老王黄焖鸡", category: String = "餐饮外卖", revoked: Boolean = false, ts: Long = 1000L, app: String = "美团") = AutoTxn(
        id, ts, "com.sankuai.meituan", app, "支付结果", kind, amount, merchant, category, "零钱", "",
        emptyList(), 90, "dedup-$id", "支付成功 ¥32.50", revoked
    )

    @Test fun onlyActiveRealDiningExpensesBecomeCalibrationCandidates() {
        val eligible = txn()
        val list = HealthMealSources.fromOrders(listOf(eligible, txn("refund", TxKind.REFUND, 32.5), txn("income", TxKind.INCOME, 100.0), txn("transfer", TxKind.TRANSFER, 32.5), txn("revoked", revoked = true), txn("taxi", merchant = "滴滴出行", category = "交通出行"), txn("zero", amount = 0.0), txn("nan", amount = Double.NaN)), emptyList())
        assertEquals(listOf("t1"), list.map { it.txnId })
        assertEquals(32.5, list.single().displayAmount, 0.0001)
        assertFalse(list.any { it.txnId in setOf("refund", "income", "transfer", "revoked", "taxi", "zero", "nan") })
    }

    @Test fun duplicateTxnIdsAndDuplicateInputsAreCollapsedNewestFirst() {
        val list = HealthMealSources.fromOrders(listOf(txn("a", ts = 10), txn("b", ts = 30), txn("a", ts = 20)), emptyList())
        assertEquals(listOf("b", "a"), list.map { it.txnId })
        assertEquals(30L, list.first().ts)
    }

    @Test fun singleKnownDishGetsReusableStoreAndDishKeyOtherwisePerOrderUnknownKey() {
        val p1 = MealPortionRecord("c1", "com.sankuai.meituan", "老王黄焖鸡", 0, 1, "t1", MealPortion("黄焖鸡米饭"))
        val p2 = MealPortionRecord("c2", "com.sankuai.meituan", "老王黄焖鸡", 0, 1, "t1", MealPortion(" 黄焖鸡米饭 "))
        val p3 = MealPortionRecord("c3", "com.sankuai.meituan", "老王黄焖鸡", 0, 1, "t1", MealPortion("可乐"))
        val single = HealthMealSources.fromOrders(listOf(txn()), listOf(p1, p2)).single()
        assertEquals("黄焖鸡米饭", single.dishName)
        assertEquals(HealthKeys.dishKey("老王黄焖鸡", "黄焖鸡米饭"), single.dishKey)
        assertTrue(single.reusableKey)
        val multi = HealthMealSources.fromOrders(listOf(txn()), listOf(p1, p3)).single()
        assertEquals("订单合计", multi.dishName)
        assertFalse(multi.reusableKey)
        assertTrue(multi.dishKey.contains("t1"))
        val other = HealthMealSources.fromOrders(listOf(txn("t2")), listOf(p1.copy(txnId = "t2"), p3.copy(txnId = "t2"))).single()
        assertTrue("多菜订单键不可碰撞复用", multi.dishKey != other.dishKey)
        val noPortion = HealthMealSources.fromOrders(listOf(txn()), emptyList()).single()
        assertFalse(noPortion.reusableKey); assertEquals("订单合计", noPortion.dishName); assertTrue(noPortion.dishKey.contains("t1"))
        val unrelated = HealthMealSources.fromOrders(listOf(txn()), listOf(p1.copy(txnId = "another"))).single()
        assertFalse(unrelated.reusableKey)
    }

    @Test fun orphanPortionCannotNameAnotherTxnAndBlankMerchantFallsBackHonestly() {
        val rec = MealPortionRecord("c", "p", "老王黄焖鸡", 0, 1, null, MealPortion("黄焖鸡米饭"))
        val s = HealthMealSources.fromOrders(listOf(txn(merchant = "   ", app = "")), listOf(rec)).single()
        assertFalse(s.reusableKey); assertEquals("餐饮商户", s.shop); assertEquals("订单合计", s.dishName)
        assertFalse(s.dishKey.contains("黄焖鸡"))
    }

    @Test fun pendingIdentityIsStablePerTxnAndNeverPretendsNutritionExists() {
        val s = HealthMealSources.fromOrders(listOf(txn()), emptyList()).single()
        val pending = HealthMealSources.pendingEntry(s)
        assertEquals(HealthIntakeRules.mealIdForTxn("t1"), pending.id)
        assertEquals("t1", pending.txnId); assertEquals(s.ts, pending.ts); assertEquals(s.dishKey, pending.dishKey)
        assertEquals(NutritionPrecision.ESTIMATED, pending.precision); assertNull(pending.calibratedAt)
        assertFalse(HealthIntakeRules.isUsable(pending)); assertEquals(0.0, pending.facts.kcal, 0.0)
        // 份量后到可丰富菜名/键，但同一交易的精校身份(主键/交易/时间)保持稳定，仍未精校。
        val enriched = HealthMealSources.pendingEntry(HealthMealSources.fromOrders(listOf(txn()), listOf(MealPortionRecord("c", "p", "老王黄焖鸡", 0, 1, "t1", MealPortion("黄焖鸡米饭")))).single())
        assertEquals(pending.id, enriched.id); assertEquals(pending.txnId, enriched.txnId); assertEquals(pending.ts, enriched.ts)
        assertEquals("黄焖鸡米饭", enriched.name); assertTrue(enriched.dishKey.endsWith("|黄焖鸡米饭"))
        assertFalse(HealthIntakeRules.isUsable(enriched)); assertNull(enriched.calibratedAt)
    }

    @Test fun reuseOnlyOffersNewestCalibratedSingleKnownDishAndNeverMultiOrderTotal() {
        val portions = listOf(MealPortionRecord("c", "p", "老王黄焖鸡", 0, 1, "t1", MealPortion("黄焖鸡米饭")))
        val order = HealthMealSources.fromOrders(listOf(txn()), portions).single()
        fun calibrated(id: String, ts: Long, c: Int, txn: String = id) = MealEntry(id, 1000L, txn, order.dishKey, "黄焖鸡米饭", NutritionFacts(kcal = c.toDouble()), NutritionPrecision.CALIBRATED, ts)
        val older = calibrated("old", 100L, 500); val newer = calibrated("new", 300L, 520); val estimated = calibrated("est", 400L, 999).copy(precision = NutritionPrecision.ESTIMATED)
        assertEquals(newer, HealthMealSources.reusableCalibration(order, listOf(older, newer, estimated)))
        assertNull(HealthMealSources.reusableCalibration(order, listOf(older.copy(txnId = "t1"))))
        assertNull(HealthMealSources.reusableCalibration(order, listOf(older.copy(dishKey = "another-key"))))
        assertNull(HealthMealSources.reusableCalibration(order.copy(reusableKey = false, dishName = "订单合计"), listOf(older.copy(dishKey = order.dishKey))))
        val other = order.copy(txnId = "t2")
        assertEquals(newer, HealthMealSources.reusableCalibration(other, listOf(newer)))
    }

    @Test fun bindingPrefersLinkedCalibratedFactAndNeverBorrowsAnotherOrdersEntry() {
        val order = HealthMealSources.fromOrders(listOf(txn()), emptyList()).single()
        val pending = HealthMealSources.pendingEntry(order)
        val estimated = pending.copy(id = "estimate-1", facts = NutritionFacts(kcal = 500.0), precision = NutritionPrecision.ESTIMATED)
        val calibrated = pending.copy(id = "real-1", facts = NutritionFacts(kcal = 520.0), precision = NutritionPrecision.CALIBRATED, calibratedAt = 5000L)
        val unrelated = calibrated.copy(id = "other", txnId = "other")
        val bound = HealthMealSources.bind(listOf(order), listOf(estimated, calibrated, unrelated)).single()
        assertEquals("real-1", bound.entry?.id)
        val estimatedOnly = HealthMealSources.bind(listOf(order), listOf(estimated)).single()
        assertEquals("estimate-1", estimatedOnly.entry?.id)
        assertTrue(HealthIntakeRules.isUsable(estimatedOnly.entry!!))
        assertFalse(HealthIntakeRules.isCalibrated(estimatedOnly.entry!!))
        val none = HealthMealSources.bind(listOf(order), listOf(unrelated)).single()
        assertNull(none.entry)
    }
}
