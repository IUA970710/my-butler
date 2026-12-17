package com.example.butler.data

import android.icu.util.ChineseCalendar
import java.util.Calendar

/**
 * 农历生日换算（2026-11-27 用户拍板）：用户和家人过农历生日，
 * 直接填农历月日，APP 自动换算成对应年份的公历日期去提醒。
 *
 * 实现基于 Android 原生 ICU ChineseCalendar（API 24+，本项目 minSdk=24 正好支持），
 * 零第三方依赖、零费用、无需网络。闰月一律取第一个月（非闰月），符合用户拍板。
 *
 * 关键坑：农历年与公历年不同步 —— 必须回读换算后的公历日期再和"今天"比较，
 * 不能拿农历年数字直接当公历年。农历某月没有 30 号时退到该月最后一天。
 */
object LunarCalendar {

    // 真编译教训：Android ICU 构造函数要用 icu.util.TimeZone，java.util.TimeZone 不匹配；
    // 且 ICU Calendar 没有可直接赋值的 time 属性。最稳做法：用 Date 单参构造。
    // ERA/YEAR 是甲子周期(1-60)，公历年必须用 EXTENDED_YEAR。
    private fun chinese(now: Calendar): ChineseCalendar =
        ChineseCalendar(java.util.Date(now.timeInMillis))

    /** 当前时刻对应的农历年（绝对年，如 2026），供编辑页显示"今年"预览。 */
    fun currentLunarYear(now: Calendar): Int = try {
        chinese(now).get(ChineseCalendar.EXTENDED_YEAR)
    } catch (e: Exception) {
        now.get(Calendar.YEAR)
    }

    /** 日精度公历日期（清掉时分秒），便于与"今天"比较。 */
    private fun dayOnly(ms: Long): Calendar = Calendar.getInstance().apply {
        timeInMillis = ms
        set(Calendar.HOUR_OF_DAY, 0)
        set(Calendar.MINUTE, 0)
        set(Calendar.SECOND, 0)
        set(Calendar.MILLISECOND, 0)
    }

    /**
     * 把某农历年的农历月日换算成公历日期。
     * @param lunarMonth 1-12；@param lunarDay 1-30（超出该月天数时退到最后一天）
     * @return 日精度公历 Calendar；解析失败返回 null
     */
    fun lunarToSolar(lunarYear: Int, lunarMonth: Int, lunarDay: Int): Calendar? = try {
        if (lunarMonth !in 1..12 || lunarDay !in 1..30) null
        else {
            // 无 Locale 依赖：农历换算只依赖 EXTENDED_YEAR/月/日，默认时区即可。
            val cc = ChineseCalendar()
            cc.clear()
            // EXTENDED_YEAR 才是绝对公历年（2026）；YEAR 是 60 甲子周期内的年(1-60)，
            // ERA 设成 AM(=0) 会算出公元前日期，农历生日永远不响——这是必须避开的坑。
            cc.set(ChineseCalendar.EXTENDED_YEAR, lunarYear)
            cc.set(ChineseCalendar.MONTH, lunarMonth - 1)
            cc.set(ChineseCalendar.IS_LEAP_MONTH, 0)   // 闰月默认过第一个月（用户拍板）
            val maxDay = cc.getActualMaximum(ChineseCalendar.DAY_OF_MONTH)
            cc.set(ChineseCalendar.DAY_OF_MONTH, minOf(lunarDay, maxDay))
            dayOnly(cc.timeInMillis)
        }
    } catch (e: Exception) {
        null
    }

    /**
     * 下一次农历生日对应的公历日期。
     * 以"当前农历年"为起点最多扫 3 年，取第一个 >= 今天的公历日；
     * includeToday=false 时跳过今天（今天时刻已过，取下一年的这次生日）。
     */
    fun nextLunarOccurrence(
        lunarMonth: Int,
        lunarDay: Int,
        now: Calendar,
        includeToday: Boolean = true
    ): Calendar? {
        val today = dayOnly(now.timeInMillis)
        val thisLunarYear = currentLunarYear(now)
        for (offset in 0..2) {
            val candidate = lunarToSolar(thisLunarYear + offset, lunarMonth, lunarDay) ?: continue
            if (candidate.before(today)) continue
            if (!includeToday && candidate == today) continue
            return candidate
        }
        return null
    }

    /** 公历日期回读为农历（用于编辑页显示"当前选的农历日期对应今年哪天"）。 */
    fun solarToLunar(date: Calendar): Triple<Int, Int, Int>? = try {
        val cc = chinese(date)
        Triple(
            cc.get(ChineseCalendar.EXTENDED_YEAR),
            cc.get(ChineseCalendar.MONTH) + 1,
            cc.get(ChineseCalendar.DAY_OF_MONTH)
        )
    } catch (e: Exception) {
        null
    }
}
