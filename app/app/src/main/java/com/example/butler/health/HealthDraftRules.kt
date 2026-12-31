package com.example.butler.health

import java.math.BigDecimal
import java.util.UUID

/** 表单原始文本；只做用户输入校验和保存前归一，不在这里写任何存储或触发提醒。 */
data class FoodDraft(
    val name: String = "", val carb: String = "", val protein: String = "",
    val fat: String = "", val kcal: String = ""
)

data class SupplementDraft(
    val name: String = "", val dosage: String = "", val unit: String = "", val targetAmount: String = "",
    /** 多成分模式每行：成分名|单次剂量|单位|每日目标(可空)。非空时替代旧单成分输入。 */
    val components: String = ""
)

data class TargetsDraft(
    val kcalMin: String = "", val kcalMax: String = "",
    val carbMin: String = "", val carbMax: String = "",
    val proteinMin: String = "", val proteinMax: String = "",
    val fatMin: String = "", val fatMax: String = "",
    val enabled: Boolean = false
)

/** value 仅在 errors 为空时非空；errors 按字段名给出可直接展示的中文原因。 */
data class DraftValidation<T>(val value: T? = null, val errors: Map<String, String> = emptyMap()) {
    val isValid: Boolean get() = value != null && errors.isEmpty()
}

/**
 * P1-B 饮食资料库的纯 JVM 规则（食物每份四项、补剂剂量/可选目标、每日达标线）。
 * 不夹值、不静默把未知/空白当 0；只有明确写 0 才存 0。读取旧值用同一套规则再校验。
 */
object HealthDraftRules {

    private fun requiredNumber(raw: String, label: String, positive: Boolean = false): Pair<Double?, String?> {
        val text = raw.trim()
        if (text.isEmpty()) return null to "请填写$label"
        val value = text.toDoubleOrNull() ?: return null to "${label}请输入数字"
        if (value.isNaN()) return null to "${label}请输入数字"
        if (!value.isFinite()) return null to "${label}数值过大"
        if (value < 0.0) return null to "${label}不能为负数"
        if (positive && value <= 0.0) return null to "${label}须大于 0"
        return value to null
    }

    private fun optionalNonNegative(raw: String, label: String, numericMessage: String = "请输入有效数字"): Pair<Double?, String?> {
        val text = raw.trim()
        if (text.isEmpty()) return 0.0 to null
        val value = text.toDoubleOrNull() ?: return null to "$label$numericMessage"
        if (value.isNaN()) return null to "$label$numericMessage"
        if (!value.isFinite()) return null to "${label}数值过大"
        if (value < 0.0) return null to "${label}不能为负数"
        return value to null
    }

    fun validateFood(
        draft: FoodDraft, existing: FoodItem? = null, now: Long = 0L,
        newId: () -> String = { UUID.randomUUID().toString() }
    ): DraftValidation<FoodItem> {
        val errors = linkedMapOf<String, String>()
        val name = draft.name.trim()
        if (name.isEmpty()) errors["name"] = "请填写食物名称"
        fun field(key: String, raw: String, label: String): Double? {
            val (value, error) = requiredNumber(raw, label)
            if (error != null) errors[key] = error
            return value
        }
        val carb = field("carb", draft.carb, "碳水")
        val protein = field("protein", draft.protein, "蛋白质")
        val fat = field("fat", draft.fat, "脂肪")
        val kcal = field("kcal", draft.kcal, "热量")
        if (errors.isNotEmpty()) return DraftValidation(errors = errors)
        val facts = NutritionFacts(carb!!, protein!!, fat!!, kcal!!)
        if (listOf(carb, protein, fat, kcal).all { it == 0.0 }) {
            return DraftValidation(errors = mapOf("facts" to "四项营养至少一项大于 0"))
        }
        val item = FoodItem(existing?.id ?: newId(), name, facts, now)
        return DraftValidation(value = item)
    }

