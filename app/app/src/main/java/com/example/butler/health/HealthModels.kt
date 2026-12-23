package com.example.butler.health

/**
 * 饮食 · 训练 · 提醒 核心模型（P1 预埋，纯 JVM，无 Android UI 依赖）。
 *
 * 契约见 docs/衡序_饮食训练与提醒_接口预留与评估.md。
 * 数据仅存本机 butler_health_v1，不进入 CloudSync/CloudData。
 */

enum class NutritionPrecision { ESTIMATED, CALIBRATED }
enum class WorkoutType { CYCLING, BODYWEIGHT, WEIGHTED, PLAN }
enum class ReminderType { SUPPLEMENT, EXERCISE_DUE, REST_DUE, OVEREAT, UNDEREAT }

/** 四项营养：碳水/蛋白质/脂肪（g）与卡路里（kcal）。 */
data class NutritionFacts(
    val carbG: Double = 0.0,
    val proteinG: Double = 0.0,
    val fatG: Double = 0.0,
    val kcal: Double = 0.0
) {
    operator fun plus(other: NutritionFacts): NutritionFacts = NutritionFacts(
        carbG + other.carbG, proteinG + other.proteinG, fatG + other.fatG, kcal + other.kcal
    )

    companion object {
        fun sum(items: Iterable<NutritionFacts>): NutritionFacts =
            items.fold(NutritionFacts()) { acc, it -> acc + it }
    }
}

data class BodyProfile(
    val age: Int? = null,
    val heightCm: Double? = null,
    val weightKg: Double? = null,
    val bodyFatPct: Double? = null, // 暂无测量工具，预留可空
    val updatedAt: Long = 0L,
    // 2026-12-23 用户拍板：只存出生日期（YYYY-MM-DD），年龄由 BodyMetrics.ageAt 实时派生，
    // 生日当天自动 +1，永不手填、不缓存绝对年龄。追加在末尾，旧 5 字段数据零迁移可读。
    val birthDate: String? = null
) {
    fun bmi(): Double? {
        val h = heightCm ?: return null
        val w = weightKg ?: return null
        if (h <= 0.0 || w <= 0.0) return null
        val m = h / 100.0
        return w / (m * m)
    }
}

data class FoodItem(
    val id: String,
    val name: String,
    val facts: NutritionFacts,
    val updatedAt: Long = 0L
)

data class SupplementItem(
    val id: String,
    val name: String,
    val dosage: Double = 0.0,
    val unit: String = "",
    val targetAmount: Double = 0.0,
    val updatedAt: Long = 0L
)

data class DailyTargets(
    val kcalMin: Double = 0.0, val kcalMax: Double = 0.0,
    val carbMin: Double = 0.0, val carbMax: Double = 0.0,
    val proteinMin: Double = 0.0, val proteinMax: Double = 0.0,
    val fatMin: Double = 0.0, val fatMax: Double = 0.0,
    val enabled: Boolean = false
) {
    /** 超过上限返回 OVEREAT，低于下限返回 UNDEREAT，其余 null（由提醒引擎按权重判定）。 */
    fun verdictFor(f: NutritionFacts): ReminderType? = when {
        !enabled -> null
        kcalMax > 0 && f.kcal > kcalMax -> ReminderType.OVEREAT
        kcalMin > 0 && f.kcal < kcalMin -> ReminderType.UNDEREAT
        else -> null
    }
}

data class MealEntry(
    val id: String,
    val ts: Long,
    val txnId: String? = null,
    val dishKey: String,
    val name: String,
    val facts: NutritionFacts,
    val precision: NutritionPrecision = NutritionPrecision.ESTIMATED,
    val calibratedAt: Long? = null
)

data class EstimateResult(
    val facts: NutritionFacts? = null,
    val confidence: Float = 0f,
    val source: String = "",
    val reason: String = ""
)

data class SupplementLog(
    val date: String,
    val supplementId: String,
    val takenAt: Long = 0L,
    val dose: Double = 0.0
)

data class WorkoutDraft(
    val type: WorkoutType,
    val sets: Int = 0,
    val reps: Int = 0,
    val weightKg: Double? = null,
    val durationMin: Double? = null,
    val distanceKm: Double? = null,
    val reportedKcal: Double? = null
)

data class WorkoutPlan(
    val id: String,
    val name: String,
    val type: WorkoutType,
    val sets: Int = 0,
    val reps: Int = 0,
    val weightKg: Double? = null,
    val targetDays: String = "",
    val note: String = "",
    val updatedAt: Long = 0L
)

data class WorkoutLog(
    val id: String,
    val ts: Long,
    val type: WorkoutType,
    val sets: Int = 0,
    val reps: Int = 0,
    val weightKg: Double? = null,
    val durationMin: Double? = null,
    val distanceKm: Double? = null,
    val kcal: Double? = null,
    val source: String = "MANUAL" // IGPSPORT | MANUAL | ESTIMATED
)

data class DeviceVitals(
    val source: String,
    val heartRate: Double? = null,
    val sleepMinutes: Double? = null,
    val restingHr: Double? = null,
    val ts: Long = 0L
)

data class ReminderState(
    val type: ReminderType,
    val scheduledAt: Long = 0L,
    val firedAt: Long? = null,
    val ackedAt: Long? = null,
    val dedupKey: String = ""
)

/** 精校复用、估算缓存与同款识别的统一键。 */
object HealthKeys {
    fun normalize(s: String): String = s.trim().lowercase()
        .replace(Regex("\\s+"), " ")
        .replace(Regex("[｜|/｜·・，,、()（）\\[\\]【】]"), " ")
        .replace(Regex("\\s+"), " ").trim()

    fun dishKey(shop: String, dish: String): String =
        "${normalize(shop)}|${normalize(dish)}".trim('|')
}
