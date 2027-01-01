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
    val birthDate: String? = null,
    // A378（2027-01-01）P2 每日消耗口径：Mifflin-St Jeor 需要性别，Katch-McArdle 需要体脂率。
    // 性别只存「男/女/未设置」三态，未设置时公式走 Katch（若有体脂率）或保持未知，绝不默认按某一性别算。
    val sex: String? = null,
    // A378 P2 每日消耗口径：用户自选活动水平（久坐/轻度/中等/高活动），默认久坐（保守起点，用户可改）。
    val activityLevel: String? = null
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

data class SupplementComponent(val name: String, val dosage: Double, val unit: String, val targetAmount: Double = 0.0)

data class SupplementItem(
    val id: String,
    val name: String,
    val dosage: Double = 0.0,
    val unit: String = "",
    val targetAmount: Double = 0.0,
    val updatedAt: Long = 0L,
    /** 多成分共用一次打卡；旧数据此表为空，按 dosage/unit/target 单成分解释。 */
    val components: List<SupplementComponent> = emptyList()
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
        (kcalMax > 0 && f.kcal > kcalMax) || (carbMax > 0 && f.carbG > carbMax) || (proteinMax > 0 && f.proteinG > proteinMax) || (fatMax > 0 && f.fatG > fatMax) -> ReminderType.OVEREAT
        (kcalMin > 0 && f.kcal < kcalMin) || (carbMin > 0 && f.carbG < carbMin) || (proteinMin > 0 && f.proteinG < proteinMin) || (fatMin > 0 && f.fatG < fatMin) -> ReminderType.UNDEREAT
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

/**
 * 一道已点菜品的结构化份量（供后续卡路里/碳水/蛋白/脂肪估算，不用于展示）。
 * quantity 是订单「数量×N」；specText 保留页面的份量规格原文（如「30克（60克）」）；
 * pieces 是本行总个数；unitWeightG 是每订单份的克重，totalWeightG 是本行合计克重。
 * 页面未写的字段保持 null，不猜单位克重或把规格混进 name。
 */
data class MealPortion(
    val name: String,
    val quantity: Int? = null,
    val specText: String = "",
    val pieces: Int? = null,
    val unitWeightG: Double? = null,
    val totalWeightG: Double? = null
)

/** 一次订单识别到的结构化份量；独立存 butler_health_v1，txnId 在财务落账后关联，不改 AutoTxn。 */
data class MealPortionRecord(
    val captureId: String,
    val pkg: String,
    val shop: String,
    val etaAtMs: Long = 0L,
    val capturedAtMs: Long = 0L,
    val txnId: String? = null,
    val portion: MealPortion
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
    val source: String = "MANUAL" // IGPSPORT | IGPSPORT_FIT | MANUAL | PLAN | PLAN_ESTIMATED：均保留具体来源，不互相冒充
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

    /** 同一次订单跨多次读屏的稳定键：有 ETA 用 pkg+ETA+店名；无 ETA 仅限当天同店。 */
    fun mealCaptureId(pkg: String, shop: String, etaAtMs: Long, capturedAtMs: Long, dayKey: (Long) -> String): String =
        if (etaAtMs > 0L) "${pkg.trim()}|${etaAtMs}|${normalize(shop)}"
        else "${pkg.trim()}|day:${dayKey(capturedAtMs)}|${normalize(shop)}"
}
