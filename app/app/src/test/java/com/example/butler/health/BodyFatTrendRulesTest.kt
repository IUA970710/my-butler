package com.example.butler.health

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 体脂/体重趋势规则的纯 JVM 单测：不碰 Android、网络、通知。 */
class BodyFatTrendRulesTest {

    @Test
    fun invalidDatesAreRejected() {
        for (bad in listOf("2026-02-30", "2026-13-01", "2026-1-5", "20260201", "2026-02-30 10:00", "", "abc")) {
            assertFalse("应判为非法日期: $bad", BodyFatTrendRules.validDate(bad))
            val errors = BodyFatTrendRules.validate(BodyFatSample(bad, 25.0, 65.2))
            assertTrue("应含 date 错误: $bad", errors.containsKey("date"))
            assertNull(BodyFatTrendRules.normalize(BodyFatSample(bad, 25.0, 65.2)))
        }
        assertTrue(BodyFatTrendRules.validDate("2026-02-28"))
        assertTrue(BodyFatTrendRules.validDate("2024-02-29"))
        assertFalse(BodyFatTrendRules.validDate("2026-02-29"))
    }

    @Test
    fun outOfRangeValuesAreRejectedAndEmptySampleNeedsAtLeastOne() {
        for (bad in listOf(2.0, 60.1, Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY)) {
            val errors = BodyFatTrendRules.validate(BodyFatSample("2026-01-05", bad, null))
            assertTrue("体脂率应非法: $bad", errors.containsKey("bodyFatPct"))
            assertNull(BodyFatTrendRules.normalize(BodyFatSample("2026-01-05", bad, null)))
        }
        for (good in listOf(3.0, 60.0, 25.5)) {
            assertTrue(BodyFatTrendRules.validate(BodyFatSample("2026-01-05", good, null)).isEmpty())
        }

        for (bad in listOf(19.0, 301.0, Double.NaN)) {
            val errors = BodyFatTrendRules.validate(BodyFatSample("2026-01-05", null, bad))
            assertTrue("体重应非法: $bad", errors.containsKey("weightKg"))
            assertNull(BodyFatTrendRules.normalize(BodyFatSample("2026-01-05", null, bad)))
        }
        for (good in listOf(20.0, 300.0, 65.4)) {
            assertTrue(BodyFatTrendRules.validate(BodyFatSample("2026-01-05", null, good)).isEmpty())
        }

        val empty = BodyFatTrendRules.validate(BodyFatSample("2026-01-05", null, null))
        assertTrue(empty.isNotEmpty())
        assertTrue(empty.values.any { it.contains("至少填写一项") })
        assertNull(BodyFatTrendRules.normalize(BodyFatSample("2026-01-05", null, null)))

        // 只有一项时合法，缺失项保持 null（不是 0）。
        val onlyFat = BodyFatTrendRules.normalize(BodyFatSample("2026-01-05", 24.0, null))
        assertEquals(24.0, onlyFat!!.bodyFatPct!!, 1e-9)
        assertNull(onlyFat.weightKg)
    }

    @Test
    fun trendSortsByDateAndKeepsLastSampleOfSameDate() {
        val trend = BodyFatTrendRules.trend(
            listOf(
                BodyFatSample("2026-01-07", 24.0, 65.0),
                BodyFatSample("2026-01-05", 23.0, 66.0),
                BodyFatSample("2026-01-07", 24.5, 64.8),
                BodyFatSample("2026-01-06", 99.0, 10.0), // 非法样本，应被丢弃
                BodyFatSample("2026-13-01", 22.0, 66.5)
            )
        )
        assertEquals(listOf("2026-01-05", "2026-01-07"), trend.samples.map { it.date })
        // 同日期两条取最后一条（24.5 / 64.8）。
        assertEquals(24.5, trend.samples[1].bodyFatPct!!, 1e-9)
        assertEquals(64.8, trend.samples[1].weightKg!!, 1e-9)
        assertEquals(24.5, trend.latestBodyFatPct!!, 1e-9)
        assertEquals(64.8, trend.latestWeightKg!!, 1e-9)
    }

