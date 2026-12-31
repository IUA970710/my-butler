package com.example.butler.health

import java.math.BigDecimal
import java.math.RoundingMode

enum class EnergyRecordStatus { KNOWN, NO_RECORDS, INCOMPLETE }
enum class WorkoutEnergySourceKind { REPORTED_DEVICE, USER_REPORTED, ESTIMATED, UNRECOGNIZED }

data class WorkoutEnergyTotal(
    val status: EnergyRecordStatus,
    val totalKcal: Double? = null,
    val reportedKcal: Double = 0.0,
    val estimatedKcal: Double = 0.0,
    val knownCount: Int = 0,
    val missingKcalCount: Int = 0,
    val estimatedCount: Int = 0,
    val unrecognizedCount: Int = 0
)

data class DailyEnergyRecord(
    val day: String,
    val intakeStatus: EnergyRecordStatus,
    val recordedIntakeKcal: Double?,
    val activityStatus: EnergyRecordStatus,
    val recordedActivityKcal: Double?,
    val reportedActivityKcal: Double,
    val estimatedActivityKcal: Double,
    val missingActivityKcalCount: Int,
    val estimatedActivityCount: Int,
    val intakeMinusRecordedActivityKcal: Double?,
    val note: String
)

/**
 * P5 每日“已记录摄入 / 已记录活动消耗”总账（纯规则）。
 * 只汇总已有记录，不推算基础代谢或全天总消耗；没有记录不等于0，部分记录不能冒充完整总和。
 * 含估算或手动上报时分别保留合计与来源数量；每日差值只是账面数字，不是热量缺口或饮食处方。
 */
object DailyEnergyRules {
    const val NOTE = "仅汇总已记录摄入与已记录训练/骑行消耗，未计算基础代谢或全天总消耗；无记录/缺热量不等于0。差值只是账面记录，不是医学结论或热量缺口处方。"
    private val CENT = BigDecimal("0.1")

    fun sourceKind(source: String): WorkoutEnergySourceKind = when (source) {
        "IGPSPORT", "IGPSPORT_FIT", "DEVICE_REPORTED", "REPORTED" -> WorkoutEnergySourceKind.REPORTED_DEVICE
        "MANUAL", "USER_REPORTED" -> WorkoutEnergySourceKind.USER_REPORTED
        "PLAN_ESTIMATED", "ESTIMATED" -> WorkoutEnergySourceKind.ESTIMATED
        else -> WorkoutEnergySourceKind.UNRECOGNIZED
    }

    fun sumActivity(logs: List<WorkoutLog>): WorkoutEnergyTotal {
        if (logs.isEmpty()) return WorkoutEnergyTotal(EnergyRecordStatus.NO_RECORDS)
        var reported = BigDecimal.ZERO; var estimated = BigDecimal.ZERO
        var known = 0; var missing = 0; var estimates = 0; var unrecognized = 0
        for (log in logs) {
            val k = log.kcal
            val v = k?.takeIf { it.isFinite() && it > 0.0 && it <= 100_000.0 }
            if (v == null) { missing++; continue }
            val kind = sourceKind(log.source)
            if (kind == WorkoutEnergySourceKind.UNRECOGNIZED) { unrecognized++; missing++; continue }
            known++
            when (kind) {
                WorkoutEnergySourceKind.ESTIMATED -> { estimated = estimated.add(BigDecimal.valueOf(v)); estimates++ }
                else -> reported = reported.add(BigDecimal.valueOf(v))
            }
        }
        val total = reported.add(estimated)
        if (missing > 0 || unrecognized > 0) return WorkoutEnergyTotal(EnergyRecordStatus.INCOMPLETE, null, reported.toDouble(), estimated.toDouble(), known, missing, estimates, unrecognized)
        val rounded = total.setScale(1, RoundingMode.HALF_UP).toDouble()
        if (!rounded.isFinite() || rounded <= 0.0) return WorkoutEnergyTotal(EnergyRecordStatus.INCOMPLETE, null, reported.toDouble(), estimated.toDouble(), known, missing, estimates, unrecognized)
        return WorkoutEnergyTotal(EnergyRecordStatus.KNOWN, rounded, reported.setScale(1, RoundingMode.HALF_UP).toDouble(), estimated.setScale(1, RoundingMode.HALF_UP).toDouble(), known, 0, estimates, 0)
    }

    fun summarize(day: String, intake: DailyIntakeSummary, dayLogs: List<WorkoutLog>): DailyEnergyRecord {
        val intakeKcal = if (intake.isComplete && intake.day == day) intake.totals?.kcal?.takeIf { it.isFinite() && it >= 0.0 } else null
        val intakeStatus = when { intakeKcal != null -> EnergyRecordStatus.KNOWN; intake.validEntries.isEmpty() && intake.excludedCount == 0 -> EnergyRecordStatus.NO_RECORDS; else -> EnergyRecordStatus.INCOMPLETE }
        val activity = sumActivity(dayLogs)
        val difference = if (intakeKcal != null && activity.status == EnergyRecordStatus.KNOWN && activity.totalKcal != null) {
            BigDecimal.valueOf(intakeKcal).subtract(BigDecimal.valueOf(activity.totalKcal)).setScale(1, RoundingMode.HALF_UP).toDouble()
        } else null
        return DailyEnergyRecord(day, intakeStatus, intakeKcal, activity.status, activity.totalKcal, activity.reportedKcal, activity.estimatedKcal, activity.missingKcalCount, activity.estimatedCount, difference, NOTE)
    }
}
