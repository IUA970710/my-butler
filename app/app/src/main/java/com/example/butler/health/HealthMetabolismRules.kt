package com.example.butler.health

import java.math.BigDecimal
import java.math.RoundingMode

/**
 * 性别：仅用于 Mifflin-St Jeor 公式；UNKNOWN 表示该数据缺失，缺项保持未知。
 */
enum class BiologicalSex { MALE, FEMALE, UNKNOWN }

/**
 * 活动水平（用户自选），factor 为公开常用的活动系数。
 */
enum class ActivityLevel(val factor: Double, val label: String) {
    SEDENTARY(1.2, "久坐"),
    LIGHT(1.375, "轻度活动"),
    MODERATE(1.55, "中等活动"),
    ACTIVE(1.725, "高活动")
}

/**
 * 基础代谢（BMR）/ 每日总消耗（TDEE）/ 每日净平衡 纯规则模块。
 *
 * 规则：
 * 1. 有可用体脂率时用 Katch-McArdle，否则用 Mifflin-St Jeor；两者的公式与来源见 FORMULA_KATCH / FORMULA_MIFFLIN。
 * 2. 缺体重/身高/年龄/性别时保持未知（null + INSUFFICIENT_DATA），不按 0 计算，也不内置默认体重。
 * 3. 数值非法（NaN / 无穷大 / 越界）时返回 INVALID_INPUT 且无数值。
 * 4. 所有对外数值统一按 BigDecimal.setScale(1, RoundingMode.HALF_UP) 保留 1 位小数。
 * 5. 纯规则、无平台依赖：不做诊断、不开处方、不写任何医疗或营养处方话术。
 */
object HealthMetabolismRules {

    const val EXPLANATION: String =
        "基础代谢（BMR）与每日净平衡都基于公开公式（Mifflin-St Jeor / Katch-McArdle）估算，" +
            "再乘以你自选的活动系数（久坐 1.2 / 轻度活动 1.375 / 中等活动 1.55 / 高活动 1.725）；" +
            "活动水平可由你自己随时调整，估算结果随之更新。" +
            "缺少体重、身高、年龄、性别或体脂率等关键数据时保持未知，不按 0 计算，也不做推测填充。" +
            "本模块只提供能量估算，不诊断疾病、不开处方；如有健康需求请咨询专业人士。"

    const val FORMULA_MIFFLIN: String =
        "Mifflin-St Jeor 公式（公开公式）：基础代谢(kcal/日) = 10×体重(kg) + 6.25×身高(cm) - 5×年龄(岁) + 5（男性）；" +
            "女性在男性式基础上再减 161。要求体重、身高、年龄齐全且性别已知。"

    const val FORMULA_KATCH: String =
        "Katch-McArdle 公式（公开公式）：基础代谢(kcal/日) = 370 + 21.6×瘦体重(kg)，" +
            "其中瘦体重 = 体重(kg) × (1 - 体脂率/100)。体脂率可用时优先使用，与性别无关。"

    private const val FORMULA_NAME_MIFFLIN = "Mifflin-St Jeor"
    private const val FORMULA_NAME_KATCH = "Katch-McArdle"

    private const val WEIGHT_MIN_KG = 20.0
    private const val WEIGHT_MAX_KG = 300.0
    private const val HEIGHT_MIN_CM = 100.0
    private const val HEIGHT_MAX_CM = 250.0
    private const val AGE_MIN_YEARS = 1
    private const val AGE_MAX_YEARS = 120
    private const val BODY_FAT_MIN_PCT = 3.0
    private const val BODY_FAT_MAX_PCT = 60.0

    /** 净平衡说明：估算口径 + 已记录训练消耗不叠加 + 缺数据保持未知。 */
    private const val BALANCE_NOTE =
        "净平衡按公开公式（Mifflin-St Jeor / Katch-McArdle）估算并乘以活动系数，属估算值而非实测，也不是医疗或营养处方；" +
            "缺数据保持未知，不按 0 计算；" +
            "已单独记录的训练消耗见每日能量卡，不重复叠加进本差额。"

    data class BmrInput(
        val bodyWeightKg: Double? = null,
        val heightCm: Double? = null,
        val ageYears: Int? = null,
        val sex: BiologicalSex = BiologicalSex.UNKNOWN,
        val bodyFatPct: Double? = null
    )

    enum class BmrStatus { KNOWN, INSUFFICIENT_DATA, INVALID_INPUT }

    data class BmrResult(
        val status: BmrStatus,
        val kcal: Double? = null,
        val formula: String = "",
        val reason: String = ""
    )

    data class BalanceInput(
        val intakeKcal: Double? = null,
        val bmrKcal: Double? = null,
        val activityLevel: ActivityLevel = ActivityLevel.SEDENTARY,
        val recordedActivityKcal: Double? = null
    )

    enum class BalanceStatus { KNOWN, INSUFFICIENT_DATA, INVALID_INPUT }

    data class BalanceResult(
        val status: BalanceStatus,
        val tdeeKcal: Double? = null,
        val netKcal: Double? = null,
        val note: String = ""
    )

