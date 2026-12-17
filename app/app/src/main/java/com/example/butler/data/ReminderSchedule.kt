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
     * 给定基准日，返回下一个到期日期的 Calendar（只到"日"精度，时刻由调用方套用）。
     *
     * @param includeToday true 时今天若匹配规则即返回今天；false 时跳过今天。
     *   2026-11-27 P0 事故根因：旧实现写死"严格晚于今天"（weekly 从 offset=1、
     *   monthly/yearly 用 > 比较），导致用户当天新建当天到点的任务被排到明天，
     *   到点不响。默认给 true，调用方若发现今天的时刻已过，再传 false 取下一周期。
     */
    fun nextOccurrence(task: LocalTask, now: Calendar, includeToday: Boolean = true): Calendar? {
        val y = now.get(Calendar.YEAR)
        val m = now.get(Calendar.MONTH) + 1
        val d = now.get(Calendar.DAY_OF_MONTH)
        return when (task.rule) {
            MONTHLY_DAY -> {
                val target = task.day
                val max = daysInMonth(y, m)
                val effective = minOf(target, max)
                // includeToday 且今天正好是目标日 → 今天；否则严格大于今天
                when {
                    includeToday && effective == d -> cal(y, m, d)
                    effective > d -> cal(y, m, effective)
                    else -> {
                        val (ny, nm) = addMonths(y, m, 1)
                        cal(ny, nm, minOf(target, daysInMonth(ny, nm)))
                    }
                }
            }
            MONTHLY_LAST -> {
                val max = daysInMonth(y, m)
                when {
                    includeToday && d == max -> cal(y, m, d)
                    d < max -> cal(y, m, max)
                    else -> {
                        val (ny, nm) = addMonths(y, m, 1)
                        cal(ny, nm, daysInMonth(ny, nm))
                    }
                }
            }
            YEARLY -> {
                if (task.isLunar) {
                    // 农历生日：农历月日 → 公历日期。闰月默认第一个月。
                    LunarCalendar.nextLunarOccurrence(task.lunarMonth, task.lunarDay, now, includeToday)
                } else {
                    val tm = (task.yearMonth ?: 1).coerceIn(1, 12)
                    val td = minOf(task.day, daysInMonth(y, tm))
                    val thisYear = cal(y, tm, td)
                    val todayOnly = dayOnly(now)
                    when {
                        includeToday && thisYear == todayOnly -> thisYear
                        thisYear.after(todayOnly) -> thisYear
                        else -> {
                            val ny = y + 1
                            cal(ny, tm, minOf(task.day, daysInMonth(ny, tm)))
                        }
                    }
                }
            }
            WEEKLY -> {
                val allowed = task.repeatDays
                val start = if (includeToday) 0 else 1
                for (offset in start..start + 6) {
                    val candidate = cal(y, m, d).apply { add(Calendar.DAY_OF_YEAR, offset) }
                    val dow = candidate.get(Calendar.DAY_OF_WEEK) - 1
                    if (allowed.isEmpty() || dow in allowed) return candidate
                }
                null
            }
            else -> null
        }
    }

    /**
     * 提前 N 天提醒的日期；advance<=0 时返回 null（无提前提醒）。
     * @param includeToday 到期日若就是今天，提前日可能落在过去——此处始终要求
     *   提前日 >= 今天（不能给过去的日期设闹钟）。
     */
    fun advanceOccurrence(task: LocalTask, now: Calendar, includeToday: Boolean = true): Calendar? {
        if (task.advance <= 0) return null
        val due = nextOccurrence(task, now, includeToday) ?: return null
        val advanceDay = (due.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, -task.advance) }
        return advanceDay.takeIf { !it.before(dayOnly(now)) }
    }

    /**
     * 股市资金准备：按任务的重复规则算出缴租日，再倒推卖出/转出日。
     * fundEarly=true 时转出日提前到缴租日前最近交易日（提前一天到账）。
     */
    fun fundPlan(task: LocalTask, now: Calendar, includeToday: Boolean = true): FundPlan? {
        val rent = nextOccurrence(task, now, includeToday) ?: return null
        return TradingCalendar.fundPlan(rent, transferOnRentDay = !task.isFundEarly)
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
