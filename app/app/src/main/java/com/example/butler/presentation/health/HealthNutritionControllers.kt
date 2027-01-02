package com.example.butler.presentation.health

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.FoodDraft
import com.example.butler.health.FoodItem
import com.example.butler.health.HealthDraftRules
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.SupplementDraft
import com.example.butler.health.SupplementItem
import com.example.butler.health.TargetsDraft

/** 饮食资料库页状态与保存编排。 */
internal class HealthNutritionController(context: Context) {
    private val ctx = context
    var tab by mutableStateOf("food"); private set
    var foods by mutableStateOf(HealthStore.foodLibrary(ctx)); private set
    var supplements by mutableStateOf(HealthStore.supplementLibrary(ctx)); private set
    var addingFood by mutableStateOf(false); private set
    var editingFood by mutableStateOf<FoodItem?>(null); private set
    var addingSupplement by mutableStateOf(false); private set
    var editingSupplement by mutableStateOf<SupplementItem?>(null); private set
    var targetsDraft by mutableStateOf(HealthDraftRules.targetsDraft(HealthStore.dailyTargets(ctx))); private set
    var targetsAttempted by mutableStateOf(false); private set
    var targetsNotice by mutableStateOf(false); private set
    var targetsActionError by mutableStateOf<String?>(null); private set

    /** 达标线校验错误：仅在用户尝试保存后暴露，界面直接渲染，不碰规则层。 */
    val targetsErrors: Map<String, String> get() = if (targetsAttempted) HealthDraftRules.validateTargets(targetsDraft).errors else emptyMap()

    fun selectTab(t: String) { tab = t }
    fun openAddFood() { editingFood = null; addingFood = true }
    fun openEditFood(item: FoodItem) { editingFood = item; addingFood = false }
    fun closeFoodEditor() { addingFood = false; editingFood = null }
    fun openAddSupplement() { editingSupplement = null; addingSupplement = true }
    fun openEditSupplement(item: SupplementItem) { editingSupplement = item; addingSupplement = false }
    fun closeSupplementEditor() { addingSupplement = false; editingSupplement = null }

    private fun saveFoodItem(item: FoodItem): HealthWriteResult {
        val result = HealthStore.saveFood(ctx, item)
        if (result == HealthWriteResult.OK) foods = HealthStore.foodLibrary(ctx)
        return result
    }
    private fun deleteFoodItem(item: FoodItem): HealthWriteResult {
        val result = HealthStore.removeFood(ctx, item.id)
        if (result == HealthWriteResult.OK) foods = HealthStore.foodLibrary(ctx)
        return result
    }
    private fun saveSupplementItem(item: SupplementItem): HealthWriteResult {
        val result = HealthStore.saveSupplement(ctx, item)
        if (result == HealthWriteResult.OK) supplements = HealthStore.supplementLibrary(ctx)
        return result
    }
    private fun deleteSupplementItem(item: SupplementItem): HealthWriteResult {
        val result = HealthStore.removeSupplement(ctx, item.id)
        if (result == HealthWriteResult.OK) supplements = HealthStore.supplementLibrary(ctx)
        return result
    }

    fun foodEditorFor(existing: FoodItem?): FoodEditorController =
        FoodEditorController(existing, { closeFoodEditor() }, { saveFoodItem(it) }, if (existing != null) { { deleteFoodItem(it) } } else null)
    fun supplementEditorFor(existing: SupplementItem?): SupplementEditorController =
        SupplementEditorController(existing, { closeSupplementEditor() }, { saveSupplementItem(it) }, if (existing != null) { { deleteSupplementItem(it) } } else null)

    fun updateTargetsDraft(value: TargetsDraft) { targetsDraft = value; targetsNotice = false; targetsActionError = null }
    fun saveTargets() {
        targetsAttempted = true; targetsNotice = false; targetsActionError = null
        val value = HealthDraftRules.validateTargets(targetsDraft).value
        if (value != null) {
            val result = HealthStore.saveNutritionTargets(ctx, value)
            if (result == HealthWriteResult.OK) { targetsDraft = HealthDraftRules.targetsDraft(HealthStore.dailyTargets(ctx)); targetsAttempted = false; targetsNotice = true }
            else targetsActionError = healthWriteMessage(result, "达标线", "保存")
        }
    }
}

