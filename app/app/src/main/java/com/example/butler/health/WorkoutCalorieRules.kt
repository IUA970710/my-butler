package com.example.butler.health

import java.math.BigDecimal
import java.math.RoundingMode

enum class WorkoutEnergyBasis { REPORTED, ESTIMATED, UNAVAILABLE }

/**
 * P4 训练消耗：只做透明、保守、显式标为估算的参考，不诊断、不制造精确感。
 * 数值依据 2024 Adult Compendium of Physical Activities 的公开条目：
 * 02022 徒手（pushups/situps/pullups/lunges）中等用力 3.8 MET；
 * 02054 负重阻力训练多个动作/可变阻力 3.5 MET。
 * 来源：https://pacompendium.com/conditioning-exercise/ （成人表，2026-12-30只读核对）。
 * 标准MET换算式：kcal ≈ MET × 3.5 × 体重kg ÷ 200 × 时长分钟。
 *
 * 重要边界：组数/次数/额外负重必须完整合法才会估算并保存在训练快照中，但本版不把
 * 负重×次数捏造成机械功：没有动作行程、节奏、组间休息与个体效率数据，不能用它们
 * 精确增加卡路里。缺体重、实际时长或输入不合法时返回不可用，绝不默认70kg或猜时长。
 */
object WorkoutCalorieRules {
    const val MET_CALISTHENICS_MODERATE = 3.8
    const val MET_RESISTANCE_TRAINING = 3.5
    const val SOURCE_CALISTHENICS = "COMPENDIUM_2024:02022"
    const val SOURCE_RESISTANCE = "COMPENDIUM_2024:02054"
    const val FORMULA = "kcal ≈ MET × 3.5 × 体重kg ÷ 200 × 时长分钟；负重另加外功项：额外负重kg×组数×次数×0.000478"
    const val ASSUMED_ROM_M = 0.5
    const val ASSUMED_EFFICIENCY = 0.25
    const val DISCLAIMER = "粗略估算，不是实测消耗或医疗/运动处方；未考虑动作强度、休息、年龄和个体差异。"

    data class Result(
        val kcal: Double? = null,
        val basis: WorkoutEnergyBasis = WorkoutEnergyBasis.UNAVAILABLE,
        val met: Double? = null,
        val weightKg: Double? = null,
        val minutes: Double? = null,
        val source: String = "",
        val reason: String = "",
        val volumeLoadKg: Double? = null,
        val extraWorkKcal: Double? = null
    )

    private fun finiteRange(v: Double?, lo: Double, hi: Double): Boolean = v != null && v.isFinite() && v >= lo && v <= hi
    private fun oneDecimal(v: Double): Double = BigDecimal.valueOf(v).setScale(1, RoundingMode.HALF_UP).toDouble()

    fun estimate(draft: WorkoutDraft, bodyWeightKg: Double?): Result {
        val reported = draft.reportedKcal
        if (reported != null) {
            if (!finiteRange(reported, 1.0, 100_000.0)) return Result(reason = "上报热量必须是大于0、有限且不超过100000 kcal；本次不采用，也不改标签冒充估算")
            return Result(oneDecimal(reported), WorkoutEnergyBasis.REPORTED, source = draft.type.name + ":REPORTED", reason = "采用设备或手动上报值，原样记录为报告值，不是本应用按公式估算")
        }
        if (draft.type != WorkoutType.BODYWEIGHT && draft.type != WorkoutType.WEIGHTED) return Result(reason = "只有徒手或负重训练可用当前MET规则参考；骑行等以码表/手动上报为准，不拿体重硬套")
        if (!finiteRange(bodyWeightKg, 1.0, 500.0)) return Result(reason = "缺少有效体重，不默认体重、本次不估算；请先在身体数据中填写实际体重，或填写设备/手动上报值")
        if (!finiteRange(draft.durationMin, 0.1, 1440.0)) return Result(reason = "缺少本次实际训练时长，不用组数猜时长；请填写后重试，或填写设备/手动上报值")
        if (draft.sets !in 1..100) return Result(reason = "组数缺失或越界，本次不估算")
        if (draft.reps !in 1..1000) return Result(reason = "每组次数缺失或越界，本次不估算")
        if (draft.type == WorkoutType.WEIGHTED && !finiteRange(draft.weightKg, WorkoutPlanRules.WEIGHT_KG_MIN, WorkoutPlanRules.WEIGHT_KG_MAX)) return Result(reason = "负重训练缺少有效额外负重，本次不估算；不会把负重当0或按徒手计算")
        if (draft.type == WorkoutType.BODYWEIGHT && draft.weightKg != null) return Result(reason = "徒手训练不应附额外负重，输入不一致，本次不估算")
        val met = if (draft.type == WorkoutType.BODYWEIGHT) MET_CALISTHENICS_MODERATE else MET_RESISTANCE_TRAINING
        val source = if (draft.type == WorkoutType.BODYWEIGHT) SOURCE_CALISTHENICS else SOURCE_RESISTANCE
        // 十进制计算避免139.65被二进制浮点误舍为139.6；最终只保留一位小数，不展示假精度。
        val volumeLoad = if (draft.type == WorkoutType.WEIGHTED) BigDecimal.valueOf(draft.weightKg!!).multiply(BigDecimal.valueOf(draft.sets.toLong())).multiply(BigDecimal.valueOf(draft.reps.toLong())) else BigDecimal.ZERO
        // 外功项仅用于额外负重：W=mg·h、肌肉效率25%时 kcal=W/4184/0.25；0.5m为公开声明的平均动作行程假设，不是实测。
        val extra = volumeLoad.multiply(BigDecimal.valueOf(ASSUMED_ROM_M)).divide(BigDecimal("4184"), 10, RoundingMode.HALF_UP).divide(BigDecimal.valueOf(ASSUMED_EFFICIENCY), 10, RoundingMode.HALF_UP)
        val kcal = try {
            BigDecimal.valueOf(met).multiply(BigDecimal("3.5")).multiply(BigDecimal.valueOf(bodyWeightKg!!))
                .multiply(BigDecimal.valueOf(draft.durationMin!!)).divide(BigDecimal("200"), 10, RoundingMode.HALF_UP).add(extra)
        } catch (_: Exception) { return Result(reason = "计算结果无效或溢出，本次不估算") }
        if (kcal.signum() <= 0) return Result(reason = "计算结果非正，本次不估算")
        val rounded = kcal.setScale(1, RoundingMode.HALF_UP).toDouble()
        if (!rounded.isFinite() || rounded <= 0.0) return Result(reason = "计算结果溢出或过小，本次不估算")
        return Result(rounded, WorkoutEnergyBasis.ESTIMATED, met, bodyWeightKg, draft.durationMin, source, DISCLAIMER + " 负重额外项按外功估算（行程0.5m、肌肉效率25%），组数×次数×额外负重参与；属于透明假设，非实测或运动处方。", volumeLoad.toDouble(), extra.toDouble())
    }
}
