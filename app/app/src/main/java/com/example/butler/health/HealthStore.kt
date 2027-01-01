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
/** P1-B 设置页保存结果：只有磁盘提交成功才是 OK，容量满/提交失败必须让 UI 如实提示。 */
enum class HealthWriteResult { OK, LIMIT_REACHED, FAILED }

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
    /** 外卖订单识别到的逐菜份量（数量/规格/个数/克重），与财务流水分开，只供营养统计。 */
    const val KEY_MEAL_PORTIONS = "meal_portions"
    const val KEY_ESTIMATE_CACHE = "estimate_cache"
    const val KEY_SUPPLEMENT_LOGS = "supplement_logs"
    const val KEY_WORKOUT_PLANS = "workout_plans"
    const val KEY_WORKOUT_LOGS = "workout_logs"
    const val KEY_DEVICE_VITALS = "device_vitals"
    const val KEY_REMINDER_STATE = "reminder_state"
    const val KEY_SUPPLEMENT_REMINDER_ENABLED = "supplement_reminder_enabled"
const val KEY_HEALTH_REMINDER_CONFIG = "health_reminder_config_v1"
const val KEY_RECOVERY_CHECKINS = "recovery_checkins_v1"
    /** A378 P2 体脂/体重趋势样本：按日期一行，只存本机。 */
    const val KEY_BODY_FAT_SAMPLES = "body_fat_samples_v1"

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

    /** P1-B 检查式写入不做 takeLast：调用方先判容量，失败绝不悄悄挤掉最旧条目。 */
    private fun encodeRows(rows: List<List<String>>): String =
        rows.joinToString(RS) { row -> row.joinToString(FS) { enc(it) } }

    /**
     * 真实 Android 的 Editor.commit() 会先改本进程 mMap 再写盘；写盘失败只返回 false，不回滚内存。
     * 因此失败时把旧原始串（原本不存在则 remove）同步恢复回内存，再尽力异步落盘旧值。
     * 这样 FAILED 后所有读路径仍看到失败前数据，后续其他成功写入也不会把失败值顺带落盘。
     */
    private fun commitText(ctx: Context, key: String, payload: String): HealthWriteResult {
        val p = prefs(ctx)
        val old = p.getString(key, null)
        if (p.edit().putString(key, payload).commit()) return HealthWriteResult.OK
        val rollback = p.edit()
        if (old == null) rollback.remove(key) else rollback.putString(key, old)
        rollback.apply()
        return HealthWriteResult.FAILED
    }

    private fun commitRows(ctx: Context, key: String, rows: List<List<String>>): HealthWriteResult =
        commitText(ctx, key, encodeRows(rows))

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
        // 第 7/8 字段 sex/activityLevel 为 A378 P2 追加；旧记录读为 null（未设置），同样零迁移。
        BodyProfile(int(f[0]), num(f[1]), num(f[2]), num(f[3]), lng(f[4]) ?: 0L,
            f.getOrNull(5)?.ifBlank { null },
            f.getOrNull(6)?.ifBlank { null },
            f.getOrNull(7)?.ifBlank { null })
    }

    fun saveBodyProfile(ctx: Context, v: BodyProfile) = synchronized(LOCK) {
        prefs(ctx).edit().putString(KEY_BODY_PROFILE,
            listOf(opt(v.age), opt(v.heightCm), opt(v.weightKg), opt(v.bodyFatPct),
                opt(v.updatedAt), opt(v.birthDate), opt(v.sex), opt(v.activityLevel)).joinToString(FS)
        ).apply()
    }

    // ---- food_library ----
    fun foodLibrary(ctx: Context): List<FoodItem> = loadRows(ctx, KEY_FOOD_LIBRARY).mapNotNull { f ->
        if (f.size < 7) return@mapNotNull null
        FoodItem(f[0], f[1], NutritionFacts(num(f[2]) ?: 0.0, num(f[3]) ?: 0.0, num(f[4]) ?: 0.0, num(f[5]) ?: 0.0),
            lng(f[6]) ?: 0L)
    }

    /** 检查式保存：新增达上限返回 LIMIT_REACHED；编辑同 id 不占新名额；磁盘失败返回 FAILED。 */
    fun saveFood(ctx: Context, v: FoodItem): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_FOOD_LIBRARY).toMutableList()
        val row = listOf(v.id, v.name, v.facts.carbG.toString(), v.facts.proteinG.toString(),
            v.facts.fatG.toString(), v.facts.kcal.toString(), v.updatedAt.toString())
        val index = rows.indexOfFirst { it.firstOrNull() == v.id }
        if (index >= 0) rows[index] = row
        else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(row)
        }
        commitRows(ctx, KEY_FOOD_LIBRARY, rows)
    }

    fun removeFood(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        commitRows(ctx, KEY_FOOD_LIBRARY, loadRows(ctx, KEY_FOOD_LIBRARY).filter { it.firstOrNull() != id })
    }

    /** 旧调用方兼容入口；正常容量内行为不变，达上限不再悄悄淘汰最旧项。 */
    fun upsertFood(ctx: Context, v: FoodItem) { saveFood(ctx, v) }

    fun deleteFood(ctx: Context, id: String) { removeFood(ctx, id) }

    // ---- supplement_library ----
    fun supplementLibrary(ctx: Context): List<SupplementItem> = loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).mapNotNull { f ->
        if (f.size < 6) return@mapNotNull null
        SupplementItem(f[0], f[1], num(f[2]) ?: 0.0, f[3], num(f[4]) ?: 0.0, lng(f[5]) ?: 0L)
    }

    fun saveSupplement(ctx: Context, v: SupplementItem): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).toMutableList()
        val row = listOf(v.id, v.name, v.dosage.toString(), v.unit, v.targetAmount.toString(), v.updatedAt.toString())
        val index = rows.indexOfFirst { it.firstOrNull() == v.id }
        if (index >= 0) rows[index] = row
        else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(row)
        }
        commitRows(ctx, KEY_SUPPLEMENT_LIBRARY, rows)
    }

    fun removeSupplement(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        commitRows(ctx, KEY_SUPPLEMENT_LIBRARY, loadRows(ctx, KEY_SUPPLEMENT_LIBRARY).filter { it.firstOrNull() != id })
    }

    fun upsertSupplement(ctx: Context, v: SupplementItem) { saveSupplement(ctx, v) }

    fun deleteSupplement(ctx: Context, id: String) { removeSupplement(ctx, id) }

    // ---- nutrition_targets ----
    fun dailyTargets(ctx: Context): DailyTargets = synchronized(LOCK) {
        val f = prefs(ctx).getString(KEY_NUTRITION_TARGETS, "").orEmpty().split(FS)
        if (f.size < 9) return@synchronized DailyTargets()
        DailyTargets(num(f[0]) ?: 0.0, num(f[1]) ?: 0.0, num(f[2]) ?: 0.0, num(f[3]) ?: 0.0,
            num(f[4]) ?: 0.0, num(f[5]) ?: 0.0, num(f[6]) ?: 0.0, num(f[7]) ?: 0.0, bool(f[8]))
    }

    fun saveNutritionTargets(ctx: Context, v: DailyTargets): HealthWriteResult = synchronized(LOCK) {
        val payload = listOf(v.kcalMin, v.kcalMax, v.carbMin, v.carbMax, v.proteinMin, v.proteinMax,
            v.fatMin, v.fatMax).map { it.toString() }.plus(v.enabled.toString()).joinToString(FS)
        commitText(ctx, KEY_NUTRITION_TARGETS, payload)
    }

    fun saveDailyTargets(ctx: Context, v: DailyTargets) { saveNutritionTargets(ctx, v) }

    // ---- meal_entries ----
    /**
     * 每个原始行独立解析；缺列/空数字/非法数字给NaN保留“异常行”身份，绝不补0或静默丢弃。
     * 新总账把这类行计为excluded并显示未知；旧 addMeal/recordDetectedMeal 不依赖本读取器。
     */
    private fun parseMealRow(f: List<String>): MealEntry = MealEntry(
        id = f.getOrNull(0).orEmpty(), ts = lng(f.getOrNull(1).orEmpty()) ?: 0L,
        txnId = f.getOrNull(2)?.ifBlank { null }, dishKey = f.getOrNull(3).orEmpty(), name = f.getOrNull(4).orEmpty(),
        facts = NutritionFacts(num(f.getOrNull(5).orEmpty()) ?: Double.NaN, num(f.getOrNull(6).orEmpty()) ?: Double.NaN,
            num(f.getOrNull(7).orEmpty()) ?: Double.NaN, num(f.getOrNull(8).orEmpty()) ?: Double.NaN),
        precision = if (f.getOrNull(9) == "CALIBRATED") NutritionPrecision.CALIBRATED else NutritionPrecision.ESTIMATED,
        calibratedAt = lng(f.getOrNull(10).orEmpty())
    )

    fun mealEntries(ctx: Context): List<MealEntry> = loadRows(ctx, KEY_MEAL_ENTRIES).map(::parseMealRow)

    /** 原始行索引与解析结果必须一一对应，禁止一个列表定位索引、另一个列表取旧值。 */
    private fun mealRowsWithIndex(rows: List<List<String>>): List<Pair<Int, MealEntry>> =
        rows.mapIndexed { index, row -> index to parseMealRow(row) }

    fun addMeal(ctx: Context, v: MealEntry) {
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).filter { it.firstOrNull() != v.id }.toMutableList()
        rows.add(listOf(v.id, v.ts.toString(), v.txnId.orEmpty(), v.dishKey, v.name,
            v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(),
            v.facts.kcal.toString(), v.precision.name, opt(v.calibratedAt)))
        saveRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /**
     * P2 精校检查式写入：只能原位修改既有餐次，绝不新增/淘汰/重排或改交易身份。
     * 旧 addMeal 保持原行为给自动记账/历史兼容；新界面的精校走本门面。
     * HealthIntakeRules.isCalibrated 只检查输出事实/精度；ESTIMATED 事实未确认不得仅改标签，
     * 调用方必须经 HealthIntakeRules.calibrate 生成已校验值。
     */
    fun saveCalibratedMeal(ctx: Context, v: MealEntry): HealthWriteResult = synchronized(LOCK) {
        if (!HealthIntakeRules.isCalibrated(v) || !HealthIntakeRules.isUsable(v)) return@synchronized HealthWriteResult.FAILED
        val calibratedAt = v.calibratedAt
        if (calibratedAt == null || calibratedAt <= 0L) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        // 唯一匹配同一原始行；前导坏行/重复ID产生歧义时拒绝，绝不换错行造成双计或假成功。
        val matches = mealRowsWithIndex(rows).filter { it.second.id == v.id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val (index, old) = matches.single()
        if (old.ts != v.ts || old.txnId != v.txnId || old.dishKey != v.dishKey || old.name.trim() != v.name.trim()) {
            return@synchronized HealthWriteResult.FAILED
        }
        // 新精校必须是新的确认时间；旧精校再改也要晚于上次确认，防旧快照覆盖/仅改精度标签。
        if (old.calibratedAt != null && calibratedAt <= old.calibratedAt!!) return@synchronized HealthWriteResult.FAILED
        val row = listOf(v.id, v.ts.toString(), v.txnId.orEmpty(), v.dishKey, v.name.trim(),
            v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(),
            v.facts.kcal.toString(), v.precision.name, opt(v.calibratedAt))
        rows[index] = row
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /**
     * P2 从真实餐饮支出首次精校：只新增一条已校验精校事实，不改原财务流水。
     * 每笔交易最多一条事实；已有该交易（无论估算/旧ID）必须走绑定后的原位编辑，防重复计数/静默覆盖。
     * 达上限明确LIMIT_REACHED，不淘汰旧项；提交失败沿用旧串回滚门面。
     */
    fun createCalibratedMeal(ctx: Context, v: MealEntry): HealthWriteResult = synchronized(LOCK) {
        if (!HealthIntakeRules.isCalibrated(v) || !HealthIntakeRules.isUsable(v)) return@synchronized HealthWriteResult.FAILED
        val txnId = v.txnId ?: return@synchronized HealthWriteResult.FAILED
        if (txnId.isBlank() || txnId != txnId.trim() || v.id != HealthIntakeRules.mealIdForTxn(txnId)) return@synchronized HealthWriteResult.FAILED
        val calibratedAt = v.calibratedAt ?: return@synchronized HealthWriteResult.FAILED
        if (calibratedAt <= 0L) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        if (rows.any { it.firstOrNull() == v.id || it.getOrNull(2) == txnId }) return@synchronized HealthWriteResult.FAILED
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(listOf(v.id, v.ts.toString(), txnId, v.dishKey, v.name.trim(),
            v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(),
            v.facts.kcal.toString(), v.precision.name, calibratedAt.toString()))
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /** 自有食物库快速记一份：写入当前时刻的独立餐次，不进财务账、不绑定交易、不覆盖库。 */
    fun quickLogFood(ctx: Context, foodId: String, nowMs: Long): HealthWriteResult = synchronized(LOCK) {
        if (nowMs <= 0L) return@synchronized HealthWriteResult.FAILED
        val food = foodLibrary(ctx).firstOrNull { it.id == foodId } ?: return@synchronized HealthWriteResult.FAILED
        val facts = food.facts
        val nums = listOf(facts.carbG, facts.proteinG, facts.fatG, facts.kcal)
        if (food.name.isBlank() || nums.any { !it.isFinite() || it < 0.0 } || nums.none { it > 0.0 }) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        val id = "meal-food-" + java.util.UUID.randomUUID().toString()
        rows.add(listOf(id, nowMs.toString(), "", "food:" + food.id, food.name.trim(), facts.carbG.toString(), facts.proteinG.toString(), facts.fatG.toString(), facts.kcal.toString(), NutritionPrecision.CALIBRATED.name, nowMs.toString()))
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /**
     * P2 撤销一次用户精校：只删这条 CALIBRATED 事实，不删财务交易/其它餐次/手工资料，不改任何金额。
     * 不存在的ID或估算/异常行一律FAILED；失败回滚沿用commitText，旧值不留到后续写入。
     */
    fun removeCalibratedMeal(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        val matches = mealRowsWithIndex(rows).filter { it.second.id == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val (index, old) = matches.single()
        if (!HealthIntakeRules.isUsable(old) || !HealthIntakeRules.isCalibrated(old)) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(index)
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /** P3 公开库低置信估算：只保存用户确认后的可用四项，精度必须是ESTIMATED，绝不冒充精校。 */
    private fun estimatedRow(v: MealEntry): Boolean =
        HealthIntakeRules.isUsable(v) && v.precision == NutritionPrecision.ESTIMATED && v.calibratedAt == null

    /** 首次保存用户确认的估算；与精校共用一笔交易一条事实的约束，已有任何事实都拒绝，改走绑定后原位更新。 */
    fun createEstimatedMeal(ctx: Context, v: MealEntry): HealthWriteResult = synchronized(LOCK) {
        val txnId = v.txnId ?: return@synchronized HealthWriteResult.FAILED
        if (!estimatedRow(v) || txnId.isBlank() || txnId != txnId.trim() || v.id != HealthIntakeRules.mealIdForTxn(txnId)) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        if (rows.any { it.firstOrNull() == v.id || it.getOrNull(2) == txnId }) return@synchronized HealthWriteResult.FAILED
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(listOf(v.id, v.ts.toString(), txnId, v.dishKey, v.name.trim(), v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(), v.facts.kcal.toString(), NutritionPrecision.ESTIMATED.name, ""))
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /** 只原位更新本来就是未精校估算的行；不改变身份/交易/菜名，不降级CALIBRATED，歧义或坏旧行不冒改。 */
    fun saveEstimatedMeal(ctx: Context, v: MealEntry): HealthWriteResult = synchronized(LOCK) {
        if (!estimatedRow(v)) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        val matches = mealRowsWithIndex(rows).filter { it.second.id == v.id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val (index, old) = matches.single()
        if (old.precision != NutritionPrecision.ESTIMATED || old.calibratedAt != null) return@synchronized HealthWriteResult.FAILED
        if (old.ts != v.ts || old.txnId != v.txnId || old.dishKey != v.dishKey || old.name.trim() != v.name.trim()) return@synchronized HealthWriteResult.FAILED
        rows[index] = listOf(v.id, v.ts.toString(), v.txnId.orEmpty(), v.dishKey, v.name.trim(), v.facts.carbG.toString(), v.facts.proteinG.toString(), v.facts.fatG.toString(), v.facts.kcal.toString(), NutritionPrecision.ESTIMATED.name, "")
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    /** 只撤销用户确认保存的可用估算事实，不碰精校、坏行、财务交易或其它餐次。 */
    fun removeEstimatedMeal(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_MEAL_ENTRIES).toMutableList()
        val matches = mealRowsWithIndex(rows).filter { it.second.id == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val (index, old) = matches.single()
        if (!estimatedRow(old)) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(index)
        commitRows(ctx, KEY_MEAL_ENTRIES, rows)
    }

    // ---- meal_portions（结构化份量；meal_entries 仍只放营养事实，不把未知营养填 0 冒充已估算） ----
    fun mealPortions(ctx: Context): List<MealPortionRecord> =
        loadRows(ctx, KEY_MEAL_PORTIONS).mapNotNull(::portionRecord)

    private fun portionRecord(f: List<String>): MealPortionRecord? {
        if (f.size < 12 || f[0].isBlank() || f[6].isBlank()) return null
        return MealPortionRecord(
            captureId = f[0], pkg = f[1], shop = f[2], etaAtMs = lng(f[3]) ?: 0L,
            capturedAtMs = lng(f[4]) ?: 0L, txnId = f[5].ifBlank { null },
            portion = MealPortion(f[6], int(f[7]), f[8], int(f[9]), num(f[10]), num(f[11]))
        )
    }

    private fun portionRow(v: MealPortionRecord): List<String> = listOf(
        v.captureId, v.pkg, v.shop, v.etaAtMs.toString(), v.capturedAtMs.toString(), opt(v.txnId),
        v.portion.name, opt(v.portion.quantity), v.portion.specText, opt(v.portion.pieces),
        opt(v.portion.unitWeightG), opt(v.portion.totalWeightG)
    )

    /** 同单重复读屏只更新同一 captureId+菜名，保留已识别字段；返回实际改动的行数。 */
    fun upsertMealPortions(ctx: Context, records: List<MealPortionRecord>): Int = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_MEAL_PORTIONS).toMutableList()
        var changed = 0
        for (raw in records) {
            val name = raw.portion.name.trim().take(60)
            if (raw.captureId.isBlank() || name.isEmpty()) continue
            val incoming = raw.copy(portion = raw.portion.copy(name = name))
            val idx = rows.indexOfFirst { it.size >= 12 && it[0] == incoming.captureId && it[6] == name }
            if (idx < 0) {
                rows.add(portionRow(incoming))
                changed++
            } else {
                val old = portionRecord(rows[idx]) ?: continue
                val merged = old.copy(
                    pkg = incoming.pkg.ifBlank { old.pkg }, shop = incoming.shop.ifBlank { old.shop },
                    etaAtMs = if (incoming.etaAtMs > 0L) incoming.etaAtMs else old.etaAtMs,
                    capturedAtMs = maxOf(old.capturedAtMs, incoming.capturedAtMs),
                    txnId = incoming.txnId ?: old.txnId,
                    portion = old.portion.copy(
                        quantity = incoming.portion.quantity ?: old.portion.quantity,
                        specText = incoming.portion.specText.ifBlank { old.portion.specText },
                        pieces = incoming.portion.pieces ?: old.portion.pieces,
                        unitWeightG = incoming.portion.unitWeightG ?: old.portion.unitWeightG,
                        totalWeightG = incoming.portion.totalWeightG ?: old.portion.totalWeightG
                    )
                )
                val row = portionRow(merged)
                if (row != rows[idx]) { rows[idx] = row; changed++ }
            }
        }
        if (changed > 0) prefs(ctx).edit().putString(KEY_MEAL_PORTIONS, joinRows(rows)).apply()
        changed
    }

    /** 自动记账识别到份量时调用：仅写 butler_health_v1，返回新增/更新的份量行数。 */
    fun recordDetectedMeal(
        ctx: Context, pkg: String, shop: String, etaAtMs: Long, capturedAtMs: Long,
        portions: List<MealPortion>, txnId: String? = null
    ): Int {
        if (pkg.isBlank() || shop.isBlank() || portions.isEmpty()) return 0
        val captureId = HealthKeys.mealCaptureId(pkg, shop, etaAtMs, capturedAtMs, ::dayKey)
        return upsertMealPortions(ctx, portions.filter { it.name.isNotBlank() }.map {
            MealPortionRecord(captureId, pkg, shop, etaAtMs, capturedAtMs, txnId, it)
        })
    }

    /** 先识别份量、后落账时，把最近一次同来源未关联捕获挂到该交易；不覆盖已关联的其他交易。 */
    fun linkPendingMealPortions(
        ctx: Context, pkg: String, txnId: String, txnTs: Long, windowMs: Long = 120_000L
    ): Int = synchronized(LOCK) {
        if (txnId.isBlank()) return@synchronized 0
        val rows = loadRows(ctx, KEY_MEAL_PORTIONS).toMutableList()
        // 该交易已直接关联过份量时不再吸收其他待定捕获，避免同来源短时间多单错挂。
        if (rows.any { it.size >= 6 && it[5] == txnId }) return@synchronized 0
        val pending = rows.mapNotNull(::portionRecord).filter {
            it.pkg == pkg && it.txnId == null && kotlin.math.abs(it.capturedAtMs - txnTs) <= windowMs
        }
        if (pending.isEmpty()) return@synchronized 0
        val nearest = pending.minOf { kotlin.math.abs(it.capturedAtMs - txnTs) }
        val ids = pending.filter { kotlin.math.abs(it.capturedAtMs - txnTs) == nearest }.map { it.captureId }.toSet()
        var changed = 0
        for (i in rows.indices) {
            val rec = portionRecord(rows[i]) ?: continue
            if (rec.captureId in ids && rec.txnId == null) {
                rows[i] = portionRow(rec.copy(txnId = txnId))
                changed++
            }
        }
        if (changed > 0) prefs(ctx).edit().putString(KEY_MEAL_PORTIONS, joinRows(rows)).apply()
        changed
    }

    fun mealPortionsForTxn(ctx: Context, txnId: String): List<MealPortionRecord> =
        mealPortions(ctx).filter { it.txnId == txnId }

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

    fun putEstimateCache(ctx: Context, dishKey: String, v: CachedEstimate) = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_ESTIMATE_CACHE).filter { it.firstOrNull() != dishKey }.toMutableList()
        rows.add(listOf(dishKey, v.facts.carbG.toString(), v.facts.proteinG.toString(),
            v.facts.fatG.toString(), v.facts.kcal.toString(), v.confidence.toString(), v.source, v.ts.toString()))
        // 新公开估算缓存专属上限：只淘汰自己最旧的128条，保留其它精校/同款估算缓存及其顺序。
        // 整个读改写在同一把锁内，避免两个成功查询交错丢缓存；旧缓存仍best-effort，不承担唯一数据源。
        val legacy = rows.filter { it.firstOrNull()?.startsWith("off-public-v2:") != true }
        val own = rows.filter { it.firstOrNull()?.startsWith("off-public-v2:") == true }.takeLast(128)
        saveRows(ctx, KEY_ESTIMATE_CACHE, legacy + own)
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

    /** P3检查式打卡：从本机真实补剂库取剂量与单位，不信任界面旧值；同补剂同日最多一条，编辑原位不增行。 */
    fun logSupplementTaken(ctx: Context, supplementId: String, date: String, takenAt: Long): HealthWriteResult = synchronized(LOCK) {
        val item = supplementLibrary(ctx).firstOrNull { it.id == supplementId } ?: return@synchronized HealthWriteResult.FAILED
        if (!SupplementIntakeRules.validDate(date) || takenAt <= 0L || !SupplementIntakeRules.validItem(item)) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_SUPPLEMENT_LOGS).toMutableList()
        val indexes = rows.mapIndexedNotNull { i, f -> if (f.getOrNull(0) == date && f.getOrNull(1) == supplementId) i else null }
        if (indexes.size > 1) return@synchronized HealthWriteResult.FAILED
        val row = listOf(date, supplementId, takenAt.toString(), item.dosage.toString())
        if (indexes.size == 1) rows[indexes.single()] = row
        else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(row)
        }
        commitRows(ctx, KEY_SUPPLEMENT_LOGS, rows)
    }

    /** P3撤销一次打卡：只删该日该补剂唯一日志，不删补剂库；无日志/歧义拒绝，失败回滚由commitText保障。 */
    fun removeSupplementTaken(ctx: Context, date: String, supplementId: String): HealthWriteResult = synchronized(LOCK) {
        if (!SupplementIntakeRules.validDate(date) || supplementId.isBlank()) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_SUPPLEMENT_LOGS).toMutableList()
        val indexes = rows.mapIndexedNotNull { i, f -> if (f.getOrNull(0) == date && f.getOrNull(1) == supplementId) i else null }
        if (indexes.size != 1) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(indexes.single())
        commitRows(ctx, KEY_SUPPLEMENT_LOGS, rows)
    }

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

    private fun workoutPlanRow(v: WorkoutPlan): List<String> = listOf(v.id, v.name.trim(), v.type.name, v.sets.toString(), v.reps.toString(), opt(v.weightKg), v.targetDays, v.note.trim(), v.updatedAt.toString())
    private fun workoutLogRow(v: WorkoutLog): List<String> = listOf(v.id, v.ts.toString(), v.type.name, v.sets.toString(), v.reps.toString(), opt(v.weightKg), opt(v.durationMin), opt(v.distanceKm), opt(v.kcal), v.source)

    /** P4 用户设定/调整计划：检查式新增或原位更新，不改其它计划/历史完成记录，满额不淘汰。 */
    fun saveWorkoutPlanChecked(ctx: Context, v: WorkoutPlan): HealthWriteResult = synchronized(LOCK) {
        val clean = WorkoutPlanRules.normalize(v) ?: return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_PLANS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == clean.id }
        if (matches.size > 1) return@synchronized HealthWriteResult.FAILED
        if (matches.size == 1) rows[matches.single().index] = workoutPlanRow(clean) else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(workoutPlanRow(clean))
        }
        commitRows(ctx, KEY_WORKOUT_PLANS, rows)
    }

    /** 只删用户计划，历史完成日志保留；不存在/重复ID不写。 */
    fun deleteWorkoutPlanChecked(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_WORKOUT_PLANS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(matches.single().index)
        commitRows(ctx, KEY_WORKOUT_PLANS, rows)
    }

    /**
     * P4 按用户设定周几对某个本地日期打钩：从当前计划生成一条快照日志，消耗留空不冒充已估算。
     * 同计划同日幂等（已有该ID返回OK不重写）；无计划/非计划日不记；满额不淘汰。
     */
    fun completeWorkoutPlanChecked(ctx: Context, planId: String, date: String, now: Long): HealthWriteResult = synchronized(LOCK) {
        if (now <= 0L || date > dayKey(now)) return@synchronized HealthWriteResult.FAILED
        val plans = workoutPlans(ctx).filter { it.id == planId }
        if (plans.size != 1) return@synchronized HealthWriteResult.FAILED
        val log = WorkoutPlanRules.snapshot(plans.single(), date) ?: return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        if (rows.any { it.firstOrNull() == log.id }) return@synchronized HealthWriteResult.OK
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(workoutLogRow(log))
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /**
     * 用户确认实际时长后，为已完成的计划打钩附加透明MET粗估算。
     * 只更新该计划该日、本来就是PLAN来源的行；保留组次/负重快照，来源改PLAN_ESTIMATED；不猜上报值。
     * 缺有效体重/时长/不支持的记录一律FAILED不改，不冒充已估算。
     */
    fun estimateCompletedWorkoutChecked(ctx: Context, planId: String, date: String, bodyWeightKg: Double?, durationMin: Double?): HealthWriteResult = synchronized(LOCK) {
        val id = WorkoutPlanRules.logId(planId, date)
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val index = matches.single().index
        val raw = rows[index]
        if (raw.getOrNull(9) != "PLAN" && raw.getOrNull(9) != "PLAN_ESTIMATED") return@synchronized HealthWriteResult.FAILED
        val old = workoutLogs(ctx).singleOrNull { it.id == id && it.source == raw.getOrNull(9) } ?: return@synchronized HealthWriteResult.FAILED
        val draft = WorkoutDraft(old.type, old.sets, old.reps, old.weightKg, durationMin)
        val r = WorkoutCalorieRules.estimate(draft, bodyWeightKg)
        val kcal = r.kcal
        if (r.basis != WorkoutEnergyBasis.ESTIMATED || kcal == null) return@synchronized HealthWriteResult.FAILED
        rows[index] = workoutLogRow(old.copy(durationMin = durationMin, kcal = kcal, source = "PLAN_ESTIMATED"))
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /** 只撤该计划该日期的打钩，不删计划、不碰其它训练/骑行/手动日志。 */
    fun undoWorkoutPlanChecked(ctx: Context, planId: String, date: String): HealthWriteResult = synchronized(LOCK) {
        val id = WorkoutPlanRules.logId(planId, date)
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val index = matches.single().index
        val old = rows[index]
        if (old.getOrNull(9) !in listOf("PLAN", "PLAN_ESTIMATED") || old.getOrNull(2) == WorkoutType.CYCLING.name) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(index)
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /** P4 设备不可用/未接入时的诚实手动降级：只新增手动骑行快照，来源MANUAL，不覆盖计划或设备记录。 */
    fun createManualCyclingLogChecked(ctx: Context, v: WorkoutLog): HealthWriteResult = synchronized(LOCK) {
        val clean = ManualWorkoutRules.normalizeCycling(v, System.currentTimeMillis()) ?: return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        if (rows.any { it.firstOrNull() == clean.id }) return@synchronized HealthWriteResult.FAILED
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(workoutLogRow(clean))
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /**
     * P4 设备文件降级导入：只新增由 FIT 解析且经 CRC 校验的骑行汇总，来源固定IGPSPORT_FIT、非公式估算。
     * 原始GPS/心率序列不写入；同内容ID幂等不改已有行，冲突/满额/非法输入不写，不碰财务或手工日志。
     */
    /** A378 P1 逐点速度：第 6 列。旧记录只有 5 列，读时按缺列处理（速度未知），不补 0。 */
    private fun encodeRideSamples(samples: List<FitCyclingImporter.RideSample>): String = samples.joinToString(";") { s -> listOf(s.offsetSec.toString(), s.distanceKm?.toString() ?: "", s.heartRateBpm?.toString() ?: "", s.cadenceRpm?.toString() ?: "", s.powerW?.toString() ?: "", s.speedKmh?.toString() ?: "").joinToString(",") }
    /** 仅读取本机已导入FIT的逐点数值；无记录/坏行返回空，不推造。 */
    fun rideSamples(ctx: Context, workoutId: String): List<FitCyclingImporter.RideSample> {
        val row = loadRows(ctx, KEY_WORKOUT_LOGS).firstOrNull { it.firstOrNull() == workoutId } ?: return emptyList()
        val raw = row.getOrNull(10).orEmpty(); if (raw.isBlank()) return emptyList()
        return raw.split(";").mapNotNull { item -> val p = item.split(","); if (p.size != 5 && p.size != 6) return@mapNotNull null; val off = p[0].toLongOrNull()?.takeIf { it >= 0L } ?: return@mapNotNull null; val spd = p.getOrNull(5)?.takeIf { it.isNotBlank() }?.toDoubleOrNull()?.takeIf { it.isFinite() && it >= 0.0 && it <= 120.0 }; FitCyclingImporter.RideSample(off, p[1].toDoubleOrNull()?.takeIf { it.isFinite() && it >= 0.0 && it <= 1000.0 }, p[2].toIntOrNull()?.takeIf { it in 20..300 }, p[3].toIntOrNull()?.takeIf { it in 0..300 }, p[4].toIntOrNull()?.takeIf { it in 0..5000 }, spd) }
    }

    fun importDeviceCyclingLogChecked(ctx: Context, v: WorkoutLog, samples: List<FitCyclingImporter.RideSample> = emptyList()): HealthWriteResult = synchronized(LOCK) {
        if (v.source != "IGPSPORT_FIT" || v.type != WorkoutType.CYCLING || !v.id.matches(Regex("^igpsport-fit-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{16}$"))) return@synchronized HealthWriteResult.FAILED
        if (v.ts <= 0L || v.ts > System.currentTimeMillis() || v.sets != 0 || v.reps != 0 || v.weightKg != null) return@synchronized HealthWriteResult.FAILED
        if (v.durationMin == null || !v.durationMin.isFinite() || v.durationMin <= 0.0 || v.durationMin > 1440.0) return@synchronized HealthWriteResult.FAILED
        if (v.distanceKm != null && (!v.distanceKm.isFinite() || v.distanceKm <= 0.0 || v.distanceKm > 1000.0)) return@synchronized HealthWriteResult.FAILED
        if (v.kcal != null && (!v.kcal.isFinite() || v.kcal < 1.0 || v.kcal > 100000.0)) return@synchronized HealthWriteResult.FAILED
        if (WorkoutPlanRules.storedLocalDate(v) != dayKey(v.ts)) return@synchronized HealthWriteResult.FAILED
       if (samples.size > 50_000 || samples.any { it.offsetSec < 0L || it.offsetSec > (v.durationMin * 60000.0).toLong() + 1000L || (it.distanceKm != null && (!it.distanceKm.isFinite() || it.distanceKm < 0.0 || it.distanceKm > 1000.0)) || (it.heartRateBpm != null && it.heartRateBpm !in 20..300) || (it.cadenceRpm != null && it.cadenceRpm !in 0..300) || (it.powerW != null && it.powerW !in 0..5000) }) return@synchronized HealthWriteResult.FAILED
        if (samples.any { it.speedKmh != null && (!it.speedKmh.isFinite() || it.speedKmh < 0.0 || it.speedKmh > 120.0) }) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        if (rows.any { it.firstOrNull() == v.id }) return@synchronized HealthWriteResult.OK
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(workoutLogRow(v.copy(type = WorkoutType.CYCLING, sets = 0, reps = 0, weightKg = null, source = "IGPSPORT_FIT")) + (if (samples.isEmpty()) emptyList() else listOf(encodeRideSamples(samples))))
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /** 只撤销用户手动补录的骑行，不碰计划打卡、估算记录、其它手动记录或财务。 */
    fun removeManualCyclingLogChecked(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        if (!id.startsWith("manual-")) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val index = matches.single().index
        val raw = rows[index]
        if (raw.getOrNull(9) != "MANUAL" || raw.getOrNull(2) != WorkoutType.CYCLING.name) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(index)
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
    }

    /**
     * 误选/错误文件导入的显式移除：只删一条本机IGPSPORT_FIT骑行汇总，不改原FIT、手动、计划或财务。
     * 删除成功后同一文件可重新由选择器导入；不存在、重复ID或来源/类型不符均不写。
     */
    fun removeImportedCyclingLogChecked(ctx: Context, id: String): HealthWriteResult = synchronized(LOCK) {
        if (!id.matches(Regex("^igpsport-fit-[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9a-f]{16}$"))) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_WORKOUT_LOGS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == id }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        val index = matches.single().index
        val raw = rows[index]
        if (raw.getOrNull(9) != "IGPSPORT_FIT" || raw.getOrNull(2) != WorkoutType.CYCLING.name) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(index)
        commitRows(ctx, KEY_WORKOUT_LOGS, rows)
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
    /** P3提醒默认关闭；只有用户在界面明确开启并具备通知/精确闹钟权限后才可为true。 */
    fun supplementReminderEnabled(ctx: Context): Boolean = synchronized(LOCK) { prefs(ctx).getBoolean(KEY_SUPPLEMENT_REMINDER_ENABLED, false) }
    fun setSupplementReminderEnabled(ctx: Context, enabled: Boolean): HealthWriteResult = synchronized(LOCK) {
        prefs(ctx).edit().putBoolean(KEY_SUPPLEMENT_REMINDER_ENABLED, enabled).commit().let { if (it) HealthWriteResult.OK else HealthWriteResult.FAILED }
    }
    /** 读取用户提醒设置；不存在/旧坏串只回安全保守默认（全关），不崩溃、不偷偷回写。 */
    fun healthReminderConfig(ctx: Context): HealthReminderConfig = synchronized(LOCK) {
        val f = prefs(ctx).getString(KEY_HEALTH_REMINDER_CONFIG, "").orEmpty().split(FS)
        if (f.size != 13) return@synchronized HealthReminderConfig()
        fun b(i: Int): Boolean? = when (f[i]) { "true" -> true; "false" -> false; else -> null }
        fun i(i: Int): Int? = f[i].toIntOrNull()
        val c = HealthReminderConfig(
            overeatEnabled = b(0) ?: return@synchronized HealthReminderConfig(), undereatEnabled = b(1) ?: return@synchronized HealthReminderConfig(),
            inactivityEnabled = b(2) ?: return@synchronized HealthReminderConfig(), recoveryEnabled = b(3) ?: return@synchronized HealthReminderConfig(),
            undereatAfterMinute = i(4) ?: return@synchronized HealthReminderConfig(), inactivityDays = i(5) ?: return@synchronized HealthReminderConfig(),
            recoveryLoadDays = i(6) ?: return@synchronized HealthReminderConfig(), recoveryFatigueThreshold = i(7) ?: return@synchronized HealthReminderConfig(),
            quietEnabled = b(8) ?: return@synchronized HealthReminderConfig(), quietStartMinute = i(9) ?: return@synchronized HealthReminderConfig(),
            quietEndMinute = i(10) ?: return@synchronized HealthReminderConfig(), cooldownMinutes = i(11) ?: return@synchronized HealthReminderConfig(),
            maxPerTypePerDay = i(12) ?: return@synchronized HealthReminderConfig()
        )
        if (HealthReminderRules.validate(c).isNotEmpty()) HealthReminderConfig() else c
    }

    /** 用户点击保存才写；参数无效/写失败一律不改旧设置。这里只存本机，不申请权限或发通知。 */
    fun saveHealthReminderConfig(ctx: Context, c: HealthReminderConfig): HealthWriteResult = synchronized(LOCK) {
        if (HealthReminderRules.validate(c).isNotEmpty()) return@synchronized HealthWriteResult.FAILED
        val payload = listOf(c.overeatEnabled, c.undereatEnabled, c.inactivityEnabled, c.recoveryEnabled, c.undereatAfterMinute, c.inactivityDays, c.recoveryLoadDays, c.recoveryFatigueThreshold, c.quietEnabled, c.quietStartMinute, c.quietEndMinute, c.cooldownMinutes, c.maxPerTypePerDay).joinToString(FS.toString())
        commitText(ctx, KEY_HEALTH_REMINDER_CONFIG, payload)
    }

    fun resetHealthReminderConfig(ctx: Context): HealthWriteResult = saveHealthReminderConfig(ctx, HealthReminderConfig())

    /** 每日恢复自述：只读本机、坏行不冒充有效输入，缺失的字段保持null。 */
    fun recoveryCheckIns(ctx: Context): List<RecoveryCheckIn> = loadRows(ctx, KEY_RECOVERY_CHECKINS).mapNotNull { f ->
        if (f.size < 5) return@mapNotNull null
        val v = RecoveryCheckIn(f[0], f[1].ifBlank { null }?.toIntOrNull(), f[2].ifBlank { null }?.toIntOrNull(), f[3], lng(f[4]) ?: 0L)
        RecoveryCheckInRules.normalize(v)
    }
    fun recoveryCheckInFor(ctx: Context, day: String): RecoveryCheckIn? = recoveryCheckIns(ctx).firstOrNull { it.day == day }

    /** 每日一条，用户明确保存才写；同一天原位更新，不触碰提醒配置/训练/营养/财务。 */
    fun saveRecoveryCheckInChecked(ctx: Context, v: RecoveryCheckIn): HealthWriteResult = synchronized(LOCK) {
        val clean = RecoveryCheckInRules.normalize(v) ?: return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_RECOVERY_CHECKINS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == clean.day }
        if (matches.size > 1) return@synchronized HealthWriteResult.FAILED
        val row = listOf(clean.day, opt(clean.consecutiveTrainingDays), opt(clean.fatigueScore), clean.note, clean.updatedAt.toString())
        if (matches.size == 1) rows[matches.single().index] = row else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(row)
        }
        commitRows(ctx, KEY_RECOVERY_CHECKINS, rows)
    }

    /** 只删指定日期的一条恢复自述，不触碰营养目标/其它日期/提醒配置/训练日志。 */
    fun removeRecoveryCheckInChecked(ctx: Context, day: String): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_RECOVERY_CHECKINS).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == day }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(matches.single().index)
        commitRows(ctx, KEY_RECOVERY_CHECKINS, rows)
    }

    // ---- body_fat_samples（A378 P2 体脂/体重趋势：只存本机，缺失保持未知） ----
    /** 读本机记录的体脂/体重样本；坏行直接丢弃，绝不补 0 冒充有效值。 */
    fun bodyFatSamples(ctx: Context): List<BodyFatSample> = loadRows(ctx, KEY_BODY_FAT_SAMPLES).mapNotNull { f ->
        if (f.size < 4) return@mapNotNull null
        BodyFatTrendRules.normalize(BodyFatSample(f[0], num(f[1]), num(f[2])))
    }

    /** 同一日期原位更新；只新增/更新这一条样本，不触碰身体档案、营养目标或训练记录。 */
    fun saveBodyFatSampleChecked(ctx: Context, v: BodyFatSample): HealthWriteResult = synchronized(LOCK) {
        val clean = BodyFatTrendRules.normalize(v) ?: return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_BODY_FAT_SAMPLES).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == clean.date }
        if (matches.size > 1) return@synchronized HealthWriteResult.FAILED
        val row = listOf(clean.date, opt(clean.bodyFatPct), opt(clean.weightKg), System.currentTimeMillis().toString())
        if (matches.size == 1) rows[matches.single().index] = row else {
            if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
            rows.add(row)
        }
        commitRows(ctx, KEY_BODY_FAT_SAMPLES, rows)
    }

    /** 只删指定日期的那一条样本，不动其它日期与身体档案。 */
    fun removeBodyFatSampleChecked(ctx: Context, date: String): HealthWriteResult = synchronized(LOCK) {
        val rows = loadRows(ctx, KEY_BODY_FAT_SAMPLES).toMutableList()
        val matches = rows.withIndex().filter { it.value.firstOrNull() == date }
        if (matches.size != 1) return@synchronized HealthWriteResult.FAILED
        rows.removeAt(matches.single().index)
        commitRows(ctx, KEY_BODY_FAT_SAMPLES, rows)
    }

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

    /** P3提醒计划事务：先剔除取消/被替换旧键，再原位/追加写入新状态；一次commit，失败恢复整段旧串。 */
    fun applyReminderChanges(ctx: Context, transition: ReminderTransition): HealthWriteResult = synchronized(LOCK) {
        if (transition.upserts.map { it.type.name to it.dedupKey }.toSet().size != transition.upserts.size) return@synchronized HealthWriteResult.FAILED
        for (s in transition.upserts) {
            if (s.type != ReminderType.SUPPLEMENT || !s.dedupKey.startsWith("supplement:") || s.scheduledAt <= 0L) return@synchronized HealthWriteResult.FAILED
            if ((s.firedAt != null && s.firedAt <= 0L) || (s.ackedAt != null && s.ackedAt <= 0L)) return@synchronized HealthWriteResult.FAILED
            if (s.ackedAt != null && (s.firedAt == null || s.ackedAt < s.firedAt)) return@synchronized HealthWriteResult.FAILED
        }
        if (transition.removeKeys.any { it.isBlank() }) return@synchronized HealthWriteResult.FAILED
        val rows = loadRows(ctx, KEY_REMINDER_STATE).toMutableList()
        // 旧表可能含其它提醒类型/坏行：只按明确dedupKey移除，不动其它类型，也不静默清理未知坏行。
        rows.removeAll { row -> row.size >= 5 && row[4] in transition.removeKeys }
        for (s in transition.upserts) {
            val row = listOf(s.type.name, s.scheduledAt.toString(), opt(s.firedAt), opt(s.ackedAt), s.dedupKey)
            val index = rows.indexOfFirst { it.size >= 5 && it[0] == s.type.name && it[4] == s.dedupKey }
            if (index >= 0) rows[index] = row else rows.add(row)
        }
        if (rows.size > MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        if (transition.upserts.isEmpty() && transition.removeKeys.isEmpty()) return@synchronized HealthWriteResult.OK
        commitRows(ctx, KEY_REMINDER_STATE, rows)
    }

    /**
     * P5 自动提醒：在工作线程锁内只追加健康规则已触发证据，不修改补剂 pending 行。
     * 同类型同毫秒重入幂等；满额/提交失败不落半截。只有非补剂四类可写。
     * firedAt 表示已提交投递意图（at-most-once）；系统是否展示不等于这里已确认用户看见。
     */
    fun recordHealthRuleFired(ctx: Context, type: ReminderType, nowMs: Long, verifyStillDue: Boolean = false): HealthWriteResult = synchronized(LOCK) {
        if (type == ReminderType.SUPPLEMENT || nowMs <= 0L) return@synchronized HealthWriteResult.FAILED
        // 与设置写入共用同一锁：提交前最后复查该类仍由用户开启，避免 Worker 读旧配置后用户已关闭还提醒。
        val cfg = healthReminderConfig(ctx)
        val enabled = when (type) { ReminderType.OVEREAT -> cfg.overeatEnabled; ReminderType.UNDEREAT -> cfg.undereatEnabled; ReminderType.EXERCISE_DUE -> cfg.inactivityEnabled; ReminderType.REST_DUE -> cfg.recoveryEnabled; else -> false }
        if (!enabled) return@synchronized HealthWriteResult.FAILED
        // 投递提交与自述/摄入/训练保存共用同一把锁：调用方可要求在本锁内重读最新记录并重新判定，
        // 防止刚清除恢复自述或刚撤销摄入后仍按旧上下文提交提醒。此处只验证，不额外写任何健康事实。
        if (verifyStillDue) {
            val fresh = HealthReminderContextBuilder.build(ctx, nowMs, cfg)
            val due = HealthReminderRules.evaluate(cfg, fresh).firstOrNull { it.type == type }
            if (due?.status != ReminderDecisionStatus.SEND) return@synchronized HealthWriteResult.FAILED
        }
        val today = dayKey(nowMs)
        val key = "health-rule:" + type.name + ":" + today + ":" + nowMs
        val rows = loadRows(ctx, KEY_REMINDER_STATE).toMutableList()
        if (rows.any { it.size >= 5 && it[0] == type.name && it[4] == key }) return@synchronized HealthWriteResult.OK
        // 只压缩我们自己写的旧健康规则行，补剂与未知行原样保留。今天每类最多保留真实日上限内条数用于计数，
        // 历史日期每类只留最近一次用于跨午夜冷却，因此健康提醒不会把共享2000行上限耗光连累补剂。
        fun oldHealth(row: List<String>): Boolean = row.size >= 5 && row[4].startsWith("health-rule:") && row[0] != ReminderType.SUPPLEMENT.name && (lng(row[2])?.let { it > 0L && dayKey(it) != today } == true)
        val keepPrior = rows.filter(::oldHealth).groupBy { it[0] }.values.mapNotNull { group -> group.maxByOrNull { lng(it[2]) ?: 0L }?.get(4) }.toSet()
        rows.removeAll { oldHealth(it) && it[4] !in keepPrior }
        if (rows.size >= MAX_ITEMS) return@synchronized HealthWriteResult.LIMIT_REACHED
        rows.add(listOf(type.name, nowMs.toString(), nowMs.toString(), "", key))
        commitRows(ctx, KEY_REMINDER_STATE, rows)
    }

    private fun workType(s: String): WorkoutType =
        runCatching { WorkoutType.valueOf(s) }.getOrDefault(WorkoutType.PLAN)

    private fun reminderType(s: String): ReminderType =
        runCatching { ReminderType.valueOf(s) }.getOrDefault(ReminderType.SUPPLEMENT)
}
