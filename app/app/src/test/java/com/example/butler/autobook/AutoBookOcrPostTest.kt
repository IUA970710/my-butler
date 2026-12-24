package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoBookOcrPostTest {

    @Test
    fun fixesSystematicConfusableChineseInOcrLines() {
        val fixed = AutoBookOcrPost.fix(listOf(
            "支付或功", "抗州深度求素", "预讨送达", "预计迭达", "全融理财", "帐单详情"
        ))
        assertEquals(listOf("支付成功", "杭州深度求索", "预计送达", "金融理财", "账单详情"), fixed)
    }

    @Test
    fun normalizesLookalikeDigitsOnlyInAmountContext() {
        val fixed = AutoBookOcrPost.fix(listOf("¥10.O0", "¥5S.00", "白条付款¥l2.20", "收款方: Ocean"))
        assertTrue(fixed.contains("¥10.00"))
        assertTrue(fixed.contains("¥55.00"))
        assertTrue(fixed.contains("白条付款¥12.20"))
        assertTrue(fixed.contains("收款方: Ocean"))
    }

    @Test
    fun dropsStatusAndNavigationUiBands() {
        val lines = listOf(
            AutoBookOcrPost.BoxedLine("18:12", 0, 60),
            AutoBookOcrPost.BoxedLine("支付成功", 400, 460),
            AutoBookOcrPost.BoxedLine("790", 2340, 2400)
        )
        assertEquals(listOf("支付成功"), AutoBookOcrPost.dropUiBands(lines, 2400))
        assertFalse(AutoBookOcrPost.dropUiBands(lines, 2400).contains("790"))
    }
}