/** 食物编辑弹层草稿、校验与落库结果提示。 */
internal class FoodEditorController(
    val existing: FoodItem?,
    private val onDismiss: () -> Unit,
    private val onSave: (FoodItem) -> HealthWriteResult,
    private val onDelete: ((FoodItem) -> HealthWriteResult)?
) {
    var draft by mutableStateOf(existing?.let(HealthDraftRules::foodDraft) ?: FoodDraft()); private set
    var attempted by mutableStateOf(false); private set
    var actionError by mutableStateOf<String?>(null); private set
    var confirmDelete by mutableStateOf(false); private set
    private val validation get() = HealthDraftRules.validateFood(draft, existing = existing, now = System.currentTimeMillis())
    val errors: Map<String, String> get() = if (attempted) validation.errors else emptyMap()
    val errorKeys: Set<String> get() = errors.keys
    val isValid: Boolean get() = validation.isValid
    val statusMessage: String? get() = actionError ?: errors.values.firstOrNull() ?: if (isValid) "✓ 四项数值有效 · 仅本机保存" else null
    fun dismiss() = onDismiss()
    fun updateName(v: String) { draft = draft.copy(name = v); actionError = null }
    fun updateCarb(v: String) { draft = draft.copy(carb = v); actionError = null }
    fun updateProtein(v: String) { draft = draft.copy(protein = v); actionError = null }
    fun updateFat(v: String) { draft = draft.copy(fat = v); actionError = null }
    fun updateKcal(v: String) { draft = draft.copy(kcal = v); actionError = null }
    fun requestDelete() { confirmDelete = true; actionError = null }
    fun cancelDelete() { confirmDelete = false; actionError = null }
    fun confirmDelete() {
        val existing = existing ?: return
        val result = onDelete?.invoke(existing) ?: return
        if (result == HealthWriteResult.OK) onDismiss() else { actionError = healthWriteMessage(result, "食物库", "删除"); confirmDelete = false }
    }
    fun save() {
        attempted = true; actionError = null
        val item = validation.value
        if (item != null) {
            val result = onSave(item)
            if (result == HealthWriteResult.OK) onDismiss() else actionError = healthWriteMessage(result, "食物库", "保存")
        }
    }
}

/** 补剂编辑弹层草稿、校验与落库结果提示。 */
internal class SupplementEditorController(
    val existing: SupplementItem?,
    private val onDismiss: () -> Unit,
    private val onSave: (SupplementItem) -> HealthWriteResult,
    private val onDelete: ((SupplementItem) -> HealthWriteResult)?
) {
    var draft by mutableStateOf(existing?.let(HealthDraftRules::supplementDraft) ?: SupplementDraft()); private set
    var attempted by mutableStateOf(false); private set
    var actionError by mutableStateOf<String?>(null); private set
    var confirmDelete by mutableStateOf(false); private set
    private val validation get() = HealthDraftRules.validateSupplement(draft, existing = existing, now = System.currentTimeMillis())
    val errors: Map<String, String> get() = if (attempted) validation.errors else emptyMap()
    val errorKeys: Set<String> get() = errors.keys
    val isValid: Boolean get() = validation.isValid
    val statusMessage: String? get() = actionError ?: errors.values.firstOrNull() ?: if (isValid) "✓ 剂量有效 · 仅本机保存" else null
    fun dismiss() = onDismiss()
    fun updateName(v: String) { draft = draft.copy(name = v); actionError = null }
    fun updateDosage(v: String) { draft = draft.copy(dosage = v); actionError = null }
    fun updateUnit(v: String) { draft = draft.copy(unit = v); actionError = null }
    fun updateTargetAmount(v: String) { draft = draft.copy(targetAmount = v); actionError = null }
    fun updateComponents(v: String) { if (v.length <= 1200) { draft = draft.copy(components = v); actionError = null } }
    fun requestDelete() { confirmDelete = true; actionError = null }
    fun cancelDelete() { confirmDelete = false; actionError = null }
    fun confirmDelete() {
        val existing = existing ?: return
        val result = onDelete?.invoke(existing) ?: return
        if (result == HealthWriteResult.OK) onDismiss() else { actionError = healthWriteMessage(result, "补剂库", "删除"); confirmDelete = false }
    }
    fun save() {
        attempted = true; actionError = null
        val item = validation.value
        if (item != null) {
            val result = onSave(item)
            if (result == HealthWriteResult.OK) onDismiss() else actionError = healthWriteMessage(result, "补剂库", "保存")
        }
    }
}
/** 资料库卡片展示用草稿数值格式化（纯展示，规则来源集中在 presentation）。 */
internal object HealthNutritionDisplay {
    fun foodNums(item: FoodItem): FoodDraft = HealthDraftRules.foodDraft(item)
    fun supplementNums(item: SupplementItem): SupplementDraft = HealthDraftRules.supplementDraft(item)
}
