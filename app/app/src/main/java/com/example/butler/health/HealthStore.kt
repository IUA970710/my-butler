package com.example.butler.health

import android.content.Context
import java.net.URLDecoder
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 饮食 · 训练 · 提醒 本机存储（仅 butler_health_v1，绝不进 CloudSync/CloudData）。
 *
 * P1 预埋：只提供读写门面，不改变任何现有页面或自动记账行为。
 * 记录以 RS 分隔、字段以 FS 分隔，持久化时逐字段 URL 编码，读取时统一解码为明文。
 */
object HealthStore {
    private const val PREF = "butler_health_v1"
    private const val RS = "\u0001"
    private const val FS = "\u0002"
    private const val MAX_ITEMS = 2000

    const val KEY_BODY_PROFILE = "body_profile"
    const val KEY_FOOD_LIBRARY = "food_library"
    const val KEY_SUPPLEMENT_LIBRARY = "supplement_library"
    const val KEY_NUTRITION_TARGETS = "nutrition_targets"
    const val KEY_MEAL_ENTRIES = "meal_entries"
    const val KEY_ESTIMATE_CACHE = "estimate_cache"
    const val KEY_SUPPLEMENT_LOGS = "supplement_logs"
    const val KEY_WORKOUT_PLANS = "workout_plans"
    const val KEY_WORKOUT_LOGS = "workout_logs"
    const val KEY_DEVICE_VITALS = "device_vitals"
    const val KEY_REMINDER_STATE = "reminder_state"

