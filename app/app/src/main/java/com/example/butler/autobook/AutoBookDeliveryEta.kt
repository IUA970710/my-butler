package com.example.butler.autobook

import com.example.butler.health.MealPortion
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
    val capturedAtMs: Long = 0L,
    /** 仅本次识别在内存中透传给营养记录；不写进 DeliveryEta 财务缓存，展示仍只用 dish。 */
    val mealPortions: List<MealPortion> = emptyList()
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
    /** 推荐/广告商户卡片的元信息：月售、起送、人均、榜单等只属于推荐流，绝非订单店铺或菜品。 */
    private val PROMO_NOISE = listOf(
        "月售", "起送", "人均", "好评", "销量", "已售", "折起", "领券", "满减", "到手价",
        "热销", "排行", "推荐", "营业", "分钟", "配送¥", "配送￥", "附近", "榜单"
    )
    /** 订单详情页「更多推荐」之后全是平台广告商户，解析店名/菜品必须在此截断。 */
    private val RECOMMEND_START = listOf(
        "更多推荐", "猜你喜欢", "为你推荐", "商家推荐", "附近商家", "周边推荐", "看了又看",
        "推荐商家", "精选好店", "人气推荐", "附近热卖", "更多商家", "相关店铺", "超值推荐"
    )
    /** 美团等平台订单页里真实店名紧跟在「商品费用」标题之后（树/ OCR 同版式），不要求带（分店）。 */
    private val GOODS_ANCHORS = listOf("商品费用", "商品清单", "商品明细", "订单商品", "商品列表", "商品信息")
    private val SHOP_UI_NOISE = listOf(
        "收藏", "更多", "分享", "进店", "展开", "收起", "点击收起", "评价", "复购", "再来一单",
        "申请售后", "联系商家", "订单已完成", "费用明细", "商品费用", "月售", "人均", "按钮"
    )
    /** 菜品区遇到这些费用/优惠行即结束，后面的打包费/红包/合计/推荐均不是菜品。 */
    private val ITEM_END = listOf(
        "打包费", "餐盒费", "包装费", "用户配送费", "配送费", "运费", "放心吃", "商家赠送",
        "已用", "红包", "优惠", "满减", "立减", "合计", "实付", "费用明细", "更多推荐"
    )
    private val PRICE_TOKEN_RX = Regex("""[¥￥]\s*([0-9]+(?:\.[0-9]+)?)""")
    private val BARE_PRICE = Regex("""^[¥￥]$""")

    /** 判断既有 merchant 是否被 OCR 噪声污染；仅用于同单 2 分钟内由可信树结果纠正。 */
    fun isOcrNoiseMerchant(merchant: String): Boolean {
        val parts = merchant.split(" · ")
        return AutoBookMerchantQuality.isUiOrFeeNoise(merchant) ||
            parts.any { s -> s.isNotBlank() && !s.first().isLetterOrDigit() } ||
            NON_ORDER_LEXICON.any { merchant.contains(it) } ||
            PROMO_NOISE.any { k -> parts.any { it.contains(k) } }
    }

    /** 已落库的 ETA 是否被推荐流/复制店名污染：启动恢复或合并时一律丢弃，绝不继续展示或继承。 */
    fun isPollutedEta(eta: DeliveryEta): Boolean =
        (eta.shop.isNotBlank() && isOcrNoiseMerchant(eta.shop)) ||
            (eta.dish.isNotBlank() && (isOcrNoiseMerchant(eta.dish) || eta.dish.trim() == eta.shop.trim()))
    private val ORDER_STATE = listOf(
        "骑手正在送货", "骑手配送中", "骑手正赶往商家", "备餐", "收餐", "取餐中", "配送地址", "联系骑手", "申请退款",
        "骑手已接单", "已送达"
    )
    private val SHOP_RX = Regex("""^[^\s¥￥0-9]{2,22}(?:（[^）]{2,14}店）|\([^)]{2,14}店\))$""")
    private val SHOP_FALLBACK = Regex("""([^\s¥￥0-9]{2,20}[（(][^）)]{2,14}店[）)])""")
    private val DISH_BAD = listOf("¥", "￥", "赞", "好评", "已拼", "热销", "到手价", "自取价", "评价", "配送费", "销量", "领取", "免拼", "自取",
        "骑手", "赶往", "配送", "联系", "退款", "送达", "预计", "备注", "地址", "更多", "查看", "实付", "分钟", "订单",
        "月售", "起送", "人均", "收藏", "推荐", "营业", "折起", "领券", "满减", "附近", "门店")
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
        pkg: String = MEITUAN_PKG,
        ownUiLines: Collection<String> = emptyList()
    ): DeliveryEta? {
        // 旧版浮层整帧含旧标记时保持原拒绝语义；新版正式/测试浮层由共享纯过滤器逐行剔除，真实订单同帧仍可解析。
        val rawJoined = lines.joinToString(" | ") { it.trim().replace(Regex("""\s+"""), " ") }
        if (rawJoined.contains("预计送达·还剩") || rawJoined.contains("店铺:") || rawJoined.contains("菜品:")) return null
        val clean = AutoBookOwnUiFilter.withoutOwnIslandUi(lines, ownUiLines)
            .map { it.trim().replace(Regex("""\s+"""), " ") }.filter { it.isNotEmpty() }
        if (clean.isEmpty()) return null
        val joined = clean.joinToString(" | ")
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
        var mealPortions: List<MealPortion> = emptyList()
        if (isJd) {
            val found = extractJdShopDish(clean, bodyStart)
            shop = found.first
            dish = found.second
            mealPortions = found.third
        } else {
            // 订单区止于「实付/合计」或「更多推荐」；推荐流里全是带（分店）+月售的广告商户，必须截断。
            val actualIdx = firstAtOrAfter(clean, bodyStart) { it == "实付" || it.startsWith("实付 ") || it.startsWith("实付¥") || it == "合计" || it.startsWith("合计 ") || it.startsWith("合计¥") }
            val recIdx = firstAtOrAfter(clean, bodyStart) { l -> RECOMMEND_START.any { l.contains(it) } }
            val end = minOf(actualIdx, recIdx, bodyStart + 120, clean.size)
            val window = clean.subList(bodyStart, end.coerceAtLeast(bodyStart))
            val windowText = window.joinToString(" | ")
            // 真实订单页：店名紧跟「商品费用」标题，通常没有（分店）后缀（如「做不好渔粉就回成都」）。
            val anchored = shopAfterGoodsAnchor(window)
            if (anchored != null) {
                shop = anchored.second
                dish = parsePaidItems(window, anchored.first + 1, shop)
                if (dish.isEmpty()) {
                    dish = window.subList((anchored.first + 1).coerceAtMost(window.size), window.size)
                        .firstOrNull { isLegacyDish(it, shop) }?.let(::tidyOrderText).orEmpty()
                }
            } else {
                // 旧版式兼容：无「商品费用」锚点时，仅认带括号分店的商户行（仍受推荐区截断保护）。
                for (i in window.indices) {
                    val line = window[i]
                    if (SHOP_RX.matches(line) || SHOP_FALLBACK.containsMatchIn(line)) {
                        val cand = tidyOrderText(if (SHOP_RX.matches(line)) line else SHOP_FALLBACK.find(line)!!.groupValues[1])
                        if (!isMerchantCandidate(cand)) continue
                        shop = cand
                        // 店名后常夹配送状态/按钮（「骑手正赶往商家」「联系骑手」），继续向后找首个真实菜品行。
                        dish = window.subList((i + 1).coerceAtMost(window.size), window.size)
                            .firstOrNull { isLegacyDish(it, shop) }?.let(::tidyOrderText).orEmpty()
                        break
                    }
                }
            }
            rider = RIDER_RX.find(windowText)?.let { "骑手距你 ${it.groupValues[1]}m · ${it.groupValues[2]}分钟" }.orEmpty()
        }
        if (etaAtMs <= 0L && shop.isEmpty() && dish.isEmpty()) return null
        return DeliveryEta(pkg, shop, dish, etaText, etaAtMs, rider, now, mealPortions)
    }

    /** 下滑后只读到店名/菜品时，与仍在有效期内的已保存送达信息合并；已读到的字段优先，缺失才回填。 */
    fun mergePartial(saved: DeliveryEta?, pkg: String, partial: DeliveryEta, now: Long): DeliveryEta {
        val usable = saved != null && !isPollutedEta(saved)
        if (partial.etaAtMs > 0L) {
            // OCR 噪声过滤后本屏可能只剩送达时间：保留同单已确认的店名/菜品，不让灵动岛丢信息。
            // 但预计送达时间变化=新订单/新页面，绝不继承上一单的店名菜品，否则旧单信息会一直挂在岛上。
            if (!usable || saved == null || saved.pkg != pkg || saved.etaAtMs != partial.etaAtMs || !isVisible(saved, now)) return partial
            return saved.copy(
                shop = partial.shop.ifBlank { saved.shop },
                dish = partial.dish.ifBlank { saved.dish },
                etaAtMs = partial.etaAtMs,
                etaText = partial.etaText,
                riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
                capturedAtMs = now,
                mealPortions = mergePortions(saved.mealPortions, partial.mealPortions)
            )
        }
        if (!usable || saved == null || saved.pkg != pkg || saved.etaAtMs <= 0L || !isVisible(saved, now)) return partial
        return saved.copy(
            shop = partial.shop.ifBlank { saved.shop },
            dish = partial.dish.ifBlank { saved.dish },
            riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
            capturedAtMs = now,
            mealPortions = mergePortions(saved.mealPortions, partial.mealPortions)
        )
    }

    /** 同单多帧只补缺字段，已识别的数量/规格/克重不被后续较弱的 OCR 帧清空。 */
    private fun mergePortions(saved: List<MealPortion>, fresh: List<MealPortion>): List<MealPortion> {
        if (saved.isEmpty()) return fresh
        if (fresh.isEmpty()) return saved
        val merged = LinkedHashMap<String, MealPortion>()
        for (p in saved) merged[p.name] = p
        for (p in fresh) {
            val old = merged[p.name]
            merged[p.name] = if (old == null) p else old.copy(
                quantity = p.quantity ?: old.quantity,
                specText = p.specText.ifBlank { old.specText },
                pieces = p.pieces ?: old.pieces,
                unitWeightG = p.unitWeightG ?: old.unitWeightG,
                totalWeightG = p.totalWeightG ?: old.totalWeightG
            )
        }
        return merged.values.toList()
    }

    private fun firstAtOrAfter(lines: List<String>, from: Int, pred: (String) -> Boolean): Int {
        for (i in from.coerceAtLeast(0) until lines.size) if (pred(lines[i])) return i
        return lines.size
    }

    private fun tidyOrderText(raw: String): String {
        var s = raw.trim().replace(Regex("""\s*[>›»→]+\s*$"""), "").trim()
        s = s.trimStart('|', '｜', ' ')
        return s.trimEnd { c -> !c.isLetterOrDigit() && c !in "）)】」』.…" }
    }

    /** 店名合法性：含中文、无金额/推荐元信息/按钮/状态文案，且不是页面噪声。 */
    private fun isMerchantCandidate(s: String): Boolean {
        if (s.length !in 2..32) return false
        if (!s.first().isLetterOrDigit() || s.any { it == '¥' || it == '￥' }) return false
        if (s.count { it in '\u4e00'..'\u9fff' } < 2) return false
        if (s.any { it.isDigit() } && !s.any { it in '\u4e00'..'\u9fff' }) return false
        if (PROMO_NOISE.any { s.contains(it) } || NON_ORDER_LEXICON.any { s.contains(it) }) return false
        if (SHOP_UI_NOISE.any { s.contains(it) }) return false
        if (listOf("订单", "骑手", "配送", "送达", "预计", "申请", "联系", "退款", "合计", "红包", "优惠", "商家", "商户").any { s.contains(it) }) return false
        return true
    }

    /** 在「商品费用」标题之后取真实店名：下一行即店名（可夹「收藏」按钮等 UI 噪声，向后最多找 4 行）。 */
    private fun shopAfterGoodsAnchor(window: List<String>): Pair<Int, String>? {
        for (i in window.indices) {
            val line = window[i]
            val key = GOODS_ANCHORS.firstOrNull { line == it || line.startsWith(it) } ?: continue
            val rest = tidyOrderText(line.substring(key.length).trimStart(':', '：', ' ', '|'))
            if (rest.isNotEmpty() && isMerchantCandidate(rest)) return i to rest
            for (j in i + 1..minOf(i + 4, window.size - 1)) {
                val cand = tidyOrderText(window[j])
                if (isMerchantCandidate(cand)) return j to cand
            }
        }
        return null
    }

    private fun isLegacyDish(raw: String, shop: String): Boolean {
        val c = raw.trim()
        if (c == shop || c.length !in 4..70) return false
        if (DISH_BAD.any { c.contains(it) } || PROMO_NOISE.any { c.contains(it) } || SHOP_UI_NOISE.any { c.contains(it) }) return false
        if (!AutoBookMerchantQuality.isPlausibleDishName(c)) return false
        return true
    }

    /** 已实付菜品名：2~48 字、含中文、非规格（1人份/默认…）、非数量/金额/推荐元信息，且不与店名重复。 */
    private fun isPaidItemName(s: String, shop: String): Boolean {
        if (s.length !in 2..48 || s == shop) return false
        if (!s.first().isLetterOrDigit() || s.first().isDigit()) return false
        if (s.any { it == '¥' || it == '￥' || it.isDigit() || it == '×' || it == 'x' || it == 'X' || it == '+' }) return false
        if (s.none { it in '\u4e00'..'\u9fff' }) return false
        if (DISH_BAD.any { s.contains(it) } || PROMO_NOISE.any { s.contains(it) } || NON_ORDER_LEXICON.any { s.contains(it) }) return false
        if (SHOP_UI_NOISE.any { s == it || s.contains(it) }) return false
        if (s.contains("默认") || s.contains("加料")) return false
        if (AutoBookOcrPost.isPromoSlogan(s)) return false
        if (!AutoBookMerchantQuality.isPlausibleDishName(s)) return false
        return true
    }

    private fun itemNameBefore(window: List<String>, from: Int, before: Int, shop: String): String {
        for (j in before - 1 downTo from.coerceAtLeast(0)) {
            val c = tidyOrderText(window[j])
            if (isPaidItemName(c, shop)) return c
        }
        return ""
    }

    /**
     * 按「菜品名 + 实付价格」成对提取已付费菜品：
     * 树结构常是 菜名 / ¥ / 28.38 / 规格，OCR 常并成「菜名 ¥28.38」；¥0 的赠送/加料不计入「吃了什么」。
     */
    private fun parsePaidItems(window: List<String>, start: Int, shop: String): String {
        val out = ArrayList<String>()
        var cursor = start
        var i = start
        while (i < window.size) {
            val raw = window[i].trim()
            if (raw.isEmpty()) { i++; continue }
            if (ITEM_END.any { raw.startsWith(it) } || RECOMMEND_START.any { raw.contains(it) }) break
            val inline = PRICE_TOKEN_RX.find(raw)
            if (inline != null) {
                val amount = inline.groupValues[1].toDoubleOrNull() ?: 0.0
                val before = tidyOrderText(raw.substring(0, inline.range.first))
                var name = if (isPaidItemName(before, shop)) before else ""
                if (name.isEmpty()) name = itemNameBefore(window, cursor, i, shop)
                if (amount > 0.0 && name.isNotEmpty() && name !in out) out.add(name)
                cursor = i + 1
                i++
                continue
            }
            if (BARE_PRICE.matches(raw)) {
                val next = window.getOrNull(i + 1)?.trim()?.replace(",", "")?.trim('¥', '￥', ' ') ?: ""
                val amount = next.toDoubleOrNull()
                if (amount != null) {
                    val name = itemNameBefore(window, cursor, i, shop)
                    if (amount > 0.0 && name.isNotEmpty() && name !in out) out.add(name)
                    cursor = i + 2
                    i += 2
                    continue
                }
            }
            i++
        }
        return out.take(3).joinToString("、")
    }

    /**
     * 京东订单详情页（Taro 自绘 OCR 文本）提取店名与菜品：
     * 店名行后通常紧跟「进店 >」；菜品在「商品总价/合计」之前，以无金额、无数量行或「菜名 + 到手¥…」出现。
     */
    private fun extractJdShopDish(clean: List<String>, from: Int): Triple<String, String, List<MealPortion>> {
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
            val idx = tail.indexOfFirst { raw ->
                // 括号里的（xx店）会被 normalizeShop 剥掉，须用原文判断是否门店行。
                val s = normalizeShop(raw)
                !s.contains("进店") && isJdShopName(s) && (raw.contains("店") || s.contains("店"))
            }
            if (idx >= 0) {
                shop = normalizeShop(tail[idx])
                shopIdx = idx
            }
        }
        // 没定位到店名说明当前屏不在菜品区（例如只露出页尾金额/状态），不猜菜品，避免把状态文案当菜名。
        if (shopIdx < 0) return Triple("", "", emptyList())
        val stop = tail.indexOfFirst {
            it.contains("商品总价") || it == "合计" || it.startsWith("合计") || it.startsWith("实付")
        }.let { if (it >= 0) it else tail.size }
        val dishStart = shopIdx + 1
        val portions = parseJdMealPortions(tail, dishStart, stop)
        if (portions.isNotEmpty()) {
            // 展示仍只取干净规范菜名；完整份量另由 health 本机存储保存，绝不拼进 dish/灵动岛。
            return Triple(shop, portions.map { it.name }.distinct().take(3).joinToString("、"), portions)
        }
        // 兼容旧版式：价格行 OCR 漏读时仍保留原有菜名展示能力，但不伪造结构化份量。
        val dishes = ArrayList<String>()
        for (i in dishStart until stop) {
            val raw = tidy(tail[i])
            if (raw.isEmpty()) continue
            if (raw.any { it.isDigit() } || raw.contains("¥") || raw.contains("￥")) {
                // OCR 可能把「菜名」与右侧「到手¥示例价」并成一行：只取价格前的菜名部分。
                val cut = raw.indexOf("到手").takeIf { it > 0 } ?: raw.indexOf('¥').takeIf { it > 0 } ?: -1
                if (cut > 0) {
                    val head = normalizeJdDish(raw.substring(0, cut))
                    if (isJdDishName(head)) dishes.add(head)
                }
                continue
            }
            val name = normalizeJdDish(raw)
            if (isJdDishName(name)) dishes.add(name)
        }
        return Triple(shop, dishes.distinct().take(3).joinToString("、"), emptyList())
    }

    private val JD_QTY_RX = Regex("""数量\s*[×xX*]\s*(\d{1,3})""")
    private val JD_ALT_QTY_RX = Regex("""(?:^|\s)[×xX*]\s*(\d{1,3})(?:\s|$)""")
    private val JD_PIECE_RX = Regex("""(\d{1,3})\s*(?:个|只|枚|颗|粒)""")
    private val JD_GRAM_RX = Regex("""(\d+(?:\.\d+)?)\s*(?:克|[gG](?![a-zA-Z]))""")
    private val JD_PORTION_UNIT_RX = Regex("""\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|克|千克|[kK][gG]|[gG]|毫升|[mM][lL])""")
    private val JD_SIZE_PREFIX_RX = Regex("""^(?:超大份|特大份|大份|中份|小份|标准份|常规份|加量份|大碗|中碗|小碗)(?:[（(].*)?$""")
    private val JD_SPEC_PARENS_RX = Regex("""[（(]([^（）()]{1,24})[）)]""")
    private val JD_COUNTABLE_SUFFIXES = listOf(
        "蛋", "小笼包", "包子", "包", "饺子", "饺", "馄饨", "烧麦", "烧卖", "丸", "饼", "汉堡", "堡",
        "卷", "串", "粽", "汤圆", "元宵", "鸡翅", "翅", "鸡腿", "挞"
    )
    /** 用户校准：醋/麻油/蘸料等调味即便作为独立付费行出现，也不计入主菜品或营养份量。 */
    private val JD_CONDIMENT_ONLY = setOf(
        "醋", "陈醋", "香醋", "米醋", "白醋", "麻油", "香油", "芝麻油", "蘸料", "蘸酱",
        "调味料", "调味汁", "酱油", "生抽", "老抽", "辣椒油", "辣油", "芥末", "蒜泥"
    )

    /** 京东菜品块锚点：到手价行，或「菜名 ¥价」合并行；原价/规格数字行不是新菜品。 */
    private fun isJdItemAnchor(raw: String): Boolean {
        if (raw.isEmpty() || raw.none { it.isDigit() }) return false
        if (raw.contains("到手")) return true
        val price = PRICE_TOKEN_RX.find(raw) ?: return false
        val before = tidy(raw.substring(0, price.range.first))
        return before.isNotEmpty() && isJdDishName(normalizeJdDish(before))
    }

    private fun jdInlineName(raw: String): String {
        val cut = raw.indexOf("到手").takeIf { it > 0 }
            ?: PRICE_TOKEN_RX.find(raw)?.range?.first?.takeIf { it > 0 } ?: return ""
        val head = raw.substring(0, cut).trim()
        return if (isJdDishName(normalizeJdDish(head))) head else ""
    }

    private fun jdSpecTokensFromName(rawName: String): List<String> =
        JD_SPEC_PARENS_RX.findAll(rawName).mapNotNull { m ->
            val inner = m.groupValues[1].trim()
            if (JD_PORTION_UNIT_RX.containsMatchIn(inner) || JD_SIZE_PREFIX_RX.matches(inner)) inner else null
        }.toList()

    private fun jdSpecTokensFromDetails(details: List<String>): List<String> = details.mapNotNull { raw ->
        val s = tidy(raw)
        if (s.isEmpty() || s.length > 40 || s.contains('¥') || s.contains('￥') || s.contains("到手")) return@mapNotNull null
        if (JD_QTY_RX.containsMatchIn(s) || JD_ALT_QTY_RX.containsMatchIn(s)) return@mapNotNull null
        if (JD_PORTION_UNIT_RX.containsMatchIn(s) || JD_SIZE_PREFIX_RX.matches(s)) s else null
    }

    /**
     * 从京东已付费菜品块抽取结构化份量（不改变展示用 dish）。
     * 真机校准例：五香茶叶蛋 数量×2、30克（60克）→ 2个/每份30克/共60克；
     * 前腿肉鲜肉小笼包（6个）数量×1、200克 → 规范名「前腿肉小笼包」、6个/200克。
     */
    private fun parseJdMealPortions(tail: List<String>, start: Int, stop: Int): List<MealPortion> {
        if (start < 0 || start >= stop || stop > tail.size) return emptyList()
        // 滑位/字号变化会让 ML Kit 把价格前缀「到手」读成「剁手/剃手」；先归一再找菜名锚点，不能把误读标签当菜。
        val region = (start until stop).map { tidy(normalizeJdPriceLabel(tail[it])) }
        val anchors = region.indices.filter { isJdItemAnchor(region[it]) }
        if (anchors.isEmpty()) return emptyList()
        data class Picked(val anchor: Int, val rawName: String, val nameIdx: Int)
        val picked = ArrayList<Picked>()
        val usedNameLines = HashSet<Int>()
        for ((pos, anchor) in anchors.withIndex()) {
            val prev = if (pos > 0) anchors[pos - 1] else -1
            val next = if (pos + 1 < anchors.size) anchors[pos + 1] else region.size
            var rawName = jdInlineName(region[anchor])
            var nameIdx = -1
            if (rawName.isEmpty()) {
                for (j in anchor - 1 downTo maxOf(prev + 1, 0)) {
                    if (j in usedNameLines) continue
                    val raw = region[j]
                    if (raw.isNotEmpty() && isJdDishName(normalizeJdDish(raw))) { rawName = raw; nameIdx = j; break }
                }
            }
            if (rawName.isEmpty()) {
                for (j in anchor + 1 until next) {
                    if (j in usedNameLines) continue
                    val raw = region[j]
                    if (raw.isNotEmpty() && isJdDishName(normalizeJdDish(raw))) { rawName = raw; nameIdx = j; break }
                }
            }
            if (rawName.isNotEmpty()) {
                if (nameIdx >= 0) usedNameLines.add(nameIdx)
                picked.add(Picked(anchor, rawName, nameIdx))
            }
        }
        val out = ArrayList<MealPortion>()
        for ((pos, p) in picked.withIndex()) {
            val name = normalizeJdDish(p.rawName)
            if (!isJdDishName(name)) continue
            val next = if (pos + 1 < picked.size) picked[pos + 1].anchor else region.size
            val details = (p.anchor + 1 until next).filter { it !in usedNameLines }.map { region[it] }
            val joinedDetails = details.joinToString(" ")
            val qty = (JD_QTY_RX.find(joinedDetails) ?: JD_ALT_QTY_RX.find(joinedDetails)
                ?: JD_QTY_RX.find(p.rawName))?.groupValues?.get(1)?.toIntOrNull()?.takeIf { it > 0 }
            val specs = (jdSpecTokensFromName(p.rawName) + jdSpecTokensFromDetails(details)).distinct()
            val specText = specs.joinToString(" / ")
            val explicitPieces = JD_PIECE_RX.find(p.rawName)?.groupValues?.get(1)?.toIntOrNull()
                ?: JD_PIECE_RX.find(specText)?.groupValues?.get(1)?.toIntOrNull()
            val pieces = when {
                explicitPieces != null && explicitPieces > 0 -> explicitPieces * (qty ?: 1)
                qty != null && JD_COUNTABLE_SUFFIXES.any { name.endsWith(it) } -> qty
                else -> null
            }
            val grams = JD_GRAM_RX.findAll(specText).mapNotNull { it.groupValues[1].toDoubleOrNull()?.takeIf { g -> g > 0.0 } }.toList()
            val unitG = grams.firstOrNull()
            val totalG = when {
                grams.isEmpty() -> null
                grams.size >= 2 -> grams.last()
                else -> unitG?.times((qty ?: 1).toDouble())
            }
            out.add(MealPortion(name, qty, specText, pieces, unitG, totalG))
        }
        return out.distinctBy { it.name }
    }

    /** 去掉 OCR 在行首/行尾读出的边框、标签竖线等噪声，并统一店名中「·」两侧空格。 */
    private fun tidy(s: String): String =
        s.trim().trim('|', ']', '[', 'く', '<', '>', '›', '»', '→', '·', ' ', '\u3000').trim()

    private fun normalizeShop(raw: String): String {
        var s = tidy(raw).replace('｜', '|')
        s = s.replace(Regex("""^外卖\s*"""), "").trim('|', ' ', '\u3000')
        // 真机：黄色「外卖」角标 OCR 偶发读成单个拉丁字母（e/a，大小写不定）或「外到」并与中文店名粘连。
        // 只剥标签噪声前缀；多字母英文品牌名不命中。去掉标签后可能还残留分隔竖线，一并清掉。
        s = s.replace(JD_SHOP_BADGE_NOISE_PREFIX, "").trim('|', ' ', '\u3000')
        // OCR 偶发把店名左侧的「外卖」小标签并成首字（如读成「到」），去掉后再保留完整店名。
        if (s.length >= 5 && s.startsWith("到") && s.contains("店")) s = s.substring(1).trim()
        // 店铺名后括号内的门店地址/分店信息对记账无意义，一律剥离。
        s = s.replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()
        s = s.replace(Regex("""\s*·\s*"""), "·").trim('|', '｜', ' ', '\u3000')
        return repairJdOcrMeatGlyphs(s)
    }

    /** 京东黄色「外卖」小角标像素化后的高发误读：单个 a/A/e/E，或把「外卖」并成「外到」。 */
    private val JD_SHOP_BADGE_NOISE_PREFIX = Regex("""^(?:[aAeE](?=[\u4e00-\u9fff]{3,})|外到)""")

    /**
     * 暗色订单页细笔画「肉」易被 ML Kit 读成「内/內」，甚至重复读出一个字。
     * 只在后续接面食/牛肉菜品词时归一，例如「牛内拉面」「牛肉内拉面」「牛內面」→「牛肉拉面/牛肉面」。
     */
    private fun repairJdOcrMeatGlyphs(raw: String): String {
        val normalized = raw.replace('內', '内')
        // 暗色细笔画「肉」可误作「内」不仅发生在牛肉：羊/猪/鸡/鸭/鹅搭配面食、饭、汤、店名时同样归一。
        // 保留真实含「肉」写法；仅在后面 0..6 字出现菜品/餐饮/门店语境时纠正，避免误改普通词。
        val meatContext = Regex("""[牛羊猪鸡鸭鹅][肉内]+(?=.{0,6}(?:拉面|烩面|炒面|拌面|焖面|面馆|面|粉|米线|汤|饭|锅|煲|饼|包|丸|腩|腱|馆|店))""")
        return meatContext.replace(normalized) { m -> m.value.first() + "肉" }
    }

    /** 只归一价格标签的确定性 OCR 形变；「到手」是金额前缀，绝不能成为菜名。 */
    private fun normalizeJdPriceLabel(raw: String): String =
        raw.replace("剁手", "到手").replace("剃手", "到手")

    /** 京东菜品行的通用清洗：去价格、去 OCR 误读的方括号/尖括号，去掉尾部「汤面分离」等包装规格。 */
    private fun normalizeJdDish(raw: String): String {
        var s = tidy(normalizeJdPriceLabel(raw))
        val price = listOf(s.indexOf("到手"), s.indexOf('¥'), s.indexOf('￥')).filter { it > 0 }.minOrNull()
        if (price != null) s = s.substring(0, price)
        // 若 OCR 把菜名括在里面（[菜名<]规格），只取闭括号前的核心，后面的包装/规格文案一律不作数，
        // 即使尾部「汤面分离」被识别错字也不会让整行超长而被丢弃。
        val closing = s.indexOfFirst { it in "]】］〕」』>〉》" }
        if (closing > 0) s = s.substring(0, closing)
        // 名称里的（6个）是份量规格，不是菜名：先整段去掉（含内容），不能只删括号留下「6个」。
        s = s.replace(Regex("""[（(][^（）()]{0,24}(?:\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|克|[gG])|[大中小]份|标准份|常规份|加量份)[^（）()]{0,24}[）)]"""), "")
        s = s.replace(Regex("""[\[\]<>〈〉《》【】く〔〕「」『』()（）]"""), "").replace(Regex("""\s+"""), "").trim()
        for (suffix in listOf("汤面分离", "汤粉分离", "面汤分离", "粉汤分离", "汤面分装", "汤粉分装", "汤粉不分离", "粉面分离")) {
            if (s.length > suffix.length && s.endsWith(suffix)) {
                s = s.dropLast(suffix.length).trim()
                break
            }
        }
        // 「前腿肉鲜肉小笼包」中紧接肉类的「鲜肉」是冗余修饰；展示/营养统一规范名「前腿肉小笼包」。
        return repairJdOcrMeatGlyphs(tidy(s)).replace("肉鲜肉", "肉")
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
        if (s in JD_CONDIMENT_ONLY || s.removeSuffix("包").trim() in JD_CONDIMENT_ONLY) return false
        // 「大份/小份/标准份」是规格不是菜品，避免首行菜名被过滤后拿规格行顶替。
        if (s.endsWith("份") && s.length <= 4) return false
        if (JD_DISH_NOISE.any { s.contains(it) } || NON_ORDER_LEXICON.any { s.contains(it) }) return false
        // 费用/规格/支付控件文案（如「应付总额」）或 OCR 变形的「去使用」不是菜品。
        if (!AutoBookMerchantQuality.isPlausibleDishName(s)) return false
        // 商品宣传图上的味觉口号（「得香」「鲜香…」）不是菜品名。
        if (AutoBookOcrPost.isPromoSlogan(s)) return false
        if (s.any { it.isDigit() || it == '×' || it == 'x' || it == 'X' }) return false
        return true
    }

    /** 胶囊是否仍在展示有效期：到点后再保留 10 分钟。 */
    fun isVisible(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =
        eta.etaAtMs > 0L && now <= eta.etaAtMs + AFTER_ETA_KEEP_MS
}
