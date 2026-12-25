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
    const val JD_PKG = "com.jingdong.app.mall"
    const val ELE_PKG = "me.ele"
    private const val JD_TAKEOUT_PKG = "com.jd.jdtakeout"
    /** 到点后胶囊继续保留的时长：用户选定 10 分钟。 */
    const val AFTER_ETA_KEEP_MS = 10 * 60_000L

    private val ETA_CLOCK = Regex("""预计\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*送达""")
    /** 京东自绘页 OCR：大号时间与「预计送达」可能在同行或相邻两行，如「今天 HH:mm 预计送达」。 */
    private val ETA_CLOCK_BEFORE = Regex("""(?:今天|明天|明日)?\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*预计\s*送达""")
    private val ETA_AFTER_LABEL = Regex("""预计送达(?:时间)?\s*[:：]?\s*(?:今天|明天|明日)?\s*(\d{1,2})\s*[:：]\s*(\d{2})""")
    private val ETA_MINUTES = Regex("""(?:约|预计)\s*(\d{1,3})\s*分钟(?:后)?(?:送达|到)""")
    private val JD_ANCHORS = listOf("商品总价", "打包费", "运费", "进店", "到手", "备注信息", "合计")
    private val JD_DISH_NOISE = listOf(
        "外卖", "进店", "备注", "配送", "点击", "收起", "展开", "更多", "联系", "申请", "催单", "退款",
        "准时", "保障", "骑手", "商家", "总价", "打包", "运费", "月卡", "优惠", "合计", "数量", "规格",
        "到手", "¥", "￥", "元", "第", "名", "支付", "餐盒", "餐具", "红包", "立减", "共减",
        "订单", "完成", "送达", "评价", "晒单", "再次", "购买", "咨询", "问题", "快速", "准时保"
    )
    /** 导航/地图/系统卡片文案：常与外卖订单页同屏被 OCR 一并读入，不是店名或菜品。 */
    private val NON_ORDER_LEXICON = listOf(
        "高速", "地图", "导航", "路况", "收费站", "服务区", "出口", "公里", "路线",
        "去使用", "去开启", "开始导航", "查看路线", "打开", "前往", "附近"
    )

    /** 判断既有 merchant 是否被 OCR 噪声污染；仅用于同单 2 分钟内由可信树结果纠正。 */
    fun isOcrNoiseMerchant(merchant: String): Boolean {
        val parts = merchant.split(" · ")
        return parts.any { s -> s.isNotBlank() && !s.first().isLetterOrDigit() } ||
            NON_ORDER_LEXICON.any { merchant.contains(it) }
    }
    private val ORDER_STATE = listOf(
        "骑手正在送货", "骑手配送中", "骑手正赶往商家", "备餐", "收餐", "取餐中", "配送地址", "联系骑手", "申请退款",
        "骑手已接单", "已送达"
    )
    private val SHOP_RX = Regex("""^[^\s¥￥0-9]{2,22}(?:（[^）]{2,14}店）|\([^)]{2,14}店\))$""")
    private val SHOP_FALLBACK = Regex("""([^\s¥￥0-9]{2,20}[（(][^）)]{2,14}店[）)])""")
    private val DISH_BAD = listOf("¥", "￥", "赞", "好评", "已拼", "热销", "到手价", "自取价", "评价", "配送费", "销量", "领取", "免拼", "自取",
        "骑手", "赶往", "配送", "联系", "退款", "送达", "预计", "备注", "地址", "更多", "查看", "实付", "分钟", "订单")
    private val RIDER_RX = Regex("""距你[^\d]{0,24}(\d{1,4})\s*m[^\d]{0,24}(\d{1,3})\s*分钟""")

    fun supports(pkg: String): Boolean =
        pkg == MEITUAN_PKG || pkg == JD_PKG || pkg == JD_TAKEOUT_PKG || pkg == ELE_PKG || pkg == "com.ele.me"

    private data class EtaHit(val atMs: Long, val text: String, val span: Int)

    /** 单行或相邻两行组合匹配 ETA；OCR 会把「今天 HH:mm」与「预计送达」拆成两块。 */
    private fun matchEta(line: String, next: String?, now: Long): EtaHit? {
        val candidates = listOf(line to 1) + (if (next != null) listOf("$line $next" to 2) else emptyList())
        for ((text, span) in candidates) {
            ETA_CLOCK.find(text)?.let { m ->
                clockAt(now, m.groupValues[1].toInt(), m.groupValues[2].toInt())?.let {
                    return EtaHit(it, m.value.replace(Regex("""\s+"""), " ").take(40), span)
                }
            }
            ETA_CLOCK_BEFORE.find(text)?.let { m ->
                clockAt(now, m.groupValues[1].toInt(), m.groupValues[2].toInt())?.let {
                    return EtaHit(it, m.value.replace(Regex("""\s+"""), " ").take(40), span)
                }
            }
            ETA_AFTER_LABEL.find(text)?.let { m ->
                clockAt(now, m.groupValues[1].toInt(), m.groupValues[2].toInt())?.let {
                    return EtaHit(it, m.value.replace(Regex("""\s+"""), " ").take(40), span)
                }
            }
            ETA_MINUTES.find(text)?.let { m ->
                val mins = m.groupValues[1].toLongOrNull() ?: return@let
                return EtaHit(now + mins * 60_000L, m.value.replace(Regex("""\s+"""), " ").take(40), span)
            }
        }
        return null
    }

    private fun clockAt(now: Long, hour: Int, minute: Int): Long? {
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
        return t
    }

    /** 仅当同屏读到预计送达（etaAtMs>0）时返回；兼容既有调用与单测。 */
    fun parse(
        lines: List<String>,
        now: Long = System.currentTimeMillis(),
        pkg: String = MEITUAN_PKG
    ): DeliveryEta? = parseOrder(lines, now, pkg)?.takeIf { it.etaAtMs > 0L }

    /**
     * 订单详情页任意位置的通用提取（含下滑后首屏不再显示预计送达的情况）：
     * 只要页面带订单态/费用锚点且读到店名、菜品或送达时间之一即返回；etaAtMs=0 表示本屏无送达时间。
     */
    fun parseOrder(
        lines: List<String>,
        now: Long = System.currentTimeMillis(),
        pkg: String = MEITUAN_PKG
    ): DeliveryEta? {
        val clean = lines.map { it.trim().replace(Regex("""\s+"""), " ") }.filter { it.isNotEmpty() }
        if (clean.isEmpty()) return null
        val joined = clean.joinToString(" | ")
        // 退回桌面后全屏 OCR 会读回本应用自己的灵动岛卡片（「预计送达·还剩」「店铺:」「菜品:」）
        // 及桌面图标名；那不是订单页，绝不能参与店名/菜品合并，否则图标名会被拼进菜品。
        if (joined.contains("预计送达·还剩") || joined.contains("店铺:") || joined.contains("菜品:")) return null
        val isJd = pkg == JD_PKG || pkg == JD_TAKEOUT_PKG
        var etaIdx = -1
        var hit: EtaHit? = null
        for (i in clean.indices) {
            hit = matchEta(clean[i], clean.getOrNull(i + 1), now) ?: continue
            etaIdx = i
            break
        }
        // 京东同一 App 里还有商超/快递订单与首页「秒送外卖」入口：只认预计送达、打包费/餐盒或配送态，
        // 泛词「外卖」不能当订单态（首页入口和推荐商家页都有「外卖」「进店」，会把浏览店铺误当已下单）。
        val jdFood = hit != null || joined.contains("打包费") || joined.contains("餐盒") ||
            joined.contains("餐具") || joined.contains("备餐") || joined.contains("取餐") ||
            joined.contains("配送费") || joined.contains("配送骑手") ||
            joined.contains("骑手已接单") || joined.contains("骑手正在送货") ||
            joined.contains("骑手配送中") || joined.contains("联系骑手")
        val stateOk = if (isJd) jdFood else ORDER_STATE.any { joined.contains(it) }
        if (!stateOk) return null
        val etaAtMs = hit?.atMs ?: 0L
        val etaText = hit?.text ?: ""
        val bodyStart = if (hit != null) (etaIdx + hit.span).coerceAtMost(clean.size) else 0

        var shop = ""
        var dish = ""
        var rider = ""
        if (isJd) {
            val pair = extractJdShopDish(clean, bodyStart)
            shop = pair.first
            dish = pair.second
        } else {
            // 订单明细区在「预计送达」之后、「实付」附近；推荐商户都在锚点之前，不会混入。
            val actualIdx = clean.indexOfFirst { it == "实付" || it.startsWith("实付 ") || it.startsWith("实付¥") }
            val end = if (actualIdx >= bodyStart) (actualIdx + 2).coerceAtMost(clean.size) else (bodyStart + 24).coerceAtMost(clean.size)
            val window = clean.subList(bodyStart, end.coerceAtLeast(bodyStart))
            val windowText = window.joinToString(" | ")
            for (i in window.indices) {
                val line = window[i]
                if (shop.isEmpty() && (SHOP_RX.matches(line) || SHOP_FALLBACK.containsMatchIn(line))) {
                    shop = if (SHOP_RX.matches(line)) line else SHOP_FALLBACK.find(line)!!.groupValues[1]
                    // 店名后常夹配送状态/按钮（「骑手正赶往商家」「联系骑手」），继续向后找首个真实菜品行。
                    dish = window.subList((i + 1).coerceAtMost(window.size), window.size).firstOrNull { c ->
                        c.length in 4..70 && DISH_BAD.none { c.contains(it) }
                    }.orEmpty()
                    break
                }
            }
            rider = RIDER_RX.find(windowText)?.let { "骑手距你 ${it.groupValues[1]}m · ${it.groupValues[2]}分钟" }.orEmpty()
        }
        if (etaAtMs <= 0L && shop.isEmpty() && dish.isEmpty()) return null
        return DeliveryEta(pkg, shop, dish, etaText, etaAtMs, rider, now)
    }

    /** 下滑后只读到店名/菜品时，与仍在有效期内的已保存送达信息合并；已读到的字段优先，缺失才回填。 */
    fun mergePartial(saved: DeliveryEta?, pkg: String, partial: DeliveryEta, now: Long): DeliveryEta {
        if (partial.etaAtMs > 0L) {
            // OCR 噪声过滤后本屏可能只剩送达时间：保留同单已确认的店名/菜品，不让灵动岛丢信息。
            if (saved == null || saved.pkg != pkg || !isVisible(saved, now)) return partial
            return saved.copy(
                shop = partial.shop.ifBlank { saved.shop },
                dish = partial.dish.ifBlank { saved.dish },
                etaAtMs = partial.etaAtMs,
                etaText = partial.etaText,
                riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
                capturedAtMs = now
            )
        }
        if (saved == null || saved.pkg != pkg || saved.etaAtMs <= 0L || !isVisible(saved, now)) return partial
        return saved.copy(
            shop = partial.shop.ifBlank { saved.shop },
            dish = partial.dish.ifBlank { saved.dish },
            riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
            capturedAtMs = now
        )
    }

    /**
     * 京东订单详情页（Taro 自绘 OCR 文本）提取店名与菜品：
     * 店名行后通常紧跟「进店 >」；菜品在「商品总价/合计」之前，以无金额、无数量行或「菜名 + 到手¥…」出现。
     */
    private fun extractJdShopDish(clean: List<String>, from: Int): Pair<String, String> {
        val tail = clean.subList(from.coerceIn(0, clean.size), clean.size)
        var shop = ""
        var shopIdx = -1
        // 1) 以「进店」按钮为锚点：店名可能在同行、上一行或上两行（中间常夹着「外卖」标签或被 OCR 多读出的竖线）。
        val anchor = tail.indexOfFirst { it.contains("进店") }
        if (anchor >= 0) {
            val same = tail[anchor].replace(Regex("""\s*进店.*$"""), "")
            val candidates = listOf(
                anchor to same,
                (anchor - 1) to tail.getOrNull(anchor - 1).orEmpty(),
                (anchor - 2) to tail.getOrNull(anchor - 2).orEmpty()
            )
            for ((idx, raw) in candidates) {
                val cand = normalizeShop(raw)
                if (isJdShopName(cand)) {
                    shop = cand
                    shopIdx = idx
                    break
                }
            }
        }
        if (shop.isEmpty()) {
            val idx = tail.indexOfFirst { val s = normalizeShop(it); !s.contains("进店") && isJdShopName(s) && s.contains("店") }
            if (idx >= 0) {
                shop = normalizeShop(tail[idx])
                shopIdx = idx
            }
        }
        // 没定位到店名说明当前屏不在菜品区（例如只露出页尾金额/状态），不猜菜品，避免把状态文案当菜名。
        if (shopIdx < 0) return "" to ""
        val stop = tail.indexOfFirst {
            it.contains("商品总价") || it == "合计" || it.startsWith("合计") || it.startsWith("实付")
        }.let { if (it >= 0) it else tail.size }
        val dishes = ArrayList<String>()
        val dishStart = if (shopIdx >= 0) shopIdx + 1 else 0
        for (i in dishStart until stop) {
            val raw = tidy(tail[i])
            if (raw.isEmpty()) continue
            if (raw.any { it.isDigit() } || raw.contains("¥") || raw.contains("￥")) {
                // OCR 可能把「菜名」与右侧「到手¥示例价」并成一行：只取价格前的菜名部分。
                val cut = raw.indexOf("到手").takeIf { it > 0 } ?: raw.indexOf('¥').takeIf { it > 0 } ?: -1
                if (cut > 0) {
                    val head = tidy(raw.substring(0, cut))
                    if (isJdDishName(head)) dishes.add(head)
                }
                continue
            }
            if (isJdDishName(raw)) dishes.add(raw)
        }
        return shop to dishes.distinct().take(3).joinToString("、")
    }

    /** 去掉 OCR 在行首/行尾读出的边框、标签竖线等噪声，并统一店名中「·」两侧空格。 */
    private fun tidy(s: String): String =
        s.trim().trim('|', ']', '[', 'く', '<', '>', '›', '»', '→', '·', ' ', '\u3000').trim()

    private fun normalizeShop(raw: String): String {
        var s = tidy(raw)
        s = s.replace(Regex("""^外卖\s*"""), "").trim()
        // OCR 偶发把店名左侧的「外卖」小标签并成首字（如读成「到」），去掉后再保留完整店名。
        if (s.length >= 5 && s.startsWith("到") && s.contains("店")) s = s.substring(1).trim()
        // 店铺名后括号内的门店地址/分店信息对记账无意义，一律剥离。
        s = s.replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()
        s = s.replace(Regex("""\s*·\s*"""), "·")
        return s
    }

    private fun isJdShopName(s: String): Boolean {
        if (s.length !in 2..32) return false
        if (!s.first().isLetterOrDigit() || s.any { it.isDigit() } || s.contains('¥') || s.contains('￥')) return false
        if (s == "外卖" || s == "新店" || s.contains("进店") || s.contains("外卖") || s.contains("周边")) return false
        if (NON_ORDER_LEXICON.any { s.contains(it) }) return false
        if (listOf("商品总价", "打包费", "合计", "实付", "预计", "骑手", "配送", "联系", "退款", "送达", "更多", "查看")
                .any { s.contains(it) }) return false
        return true
    }

    /** 菜品名通常不超过 7~8 个汉字；过长行多为宣传图内嵌文案或价格/规格拼接，直接拒绝。 */
    private const val MAX_JD_DISH_LEN = 8

    private fun isJdDishName(s: String): Boolean {
        if (s.length !in 2..MAX_JD_DISH_LEN) return false
        if (!s.first().isLetterOrDigit() || s == "外卖" || s.contains("进店")) return false
        if (JD_DISH_NOISE.any { s.contains(it) } || NON_ORDER_LEXICON.any { s.contains(it) }) return false
        // 商品宣传图上的味觉口号（「得香」「鲜香…」）不是菜品名。
        if (AutoBookOcrPost.isPromoSlogan(s)) return false
        if (s.any { it.isDigit() || it == '×' || it == 'x' || it == 'X' }) return false
        return true
    }

    /** 胶囊是否仍在展示有效期：到点后再保留 10 分钟。 */
    fun isVisible(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =
        eta.etaAtMs > 0L && now <= eta.etaAtMs + AFTER_ETA_KEEP_MS
}
