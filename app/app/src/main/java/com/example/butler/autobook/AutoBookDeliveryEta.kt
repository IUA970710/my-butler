package com.example.butler.autobook

import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

/**
 * 外卖订单页「预计送达时间 + 吃了什么」本机识别（纯 JVM，可单测）。
 *
 * 只从已读屏的订单页文本提取，不监听通知栏、不联网、不模拟点击。
 * 必须与订单态锚点同屏，避免商户推荐列表里的「约25分钟送达」误触发。
 */
data class DeliveryEta(
    val pkg: String,
    val shop: String,
    val dish: String,
    val etaText: String,
    val etaAtMs: Long,
    val riderInfo: String = "",
    val capturedAtMs: Long = 0L
)

object AutoBookDeliveryEta {
    const val MEITUAN_PKG = "com.sankuai.meituan.takeoutnew"
    /** 到点后胶囊继续保留的时长：用户选定 10 分钟。 */
    const val AFTER_ETA_KEEP_MS = 10 * 60_000L

    private val ETA_CLOCK = Regex("""预计\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*送达""")
    private val ETA_MINUTES = Regex("""(?:约|预计)\s*(\d{1,3})\s*分钟(?:后)?(?:送达|到)""")
    private val ORDER_STATE = listOf("骑手正在送货", "骑手配送中", "备餐", "收餐", "配送地址", "联系骑手", "申请退款")
    private val SHOP_RX = Regex("""^[^\s¥￥0-9]{2,22}(?:（[^）]{2,14}店）|\([^)]{2,14}店\))$""")
    private val SHOP_FALLBACK = Regex("""([^\s¥￥0-9]{2,20}[（(][^）)]{2,14}店[）)])""")
    private val DISH_BAD = listOf("¥", "￥", "赞", "好评", "已拼", "热销", "到手价", "自取价", "评价", "配送费", "销量", "领取", "免拼", "自取")
    private val RIDER_RX = Regex("""距你[^\d]{0,24}(\d{1,4})\s*m[^\d]{0,24}(\d{1,3})\s*分钟""")

    fun parse(
        lines: List<String>,
        now: Long = System.currentTimeMillis(),
        pkg: String = MEITUAN_PKG
    ): DeliveryEta? {
        val clean = lines.map { it.trim().replace(Regex("""\s+"""), " ") }.filter { it.isNotEmpty() }
        val joined = clean.joinToString(" | ")
        val etaIdx = clean.indexOfFirst { ETA_CLOCK.containsMatchIn(it) || ETA_MINUTES.containsMatchIn(it) }
        if (etaIdx < 0) return null
        if (ORDER_STATE.none { joined.contains(it) }) return null

        val etaAtMs = when (val m = ETA_CLOCK.find(clean[etaIdx])) {
            null -> {
                val mm = ETA_MINUTES.find(clean[etaIdx]) ?: return null
                now + mm.groupValues[1].toLong() * 60_000L
            }
            else -> {
                val hour = m.groupValues[1].toInt()
                val minute = m.groupValues[2].toInt()
                if (hour !in 0..23 || minute !in 0..59) return null
                val cal = Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"), Locale.CHINA).apply {
                    timeInMillis = now
                    set(Calendar.HOUR_OF_DAY, hour)
                    set(Calendar.MINUTE, minute)
                    set(Calendar.SECOND, 0)
                    set(Calendar.MILLISECOND, 0)
                }
                var t = cal.timeInMillis
                // 跨午夜场景：预计时刻已经过去 30 分钟以上，视为次日。
                if (t < now - 30 * 60_000L) t += 24 * 3600_000L
                t
            }
        }
        val etaText = clean[etaIdx].take(40)

        // 订单明细区在「预计送达」之后、「实付」附近；推荐商户都在锚点之前，不会混入。
        val actualIdx = clean.indexOfFirst { it == "实付" || it.startsWith("实付 ") || it.startsWith("实付¥") }
        val end = if (actualIdx > etaIdx) (actualIdx + 2).coerceAtMost(clean.size) else (etaIdx + 24).coerceAtMost(clean.size)
        val window = clean.subList(etaIdx + 1, end)
        val windowText = window.joinToString(" | ")

        var shop = ""
        var dish = ""
        for (i in window.indices) {
            val line = window[i]
            if (shop.isEmpty() && (SHOP_RX.matches(line) || SHOP_FALLBACK.containsMatchIn(line))) {
                shop = if (SHOP_RX.matches(line)) line else SHOP_FALLBACK.find(line)!!.groupValues[1]
                if (i + 1 < window.size) {
                    val candidate = window[i + 1]
                    if (candidate.length in 4..70 && DISH_BAD.none { candidate.contains(it) }) dish = candidate
                }
                break
            }
        }
        val rider = RIDER_RX.find(windowText)?.let { "骑手距你 ${it.groupValues[1]}m · ${it.groupValues[2]}分钟" }.orEmpty()
        return DeliveryEta(pkg, shop, dish, etaText, etaAtMs, rider, now)
    }

    /** 胶囊是否仍在展示有效期：到点后再保留 10 分钟。 */
    fun isVisible(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =
        eta.etaAtMs > 0L && now <= eta.etaAtMs + AFTER_ETA_KEEP_MS
}
