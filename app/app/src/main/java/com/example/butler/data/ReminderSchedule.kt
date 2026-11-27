package com.example.butler.data

import java.util.Calendar

/**
 * 事项提醒的重复规则计算（P0 方案A）。纯函数、无 Android 依赖，便于单测与守卫。
 *
 * 支持四种规则：weekly / monthly_day / monthly_last / yearly。
 * - monthly_last 自动适配大小月（2 月非闰年取 28）
 * - yearly 取 monthDay + yearMonth，公历生日；2-29 在非闰年退到 2-28
 * - 当日提醒始终存在；advanceDays 只额外增加"提前 N 天"一次提醒
 */
object ReminderSchedule {

    /** 规则常量，与 UI 下拉选项一一对应。 */
    const val WEEKLY = "weekly"
    const val MONTHLY_DAY = "monthly_day"
    const val MONTHLY_LAST = "monthly_last"
    const val YEARLY = "yearly"

    /** 指定年月的最大天数（月份 1-12）。 */
    fun daysInMonth(year: Int, month: Int): Int = when (month) {
        1, 3, 5, 7, 8, 10, 12 -> 31
        4, 6, 9, 11 -> 30
        2 -> if (isLeapYear(year)) 29 else 28
        else -> 30
    }

    fun isLeapYear(year: Int): Boolean =
        year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)

    /**
     * 给定基准日，返回下一次（严格晚于 now）到期日期的 Calendar。
     * 只到"日"精度，时刻由调用方套用 task.time。
     */
    fun nextOccurrence(task: LocalTask, now: Calendar): Calendar? {
        val y = now.get(Calendar.YEAR)
        val m = now.get(Calendar.MONTH) + 1
        val d = now.get(Calendar.DAY_OF_MONTH)
        return when (task.rule) {
            MONTHLY_DAY -> {
                val target = task.day
                // 当月：目标日 > 今天才算；否则下月
                val max = daysInMonth(y, m)
                val effective = minOf(target, max)
                if (effective > d) cal(y, m, effective)
                else {
                    val (ny, nm) = addMonths(y, m, 1)
                    cal(ny, nm, minOf(target, daysInMonth(ny, nm)))
                }
            }
            MONTHLY_LAST -> {
                val max = daysInMonth(y, m)
                if (d < max) cal(y, m, max)
                else {
                    val (ny, nm) = addMonths(y, m, 1)
                    cal(ny, nm, daysInMonth(ny, nm))
                }
            }
            YEARLY -> {
                val tm = (task.yearMonth ?: 1).coerceIn(1, 12)
                val td = minOf(task.day, daysInMonth(y, tm))
                val thisYear = cal(y, tm, td)
                if (thisYear.after(dayOnly(now))) thisYear
                else {
                    val ny = y + 1
                    cal(ny, tm, minOf(task.day, daysInMonth(ny, tm)))
                }
            }
            WEEKLY -> {
                val allowed = task.repeatDays
                for (offset in 1..7) {
                    val candidate = cal(y, m, d).apply { add(Calendar.DAY_OF_YEAR, offset) }
                    val dow = candidate.get(Calendar.DAY_OF_WEEK) - 1
                    if (allowed.isEmpty() || dow in allowed) return candidate
                }
                null
            }
            else -> null
        }
    }

    /** 提前 N 天提醒的日期；advance<=0 时返回 null（无提前提醒）。 */
    fun advanceOccurrence(task: LocalTask, now: Calendar): Calendar? {
        if (task.advance <= 0) return null
        return nextOccurrence(task, now)?.apply { add(Calendar.DAY_OF_YEAR, -task.advance) }
            ?.takeIf { it.after(dayOnly(now)) }
    }

    private fun dayOnly(now: Calendar): Calendar = cal(
        now.get(Calendar.YEAR), now.get(Calendar.MONTH) + 1, now.get(Calendar.DAY_OF_MONTH)
    )

    private fun cal(year: Int, month: Int, day: Int): Calendar =
        Calendar.getInstance().apply {
            clear()
            set(Calendar.YEAR, year)
            set(Calendar.MONTH, month - 1)
            set(Calendar.DAY_OF_MONTH, day)
        }

    private fun addMonths(year: Int, month: Int, delta: Int): Pair<Int, Int> {
        val total = (year * 12 + (month - 1)) + delta
        return Pair(total / 12, total % 12 + 1)
    }
}
