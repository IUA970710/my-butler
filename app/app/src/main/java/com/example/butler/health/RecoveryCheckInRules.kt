package com.example.butler.health

import java.time.LocalDate
import java.time.format.DateTimeParseException

/**
 * P5 恢复提醒的每日主观/负荷自述（纯模型规则，尚未接入UI或自动通知）。
 * 两个值可独立缺失；缺失保持null，绝不补0或替用户推断。疲劳0表示自觉不疲劳，10表示非常疲劳。
 */
data class RecoveryCheckIn(
    val day: String,
    val consecutiveTrainingDays: Int? = null,
    val fatigueScore: Int? = null,
    val note: String = "",
    val updatedAt: Long = 0L
)

object RecoveryCheckInRules {
    const val EXPLANATION = "这些只是你当天自己的记录，供你调整训练或休息参考；不是医疗诊断。连续训练天数和主观疲劳任一项没填，就不判断恢复提醒。疲劳评分0是不疲劳、10是非常疲劳。"
    private fun validDay(day: String): Boolean = try { LocalDate.parse(day, java.time.format.DateTimeFormatter.ISO_LOCAL_DATE); day.length == 10 } catch (_: DateTimeParseException) { false }
    fun validate(v: RecoveryCheckIn): Map<String, String> {
        val e = linkedMapOf<String, String>()
        if (!validDay(v.day)) e["day"] = "请选择有效日期（yyyy-MM-dd）"
        if (v.consecutiveTrainingDays != null && v.consecutiveTrainingDays !in 0..365) e["consecutiveTrainingDays"] = "连续训练天数应在0到365天；不知道请留空"
        if (v.fatigueScore != null && v.fatigueScore !in 0..10) e["fatigueScore"] = "自我疲劳评分应为0到10的整数；没填请留空"
        if (v.consecutiveTrainingDays == null && v.fatigueScore == null) e["empty"] = "至少填写一项，两项都空不作记录"
        if (v.note.length > 140) e["note"] = "备注最多140字"
        if (v.updatedAt <= 0L) e["updatedAt"] = "记录时间无效"
        return e
    }
    fun normalize(v: RecoveryCheckIn): RecoveryCheckIn? {
        if (validate(v).isNotEmpty()) return null
        return v.copy(note = v.note.trim())
    }
    /** 只把用户实际保存的记录交给提醒规则；缺失值保持null，不把没记录的日子当0次训练或不疲劳。 */
    fun inputFor(v: RecoveryCheckIn?): Pair<Int?, Int?> = if (v == null) (null to null) else (v.consecutiveTrainingDays to v.fatigueScore)
}