    @Test
    fun directionReflectsBodyFatChangeWithFlatCase() {
        val rising = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", 23.0, null), BodyFatSample("2026-01-07", 25.0, null))
        )
        assertEquals(2.0, rising.bodyFatChangePct!!, 1e-9)
        assertEquals("上升", rising.direction)

        val falling = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", 25.0, null), BodyFatSample("2026-01-07", 22.0, null))
        )
        assertEquals(-3.0, falling.bodyFatChangePct!!, 1e-9)
        assertEquals("下降", falling.direction)

        val flat = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", 23.0, null), BodyFatSample("2026-01-07", 23.2, null))
        )
        assertEquals(0.2, flat.bodyFatChangePct!!, 1e-9)
        assertEquals("持平", flat.direction)

        // 只有一条记录时不足两点，方向未知、变化量不给。
        val single = BodyFatTrendRules.trend(listOf(BodyFatSample("2026-01-05", 23.0, 65.0)))
        assertEquals("未知", single.direction)
        assertNull(single.bodyFatChangePct)
        assertNull(single.weightChangeKg)
    }

    @Test
    fun missingEitherEndKeepsChangeUnknownInsteadOfZero() {
        // 最新一条缺体脂率：体脂变化保持未知（不是 0）；体重两端都有，照常给出。
        val missingLatest = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", 23.0, 66.0), BodyFatSample("2026-01-07", null, 65.0))
        )
        assertNull(missingLatest.bodyFatChangePct)
        assertEquals(-1.0, missingLatest.weightChangeKg!!, 1e-9)
        assertEquals("未知", missingLatest.direction)

        // 最早一条缺体脂率：同样保持未知。
        val missingEarliestFat = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", null, 66.0), BodyFatSample("2026-01-07", 25.0, 65.0))
        )
        assertNull(missingEarliestFat.bodyFatChangePct)
        assertEquals(-1.0, missingEarliestFat.weightChangeKg!!, 1e-9)
        assertEquals("未知", missingEarliestFat.direction)

        // 最早一条两项都空：属无效样本直接丢弃，只剩一条记录，不给变化量。
        val missingEarliest = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", null, null), BodyFatSample("2026-01-07", 25.0, 65.0))
        )
        assertNull(missingEarliest.bodyFatChangePct)
        assertNull(missingEarliest.weightChangeKg)
        assertEquals("未知", missingEarliest.direction)
        // 最新值仍然照实给出。
        assertEquals(25.0, missingEarliest.latestBodyFatPct!!, 1e-9)
        assertEquals(65.0, missingEarliest.latestWeightKg!!, 1e-9)

        // 两端齐全时体重变化照常给出。
        val both = BodyFatTrendRules.trend(
            listOf(BodyFatSample("2026-01-05", 23.0, 66.0), BodyFatSample("2026-01-07", 23.0, 64.0))
        )
        assertEquals(-2.0, both.weightChangeKg!!, 1e-9)
        assertEquals(0.0, both.bodyFatChangePct!!, 1e-9)
        assertEquals("持平", both.direction)
    }

    @Test
    fun noteAndExplanationStateBoundaries() {
        val trend = BodyFatTrendRules.trend(listOf(BodyFatSample("2026-01-05", 23.0, 65.0)))
        assertTrue(trend.note.contains("未知") || trend.note.contains("不是"))
        assertTrue(trend.note.contains("不是设备实测"))
        assertTrue(trend.note.contains("不做健康判断"))

        assertTrue(BodyFatTrendRules.EXPLANATION.contains("本机记录"))
        assertTrue(BodyFatTrendRules.EXPLANATION.contains("不是"))
        assertEquals(3.0, BodyFatTrendRules.MIN_PCT, 1e-9)
        assertEquals(60.0, BodyFatTrendRules.MAX_PCT, 1e-9)
        assertEquals(20.0, BodyFatTrendRules.MIN_WEIGHT_KG, 1e-9)
        assertEquals(300.0, BodyFatTrendRules.MAX_WEIGHT_KG, 1e-9)
    }
}
