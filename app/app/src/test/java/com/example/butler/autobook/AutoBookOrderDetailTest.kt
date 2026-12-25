package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoBookOrderDetailTest {
    @Test
    fun orderPageWithOnlyStateAddressAndRecommendationsNeedsOcr() {
        val lines = listOf(
            "待发货", "示例大道示例大厦楼下", "¥", "5", ".9", "大促价",
            "¥", "1", ".98", "券后价", "¥", "2", ".88", "券后价"
        )
        assertTrue(AutoBookOrderDetail.needsOcr(lines))
        assertNull(AutoBookOrderDetail.topItemFromTree(lines))
    }

    @Test
    fun orderPageWithRealItemInTreeDoesNotNeedOcr() {
        val lines = listOf("待发货", "示例商品名称", "示例大道示例大厦楼下", "¥", "5", ".9", "大促价")
        assertFalse(AutoBookOrderDetail.needsOcr(lines))
        assertEquals("示例商品名称", AutoBookOrderDetail.topItemFromTree(lines))
    }

    @Test
    fun paymentSuccessPageNeverTreatedAsOrderDetail() {
        val lines = listOf("购买成功", "确认收货后抖音月付付款¥18.81")
        assertFalse(AutoBookOrderDetail.needsOcr(lines))
    }
}
