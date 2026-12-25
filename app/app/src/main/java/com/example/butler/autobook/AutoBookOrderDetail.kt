package com.example.butler.autobook

/**
 * 购物订单详情页（阶段2）通用解析：只取顶部订单信息区，遇到同类推荐区立即截断。
 * 全部本机纯 JVM，不联网、不落盘、不绑定具体商家或订单。
 */
object AutoBookOrderDetail {
    private val ORDER_STATE = listOf(
        "待发货", "待收货", "已发货", "订单详情", "查看物流", "待付款", "订单已提交", "交易成功"
    )
    private val RECOMMEND = listOf(
        "你可能还会喜欢", "猜你喜欢", "为你推荐", "同类推荐", "相关推荐", "更多推荐", "看了又看",
        "达人推荐", "大促价", "券后价", "到手价", "热销", "已拼", "好评", "秒杀价", "限时价",
        "立减", "满减", "领券", "包邮", "降价", "买就送", "无理由退货"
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
    fun topItemFromTree(lines: List<String>): String? = parse(lines)

    /** 从树或 OCR 文本中提取顶部订单商品名；仅认订单态页面，遇推荐区立即截断。 */
    fun parse(lines: List<String>): String? {
        if (lines.none { l -> ORDER_STATE.any { it in l } }) return null
        val top = lines.takeWhile { l -> RECOMMEND.none { it in l } }
        return top.firstOrNull { isItemTitle(it) }?.let { clean(it) }
    }

    private val PRICE_TOKEN = Regex("""[¥￥]\s*[0-9OoSslI][0-9OoSslI.,]*\s*元?""")

    private fun stripPrice(s: String): String = PRICE_TOKEN.replace(s, " ").trim()

    private fun isItemTitle(raw: String): Boolean {
        val s = stripPrice(raw.trim())
        if (s.length !in 8..60) return false
        if (RECOMMEND.any { it in s } || ORDER_STATE.any { it in s } || ADDRESS_HINT.any { it in s }) return false
        if (s.contains("¥") || s.contains("￥") || s.any { it.isDigit() }) return false
        val han = s.count { it in '\u4e00'..'\u9fff' }
        return han >= 6
    }

    private fun clean(s: String): String =
        stripPrice(s.trim()).trimEnd('.', '…', '·', ' ', '|', '>').take(60).trim()
}
