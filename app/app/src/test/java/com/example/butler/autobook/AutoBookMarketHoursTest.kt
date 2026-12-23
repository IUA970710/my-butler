package com.example.butler.autobook

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar
import java.util.GregorianCalendar
import java.util.TimeZone

/** A 股交易时段判定单测：北京时间周一至周五 09:30-11:30、13:00-15:00 才暂停抓取。 */
class AutoBookMarketHoursTest {

    private val cn = TimeZone.getTimeZone("Asia/Shanghai")

    /** 构造北京时间（UTC+8）指定日期时间的 epoch 毫秒。 */
    private fun at(year: Int, month: Int, day: Int, hour: Int, minute: Int): Long =
        GregorianCalendar(cn).apply {
            clear()
            set(year, month - 1, day, hour, minute, 0)
        }.timeInMillis

    @Test
    fun weekdayContinuousAuctionBoundaries() {
        // 2026-12-21 是周一
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 9, 29)))
        assertTrue(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 9, 30)))
        assertTrue(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 10, 0)))
        assertTrue(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 11, 29)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 11, 30)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 12, 30)))
        assertTrue(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 13, 0)))
        assertTrue(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 14, 59)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 15, 0)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 21, 20, 0)))
    }

    @Test
    fun weekendIsAlwaysNonTrading() {
        // 2026-12-19 周六、2026-12-20 周日
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 19, 10, 0)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 19, 14, 0)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 20, 10, 0)))
        assertFalse(AutoBookMarketHours.isTradingHours(at(2026, 12, 20, 14, 0)))
    }

    @Test
    fun usesBeijingTimeNotDeviceLocalTime() {
        // UTC 2026-12-21 01:29 = 北京 09:29（未开盘）；UTC 01:30 = 北京 09:30（开盘）
        fun utc(h: Int, m: Int): Long = GregorianCalendar(TimeZone.getTimeZone("UTC")).apply {
            clear()
            set(2026, Calendar.DECEMBER, 21, h, m, 0)
        }.timeInMillis
        assertFalse(AutoBookMarketHours.isTradingHours(utc(1, 29)))
        assertTrue(AutoBookMarketHours.isTradingHours(utc(1, 30)))
        assertFalse(AutoBookMarketHours.isTradingHours(utc(7, 0))) // 北京 15:00 收盘
    }
}