    private val LOCK = Any()
    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)
    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8")
    private fun dec(s: String): String = try { URLDecoder.decode(s, "UTF-8") } catch (_: Exception) { s }
    private fun num(s: String): Double? = s.ifBlank { null }?.toDoubleOrNull()
    private fun int(s: String): Int? = s.ifBlank { null }?.toIntOrNull()
    private fun lng(s: String): Long? = s.ifBlank { null }?.toLongOrNull()
    private fun bool(s: String): Boolean = s == "true"
    private fun opt(v: Double?) = v?.toString().orEmpty()
    private fun opt(v: Int?) = v?.toString().orEmpty()
    private fun opt(v: Long?) = v?.toString().orEmpty()
    private fun opt(v: String?) = v.orEmpty()

    private fun splitRows(raw: String): List<List<String>> = raw.split(RS)
        .filter { it.isNotBlank() }
        .map { row -> row.split(FS).map { dec(it) } }

    private fun joinRows(rows: List<List<String>>): String =
        rows.takeLast(MAX_ITEMS).joinToString(RS) { row -> row.joinToString(FS) { enc(it) } }

    private fun loadRows(ctx: Context, key: String): List<List<String>> =
        synchronized(LOCK) { splitRows(prefs(ctx).getString(key, "").orEmpty()) }

    private fun saveRows(ctx: Context, key: String, rows: List<List<String>>) {
        synchronized(LOCK) { prefs(ctx).edit().putString(key, joinRows(rows)).apply() }
    }

    fun dayKey(ts: Long): String =
        SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).format(Date(ts))

    // ---- body_profile ----
    fun bodyProfile(ctx: Context): BodyProfile = synchronized(LOCK) {
        val f = prefs(ctx).getString(KEY_BODY_PROFILE, "").orEmpty().split(FS)
        if (f.size < 5) return@synchronized BodyProfile()
        // 第 6 字段 birthDate 为 2026-12-23 追加；旧 5 字段记录读为 null，兼容零迁移。
        BodyProfile(int(f[0]), num(f[1]), num(f[2]), num(f[3]), lng(f[4]) ?: 0L,
            f.getOrNull(5)?.ifBlank { null })
    }

    fun saveBodyProfile(ctx: Context, v: BodyProfile) = synchronized(LOCK) {
        prefs(ctx).edit().putString(KEY_BODY_PROFILE,
            listOf(opt(v.age), opt(v.heightCm), opt(v.weightKg), opt(v.bodyFatPct),
                opt(v.updatedAt), opt(v.birthDate)).joinToString(FS)
        ).apply()
    }

    // ---- food_library ----
    fun foodLibrary(ctx: Context): List<FoodItem> = loadRows(ctx, KEY_FOOD_LIBRARY).mapNotNull { f ->
        if (f.size < 7) return@mapNotNull null
        FoodItem(f[0], f[1], NutritionFacts(num(f[2]) ?: 0.0, num(f[3]) ?: 0.0, num(f[4]) ?: 0.0, num(f[5]) ?: 0.0),
            lng(f[6]) ?: 0L)
    }

    fun upsertFood(ctx: Context, v: FoodItem) {
        val rows = loadRows(ctx, KEY_FOOD_LIBRARY).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.name, v.facts.carbG.toString(), v.facts.proteinG.toString(),
            v.facts.fatG.toString(), v.facts.kcal.toString(), v.updatedAt.toString()))
        saveRows(ctx, KEY_FOOD_LIBRARY, rows)
    }

    fun deleteFood(ctx: Context, id: String) =
        saveRows(ctx, KEY_FOOD_LIBRARY, loadRows(ctx, KEY_FOOD_LIBRARY).filter { it.firstOrNull() != id })

    // ---- supplement_library ----
    fun supplementLibrary(ctx: Context): List<SupplementItem> = loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).mapNotNull { f ->
        if (f.size < 6) return@mapNotNull null
        SupplementItem(f[0], f[1], num(f[2]) ?: 0.0, f[3], num(f[4]) ?: 0.0, lng(f[5]) ?: 0L)
    }

    fun upsertSupplement(ctx: Context, v: SupplementItem) {
        val rows = loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.name, v.dosage.toString(), v.unit, v.targetAmount.toString(), v.updatedAt.toString()))
        saveRows(ctx, KEY_SUPPLEMENT_LIBRARY, rows)
    }

    fun deleteSupplement(ctx: Context, id: String) =
        saveRows(ctx, KEY_SUPPLEMENT_LIBRARY, loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).filter { it.firstOrNull() != id })

    // ---- nutrition_targets ----
    fun dailyTargets(ctx: Context): DailyTargets = synchronized(LOCK) {
        val f = prefs(ctx).getString(KEY_NUTRITION_TARGETS, "").orEmpty().split(FS)
        if (f.size < 9) return@synchronized DailyTargets()
        DailyTargets(num(f[0]) ?: 0.0, num(f[1]) ?: 0.0, num(f[2]) ?: 0.0, num(f[3]) ?: 0.0,
            num(f[4]) ?: 0.0, num(f[5]) ?: 0.0, num(f[6]) ?: 0.0, num(f[7]) ?: 0.0, bool(f[8]))
    }

    fun saveDailyTargets(ctx: Context, v: DailyTargets) = synchronized(LOCK) {
        prefs(ctx).edit().putString(KEY_NUTRITION_TARGETS,
            listOf(v.kcalMin, v.kcalMax, v.carbMin, v.carbMax, v.proteinMin, v.proteinMax,
                v.fatMin, v.fatMax).map { it.toString() }.plus(v.enabled.toString()).joinToString(FS)
        ).apply()
    }

    // ---- meal_entries ----
    fun mealEntries(ctx: Context): List<MealEntry> = loadRows(ctx, KEY_MEAL_ENTRIES).mapNotNull { f ->
        if (f.size < 10) return@mapNotNull null
        MealEntry(f[0], lng(f[1]) ?: 0L, f[2].ifBlank { null }, f[3], f[4],
            NutritionFacts(num(f[5]) ?: 0.0, num(f[6]) ?: 0.0, num(f[7]) ?: 0.0, num(f[8]) ?: 0.0),
            if (f[9] == "CALIBRATED") NutritionPrecision.CALIBRATED else NutritionPrecision.ESTIMATED,
            lng(f[10]))
    }

    fun addMeal(ctx: Context, v: MealEntry) {
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.ts.toString(), v.txnId.orEmpty(), v.dishKey, v.name,
            v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(),
            v.facts.kcal.toString(), v.precision.name, opt(v.calibratedAt)))
        saveRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /** 同款精校复用：只返回 CALIBRATED 的最新一条。 */
    fun calibratedMealFor(ctx: Context, dishKey: String): MealEntry? =
        mealEntries(ctx).filter { it.dishKey == dishKey && it.precision == NutritionPrecision.CALIBRATED }
            .maxByOrNull { it.calibratedAt ?: it.ts }

    fun mealsForDay(ctx: Context, day: String): List<MealEntry> =
        mealEntries(ctx).filter { dayKey(it.ts) == day }

    // ---- estimate_cache ----
    data class CachedEstimate(val facts: NutritionFacts, val confidence: Float, val source: String, val ts: Long)

    fun cachedEstimate(ctx: Context, dishKey: String): CachedEstimate? = loadRows(ctx, KEY_ESTIMATE_CACHE)
        .firstOrNull { it.size >= 8 && it[0] == dishKey }?.let { f ->
            CachedEstimate(NutritionFacts(num(f[1]) ?: 0.0, num(f[2]) ?: 0.0, num(f[3]) ?: 0.0, num(f[4]) ?: 0.0),
                (num(f[5]) ?: 0.0).toFloat(), f[6], lng(f[7]) ?: 0L)
        }

    fun putEstimateCache(ctx: Context, dishKey: String, v: CachedEstimate) {
        val rows = loadRows(ctx, KEY_ESTIMATE_CACHE).filter { it.firstOrNull() != dishKey }.toMutableList()
        rows.add(listOf(dishKey, v.facts.carbG.toString(), v.facts.proteinG.toString(),
            v.facts.fatG.toString(), v.facts.kcal.toString(), v.confidence.toString(), v.source, v.ts.toString()))
        saveRows(ctx, KEY_ESTIMATE_CACHE, rows)
    }

    // ---- supplement_logs ----
    fun supplementLogs(ctx: Context): List<SupplementLog> = loadRows(ctx, KEY_SUPPLEMENT_LOGS).mapNotNull { f ->
        if (f.size < 4) return@mapNotNull null
        SupplementLog(f[0], f[1], lng(f[2]) ?: 0L, num(f[3]) ?: 0.0)
    }

    fun markSupplementTaken(ctx: Context, log: SupplementLog) {
        val rows = loadRows(ctx, KEY_SUPPLEMENT_LOGS)
            .filter { !(it.size >= 2 && it[0] == log.date && it[1] == log.supplementId) }.toMutableList()
        rows.add(listOf(log.date, log.supplementId, log.takenAt.toString(), log.dose.toString()))
        saveRows(ctx, KEY_SUPPLEMENT_LOGS, rows)
    }

    fun takenSupplementIds(ctx: Context, date: String): Set<String> =
        supplementLogs(ctx).filter { it.date == date }.map { it.supplementId }.toSet()

    // ---- workout_plans ----
    fun workoutPlans(ctx: Context): List<WorkoutPlan> = loadRows(ctx, KEY_WORKOUT_PLANS).mapNotNull { f ->
        if (f.size < 9) return@mapNotNull null
        WorkoutPlan(f[0], f[1], workType(f[2]), int(f[3]) ?: 0, int(f[4]) ?: 0, num(f[5]), f[6], f[7], lng(f[8]) ?: 0L)
    }

    fun upsertWorkoutPlan(ctx: Context, v: WorkoutPlan) {
        val rows = loadRows(ctx, KEY_WORKOUT_PLANS).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.name, v.type.name, v.sets.toString(), v.reps.toString(),
            opt(v.weightKg), v.targetDays, v.note, v.updatedAt.toString()))
        saveRows(ctx, KEY_WORKOUT_PLANS, rows)
    }

    fun deleteWorkoutPlan(ctx: Context, id: String) =
        saveRows(ctx, KEY_WORKOUT_PLANS, loadRows(ctx, KEY_WORKOUT_PLANS).filter { it.firstOrNull() != id })

    // ---- workout_logs ----
    fun workoutLogs(ctx: Context): List<WorkoutLog> = loadRows(ctx, KEY_WORKOUT_LOGS).mapNotNull { f ->
        if (f.size < 10) return@mapNotNull null
        WorkoutLog(f[0], lng(f[1]) ?: 0L, workType(f[2]), int(f[3]) ?: 0, int(f[4]) ?: 0,
            num(f[5]), num(f[6]), num(f[7]), num(f[8]), f[9].ifBlank { "MANUAL" })
    }

    fun addWorkoutLog(ctx: Context, v: WorkoutLog) {
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.ts.toString(), v.type.name, v.sets.toString(), v.reps.toString(),
            opt(v.weightKg), opt(v.durationMin), opt(v.distanceKm), opt(v.kcal), v.source))
        saveRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    // ---- device_vitals ----
    fun deviceVitals(ctx: Context): DeviceVitals? = synchronized(LOCK) {
        val f = prefs(ctx).getString(KEY_DEVICE_VITALS, "").orEmpty().split(FS)
        if (f.size < 5) return@synchronized null
        DeviceVitals(f[0], num(f[1]), num(f[2]), num(f[3]), lng(f[4]) ?: 0L)
    }

    fun saveDeviceVitals(ctx: Context, v: DeviceVitals) = synchronized(LOCK) {
        prefs(ctx).edit().putString(KEY_DEVICE_VITALS,
            listOf(v.source, opt(v.heartRate), opt(v.sleepMinutes), opt(v.restingHr), opt(v.ts)).joinToString(FS)
        ).apply()
    }

    // ---- reminder_state ----
    fun reminderStates(ctx: Context): List<ReminderState> = loadRows(ctx, KEY_REMINDER_STATE).mapNotNull { f ->
        if (f.size < 5) return@mapNotNull null
        ReminderState(reminderType(f[0]), lng(f[1]) ?: 0L, lng(f[2]), lng(f[3]), f[4])
    }

    fun saveReminderState(ctx: Context, v: ReminderState) {
        val rows = loadRows(ctx, KEY_REMINDER_STATE)
            .filter { !(it.size >= 5 && it[4] == v.dedupKey && it[0] == v.type.name) }.toMutableList()
        rows.add(listOf(v.type.name, v.scheduledAt.toString(), opt(v.firedAt), opt(v.ackedAt), v.dedupKey))
        saveRows(ctx, KEY_REMINDER_STATE, rows)
    }

    private fun workType(s: String): WorkoutType =
        runCatching { WorkoutType.valueOf(s) }.getOrDefault(WorkoutType.PLAN)

    private fun reminderType(s: String): ReminderType =
        runCatching { ReminderType.valueOf(s) }.getOrDefault(ReminderType.SUPPLEMENT)
}
