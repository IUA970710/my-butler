package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

class AutoBookDeliveryEtaTest {

    private fun beijingNow(hour: Int, minute: Int): Long =
        Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"), Locale.CHINA).apply {
            set(2026, Calendar.DECEMBER, 23, hour, minute, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis

    @Test
    fun parseRealMeituanOrderPageForEtaShopAndDish() {
        val lines = listOf(
            "备餐", "骑手配送中", "收餐", "预计11:24送达", "1笔返利", "联系骑手", "联系商家", "申请退款",
            "骑手正在送货", "距你", "316m", "|", "3分钟",
            "示例汤粉店（测试店）",
            "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）",
            "拼单价", "¥10.2", "默认+河粉+猪肉丸+卤蛋", "x", "1", "实付", "¥10.2"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(11, 15))!!
        assertEquals("示例汤粉店（测试店）", e.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", e.dish)
        assertEquals("预计11:24送达", e.etaText)
        assertEquals("骑手距你 316m · 3分钟", e.riderInfo)
        assertTrue(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 15)))
        assertTrue(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 34)))
        assertFalse(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 35)))
    }

    @Test
    fun recommendationCardWithoutOrderStateIsIgnored() {
        val lines = listOf("约25分钟送达", "1.8km", "白姐·隆江猪脚饭·原味汤粉（新澳大道店）", "热销600+")
        assertNull(AutoBookDeliveryEta.parse(lines, beijingNow(11, 15)))
    }

    @Test
    fun relativeMinutesEtaAndCrossMidnightClock() {
        val rel = AutoBookDeliveryEta.parse(listOf("预计10分钟后送达", "骑手正在送货"), beijingNow(11, 15))!!
        assertEquals(beijingNow(11, 25), rel.etaAtMs)
        val cross = AutoBookDeliveryEta.parse(listOf("预计00:10送达", "骑手正在送货"), beijingNow(23, 50))!!
        val nextDay = Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"), Locale.CHINA).apply {
            timeInMillis = cross.etaAtMs
        }
        assertEquals(24, nextDay.get(Calendar.DAY_OF_MONTH))
        assertEquals(0, nextDay.get(Calendar.HOUR_OF_DAY))
        assertEquals(10, nextDay.get(Calendar.MINUTE))
    }

    @Test
    fun evidenceSignatureStableForSamePage() {
        val a = listOf("支付成功", "交易成功", "¥10.19", "美团月付")
        assertEquals(AutoBookRules.evidenceOf(a), AutoBookRules.evidenceOf(a + "支付成功"))
        assertNotNull(AutoBookRules.evidenceOf(a))
    }
}
