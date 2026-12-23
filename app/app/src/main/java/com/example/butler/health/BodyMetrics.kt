package com.example.butler.health

import java.util.Calendar
import java.util.Locale

/**
 * 身体数据纯 JVM 计算（无 Android UI 依赖，仅本机使用）。
 *
 * 2026-12-23 用户拍板：年龄不手填、不缓存，只存出生日期 YYYY-MM-DD，
 * 每次按当天实时算周岁，生日当天自动 +1，随时间推移自动更新。
 */
object BodyMetrics {
    const val MIN_BIRTH_YEAR = 1900
    private val DATE_RE = Regex("^(\\d{4})-(\\d{2})-(\\d{2})$")

    private fun parse(s: String?): Triple<Int, Int, Int>? {
        val m = DATE_RE.matchEntire(s?.trim().orEmpty()) ?: return null
        return Triple(m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].toInt())
    }

    /** 严格校验真实日历日期、不早于 1900、不晚于今天。 */
    fun isValidBirthDate(s: String?, today: Calendar = Calendar.getInstance()): Boolean {
        val (y, m, d) = parse(s) ?: return false
        if (y < MIN_BIRTH_YEAR || m !in 1..12 || d !in 1..31) return false
        val cal = Calendar.getInstance().apply {
            clear()
            set(y, m - 1, d)
        }
        if (cal.get(Calendar.YEAR) != y || cal.get(Calendar.MONTH) != m - 1 || cal.get(Calendar.DAY_OF_MONTH) != d) {
            return false // 如 2-30 / 非闰年 2-29
        }
        val todayStart = Calendar.getInstance().apply {
            clear()
            set(today.get(Calendar.YEAR), today.get(Calendar.MONTH), today.get(Calendar.DAY_OF_MONTH))
        }
        return !cal.after(todayStart)
    }

    /** 按今天实时算周岁；未过今年生日减 1，生日当天 +1；非法/未设置返回 null。 */
    fun ageAt(birthDate: String?, today: Calendar = Calendar.getInstance()): Int? {
        if (!isValidBirthDate(birthDate, today)) return null
        val (y, m, d) = parse(birthDate)!!
        var age = today.get(Calendar.YEAR) - y
        val tm = today.get(Calendar.MONTH) + 1
        val td = today.get(Calendar.DAY_OF_MONTH)
        if (tm < m || (tm == m && td < d)) age--
        return age.coerceAtLeast(0)
    }

    fun formatAge(age: Int?): String = if (age == null) "未设置" else "$age 岁"

    /** BMI 中国成人参考分级；无有效 BMI 返回「—」。 */
    fun bmiLabel(bmi: Double?): String = when {
        bmi == null || bmi <= 0.0 -> "—"
        bmi < 18.5 -> "偏瘦"
        bmi < 24.0 -> "正常"
        bmi < 28.0 -> "偏重"
        else -> "肥胖"
    }

    fun formatDate(y: Int, m: Int, d: Int): String =
        String.format(Locale.CHINA, "%04d-%02d-%02d", y, m, d)
}
