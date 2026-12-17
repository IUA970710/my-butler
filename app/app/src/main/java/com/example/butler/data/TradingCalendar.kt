package com.example.butler.data

import java.util.Calendar

/**
 * A 股交易日日历 +「股市取钱交房租」倒推算法（2026-11-27 用户拍板方案）。
 *
 * 规则依据：
 * 1. A 股 T+1：卖出当天资金可用不可取，下一交易日才能通过银证转账转出；
 *    周末与法定节假日银证转账通道关闭（交易日 9:00-16:00，券商略有差异）。
 * 2. 上交所《2026 年部分节假日休市安排》公告（上证公告〔2025〕45号）：
 *    元旦 1/1-1/3、春节 2/15-2/23、清明 4/4-4/6、劳动节 5/1-5/5、
 *    端午 6/19-6/21、中秋 9/25-9/27、国庆 10/1-10/7。
 *
 * 纯函数、无 Android 依赖。2027 年公告发布后随 APP 版本更新日历即可，
 * 其他年份先按「周末 + 固定国定假日」保守处理，宁可提前、不漏报。
 */
data class FundPlan(
    val sell: Calendar,      // 卖出股票日（09:15 提醒）
    val transfer: Calendar,  // 银证转账转出日（09:00 提醒）
    val rent: Calendar       // 缴租日（原提醒时刻）
)

object TradingCalendar {
    /** 2026 上交所休市日中的工作日（周末单独判断，无需列入）。 */
    private val CLOSED_2026 = setOf(
        "01-01", "01-02",                                   // 元旦 1/1(四)-1/3(六)
        "02-16", "02-17", "02-18", "02-19", "02-20", "02-23", // 春节 2/15(日)-2/23(一)
        "04-06",                                            // 清明 4/4(六)-4/6(一)
        "05-01", "05-04", "05-05",                          // 劳动节 5/1(五)-5/5(二)
        "06-19",                                            // 端午 6/19(五)-6/21(日)
        "09-25",                                            // 中秋 9/25(五)-9/27(日)
        "10-01", "10-02", "10-05", "10-06", "10-07"          // 国庆 10/1(四)-10/7(三)
    )

    /** 未内置精确公告的年份：固定国定假日一律按休市处理。 */
    private val ALWAYS_CLOSED = setOf("01-01", "05-01", "10-01", "10-02", "10-03")

    fun isTradingDay(day: Calendar): Boolean {
        val dow = day.get(Calendar.DAY_OF_WEEK)
        if (dow == Calendar.SATURDAY || dow == Calendar.SUNDAY) return false
        val key = "%02d-%02d".format(
            day.get(Calendar.MONTH) + 1, day.get(Calendar.DAY_OF_MONTH)
        )
        return if (day.get(Calendar.YEAR) == 2026) key !in CLOSED_2026 else key !in ALWAYS_CLOSED
    }

    /** 返回严格早于 day 的最近交易日；极端情况（连续休市 40 天以上）返回 null。 */
    fun previousTradingDay(day: Calendar): Calendar? {
        val cursor = dayOnly(day)
        repeat(40) {
            cursor.add(Calendar.DAY_OF_YEAR, -1)
            if (isTradingDay(cursor)) return cursor
        }
        return null
    }

    /**
     * 缴租日 → 卖出/转出/缴租三段日期。
     * @param transferOnRentDay true=缴租日若是交易日则当天转出（用户默认习惯）；
     *   false=「提前一天到账」，转出日提前到缴租日前最近交易日。
     */
    fun fundPlan(rent: Calendar, transferOnRentDay: Boolean = true): FundPlan? {
        val r = dayOnly(rent)
        val transfer = if (transferOnRentDay && isTradingDay(r)) {
            r
        } else {
            previousTradingDay(r) ?: return null
        }
        val sell = previousTradingDay(transfer) ?: return null
        return FundPlan(sell, transfer, r)
    }

    private fun dayOnly(day: Calendar): Calendar = Calendar.getInstance().apply {
        clear()
        set(Calendar.YEAR, day.get(Calendar.YEAR))
        set(Calendar.MONTH, day.get(Calendar.MONTH))
        set(Calendar.DAY_OF_MONTH, day.get(Calendar.DAY_OF_MONTH))
    }
}
