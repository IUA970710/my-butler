package com.example.butler.presentation.health

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.autobook.AutoBookStore
import com.example.butler.health.DailyEnergyRecord
import com.example.butler.health.DailyEnergyRules
import com.example.butler.health.DailyIntakeSummary
import com.example.butler.health.FoodDraft
import com.example.butler.health.FoodItem
import com.example.butler.health.HealthIntakeRules
import com.example.butler.health.HealthMealSources
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.IntakeMealRow
import com.example.butler.health.MealEntry
import com.example.butler.health.NutritionPrecision
import com.example.butler.health.WorkoutPlanRules
import kotlinx.coroutines.CoroutineScope
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

/** 摄入总账页状态、每日派生与保存/撤销编排；界面只渲染并转发用户动作。 */
internal class HealthIntakeController(context: Context) {
    private val ctx = context
    var selectedDay by mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())); private set
    var editing by mutableStateOf<IntakeMealRow?>(null); private set
    var quickOpen by mutableStateOf(false); private set
    var quickNotice by mutableStateOf<String?>(null); private set
    var foods by mutableStateOf<List<FoodItem>>(emptyList()); private set
    var entries by mutableStateOf(HealthStore.mealEntries(ctx)); private set
    var orders by mutableStateOf(HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), HealthStore.mealPortions(ctx))); private set
    var rows by mutableStateOf(HealthMealSources.bind(orders, entries)); private set
    var dayRows by mutableStateOf<List<IntakeMealRow>>(emptyList()); private set
    private var activeIds: Set<String> = emptySet()
    private var dayEntries: List<MealEntry> = emptyList()
    private var countableEntries: List<MealEntry> = emptyList()
    var orphanEntries by mutableStateOf<List<MealEntry>>(emptyList()); private set
    private var targets by mutableStateOf(HealthStore.dailyTargets(ctx))
    var summary by mutableStateOf(HealthIntakeRules.summarize(selectedDay, emptyList(), targets)); private set
    var energyRecord by mutableStateOf(DailyEnergyRules.summarize(selectedDay, summary, emptyList())); private set
    var balance by mutableStateOf(HealthBalancePresenter.build(null, HealthStore.bodyProfile(ctx))); private set

    init { refresh() }

    private fun refresh() {
        entries = HealthStore.mealEntries(ctx)
        orders = HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), HealthStore.mealPortions(ctx))
        rows = HealthMealSources.bind(orders, entries)
        targets = HealthStore.dailyTargets(ctx)
        recomputeDay()
    }

    private fun recomputeDay() {
        dayRows = rows.filter { HealthStore.dayKey(it.order.ts) == selectedDay }
        activeIds = orders.map { it.txnId }.toSet()
        dayEntries = entries.filter { HealthStore.dayKey(it.ts) == selectedDay }
        // 财务撤销/超500笔淘汰后，交易不再出现在有效支出源：营养事实保留供审计，但不计入总账且仍可撤销。
        orphanEntries = dayEntries.filter { it.txnId != null && it.txnId !in activeIds }
        countableEntries = dayEntries.filter { it.txnId == null || it.txnId in activeIds }
        summary = HealthIntakeRules.summarize(selectedDay, countableEntries, targets)
        energyRecord = DailyEnergyRules.summarize(selectedDay, summary, HealthStore.workoutLogs(ctx).filter { WorkoutPlanRules.storedLocalDate(it) == selectedDay })
        // 每日净平衡只读身体档案与当天已记录摄入：缺项保持未知，不写财务/训练/目标任何数据。
        val bodyProfile = HealthStore.bodyProfile(ctx)
        val intakeKcal = if (summary.isComplete) summary.totals?.kcal?.takeIf { it.isFinite() && it >= 0.0 } else null
        balance = HealthBalancePresenter.build(intakeKcal, bodyProfile)
    }

    fun shiftDay(delta: Int) { selectedDay = shiftDayKey(selectedDay, delta); recomputeDay() }
    fun openEditor(row: IntakeMealRow) { editing = row }
    fun closeEditor() { editing = null }
    fun openQuickFood() { quickOpen = true; quickNotice = null; foods = HealthStore.foodLibrary(ctx) }
    fun closeQuickFood() { quickOpen = false }

    fun quickLogFood(foodId: String) {
        val rr = HealthStore.quickLogFood(ctx, foodId, System.currentTimeMillis())
        if (rr == HealthWriteResult.OK) { refresh(); selectedDay = HealthStore.dayKey(System.currentTimeMillis()); recomputeDay(); quickOpen = false }
        else quickNotice = healthWriteMessage(rr, "自有食物", "记录")
    }

    fun usable(entry: MealEntry?): Boolean = entry?.let(HealthIntakeRules::isUsable) == true
    fun calibrated(entry: MealEntry?): Boolean = entry != null && HealthIntakeRules.isCalibrated(entry)
    fun orphanUndoable(entry: MealEntry): Boolean = HealthIntakeRules.isUsable(entry) && (HealthIntakeRules.isCalibrated(entry) || entry.precision == NutritionPrecision.ESTIMATED)

    fun editorFor(target: IntakeMealRow, scope: CoroutineScope): HealthIntakeEditorController {
        val allow = target.entry?.txnId == null || target.entry?.txnId in activeIds
        val suggestion = if (target.entry == null) HealthMealSources.reusableCalibration(target.order, entries) else null
        return HealthIntakeEditorController(ctx, target, allow, suggestion, scope, { closeEditor() }, { draft, now, asEstimate -> save(target, draft, now, asEstimate) }, { deleteEntry(it) })
    }

    private fun save(target: IntakeMealRow, draft: FoodDraft, now: Long, asEstimate: Boolean): String? {
        val base = target.entry ?: HealthMealSources.pendingEntry(target.order)
        val checked = HealthIntakeRules.calibrate(base, draft, now).value
        if (checked == null) return "请检查四项营养"
        // 公开库估算只能保存为ESTIMATED；必须由用户查看提示后主动确认，不能借精校标签冒充实测。
        val value = if (asEstimate) checked.copy(precision = NutritionPrecision.ESTIMATED, calibratedAt = null) else checked
        val result = when {
            asEstimate && target.entry == null -> HealthStore.createEstimatedMeal(ctx, value)
            asEstimate && target.entry?.precision == NutritionPrecision.ESTIMATED && target.entry.calibratedAt == null -> HealthStore.saveEstimatedMeal(ctx, value)
            !asEstimate && target.entry == null -> HealthStore.createCalibratedMeal(ctx, value)
            !asEstimate && target.entry?.precision == NutritionPrecision.CALIBRATED -> HealthStore.saveCalibratedMeal(ctx, value)
            else -> HealthWriteResult.FAILED
        }
        if (result == HealthWriteResult.OK) { refresh(); editing = null; return null }
        return healthWriteMessage(result, "摄入总账", if (asEstimate) "保存估算" else "保存")
    }

    private fun deleteEntry(row: IntakeMealRow): String? {
        val entry = row.entry
        if (entry == null || !HealthIntakeRules.isUsable(entry)) return "当前没有可撤销的营养记录"
        val result = if (entry.precision == NutritionPrecision.CALIBRATED) HealthStore.removeCalibratedMeal(ctx, entry.id)
            else if (entry.precision == NutritionPrecision.ESTIMATED && entry.calibratedAt == null) HealthStore.removeEstimatedMeal(ctx, entry.id) else HealthWriteResult.FAILED
        if (result == HealthWriteResult.OK) { refresh(); editing = null; return null }
        return healthWriteMessage(result, "摄入总账", "撤销")
    }

    private fun shiftDayKey(day: String, delta: Int): String {
        val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
        val cal = Calendar.getInstance()
        try { fmt.parse(day)?.let { cal.time = it } } catch (_: Exception) { return day }
        cal.add(Calendar.DAY_OF_MONTH, delta)
        return fmt.format(cal.time)
    }
}
