package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test
import java.util.Calendar

/** 出生日期派生年龄：跨生日 / 闰年 / 未来日期 / 旧 5 字段兼容。 */
class BodyMetricsTest {
    private fun day(y: Int, m: Int, d: Int): Calendar = Calendar.getInstance().apply {
        clear()
        set(y, m - 1, d)
    }

    @Test
    fun ageAtBirthdayAndAcrossYear() {
        val today = day(2026, 12, 23)
        assertEquals(28, BodyMetrics.ageAt("1998-06-15", today))      // 生日已过
        assertEquals(27, BodyMetrics.ageAt("1998-12-24", today))      // 明天生日
        assertEquals(28, BodyMetrics.ageAt("1998-12-23", today))      // 生日当天 +1
        assertEquals(0, BodyMetrics.ageAt("2026-12-23", today))       // 出生当天
        assertEquals("28 岁", BodyMetrics.formatAge(28))
        assertEquals("未设置", BodyMetrics.formatAge(null))
    }

    @Test
    fun ageAutoUpdatesWhenDayAdvances() {
        val before = day(2026, 6, 14)
        val on = day(2026, 6, 15)
        assertEquals(27, BodyMetrics.ageAt("1998-06-15", before))
        assertEquals(28, BodyMetrics.ageAt("1998-06-15", on))
    }

    @Test
    fun leapYearAndInvalidDatesRejected() {
        val today = day(2026, 12, 23)
        assertTrue(BodyMetrics.isValidBirthDate("2000-02-29", today))
        assertFalse(BodyMetrics.isValidBirthDate("1999-02-29", today)) // 非闰年
        assertFalse(BodyMetrics.isValidBirthDate("2026-02-30", today))
        assertFalse(BodyMetrics.isValidBirthDate("2026-13-01", today))
        assertFalse(BodyMetrics.isValidBirthDate("2026-12-24", today)) // 未来
        assertFalse(BodyMetrics.isValidBirthDate("1899-12-31", today)) // 早于下限
        assertFalse(BodyMetrics.isValidBirthDate("98-06-15", today))   // 非 YYYY-MM-DD
        assertNull(BodyMetrics.ageAt(null, today))
        assertNull(BodyMetrics.ageAt("", today))
        assertEquals("1998-06-15", BodyMetrics.formatDate(1998, 6, 15))
    }

    @Test
    fun bmiLabels() {
        assertEquals("偏瘦", BodyMetrics.bmiLabel(17.0))
        assertEquals("正常", BodyMetrics.bmiLabel(22.0))
        assertEquals("偏重", BodyMetrics.bmiLabel(25.5))
        assertEquals("肥胖", BodyMetrics.bmiLabel(29.0))
        assertEquals("—", BodyMetrics.bmiLabel(null))
    }
}
