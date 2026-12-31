package com.example.butler.health

import java.math.BigDecimal

/** 每日总账单个营养维度的展示口径；UNKNOWN 包含无有效摄入记录、记录不完整或目标异常，绝不冒算 0/达标。 */
enum class NutrientBand { BELOW, WITHIN, ABOVE, NO_TARGET, DISABLED, UNKNOWN }

data class DailyIntakeSummary(
    val day: String,
    val validEntries: List<MealEntry>,
    val excludedCount: Int,
    val totals: NutritionFacts?,
    val targets: DailyTargets,
    val bands: Map<String, NutrientBand>,
    val invalidTargetKeys: Set<String>
) {
    /** 只表示摄入记录足以汇总；不代表目标配置有效或已经达标。 */
    val isComplete: Boolean get() = validEntries.isNotEmpty() && excludedCount == 0 && totals != null
    val hasActiveVerdict: Boolean get() = bands.values.any { it == NutrientBand.BELOW || it == NutrientBand.WITHIN || it == NutrientBand.ABOVE }
    fun band(key: String): NutrientBand = bands[key] ?: NutrientBand.UNKNOWN
}

/**
 * P2 摄入精校/每日总账纯规则。不写存储、不联网、不估算：
 * - 精校四值必须完整非负有限且至少一项>0，继承既有餐次身份防止重记成另一条；
 * - 总账逐条累加，空日=未知不是0；坏行/溢出/不完整使状态下调UNKNOWN，不硬给吃多吃少结论；
 * - 达标线沿用 P1 的 enabled/空白0=不设限/等值允许口径，边界包含等值。
 */
object HealthIntakeRules {
    val nutrientKeys: List<String> = listOf("kcal", "carb", "protein", "fat")

    fun mealIdForTxn(txnId: String): String = "meal-txn-" + txnId.trim()

    fun isUsable(entry: MealEntry): Boolean {
        val f = entry.facts
        val nums = listOf(f.carbG, f.proteinG, f.fatG, f.kcal)
        return entry.name.isNotBlank() && nums.all { it.isFinite() && it >= 0.0 } && nums.any { it > 0.0 }
    }

    fun isCalibrated(entry: MealEntry): Boolean = entry.precision == NutritionPrecision.CALIBRATED

    fun precisionLabel(p: NutritionPrecision): String = p.name

    fun calibrate(existing: MealEntry, draft: FoodDraft, now: Long): DraftValidation<MealEntry> {
        // 名称来自真实餐次；精校只改四项营养，不复用食物库的“新增/改名”语义。
        val checked = HealthDraftRules.validateFood(draft.copy(name = existing.name.trim()), existing = null, now = now)
        if (!checked.isValid) return DraftValidation(errors = checked.errors)
        val item = checked.value!!
        return DraftValidation(value = existing.copy(
            name = existing.name.trim(), facts = item.facts,
            precision = NutritionPrecision.CALIBRATED, calibratedAt = now
        ))
    }

    fun calibrationDraft(entry: MealEntry): FoodDraft =
        HealthDraftRules.foodDraft(FoodItem(entry.id, entry.name, entry.facts, entry.calibratedAt ?: entry.ts))

    private fun invalidTargetRow(lo: Double, hi: Double, enabled: Boolean): Boolean {
        if (!enabled) return false
        if (!lo.isFinite() || !hi.isFinite() || lo < 0.0 || hi < 0.0) return true
        return lo > 0.0 && hi > 0.0 && lo > hi
    }

    fun summarize(day: String, entries: List<MealEntry>, targets: DailyTargets): DailyIntakeSummary {
        val valid = entries.filter(::isUsable)
        val excluded = entries.size - valid.size
        // Double.MAX_VALUE + 50.0 会静默舍入回 MAX_VALUE；BigDecimal.doubleValue() 也可能舍入回MAX。
        // 因此先在十进制域精确求和，逐项与Double.MAX_VALUE比较，超界即整日降级，绝不丢项后照常判定。
        val exactTotals: List<BigDecimal> = if (valid.isEmpty()) emptyList() else listOf<(NutritionFacts) -> Double>(
            { it.carbG }, { it.proteinG }, { it.fatG }, { it.kcal }
        ).map { select -> valid.fold(BigDecimal.ZERO) { acc, e -> acc.add(BigDecimal.valueOf(select(e.facts))) } }
        val maxRepresentable = BigDecimal.valueOf(Double.MAX_VALUE)
        if (exactTotals.any { it > maxRepresentable }) {
            val bands = nutrientKeys.associateWith { NutrientBand.UNKNOWN }
            return DailyIntakeSummary(day, emptyList(), entries.size, null, targets, bands, emptySet())
        }
        var aggregate: NutritionFacts? = if (valid.isEmpty()) null else NutritionFacts(
            exactTotals[0].toDouble(), exactTotals[1].toDouble(), exactTotals[2].toDouble(), exactTotals[3].toDouble()
        )
        if (aggregate != null && listOf(aggregate.carbG, aggregate.proteinG, aggregate.fatG, aggregate.kcal).any { !it.isFinite() }) {
            // 浮点累加溢出：整日的总量与状态都不可信，不返回Infinity/部分看似正常的行。
            aggregate = null
            val bands = nutrientKeys.associateWith { NutrientBand.UNKNOWN }
            return DailyIntakeSummary(day, emptyList(), entries.size, null, targets, bands, emptySet())
        }
        val rows = linkedMapOf(
            "kcal" to (targets.kcalMin to targets.kcalMax),
            "carb" to (targets.carbMin to targets.carbMax),
            "protein" to (targets.proteinMin to targets.proteinMax),
            "fat" to (targets.fatMin to targets.fatMax)
        )
        val invalidTargets = rows.filterValues { (lo, hi) -> invalidTargetRow(lo, hi, targets.enabled) }.keys
        val bands: Map<String, NutrientBand> = when {
            !targets.enabled -> nutrientKeys.associateWith { NutrientBand.DISABLED }
            aggregate == null || excluded > 0 -> nutrientKeys.associateWith { NutrientBand.UNKNOWN }
            else -> rows.mapValues { (key, pair) ->
                val (lo, hi) = pair
                if (key in invalidTargets) NutrientBand.UNKNOWN
                else if (lo == 0.0 && hi == 0.0) NutrientBand.NO_TARGET
                else {
                    val value = when (key) {
                        "kcal" -> aggregate.kcal; "carb" -> aggregate.carbG
                        "protein" -> aggregate.proteinG; else -> aggregate.fatG
                    }
                    when {
                        hi > 0.0 && value > hi -> NutrientBand.ABOVE
                        lo > 0.0 && value < lo -> NutrientBand.BELOW
                        else -> NutrientBand.WITHIN
                    }
                }
            }
        }
        return DailyIntakeSummary(day, valid, excluded, aggregate, targets, bands, invalidTargets)
    }
}
