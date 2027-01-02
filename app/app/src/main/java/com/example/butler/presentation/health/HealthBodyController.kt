package com.example.butler.presentation.health

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.ActivityLevel
import com.example.butler.health.BiologicalSex
import com.example.butler.health.BodyFatSample
import com.example.butler.health.BodyFatTrendRules
import com.example.butler.health.BodyMetrics
import com.example.butler.health.BodyProfile
import com.example.butler.health.HealthMetabolismRules
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import java.text.SimpleDateFormat
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.util.Calendar
import java.util.Date
import java.util.Locale

/** 身体数据页：档案、体脂/体重样本、BMR/TDEE/趋势派生与写入；界面只渲染字段。 */
internal class HealthBodyController(context: Context) {
    private val ctx = context
    // A380 三批：静息心率/昨晚睡眠只读摘要（小米运动健康界面采集，默认关闭）。UI 层禁直调业务对象，读数走本控制器。
    val latestHeart: com.example.butler.health.MiHealthUiReadCapture.HeartRecord? get() = com.example.butler.health.MiHealthUiReadCapture.heartRecords(ctx).maxByOrNull { it.capturedAtMs }
    val latestSleep: com.example.butler.health.MiHealthUiReadCapture.SleepRecord? get() = com.example.butler.health.MiHealthUiReadCapture.sleepRecords(ctx).maxByOrNull { it.capturedAtMs }
    // A380 对齐稿 v4：心率/睡眠真实序列也按曲线页所选周期过滤（采集标签只带月日/完整中文日期，统一归一到 LocalDate）。
    // 训练页授权的界面采集，默认关闭；无记录为空表，曲线页显诚实空态。
    fun heartSeries(days: Int): List<Pair<String, Float>> {
        val today = LocalDate.now()
        val cutoff = today.minusDays((days.coerceAtLeast(1) - 1).toLong())
        return com.example.butler.health.MiHealthUiReadCapture.heartRecords(ctx).mapNotNull { r ->
            val day = parseHeartSeriesDate(r.measuredAtLabel, today)
                ?: Instant.ofEpochMilli(r.capturedAtMs).atZone(ZoneId.systemDefault()).toLocalDate()
            if (day.isBefore(cutoff) || day.isAfter(today)) null else Triple(day, r.capturedAtMs, r.measuredAtLabel to r.avgBpm.toFloat())
        }.sortedWith(compareBy({ it.first }, { it.second })).map { it.third }
    }
    fun sleepSeries(days: Int): List<Pair<String, Float>> {
        val today = LocalDate.now()
        val cutoff = today.minusDays((days.coerceAtLeast(1) - 1).toLong())
        return com.example.butler.health.MiHealthUiReadCapture.sleepRecords(ctx).mapNotNull { r ->
            val day = parseSleepSeriesDate(r.dateLabel)
                ?: Instant.ofEpochMilli(r.capturedAtMs).atZone(ZoneId.systemDefault()).toLocalDate()
            if (day.isBefore(cutoff) || day.isAfter(today)) null else Triple(day, r.capturedAtMs, r.dateLabel to r.totalMinutes.toFloat())
        }.sortedWith(compareBy({ it.first }, { it.second })).map { it.third }
    }
    var profile by mutableStateOf(HealthStore.bodyProfile(ctx)); private set
    var editing by mutableStateOf<String?>(null); private set
    var sexChoice by mutableStateOf(profile.sex); private set
    var activityChoice by mutableStateOf(profile.activityLevel); private set
    var profileSaved by mutableStateOf(false); private set
    var samples by mutableStateOf(HealthStore.bodyFatSamples(ctx)); private set
    var sampleDate by mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())); private set
    var sampleFatText by mutableStateOf(""); private set
    var sampleWeightText by mutableStateOf(""); private set
    var sampleError by mutableStateOf<String?>(null); private set
    var sampleNote by mutableStateOf<String?>(null); private set
    val trendExplanation: String get() = BodyFatTrendRules.EXPLANATION

    val todayAge: Int? get() = BodyMetrics.ageAt(profile.birthDate, Calendar.getInstance())
    val ageText: String get() = BodyMetrics.formatAge(todayAge)
    val bmi: Double? get() = profile.bmi()
    val bmiLabel: String get() = BodyMetrics.bmiLabel(bmi)
    val updatedText: String get() = if (profile.updatedAt > 0L) SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date(profile.updatedAt)) else "未记录"
    val orderedSamples: List<BodyFatSample> get() = samples.sortedBy { it.date }
    val trend: BodyFatTrendRules.Trend get() = BodyFatTrendRules.trend(orderedSamples)
    private val latestSample: BodyFatSample? get() = orderedSamples.lastOrNull()
    val bodyFatSource: String get() = when {
        profile.bodyFatPct != null -> "身体档案"
        latestSample?.bodyFatPct != null && latestSample?.date != null -> "${latestSample?.date} 的记录"
        else -> "未设置"
    }
    private val bmr get() = HealthMetabolismRules.basalMetabolicRate(HealthMetabolismRules.BmrInput(
        bodyWeightKg = profile.weightKg, heightCm = profile.heightCm, ageYears = todayAge,
        sex = when (profile.sex) { "男" -> BiologicalSex.MALE; "女" -> BiologicalSex.FEMALE; else -> BiologicalSex.UNKNOWN },
        bodyFatPct = profile.bodyFatPct ?: latestSample?.bodyFatPct
    ))
    val bmrKcal: Double? get() = bmr.kcal
    val bmrFormula: String get() = bmr.formula
    val bmrReason: String get() = bmr.reason
    private val activity: ActivityLevel get() = activityOf(profile.activityLevel)
    val activityLabel: String get() = activity.label
    val activityFactor: Double get() = activity.factor
    val sedentaryFactor: Double get() = ActivityLevel.SEDENTARY.factor
    fun activityFactorFor(label: String?): Double = activityOf(label).factor
    val tdeeKcal: Double? get() = HealthMetabolismRules.tdeeKcal(bmr.kcal, activity)

    fun updateSex(value: String?) { sexChoice = value }
    fun updateActivity(value: String?) { activityChoice = value }
    fun openEditor(field: String) { editing = field }
    fun closeEditor() { editing = null }

    fun save(updated: BodyProfile) {
        HealthStore.saveBodyProfile(ctx, updated.copy(age = null, updatedAt = System.currentTimeMillis()))
        profile = HealthStore.bodyProfile(ctx)
    }

    /** 性别与活动水平：只写这两个字段与 updatedAt；未选过的活动水平保持未设置（null），不替用户写死久坐。 */
    fun saveSexActivity() {
        HealthStore.saveBodyProfile(ctx, profile.copy(sex = sexChoice, activityLevel = activityChoice, updatedAt = System.currentTimeMillis(), age = null))
        profile = HealthStore.bodyProfile(ctx)
        profileSaved = true
    }

    fun saveBirthDate(value: String) { save(profile.copy(birthDate = value)); editing = null }
    fun saveNumberField(field: String, value: Double?) {
        when (field) {
            "heightCm" -> save(profile.copy(heightCm = value))
            "weightKg" -> save(profile.copy(weightKg = value))
            else -> save(profile.copy(bodyFatPct = value))
        }
        editing = null
    }

    fun updateSampleDate(v: String) { sampleDate = v.take(10) }
    fun updateSampleFat(v: String) { sampleFatText = v.filter { c -> c.isDigit() || c == '.' }.take(5) }
    fun updateSampleWeight(v: String) { sampleWeightText = v.filter { c -> c.isDigit() || c == '.' }.take(5) }

    /** 体脂/体重样本：按日期原位更新同一条；非法日期或越界值按规则返回的原因如实提示，不写库。 */
    fun saveSample() {
        val date = sampleDate.trim(); val fatText = sampleFatText.trim(); val weightText = sampleWeightText.trim()
        val fat = if (fatText.isEmpty()) null else fatText.toDoubleOrNull()
        val weight = if (weightText.isEmpty()) null else weightText.toDoubleOrNull()
        if (fatText.isNotEmpty() && fat == null) { sampleError = "体脂率请填写数字（%），留空表示这条不记体脂"; sampleNote = null; return }
        if (weightText.isNotEmpty() && weight == null) { sampleError = "体重请填写数字（kg），留空表示这条不记体重"; sampleNote = null; return }
        val candidate = BodyFatSample(date, fat, weight)
        val problems = BodyFatTrendRules.validate(candidate)
        if (problems.isNotEmpty()) { sampleError = problems.values.joinToString("；"); sampleNote = null; return }
        val result = HealthStore.saveBodyFatSampleChecked(ctx, candidate)
        if (result == HealthWriteResult.OK) { samples = HealthStore.bodyFatSamples(ctx); sampleError = null; sampleNote = "已记录 $date 的体脂/体重" }
        else { sampleError = "保存失败，本机数据未改动，请重试"; sampleNote = null }
    }

    fun removeSample(date: String) {
        val result = HealthStore.removeBodyFatSampleChecked(ctx, date)
        if (result == HealthWriteResult.OK) { samples = HealthStore.bodyFatSamples(ctx); sampleError = null; sampleNote = "已删除 $date 的记录" }
        else { sampleError = "删除失败，本机数据未改动，请重试"; sampleNote = null }
    }

    private fun activityOf(label: String?): ActivityLevel = when (label) {
        "轻度活动" -> ActivityLevel.LIGHT; "中等活动" -> ActivityLevel.MODERATE; "高活动" -> ActivityLevel.ACTIVE; else -> ActivityLevel.SEDENTARY
    }

    companion object {
        fun birthDateCandidate(year: Int, month: Int, day: Int): String = BodyMetrics.formatDate(year, month, day)
        fun validBirthDate(candidate: String, today: Calendar): Boolean = BodyMetrics.isValidBirthDate(candidate, today)
    }
}


/** 曲线页周期过滤用：把心率采集标签「M月d日 HH:mm」归一到本地日期；无年份，未来月日按上一年。 */
internal fun parseHeartSeriesDate(label: String, today: LocalDate): LocalDate? {
    val m = Regex("^(\\d{1,2})月(\\d{1,2})日").find(label.trim()) ?: return null
    val month = m.groupValues[1].toInt(); val day = m.groupValues[2].toInt()
    val sameYear = runCatching { LocalDate.of(today.year, month, day) }.getOrNull()
        ?: runCatching { LocalDate.of(today.year - 1, month, day) }.getOrNull() ?: return null
    return if (sameYear.isAfter(today)) sameYear.minusYears(1) else sameYear
}

/** 曲线页周期过滤用：把睡眠采集标签「yyyy年M月d日」归一到本地日期。 */
internal fun parseSleepSeriesDate(label: String): LocalDate? {
    val m = Regex("^(\\d{4})年(\\d{1,2})月(\\d{1,2})日").find(label.trim()) ?: return null
    return runCatching { LocalDate.of(m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].toInt()) }.getOrNull()
}
