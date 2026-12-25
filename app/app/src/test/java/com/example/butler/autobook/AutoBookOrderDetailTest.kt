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
        val lines = listOf("待发货", "示例商品名称足够长", "示例大道示例大厦楼下", "¥", "5", ".9", "大促价")
        assertFalse(AutoBookOrderDetail.needsOcr(lines))
        assertEquals("示例商品名称足够长", AutoBookOrderDetail.topItemFromTree(lines))
    }

    @Test
    fun paymentSuccessPageNeverTreatedAsOrderDetail() {
        val lines = listOf("购买成功", "确认收货后抖音月付付款¥18.81")
        assertFalse(AutoBookOrderDetail.needsOcr(lines))
        assertNull(AutoBookOrderDetail.parse(lines))
    }

    @Test
    fun topOrderItemFromOcrWinsAndRecommendationSectionIsDropped() {
        val lines = listOf(
            "く", "待发货", "暴不塾还", "巴西固体棕榈蜡漆面美容上光...", "¥1881",
            "巴西棕桐植物蜡", "一次打蜡护60天", "买就送", "7天无理由退货",
            "你可能还会喜欢", "双面加厚", "全新车漆镀膜剂", "汽车镀膜剂"
        )
        assertEquals("巴西固体棕榈蜡漆面美容上光", AutoBookOrderDetail.parse(lines))
    }

    @Test
    fun mergedTitleAndPriceLineStillExtractsItem() {
        val lines = listOf(
            "く", "待发货", "暴不塾还", "巴西固体棕榈蜡漆面美容上光...¥1881",
            "巴西棕桐植物蜡", "你可能还会喜欢", "全新车漆镀膜剂"
        )
        assertEquals("巴西固体棕榈蜡漆面美容上光", AutoBookOrderDetail.parse(lines))
    }

    @Test
    fun recommendationOnlyPageNeverBackfills() {
        val lines = listOf(
            "你可能还会喜欢", "双面加厚", "鹿皮珊瑚绒", "全新车漆镀膜剂", "汽车镀膜剂"
        )
        assertNull(AutoBookOrderDetail.parse(lines))
    }
}
