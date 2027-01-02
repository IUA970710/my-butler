package com.example.butler.presentation.health

import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class HealthBodySeriesRangeTest {
    @Test fun heartLabelSameYearUsesTodayYear() {
        val today = LocalDate.of(2027, 1, 2)
        assertEquals(LocalDate.of(2027, 1, 1), parseHeartSeriesDate("1月1日 07:30", today))
        assertEquals(LocalDate.of(2027, 1, 2), parseHeartSeriesDate("1月2日 06:05", today))
    }

    @Test fun heartLabelAcrossNewYearRollsBackOneYear() {
        val today = LocalDate.of(2027, 1, 2)
        assertEquals(LocalDate.of(2026, 12, 31), parseHeartSeriesDate("12月31日 23:10", today))
        // 月日标签没有年份：明显落在未来的日期只能是去年同一月日。
        assertEquals(LocalDate.of(2026, 12, 20), parseHeartSeriesDate("12月20日 08:00", today))
    }

    @Test fun invalidHeartAndSleepLabelsStayUnknownInsteadOfGuessing() {
        val today = LocalDate.of(2027, 1, 2)
        assertNull(parseHeartSeriesDate("今日心率", today))
        assertNull(parseHeartSeriesDate("2月30日 07:00", today))
        assertNull(parseSleepSeriesDate("昨晚"))
        assertNull(parseSleepSeriesDate("2027年2月30日"))
    }

    @Test fun sleepFullChineseDateParsesForRangeFilter() {
        assertEquals(LocalDate.of(2026, 12, 31), parseSleepSeriesDate("2026年12月31日"))
        assertEquals(LocalDate.of(2027, 1, 2), parseSleepSeriesDate("2027年1月2日"))
    }
}
