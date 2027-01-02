package com.example.butler.presentation.health

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.FoodDraft
import com.example.butler.health.HealthIntakeRules
import com.example.butler.health.HealthMealSources
import com.example.butler.health.IntakeMealRow
import com.example.butler.health.MealEntry
import com.example.butler.health.NutritionPrecision
import com.example.butler.health.PublicEstimateCacheService
import com.example.butler.health.PublicFoodCatalog
import com.example.butler.health.WholeMealCatalog
import com.example.butler.health.WholeMealDecomposer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.math.BigDecimal
import java.math.RoundingMode

/** 单份餐次精校/估算弹层的草稿、校验、公开库查询代次与保存委托。 */
internal class HealthIntakeEditorController(
    context: Context,
    val existing: IntakeMealRow,
    val allowSave: Boolean,
    val suggestion: MealEntry?,
    private val scope: CoroutineScope,
    private val onDismissRequested: () -> Unit,
    private val onSaveRequested: (FoodDraft, Long, Boolean) -> String?,
    private val onDeleteRequested: (IntakeMealRow) -> String?
) {
    private val ctx = context
    private val initial = existing.entry?.takeIf(HealthIntakeRules::isUsable)?.let(HealthIntakeRules::calibrationDraft)
        ?: suggestion?.let(HealthIntakeRules::calibrationDraft) ?: FoodDraft()
    private val base = existing.entry ?: HealthMealSources.pendingEntry(existing.order)
    var draft by mutableStateOf(initial); private set
    var attempted by mutableStateOf(false); private set
    var actionError by mutableStateOf<String?>(null); private set
    var confirmDelete by mutableStateOf(false); private set
    val isSavedEstimate = existing.entry?.let { HealthIntakeRules.isUsable(it) && it.precision == NutritionPrecision.ESTIMATED } == true
    var asEstimate by mutableStateOf(isSavedEstimate); private set
    var gramsText by mutableStateOf(""); private set
    var estimating by mutableStateOf(false); private set
    var estimateNotice by mutableStateOf<String?>(null); private set
    var estimateSource by mutableStateOf(""); private set
    var autoBusy by mutableStateOf(false); private set
    private var estimateRequest = 0
    val canDelete = existing.entry?.let { HealthIntakeRules.isUsable(it) && (HealthIntakeRules.isCalibrated(it) || it.precision == NutritionPrecision.ESTIMATED) } == true
    val canEstimate = allowSave && existing.order.reusableKey && PublicFoodCatalog.match(existing.order.dishName) != null && existing.entry?.precision != NutritionPrecision.CALIBRATED
    // 模板命中照旧自动整单估算；白名单可完全分解的未知复合菜也自动估算。只发基础食材通用词、结果低置信，需用户核对后才保存。
    // 已能按克重主动查询的单菜（鸡蛋/米饭等基础食材）不自动联网，保持「打开弹层不自动请求公开库」既有契约。
    val autoEligible = allowSave && existing.entry == null && suggestion == null && (WholeMealCatalog.match(existing.order.dishNames) != null || (WholeMealDecomposer.match(existing.order.dishNames) != null && !canEstimate))
    val deleteWord = if (existing.entry?.precision == NutritionPrecision.ESTIMATED) "估算" else "精校"
    private val validation get() = HealthIntakeRules.calibrate(base, draft, System.currentTimeMillis())
    val errors: Map<String, String> get() = if (attempted) validation.errors else emptyMap()

    fun dismiss() = onDismissRequested()

    fun startAutoEstimate() {
        if (!autoEligible) return
        val token = ++estimateRequest; autoBusy = true; estimateNotice = null; actionError = null
        scope.launch {
            val res = withContext(Dispatchers.IO) { PublicEstimateCacheService.estimateWholeMeal(ctx, existing.order.dishNames) }
            if (token != estimateRequest) return@launch
            autoBusy = false
            val f = res.facts
            if (f != null && draft == FoodDraft()) {
                draft = FoodDraft(carb = estimateInput(f.carbG), protein = estimateInput(f.proteinG), fat = estimateInput(f.fatG), kcal = estimateInput(f.kcal))
                asEstimate = true; attempted = false; estimateSource = res.source
                estimateNotice = "已自动联网估算整单并预填四项，尚未保存。" + res.reason + " 置信度 " + res.confidence + "（低）。"
            } else if (f == null) estimateNotice = res.reason
        }
    }

    fun updateDraft(metric: String, value: String) {
        draft = when (metric) { "carb" -> draft.copy(carb = value); "protein" -> draft.copy(protein = value); "fat" -> draft.copy(fat = value); else -> draft.copy(kcal = value) }
        actionError = null
    }

    fun updateGrams(value: String) {
        if (value.length <= 8) {
            gramsText = value; estimateNotice = null; actionError = null; estimateRequest++; estimating = false; estimateSource = ""
            if (asEstimate) { draft = FoodDraft(); asEstimate = false; attempted = false }
        }
    }

    fun queryByGrams() {
        if (estimating) return
        val grams = gramsText.trim().toDoubleOrNull()
        if (grams == null) { estimateNotice = "请先输入本次食用的克重（克），再查询；不会发送请求。"; asEstimate = isSavedEstimate; return }
        // 每次主动查询都作废旧结果与旧估算预填；请求代次阻止在途旧克重结果回写当前草稿。
        estimateRequest++; val token = estimateRequest
        if (asEstimate) { draft = FoodDraft(); asEstimate = false; attempted = false }
        estimateSource = ""
        estimating = true; estimateNotice = null; actionError = null
        scope.launch {
            val res = withContext(Dispatchers.IO) { PublicEstimateCacheService.query(ctx, existing.order.dishName, grams) }
            if (token != estimateRequest) return@launch
            estimating = false
            val f = res.facts
            if (f != null) {
                draft = FoodDraft(carb = estimateInput(f.carbG), protein = estimateInput(f.proteinG), fat = estimateInput(f.fatG), kcal = estimateInput(f.kcal))
                asEstimate = true; attempted = false; estimateSource = res.source
                estimateNotice = "已预填四项，尚未保存。公开库估算置信度 " + res.confidence + "（低）：" + res.reason + " 来源：" + res.source
            } else {
                estimateSource = ""
                estimateNotice = res.reason + "。本次查询未取得可用估算，未用查询结果预填或自动保存任何数值。"
            }
        }
    }

    fun requestDelete() { confirmDelete = true; actionError = null }
    fun cancelDelete() { confirmDelete = false; actionError = null }
    fun confirmDelete() {
        val error = onDeleteRequested(existing)
        if (error != null) { actionError = error; confirmDelete = false }
    }

    fun save() {
        attempted = true; actionError = null
        val value = validation.value
        if (value != null) actionError = onSaveRequested(draft, System.currentTimeMillis(), asEstimate)
    }

    private fun estimateInput(v: Double): String = if (!v.isFinite()) "" else BigDecimal.valueOf(v).setScale(4, RoundingMode.HALF_UP).stripTrailingZeros().toPlainString()
}
