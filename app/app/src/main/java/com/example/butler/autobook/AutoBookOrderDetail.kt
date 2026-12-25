package com.example.butler.autobook

/**
 * 购物订单详情页（阶段2）通用解析：只取顶部订单信息区，剔除下方同类推荐。
 * 全部本机纯 JVM，不联网、不落盘、不绑定具体商家或订单。
 */
object AutoBookOrderDetail {
    private val ORDER_STATE = listOf(
        "待发货", "待收货", "已发货", "订单详情", "查看物流", "待付款", "订单已提交", "交易成功"
    )
    private val RECOMMEND = listOf(
        "大促价", "券后价", "到手价", "猜你喜欢", "为你推荐", "同类推荐", "热销", "已拼",
        "好评", "秒杀价", "限时价", "立减", "满减", "领券", "包邮", "降价"
    )
    private val ADDRESS_HINT = listOf(
        "大道", "楼下", "大厦", "小区", "街道", "路", "号", "栋", "单元", "楼", "省", "市", "区", "收货地址"
    )

    /** 命中订单详情页且顶部有效区读不到商品名时，按铁律降级离线 OCR。 */
    fun needsOcr(lines: List<String>): Boolean {
        if (lines.none { l -> ORDER_STATE.any { it in l } }) return false
        return topItemFromTree(lines) == null
    }

    /** 从无障碍树顶部订单信息区提取商品名；读不到返回 null（不猜推荐区）。 */
    fun topItemFromTree(lines: List<String>): String? =
        lines.firstOrNull { l ->
            val s = l.trim()
            if (s.length !in 3..60) return@firstOrNull false
            if (RECOMMEND.any { it in s } || ORDER_STATE.any { it in s } || ADDRESS_HINT.any { it in s }) return@firstOrNull false
            if (s.any { it.isDigit() } || s.contains("¥") || s.contains("￥")) return@firstOrNull false
            true
        }
}