    fun validateSupplement(
        draft: SupplementDraft, existing: SupplementItem? = null, now: Long = 0L,
        newId: () -> String = { UUID.randomUUID().toString() }
    ): DraftValidation<SupplementItem> {
        val errors = linkedMapOf<String, String>()
        val name = draft.name.trim()
        if (name.isEmpty()) errors["name"] = "请填写补剂名称"
        if (draft.components.isNotBlank()) {
            val parsed = draft.components.lines().map { it.trim() }.filter { it.isNotEmpty() }.map { line ->
                val p = line.split('|').map { it.trim() }
                if (p.size !in 2..4) { errors["components"] = "每行格式：成分名|单次剂量|单位|每日目标（目标可空）"; return@map null }
                val d = p[1].toDoubleOrNull(); val t = if (p.size >= 4 && p[3].isNotEmpty()) p[3].toDoubleOrNull() else 0.0
                if (p[0].isEmpty() || p[2].isEmpty() || d == null || !d.isFinite() || d <= 0.0 || t == null || !t.isFinite() || t < 0.0) { errors["components"] = "多成分需填名称、单位、正数单次剂量和非负每日目标"; return@map null }
                SupplementComponent(p[0], d, p[2], t)
            }.filterNotNull()
            if (errors.containsKey("components")) return DraftValidation(errors = errors)
            if (parsed.isEmpty() || parsed.map { it.name to it.unit }.distinct().size != parsed.size) { errors["components"] = "至少一个成分，且成分名与单位不可重复"; return DraftValidation(errors = errors) }
            if (name.isEmpty()) return DraftValidation(errors = errors)
            val first = parsed.first()
            return DraftValidation(value = SupplementItem(existing?.id ?: newId(), name, first.dosage, first.unit, first.targetAmount, now, parsed))
        }
        val (dosage, dosageError) = requiredNumber(draft.dosage, "单次剂量", positive = true)
        if (dosageError != null) errors["dosage"] = dosageError
        val unit = draft.unit.trim()
        if (unit.isEmpty()) errors["unit"] = "请填写单位"
        val (target, targetError) = optionalNonNegative(draft.targetAmount, "每日目标", "请输入数字")
        if (targetError != null) errors["targetAmount"] = targetError
        if (errors.isNotEmpty()) return DraftValidation(errors = errors)
        val item = SupplementItem(existing?.id ?: newId(), name, dosage!!, unit, target ?: 0.0, now)
        return DraftValidation(value = item)
    }

    fun validateTargets(draft: TargetsDraft): DraftValidation<DailyTargets> {
        val errors = linkedMapOf<String, String>()
        val values = linkedMapOf<String, Double>()
        val fields = listOf(
            "kcalMin" to draft.kcalMin, "kcalMax" to draft.kcalMax,
            "carbMin" to draft.carbMin, "carbMax" to draft.carbMax,
            "proteinMin" to draft.proteinMin, "proteinMax" to draft.proteinMax,
            "fatMin" to draft.fatMin, "fatMax" to draft.fatMax
        )
        val labels = mapOf(
            "kcalMin" to "热量下限", "kcalMax" to "热量上限", "carbMin" to "碳水下限", "carbMax" to "碳水上限",
            "proteinMin" to "蛋白质下限", "proteinMax" to "蛋白质上限", "fatMin" to "脂肪下限", "fatMax" to "脂肪上限"
        )
        for ((key, raw) in fields) {
            val (value, error) = optionalNonNegative(raw, labels.getValue(key))
            if (error != null) errors[key] = error else values[key] = value!!
        }
        val rows = listOf(
            Triple("kcal", "热量", "kcalMin" to "kcalMax"),
            Triple("carb", "碳水", "carbMin" to "carbMax"),
            Triple("protein", "蛋白质", "proteinMin" to "proteinMax"),
            Triple("fat", "脂肪", "fatMin" to "fatMax")
        )
        for ((row, label, pair) in rows) {
            val lo = values[pair.first] ?: continue
            val hi = values[pair.second] ?: continue
            if (lo > 0.0 && hi > 0.0 && lo > hi) errors[row] = "${label}下限不能高于上限"
        }
        if (errors.isEmpty() && draft.enabled && values.values.none { it > 0.0 }) {
            errors["enabled"] = "开启达标判断前，至少填写一项大于 0 的目标"
        }
        if (errors.isNotEmpty()) return DraftValidation(errors = errors)
        return DraftValidation(value = DailyTargets(
            kcalMin = values.getValue("kcalMin"), kcalMax = values.getValue("kcalMax"),
            carbMin = values.getValue("carbMin"), carbMax = values.getValue("carbMax"),
            proteinMin = values.getValue("proteinMin"), proteinMax = values.getValue("proteinMax"),
            fatMin = values.getValue("fatMin"), fatMax = values.getValue("fatMax"),
            enabled = draft.enabled
        ))
    }

    private fun editable(value: Double, blankZero: Boolean): String {
        if (value == 0.0) return if (blankZero) "" else "0"
        if (!value.isFinite()) return value.toString()
        return BigDecimal.valueOf(value).stripTrailingZeros().toPlainString()
    }

    fun foodDraft(item: FoodItem): FoodDraft = FoodDraft(
        name = item.name, carb = editable(item.facts.carbG, false), protein = editable(item.facts.proteinG, false),
        fat = editable(item.facts.fatG, false), kcal = editable(item.facts.kcal, false)
    )

    fun supplementDraft(item: SupplementItem): SupplementDraft = SupplementDraft(
        name = item.name, dosage = editable(item.dosage, false), unit = item.unit,
        targetAmount = editable(item.targetAmount, true),
        components = item.components.joinToString("\n") { it.name + "|" + editable(it.dosage, false) + "|" + it.unit + "|" + editable(it.targetAmount, true) }
    )

    fun targetsDraft(v: DailyTargets): TargetsDraft = TargetsDraft(
        kcalMin = editable(v.kcalMin, true), kcalMax = editable(v.kcalMax, true),
        carbMin = editable(v.carbMin, true), carbMax = editable(v.carbMax, true),
        proteinMin = editable(v.proteinMin, true), proteinMax = editable(v.proteinMax, true),
        fatMin = editable(v.fatMin, true), fatMax = editable(v.fatMax, true), enabled = v.enabled
    )
}
