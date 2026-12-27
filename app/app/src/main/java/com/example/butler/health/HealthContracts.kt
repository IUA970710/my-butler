package com.example.butler.health

import android.content.Context

/**
 * 可插拔服务接口与只读钩子（P1 预埋，默认全部 NO-OP，不影响现有功能）。
 *
 * 契约见 docs/衡序_饮食训练与提醒_接口预留与评估.md：
 * - 营养估算必须在手机端完成（端侧接口内闭环，不上传个人饮食文本）；
 * - 设备数据失败时降级为手动录入，不阻塞主流程；
 * - 提醒复用现有通道，dedupKey 防重复。
 */

interface NutritionEstimator {
    fun estimate(dishKey: String, displayName: String, ctx: Context): EstimateResult
}

interface WorkoutCalorieEstimator {
    fun estimate(draft: WorkoutDraft, weightKg: Double?): Double?
}

interface DeviceDataProvider {
    val source: String
    fun read(ctx: Context): DeviceVitals?
}

interface ReminderSink {
    fun schedule(type: ReminderType, atMs: Long, dedupKey: String)
}

object NoOpNutritionEstimator : NutritionEstimator {
    override fun estimate(dishKey: String, displayName: String, ctx: Context): EstimateResult =
        EstimateResult(null, 0f, "NONE", "P1 预埋，端侧估算尚未启用")
}

object NoOpWorkoutCalorieEstimator : WorkoutCalorieEstimator {
    override fun estimate(draft: WorkoutDraft, weightKg: Double?): Double? =
        draft.reportedKcal // 仅透传设备上报值，不做公式推断
}

object NoOpReminderSink : ReminderSink {
    override fun schedule(type: ReminderType, atMs: Long, dedupKey: String) = Unit
}

/**
 * 自动记账 → 健康模块的只读扩展点。
 *
 * 默认监听器为空，调用零副作用；后续 P2/P3 只需运行时注入实现，无需改自动记账核心代码。
 */
object HealthHooks {
    @Volatile var nutritionEstimator: NutritionEstimator = NoOpNutritionEstimator
    @Volatile var workoutCalorieEstimator: WorkoutCalorieEstimator = NoOpWorkoutCalorieEstimator
    @Volatile var deviceDataProviders: List<DeviceDataProvider> = emptyList()
    @Volatile var reminderSink: ReminderSink = NoOpReminderSink

    @Volatile var mealDetectedListener: ((MealDetected) -> Unit)? = null
    @Volatile var expenseCommittedListener: ((ExpenseCommitted) -> Unit)? = null

    data class MealDetected(
        val shop: String, val dish: String, val etaAtMs: Long, val pkg: String,
        val portions: List<MealPortion> = emptyList()
    )
    data class ExpenseCommitted(val txnId: String, val packageName: String, val amount: Double, val merchant: String)

    fun onMealDetected(shop: String, dish: String, etaAtMs: Long, pkg: String, portions: List<MealPortion> = emptyList()) {
        mealDetectedListener?.invoke(MealDetected(shop, dish, etaAtMs, pkg, portions))
    }

    fun onExpenseCommitted(txnId: String, packageName: String, amount: Double, merchant: String) {
        expenseCommittedListener?.invoke(ExpenseCommitted(txnId, packageName, amount, merchant))
    }

    /** 送达后 30 分钟补剂提醒锚点（P3 启用）。 */
    fun supplementReminderAt(etaAtMs: Long): Long = etaAtMs + 30 * 60_000L
}
