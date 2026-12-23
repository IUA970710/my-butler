package com.example.butler.autobook

import java.util.Calendar
import java.util.TimeZone

/**
 * A 股交易时段判定（纯本机时钟，不联网、不读行情接口）。
 *
 * 交易日的连续竞价时段（北京时间）总资产随持仓价格实时变动，
 * 频繁抓屏会产生连续校准流水；因此东方财富只在非交易时段做资产校准。
 * 午休（11:30–13:00）、收盘后（15:00 起）、周末均属非交易时段，价格静止可安全校准。
 *
 * 仅按本地日历/时钟判断，无法识别交易所临时休市（法定节假日）；
 * 节假日即便处在周一至周五也会被当作交易时段静默跳过，不会误落账。
 */
object AutoBookMarketHours {
    const val EAST_MONEY_PKG = "com.eastmoney.android.berlin"

    private val cnZone: TimeZone = TimeZone.getTimeZone("Asia/Shanghai")
    private const val MORNING_OPEN = 9 * 60 + 30
    private const val MORNING_CLOSE = 11 * 60 + 30
    private const val AFTERNOON_OPEN = 13 * 60
    private const val AFTERNOON_CLOSE = 15 * 60

    fun isTradingHours(now: Long = System.currentTimeMillis()): Boolean {
        val cal = Calendar.getInstance(cnZone).apply { timeInMillis = now }
        val dow = cal.get(Calendar.DAY_OF_WEEK)
        if (dow == Calendar.SATURDAY || dow == Calendar.SUNDAY) return false
        val minutes = cal.get(Calendar.HOUR_OF_DAY) * 60 + cal.get(Calendar.MINUTE)
        return minutes in MORNING_OPEN until MORNING_CLOSE ||
            minutes in AFTERNOON_OPEN until AFTERNOON_CLOSE
    }
}
