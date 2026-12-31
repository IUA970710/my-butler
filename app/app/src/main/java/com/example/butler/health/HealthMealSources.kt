package com.example.butler.health

import com.example.butler.autobook.AutoTxn
import com.example.butler.autobook.TxKind

/** 从真实餐饮支出只读得到的待记餐次；不是营养估算结果，金额也不参与热量计算。 */
data class IntakeMealOrder(
    val txnId: String,
    val ts: Long,
    val shop: String,
    val dishName: String,
    val dishKey: String,
    val displayAmount: Double,
    val reusableKey: Boolean,
    /** 整单实际识别到的菜名；用于多菜自动模板求和，不用于同款复用。 */
    val dishNames: List<String> = emptyList()
)

data class IntakeMealRow(val order: IntakeMealOrder, val entry: MealEntry?)

/**
 * P2 财务 → 健康只读适配（不调用任何财务写入，不改AutoTxn/AssetStore）。
 * 只在用户确认时才把候选变成营养事实；未精校订单只显示待填，不当零摄入/零营养。
 */
object HealthMealSources {
    fun fromOrders(txns: List<AutoTxn>, portions: List<MealPortionRecord>): List<IntakeMealOrder> = txns.asSequence()
        .filter { it.kind == TxKind.EXPENSE && !it.revoked && it.category == "餐饮外卖" }
        .filter { it.id.isNotBlank() && it.amount.isFinite() && it.amount != 0.0 }
        .groupBy { it.id }
        .mapNotNull { (_, same) -> same.maxByOrNull { it.ts } }
        .sortedWith(compareByDescending<AutoTxn> { it.ts }.thenBy { it.id })
        .map { txn ->
            val shop = txn.merchant.trim().ifBlank { txn.appName.trim() }.ifBlank { "餐饮商户" }
            // 自动记账的份量行已关联该真实交易才可作菜名。归一后仅一个不同菜名才可同款复用；
            // 多菜/无菜名只知道订单合计，键带交易号，绝不把别桌的合计当同款营养套用。
            val names = portions.filter { it.txnId == txn.id && it.portion.name.isNotBlank() }
                .map { it.portion.name.trim() }
            val distinctNames = names.distinctBy { HealthKeys.normalize(it) }
            val knownSingleDish = distinctNames.size == 1
            val dish = if (knownSingleDish) distinctNames.single() else "订单合计"
            val key = if (knownSingleDish) HealthKeys.dishKey(shop, dish) else HealthKeys.dishKey(shop, "订单合计") + "#txn:" + txn.id
            IntakeMealOrder(txn.id, txn.ts, shop, dish, key, kotlin.math.abs(txn.amount), knownSingleDish, distinctNames)
        }.toList()

    /** 新建精校的稳定身份；没有既有记录时也用它构造内存草稿，但绝不以零营养精度冒充已精校。 */
    fun pendingEntry(order: IntakeMealOrder): MealEntry = MealEntry(
        id = HealthIntakeRules.mealIdForTxn(order.txnId), ts = order.ts, txnId = order.txnId,
        dishKey = order.dishKey, name = if (order.reusableKey) order.dishName else order.shop + " · 订单合计",
        facts = NutritionFacts(0.0, 0.0, 0.0, 0.0), precision = NutritionPrecision.ESTIMATED, calibratedAt = null
    )

    /**
     * 同款复用只给“填写前参考”，不是本次已估/已精校，也不自动保存：
     * 仅唯一明确菜名同店同菜键可取；多菜/无菜名不外推；只取最新用户精校，未确认估算不充当精校。
     */
    fun reusableCalibration(order: IntakeMealOrder, entries: List<MealEntry>): MealEntry? {
        if (!order.reusableKey) return null
        return entries.filter { it.txnId != order.txnId && it.dishKey == order.dishKey && HealthIntakeRules.isUsable(it) && HealthIntakeRules.isCalibrated(it) }
            .maxByOrNull { it.calibratedAt ?: Long.MIN_VALUE }
    }

    fun bind(orders: List<IntakeMealOrder>, entries: List<MealEntry>): List<IntakeMealRow> = orders.map { order ->
        val candidates = entries.filter { it.txnId == order.txnId }
        val chosen = candidates.maxWithOrNull(compareBy<MealEntry> { if (HealthIntakeRules.isCalibrated(it)) 1 else 0 }
            .thenBy { it.calibratedAt ?: Long.MIN_VALUE }.thenBy { it.ts })
        IntakeMealRow(order, chosen)
    }
}
