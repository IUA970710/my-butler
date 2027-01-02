package com.example.butler.presentation.health

import com.example.butler.health.ActivityLevel
import com.example.butler.health.BiologicalSex
import com.example.butler.health.BodyMetrics
import com.example.butler.health.BodyProfile
import com.example.butler.health.HealthMetabolismRules
import java.util.Calendar

/** 每日净平衡卡所需的只读展示模型；所有公式与缺项口径都留在功能层。 */
internal data class DailyBalanceDisplay(
    val intakeKcal: Double?,
    val bmrKnown: Boolean,
    val bmrKcal: Double?,
    val bmrFormula: String,
    val bmrReason: String,
    val levelLabel: String,
    val levelFactor: Double,
    val levelNote: String,
    val tdeeKcal: Double?,
    val netKcal: Double?,
    val note: String,
    val explanation: String
)

internal object HealthBalancePresenter {
    fun build(intakeKcal: Double?, profile: BodyProfile): DailyBalanceDisplay {
        val age = BodyMetrics.ageAt(profile.birthDate, Calendar.getInstance())
        val sex = when (profile.sex) {
            "男" -> BiologicalSex.MALE
            "女" -> BiologicalSex.FEMALE
            else -> BiologicalSex.UNKNOWN
        }
        val level = when (profile.activityLevel) {
            "轻度活动" -> ActivityLevel.LIGHT
            "中等活动" -> ActivityLevel.MODERATE
            "高活动" -> ActivityLevel.ACTIVE
            else -> ActivityLevel.SEDENTARY
        }
        val bmr = HealthMetabolismRules.basalMetabolicRate(
            HealthMetabolismRules.BmrInput(profile.weightKg, profile.heightCm, age, sex, profile.bodyFatPct)
        )
        val balance = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(intakeKcal, bmr.kcal, level, null)
        )
        val bmrKnown = bmr.status == HealthMetabolismRules.BmrStatus.KNOWN && bmr.kcal != null
        return DailyBalanceDisplay(
            intakeKcal = intakeKcal,
            bmrKnown = bmrKnown,
            bmrKcal = if (bmrKnown) bmr.kcal else null,
            bmrFormula = bmr.formula,
            bmrReason = bmr.reason,
            levelLabel = level.label,
            levelFactor = level.factor,
            levelNote = if (profile.activityLevel.isNullOrBlank()) " · 身体档案未设置活动水平，按久坐保守估算" else "",
            tdeeKcal = balance.tdeeKcal,
            netKcal = balance.netKcal,
            note = balance.note,
            explanation = HealthMetabolismRules.EXPLANATION
        )
    }
}