    /**
     * 基础代谢估算。
     * - 体脂率可用（3.0..60.0 闭区间）→ Katch-McArdle，与性别无关。
     * - 否则性别已知且体重/身高/年龄齐全 → Mifflin-St Jeor。
     * - 关键数据缺失 → INSUFFICIENT_DATA（kcal 为 null，保持未知）。
     * - 数值非法（NaN / 无穷大 / 越界）→ INVALID_INPUT（无数值）。
     */
    fun basalMetabolicRate(input: BmrInput): BmrResult {
        val weight = input.bodyWeightKg
        val height = input.heightCm
        val age = input.ageYears
        val bodyFat = input.bodyFatPct

        if (weight != null && !weight.isFinite()) {
            return invalidBmr("体重数值非法（NaN 或无穷大），基础代谢保持未知，不按 0 计算。")
        }
        if (height != null && !height.isFinite()) {
            return invalidBmr("身高数值非法（NaN 或无穷大），基础代谢保持未知，不按 0 计算。")
        }
        if (bodyFat != null && !bodyFat.isFinite()) {
            return invalidBmr("体脂率数值非法（NaN 或无穷大），基础代谢保持未知，不按 0 计算。")
        }
        if (weight != null && (weight < WEIGHT_MIN_KG || weight > WEIGHT_MAX_KG)) {
            return invalidBmr("体重不在合理范围 20.0..300.0 kg 内，基础代谢保持未知，不按 0 计算。")
        }
        if (height != null && (height < HEIGHT_MIN_CM || height > HEIGHT_MAX_CM)) {
            return invalidBmr("身高不在合理范围 100.0..250.0 cm 内，基础代谢保持未知，不按 0 计算。")
        }
        if (age != null && (age < AGE_MIN_YEARS || age > AGE_MAX_YEARS)) {
            return invalidBmr("年龄不在合理范围 1..120 岁内，基础代谢保持未知，不按 0 计算。")
        }

        if (bodyFat != null && bodyFat >= BODY_FAT_MIN_PCT && bodyFat <= BODY_FAT_MAX_PCT) {
            val fat = bodyFat
            val fatWeight = weight
            if (fatWeight == null) {
                return insufficientBmr(listOf("体重"))
            }
            val leanMassKg = fatWeight * (1.0 - fat / 100.0)
            return BmrResult(BmrStatus.KNOWN, round1(370 + 21.6 * leanMassKg), FORMULA_NAME_KATCH, "")
        }

        val missing = mutableListOf<String>()
        if (weight == null) missing.add("体重")
        if (height == null) missing.add("身高")
        if (age == null) missing.add("年龄")
        if (input.sex == BiologicalSex.UNKNOWN) missing.add("性别与体脂率")
        if (missing.isNotEmpty()) {
            return insufficientBmr(missing)
        }

        val w = weight
        val h = height
        val a = age
        if (w == null || h == null || a == null || input.sex == BiologicalSex.UNKNOWN) {
            return insufficientBmr(missing)
        }
        val base = 10.0 * w + 6.25 * h - 5.0 * a
        val kcal = if (input.sex == BiologicalSex.MALE) base + 5.0 else base - 161.0
        return BmrResult(BmrStatus.KNOWN, round1(kcal), FORMULA_NAME_MIFFLIN, "")
    }

    /**
     * 每日总消耗 = 基础代谢 × 活动系数。基础代谢未知或数值非法时返回 null（保持未知）。
     */
    fun tdeeKcal(bmrKcal: Double?, level: ActivityLevel): Double? {
        val bmr = bmrKcal
        if (bmr == null) return null
        if (!bmr.isFinite() || bmr <= 0.0) return null
        return round1(bmr * level.factor)
    }

    /**
     * 每日净平衡 = 摄入 - 每日总消耗。
     * - 缺摄入或缺基础代谢 → INSUFFICIENT_DATA，netKcal 为 null（不按 0 计算，也不只靠摄入推差额）。
     * - 已单独记录的训练消耗不叠加进 net 或 tde（活动系数已含平均活动）。
     */
    fun dailyBalance(input: BalanceInput): BalanceResult {
        val intake = input.intakeKcal
        val bmr = input.bmrKcal
        val level = input.activityLevel

        if (intake != null && (!intake.isFinite() || intake < 0.0)) {
            return BalanceResult(
                BalanceStatus.INVALID_INPUT, null, null,
                "摄入热量数值非法（NaN、无穷大或负数），净平衡保持未知，不按 0 计算；" + BALANCE_NOTE
            )
        }
        if (bmr != null && (!bmr.isFinite() || bmr <= 0.0)) {
            return BalanceResult(
                BalanceStatus.INVALID_INPUT, null, null,
                "基础代谢数值非法（NaN、无穷大或非正数），净平衡保持未知，不按 0 计算；" + BALANCE_NOTE
            )
        }

        val tdee = computeTdee(bmr, level)
        if (intake == null) {
            return BalanceResult(
                BalanceStatus.INSUFFICIENT_DATA, tdee, null,
                "缺少当日摄入记录，净平衡保持未知，不按 0 计算；" + BALANCE_NOTE
            )
        }
        if (tdee == null) {
            return BalanceResult(
                BalanceStatus.INSUFFICIENT_DATA, null, null,
                "缺少基础代谢估算所需数据，净平衡保持未知，不按 0 计算；" + BALANCE_NOTE
            )
        }
        return BalanceResult(BalanceStatus.KNOWN, tdee, round1(intake - tdee), BALANCE_NOTE)
    }

    private fun computeTdee(bmrKcal: Double?, level: ActivityLevel): Double? {
        val bmr = bmrKcal
        if (bmr == null) return null
        if (!bmr.isFinite() || bmr <= 0.0) return null
        return round1(bmr * level.factor)
    }

    private fun insufficientBmr(missing: List<String>): BmrResult =
        BmrResult(
            BmrStatus.INSUFFICIENT_DATA, null, "",
            "缺少" + missing.joinToString("、") + "，无法估算基础代谢；缺项保持未知，不按 0 计算。"
        )

    private fun invalidBmr(reason: String): BmrResult = BmrResult(BmrStatus.INVALID_INPUT, null, "", reason)

    private fun round1(value: Double): Double =
        BigDecimal.valueOf(value).setScale(1, RoundingMode.HALF_UP).toDouble()
}
