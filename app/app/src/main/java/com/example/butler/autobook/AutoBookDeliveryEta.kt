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
/** 外卖 App 页面可观测的订单阶段；时钟到点只表示预计时间到，不等于已送达。 */
enum class DeliveryPhase { SCHEDULED, DELIVERED, COMPLETED, CANCELED }

data class DeliveryEta(
    val pkg: String,
    val shop: String,
    val dish: String,
    val etaText: String,
    val etaAtMs: Long,
    val riderInfo: String = "",
    val capturedAtMs: Long = 0L,
    /** 仅本次识别在内存中透传给营养记录；不写进 DeliveryEta 财务缓存，展示仍只用 dish。 */
    val mealPortions: List<MealPortion> = emptyList(),
    /** 前台页面明确显示的终态；默认仍为预计中。 */
    val phase: DeliveryPhase = DeliveryPhase.SCHEDULED,
    /** 页面显示的终态短文案（如已送达/订单已完成）；仅展示，不参与费用或营养。 */
    val phaseText: String = "",
    /** 同一订单的稳定会话键；同单修正 ETA 不变，真正新订单才换键。空值兼容旧测试按pkg+eta。 */
    val orderKey: String = "",
    /** 页面可见的订单号（如 App 展示）；仅本机用于同单/历史完成页辨别，从不展示、不进财务或云端。空=本屏未读到。 */
    val orderNo: String = ""
)

object AutoBookDeliveryEta {
    const val MEITUAN_PKG = "com.sankuai.meituan.takeoutnew"
    const val JD_PKG = "com.jingdong.app.mall"
    const val ELE_PKG = "me.ele"
    private const val JD_TAKEOUT_PKG = "com.jd.jdtakeout"
    /** 到点后胶囊继续保留的时长：用户选定 10 分钟（只管显示，不在这里把同单跟踪身份判死）。 */
    const val AFTER_ETA_KEEP_MS = 10 * 60_000L
    /** 原预计时刻过后仍可接住前台App修正ETA/终态的有限跟踪窗；只为前台迟到更新兜底，不是后台实时承诺。 */
    const val ORDER_TRACKING_KEEP_MS = 2 * 60 * 60_000L

    private val ETA_CLOCK = Regex("""预计\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*送达""")
    /** 京东自绘页 OCR：大号时间与「预计送达」可能在同行或相邻两行，如「今天 HH:mm 预计送达」。 */
    private val ETA_CLOCK_BEFORE = Regex("""(?:今天|明天|明日)?\s*(\d{1,2})\s*[:：]\s*(\d{2})\s*预计\s*送达""")
    private val ETA_AFTER_LABEL = Regex("""预计送达(?:时间)?\s*[:：]?\s*(?:今天|明天|明日)?\s*(\d{1,2})\s*[:：]\s*(\d{2})""")
    private val ETA_MINUTES = Regex("""(?:约|预计)\s*(\d{1,3})\s*分钟(?:后)?(?:送达|到)""")
    private val JD_ANCHORS = listOf("商品总价", "打包费", "运费", "进店", "到手", "备注信息", "合计")
    /** 外卖自选餐标题的明确计数语法（如3荤10素/三荤十素）；普通实物商品几乎不会出现，用来补强无打包费已完成单的状态证据。 */
    private val JD_SELF_SELECT_EVIDENCE = Regex("""(?:[0-9]{1,2}|[一二两三四五六七八九十]{1,3})\s*荤\s*(?:[0-9]{1,2}|[一二两三四五六七八九十]{1,3})\s*素""")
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
    private data class TerminalHit(val phase: DeliveryPhase, val text: String)
    // 只认同义订单标识标签；不混入「交易单号」等可能是支付流水号的另一套编号，避免同一单跨帧拿不同号而误拒终态。
    private val ORDER_REF_RX = Regex("""(?:订单号|订单编号)[:：\s]*([A-Za-z0-9]{6,40})""")
    private val ORDER_REF_LABEL = Regex("""^(?:订单号|订单编号)[:：\s]*$""")
    private val ORDER_REF_VALUE = Regex("""^[A-Za-z0-9]{6,40}$""")

    /** 只取页面明示标签后的订单编号；无标签/被截断/只有数字片段时不猜。OCR 同行或下一行两种形态。 */
    private fun detectOrderRef(clean: List<String>): String {
        for (i in clean.indices) {
            val line = clean[i].trim()
            val spaced = line.replace(" ", "")
            val hit = ORDER_REF_RX.find(spaced) ?: ORDER_REF_RX.find(line)
            if (hit != null) return hit.groupValues[1].uppercase(Locale.ROOT)
            if (ORDER_REF_LABEL.matches(line) && i + 1 < clean.size) {
                val next = clean[i + 1].trim()
                if (ORDER_REF_VALUE.matches(next)) return next.uppercase(Locale.ROOT)
            }
        }
        return ""
    }

    /** 只认订单当前状态里的明确终态词；预计送达、准时送达、配送宣传不算完成。取消/关闭是另一类终态。 */
    private fun detectTerminal(clean: List<String>): TerminalHit? {
        val joined = clean.joinToString(" | ")
        for (label in listOf("订单已取消", "已取消订单", "订单取消成功", "订单已关闭", "订单已失效")) {
            if (joined.contains(label)) return TerminalHit(DeliveryPhase.CANCELED, "订单已取消")
        }
        for (label in listOf("订单已完成", "已完成配送", "配送已完成", "订单配送完成")) {
            if (joined.contains(label)) return TerminalHit(DeliveryPhase.COMPLETED, "订单已完成")
        }
        for (label in listOf("已送达", "订单已送达", "已签收", "订单已签收")) {
            if (joined.contains(label)) return TerminalHit(DeliveryPhase.DELIVERED, "已送达")
        }
        return null
    }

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
        val terminal = detectTerminal(clean)
        var etaIdx = -1
        var hit: EtaHit? = null
        for (i in clean.indices) {
            hit = matchEta(clean[i], clean.getOrNull(i + 1), now) ?: continue
            etaIdx = i
            break
        }
        // 京东同一 App 里还有商超/快递订单与首页「秒送外卖」入口：只认预计送达、打包费/餐盒或配送态，
        // 泛词「外卖」不能当订单态（首页入口和推荐商家页都有「外卖」「进店」，会把浏览店铺误当已下单）。
        val jdFoodBaseline = hit != null || joined.contains("打包费") || joined.contains("餐盒") ||
            joined.contains("餐具") || joined.contains("备餐") || joined.contains("取餐") ||
            joined.contains("配送费") || joined.contains("配送骑手") ||
            joined.contains("骑手已接单") || joined.contains("骑手正在送货") ||
            joined.contains("骑手配送中") || joined.contains("联系骑手")
        // 已完成外卖自选餐可能没有打包费/配送态行：除明确排除实物包裹/快递词外，普通费用结构还须同时出现
        // 「N荤M素」这种外卖菜单特有的计数标题。只认通用运费/支付有礼/到手会把无物流词的实物订单误认成外卖。
        // 词法命中只是候选资格；提取后再绑定为同店麻辣烫套餐，实物标题偶含数字组合也不得成为外卖单。
        val jdCompletedCombo = !listOf("包裹", "快递", "配送地址", "收货地址", "签收", "发货", "售后").any { joined.contains(it) } &&
            joined.contains("商品总价") && (joined.contains("运费") || joined.contains("支付有礼")) &&
            JD_SELF_SELECT_EVIDENCE.containsMatchIn(joined)
        val jdFood = jdFoodBaseline || jdCompletedCombo
        val stateOk = if (isJd) jdFood else (ORDER_STATE.any { joined.contains(it) } || terminal != null)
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
            // 仅靠已完成单词法证据进来的路径，必须确实解析成同店「品牌+麻辣烫+中文计数套餐」，否则不是外卖。
            if (!jdFoodBaseline && jdCompletedCombo && !(shop.endsWith("麻辣烫") && JD_MALATANG_COMBO.matches(dish))) return null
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
        return DeliveryEta(pkg, shop, dish, etaText, etaAtMs, rider, now, mealPortions,
            phase = terminal?.phase ?: DeliveryPhase.SCHEDULED, phaseText = terminal?.text.orEmpty(), orderNo = detectOrderRef(clean))
    }

    /**
     * 同单身份只从页面可核对字段推断：同包且至少共享一个非空店名/菜品，且两边都有的字段不冲突。
     * 无身份字段或店铺菜品都不同则保守当作新单/不明页面，绝不把旧明细、旧菜单或旧终态挂上去。
     */
    private fun conflictingOrderIdentity(saved: DeliveryEta, partial: DeliveryEta): Boolean {
        if (saved.pkg != partial.pkg) return true
        val ss = saved.shop.trim(); val ps = partial.shop.trim()
        val sd = saved.dish.trim(); val pd = partial.dish.trim()
        if (ss.isNotEmpty() && ps.isNotEmpty() && ss != ps) return true
        if (sd.isNotEmpty() && pd.isNotEmpty() && sd != pd) return true
        return saved.orderNo.isNotBlank() && partial.orderNo.isNotBlank() && !saved.orderNo.equals(partial.orderNo, true)
    }

    fun sameOrderContinuity(saved: DeliveryEta?, partial: DeliveryEta): Boolean {
        if (saved == null || conflictingOrderIdentity(saved, partial)) return false
        val ss = saved.shop.trim(); val ps = partial.shop.trim()
        val sd = saved.dish.trim(); val pd = partial.dish.trim()
        return (ss.isNotEmpty() && ss == ps) || (sd.isNotEmpty() && sd == pd)
    }

    /**
     * 终态比普通进度更严格：只要任一侧读到订单号，就要求双方都有且相等（单侧缺失宁可漏终态也不猜）；
     * 双方都没有订单号时才退到同时共享非空店名+菜品（仅一项相同不够）。
     * 已知残余：双方无订单号且店菜完全相同的历史完成页与当前单在纯OCR上不可区分，会按同单结束；有订单号即可可靠区分。
     */
    fun terminalIdentityMatches(saved: DeliveryEta, partial: DeliveryEta): Boolean {
        if (!sameOrderContinuity(saved, partial)) return false
        val so = saved.orderNo.trim(); val po = partial.orderNo.trim()
        if (so.isNotEmpty() || po.isNotEmpty()) return so.isNotEmpty() && po.isNotEmpty() && so.equals(po, true)
        val ss = saved.shop.trim(); val ps = partial.shop.trim()
        val sd = saved.dish.trim(); val pd = partial.dish.trim()
        return ss.isNotEmpty() && ss == ps && sd.isNotEmpty() && sd == pd
    }

    /** 下滑后只读到店名/菜品时，与仍在有效期内的已保存送达信息合并；已读到的字段优先，缺失才回填。 */
    fun mergePartial(saved: DeliveryEta?, pkg: String, partial: DeliveryEta, now: Long): DeliveryEta {
        val usable = saved != null && !isPollutedEta(saved)
        // 续接/收终态看有限跟踪窗，不看10分钟显示窗：原ETA已过10分钟但App随后延后送达或明确完成，仍是同单。
        val activeSaved = usable && saved != null && saved.pkg == pkg && isTracking(saved, now)
        // 前台明确终态只用于结束仍在跟踪的同一单；历史完成页/别的订单不充当新岛，不复用旧促销/页脚状态。
        if (partial.phase != DeliveryPhase.SCHEDULED) {
            if (!activeSaved || saved == null || !terminalIdentityMatches(saved, partial)) return partial
            return saved.copy(
                shop = partial.shop.ifBlank { saved.shop },
                dish = partial.dish.ifBlank { saved.dish },
                riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
                phase = partial.phase,
                phaseText = partial.phaseText,
                orderKey = saved.orderKey.ifBlank { "${saved.pkg}|${saved.etaAtMs}" },
                orderNo = saved.orderNo.ifBlank { partial.orderNo }
            )
        }
        if (partial.etaAtMs > 0L) {
            // OCR 噪声过滤后本屏可能只剩送达时间：保留同单已确认的店名/菜品，不让灵动岛丢信息。
            // 修正送达时间不等于换单：同店/同菜才沿用餐品明细并保留稳定会话键；有冲突或没有身份证据则当新单。
            if (!activeSaved || saved == null) return partial
            // 复审P1-6：身份冲突优先于同一ETA；同一分钟不同店/菜是新单，不能继承旧键/份量/在途识别。
            if (conflictingOrderIdentity(saved, partial)) return partial
            if (saved.etaAtMs == partial.etaAtMs || sameOrderContinuity(saved, partial)) return saved.copy(
                shop = partial.shop.ifBlank { saved.shop },
                dish = partial.dish.ifBlank { saved.dish },
                etaAtMs = partial.etaAtMs,
                etaText = partial.etaText,
                riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
                capturedAtMs = now,
                mealPortions = mergePortions(saved.mealPortions, partial.mealPortions),
                orderKey = saved.orderKey.ifBlank { "${saved.pkg}|${saved.etaAtMs}" },
                orderNo = saved.orderNo.ifBlank { partial.orderNo }
            )
            return partial
        }
        if (!activeSaved || saved == null || saved.etaAtMs <= 0L) return partial
        return saved.copy(
            shop = partial.shop.ifBlank { saved.shop },
            dish = partial.dish.ifBlank { saved.dish },
            riderInfo = partial.riderInfo.ifBlank { saved.riderInfo },
            capturedAtMs = now,
            mealPortions = mergePortions(saved.mealPortions, partial.mealPortions),
            orderKey = saved.orderKey.ifBlank { "${saved.pkg}|${saved.etaAtMs}" },
            orderNo = saved.orderNo.ifBlank { partial.orderNo }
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
            // OCR 按 top→left 排序，黄色角标/按钮的 top 常与店名差几像素，真实店名可能在锚点前一行或前两行；
            // 不能取第一个“合法”短串（会把角标误读「外录/外支」当店名）。只看锚点及上方候选，绝不吃进下方名次/菜品行。
            val candidates = LinkedHashMap<Int, String>()
            candidates[anchor] = same
            for (off in listOf(-1, -2)) {
                val idx = anchor + off
                if (idx in tail.indices) candidates[idx] = tail[idx]
            }
            var best: Pair<Int, String>? = null
            var bestScore = Int.MIN_VALUE
            for ((idx, raw) in candidates) {
                val cand = normalizeShop(raw)
                if (!isJdShopName(cand)) continue
                val han = cand.count { it in '\u4e00'..'\u9fff' }
                // 三字以下极短串可能是角标误读；真实短品牌仍可在无更长候选时保留。长度按汉字计，错字前缀不因多一个噪声字胜出。
                val score = han * 10 + (if (cand.contains("·")) 3 else 0) - kotlin.math.abs(idx - anchor)
                if (score > bestScore) {
                    bestScore = score
                    best = idx to cand
                }
            }
            if (best != null) {
                shopIdx = best.first
                shop = best.second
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
        // 店名可能在进店按钮上方两行（中间夹黄色角标误读）；菜品区始终从按钮锚点之后开始，不能把已跳过的角标碎片收成菜品。
        val dishStart = if (anchor >= 0) anchor + 1 else shopIdx + 1
        val portions = parseJdMealPortions(tail, dishStart, stop, shop)
        if (portions.isNotEmpty()) {
            // 展示仍只取干净规范菜名；完整份量另由 health 本机存储保存，绝不拼进 dish/灵动岛。
            return Triple(shop, portions.map { it.name }.distinct().take(3).joinToString("、"), portions)
        }
        // 兼容旧版式：价格行 OCR 漏读时仍保留原有菜名展示能力，但不伪造结构化份量。
        var firstDish = ""
        for (i in dishStart until stop) {
            val raw = normalizeJdPriceLabel(tail[i]).trim(' ', '\u3000', '|', '｜')
            if (raw.isEmpty()) continue
            val candidate = if (raw.any { it.isDigit() } || raw.contains("¥") || raw.contains("￥")) {
                // OCR 可能把「菜名」与右侧「到手¥示例价」并成一行：只取价格前的菜名部分。
                val cut = raw.indexOf("到手").takeIf { it > 0 } ?: raw.indexOf('¥').takeIf { it > 0 } ?: -1
                if (cut > 0) normalizeJdDish(raw.substring(0, cut), shop) else ""
            } else normalizeJdDish(raw, shop)
            if (candidate.isNotEmpty() && isJdDishName(candidate)) { firstDish = candidate; break }
        }
        // 无价格锚的旧版式：只认页面自上而下第一个合格菜名（标题在图片/宣传行之前），不逐个收集后续广告/推荐。
        // 多道菜但所有价格均漏读时只承诺首个真实菜名，少报优于把图片文案、下一单或推荐写入流水。
        return Triple(shop, firstDish, emptyList())
    }

    private val JD_QTY_RX = Regex("""数量\s*[×xX*]\s*(\d{1,3})""")
    private val JD_ALT_QTY_RX = Regex("""(?:^|\s)[×xX*]\s*(\d{1,3})(?:\s|$)""")
    private val JD_PIECE_RX = Regex("""(\d{1,3})\s*(?:个|只|枚|颗|粒|片|块|勺)""")
    private val JD_GRAM_RX = Regex("""(\d+(?:\.\d+)?)\s*(?:克|[gG](?![a-zA-Z]))""")
    private val JD_PORTION_UNIT_RX = Regex("""\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|片|块|勺|克|千克|[kK][gG]|[gG]|毫升|[mM][lL])""")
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
    private fun isJdItemAnchor(raw: String, shop: String = ""): Boolean {
        if (raw.isEmpty() || raw.none { it.isDigit() }) return false
        if (raw.contains("到手")) return true
        val price = PRICE_TOKEN_RX.find(raw) ?: return false
        val before = tidy(raw.substring(0, price.range.first))
        return before.isNotEmpty() && isJdDishName(normalizeJdDish(before, shop))
    }

    private fun jdInlineName(raw: String, shop: String = ""): String {
        val cut = raw.indexOf("到手").takeIf { it > 0 }
            ?: PRICE_TOKEN_RX.find(raw)?.range?.first?.takeIf { it > 0 } ?: return ""
        val head = raw.substring(0, cut).trim()
        return if (isJdDishName(normalizeJdDish(head, shop))) head else ""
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
    private fun parseJdMealPortions(tail: List<String>, start: Int, stop: Int, shop: String = ""): List<MealPortion> {
        if (start < 0 || start >= stop || stop > tail.size) return emptyList()
        // 滑位/字号变化会让 ML Kit 把价格前缀「到手」读成「剁手/剃手」；先归一再找菜名锚点，不能把误读标签当菜。
        // 只归一价格标签/空白边框，不提前用tidy剥掉首尾方括号；否则[菜名]大份丢失结构信息。
        val region = (start until stop).map { normalizeJdPriceLabel(tail[it]).trim(' ', '\u3000', '|', '｜') }
        val anchors = region.indices.filter { isJdItemAnchor(region[it], shop) }
        if (anchors.isEmpty()) return emptyList()
        data class Picked(val anchor: Int, val rawName: String, val nameIdx: Int)
        val picked = ArrayList<Picked>()
        val usedNameLines = HashSet<Int>()
        for ((pos, anchor) in anchors.withIndex()) {
            val prev = if (pos > 0) anchors[pos - 1] else -1
            val next = if (pos + 1 < anchors.size) anchors[pos + 1] else region.size
            var rawName = jdInlineName(region[anchor], shop)
            var nameIdx = -1
            if (rawName.isEmpty()) {
                // 价格锚之前：在上一个价格块之后按页面自上而下取第一个合格行——真实菜名标题在商品图/宣传行之前，
                // 不再用营销词种数猜真假（真实菜名常有多个修饰词，广告可能有未收录新词而分数更低）。
                for (j in maxOf(prev + 1, 0) until anchor) {
                    if (j in usedNameLines) continue
                    val raw = region[j]
                    val norm = normalizeJdDish(raw, shop)
                    if (raw.isNotEmpty() && isJdDishName(norm)) { rawName = raw; nameIdx = j; break }
                }
            }
            if (rawName.isEmpty()) {
                // 少数重排把标题放到价格之后：向该价格块尾部找最后一个合格行，使贴近价格上方/下方的图片广告不截胡。
                for (j in next - 1 downTo anchor + 1) {
                    if (j in usedNameLines) continue
                    val raw = region[j]
                    val norm = normalizeJdDish(raw, shop)
                    if (raw.isNotEmpty() && isJdDishName(norm)) { rawName = raw; nameIdx = j; break }
                }
            }
            if (rawName.isNotEmpty()) {
                if (nameIdx >= 0) usedNameLines.add(nameIdx)
                picked.add(Picked(anchor, rawName, nameIdx))
            }
        }
        val out = ArrayList<MealPortion>()
        for ((pos, p) in picked.withIndex()) {
            val name = normalizeJdDish(p.rawName, shop)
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
        // OCR 偶发把店名左侧的「外卖」小标签并成首字（读成「到」，暗底另见「国」），去掉后再保留完整店名。
        // 暗底另见前导「国」粘连，但真实品牌也可能以国开头（国华大饭店/国珍餐饮店等）；纯字符串无法区分，禁止盲删首字。
        // 仅在取得独立角标框/原始 symbol 置信度或可信树值证据后再结构化消歧；本轮宁可保留歧义也不改真店名。
        // 真实品牌也可能叫到味餐厅/A佳餐厅/E家餐厅：只对括号分店前≥6汉字的长店名剥单个疑似角标噪声前缀，短真实品牌保留。
        // 黄色「外卖」角标与店名同行时，除 a/e 外还实际读成 到/外/肉 + 长中文店名；只清长名首字，并保护已知同形真品牌。
        val beforeBranch = s.substringBefore("（").substringBefore("(")
        // 常见真实餐饮词本身以 外/肉 开头：即使后面带长直营/连锁后缀也不能当角标剥字；只保护词素，不写死任何具体商户。
        val protectedBrand = listOf(
            "到味", "到家",
            "外婆", "外滩", "外贸", "外交", "外企", "外国", "外语", "外籍", "外观", "外形", "外表", "外焦", "外酥", "外脆", "外嫩",
            "肉夹", "肉骨", "肉蟹", "肉丸", "肉松", "肉脯", "肉干", "肉串", "肉饼", "肉酱", "肉燕", "肉粽",
            "肉末", "肉沫", "肉排", "肉柳", "肉粒", "肉片", "肉丝", "肉丁", "肉块", "肉屋", "肉铺", "肉祭", "肉食", "肉欲", "肉感", "肉控",
            "肉联", "肉多多", "肉掌柜", "肉班长", "肉本", "肉米", "肉匠", "肉团", "肉球", "肉肉"
        ).any { s.startsWith(it) }
        if (!protectedBrand && s.length >= 5) {
            val tailHan = beforeBranch.drop(1).count { it in '\u4e00'..'\u9fff' }
            // 含中点并不证明是噪声（真实品牌到味·小炒店等也含）；统一要求剥后≥6汉字，短名一律保真。
            val suspected = (s.startsWith("到") || s.startsWith("外") || s.startsWith("肉")) && tailHan >= 6
            if (suspected) s = s.substring(1).trim()
        }
        // 店铺名后括号内的门店地址/分店信息对记账无意义，一律剥离。
        s = s.replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()
        s = s.replace(Regex("""\s*·\s*"""), "·").trim('|', '｜', ' ', '\u3000')
        return repairJdOcrMeatGlyphs(s)
    }

    /** 京东黄色「外卖」小角标像素化后的高发误读：单个 a/A/e/E，或把「外卖」并成「外到」。 */
    private val JD_SHOP_BADGE_NOISE_PREFIX = Regex("""^(?:[aAeE](?=[\u4e00-\u9fff]{6,})|外到)""")

    /**
     * 暗色订单页细笔画「肉」易被 ML Kit 读成「内/內」，甚至重复读出一个字。
     * 只在后续接面食/牛肉菜品词时归一，例如「牛内拉面」「牛肉内拉面」「牛內面」→「牛肉拉面/牛肉面」。
     */
    private fun repairJdOcrMeatGlyphs(raw: String): String {
        val normalized = raw.replace('內', '内')
        // 暗色细笔画「肉」可误作「内」不仅发生在牛肉：羊/猪/鸡/鸭/鹅搭配面食、饭、汤、店名时同样归一。
        // 保留真实含「肉」写法；仅在后面 0..6 字出现菜品/餐饮/门店语境时纠正，避免误改普通词。
        // 真食材「鸡内金/鸭内金」不能被当肉/内误字；后续先排除内金再接餐品语境。
        val meatContext = Regex("""[牛羊猪鸡鸭鹅][肉内]+(?![金蒙脏部衣裤膜])(?=.{0,6}(?:拉面|烩面|炒面|拌面|焖面|面馆|面|粉|米线|汤|饭|锅|煲|饼|包|丸|腩|腱|馆|店))""")
        return meatContext.replace(normalized) { m -> m.value.first() + "肉" }
    }

    /**
     * 菜品域形近字归一，仅做有明确左侧烹饪/食材锚点的确定性修复：
     * - 来/未/木误作米：只认「烹饪法/常见食材 + 来粉/来线」搭配，不能把未来粉、木粉、奇妙饭等真实词全局改字；
     * - 炒误作妙缺少可证明的上下文（妙米线/奇妙饭都是合法组合），不做猜测式还原，保留原字交质量校验。
     */
    private fun repairJdOcrDishGlyphs(raw: String): String {
        val grain = Regex("""(酸辣|香辣|麻辣|酸汤|番茄|牛肉|肥肠|花甲|螺蛳|虾仁|鸡蛋|炒|煮|拌|蒸|烫|汤|卤|凉|烩|焖)([来未木])(?=[粉线])""")
        val fixedGrain = grain.replace(raw) { m -> m.groupValues[1] + "米" }
        // 螺蛳粉是固定餐饮词；暗底细字「蛳」易读成形近的「蛎/蠣」。只修「螺X粉」内的已见形近误字，不全局替换。
        val snail = fixedGrain.replace(Regex("""螺[蛎蠣]粉"""), "螺蛳粉")
        return repairJdOcrMeatGlyphs(snail)
    }

    /** 只归一价格标签的确定性 OCR 形变；「到手」是金额前缀，绝不能成为菜名。 */
    private fun normalizeJdPriceLabel(raw: String): String =
        raw.replace("剁手", "到手").replace("剃手", "到手")

    /**
     * 京东菜品行的通用归一，不按订单或具体菜名写规则：
     * 1) 去价格、规格括号和包装尾注；2) 成对解析装饰/宣传括号，去掉无实质餐品字的标签而不是把标签内容当菜名；
     * 3) 保留主菜名里的真实配料/主料，过长只由 [isJdDishName] 按语义密度判，不再用 8 字一刀切；
     * 4) 只做有餐饮上下文锚点的形近字修复（粗细笔画/米来等），展示和结构化份量走同一出口。
     */
    private val JD_UI_ELLIPSIS_TAIL = Regex("""(?:…|⋯|\.{2,})\s*$""")
    private val JD_MALATANG_COMBO = Regex("""^([\u4e00-\u9fff]{2,8}?)(?:麻辣烫)?([0-9]{1,2}|[一二两三四五六七八九十]{1,3})荤([0-9]{1,2}|[一二两三四五六七八九十]{1,3})素\s*(?:麻辣烫)?\s*(?:…|⋯|\.{2,})?$""")

    private fun canonicalJdEllipsis(raw: String): String {
        val m = JD_UI_ELLIPSIS_TAIL.find(raw) ?: return raw
        val stem = raw.substring(0, m.range.first)
        return if (stem.isBlank()) "" else stem.trimEnd() + "…"
    }

    private fun jdCountValue(token: String): Int? {
        token.toIntOrNull()?.let { if (it in 1..99) return it }
        val d: Map<Char, Int> = mapOf('一' to 1, '二' to 2, '两' to 2, '三' to 3, '四' to 4, '五' to 5, '六' to 6, '七' to 7, '八' to 8, '九' to 9)
        if (token.length == 1) return d[token.single()] ?: if (token == "十") 10 else null
        val ten = token.indexOf('十')
        if (ten < 0) return null
        val tens = if (ten == 0) 1 else d[token[ten - 1]] ?: return null
        val ones = if (ten == token.lastIndex) 0 else d[token[ten + 1]] ?: return null
        return (tens * 10 + ones).coerceIn(1, 99)
    }

    private fun jdCountChinese(n: Int): String {
        val d = "零一二三四五六七八九"
        if (n < 10) return d[n].toString()
        val tens = n / 10
        val ones = n % 10
        return (if (tens == 1) "十" else d[tens].toString() + "十") + if (ones == 0) "" else d[ones].toString()
    }

    /**
     * 麻辣烫自选套餐标题（如「某品牌3荤10素…」）是数量组合，不是菜名里的数字规格。
     * 数字读法统一为中文计数；若树/OCR完整店名给出同品牌「…麻辣烫」，补回被UI省略号遮住的品类主体。
     * 只认『品牌+N荤+M素』这一固定餐饮结构，且品牌必须与当前店铺开头一致；普通菜名数字仍由isJdDishName拒绝。
     */
    private fun canonicalJdComboDish(normalized: String, shopHint: String): String {
        val m = JD_MALATANG_COMBO.matchEntire(normalized) ?: return normalized
        val brand = m.groupValues[1]
        val meat = jdCountValue(m.groupValues[2]) ?: return normalized
        val veg = jdCountValue(m.groupValues[3]) ?: return normalized
        if (!shopHint.endsWith("麻辣烫") || !shopHint.startsWith(brand)) return normalized
        return brand + "麻辣烫" + jdCountChinese(meat) + "荤" + jdCountChinese(veg) + "素"
    }

    private fun normalizeJdDish(raw: String, shopHint: String = ""): String {
        // 这里只去空白/竖线，不提前剥首尾括号：方括号也是结构信号，提前tidy会让 [菜名]份量 退化成无法配对的硬拼串。
        var s = normalizeJdPriceLabel(raw).trim(' ', '\u3000', '|', '｜')
        val price = listOf(s.indexOf("到手"), s.indexOf('¥'), s.indexOf('￥')).filter { it > 0 }.minOrNull()
        if (price != null) s = s.substring(0, price)
        // 名称里的（6个）是份量规格，不是菜名：先整段去掉（含内容），不能只删括号留下「6个」。
        s = s.replace(JD_SIZE_ONLY_PAREN, "")
        // 只剥能完全解释为营销词素的前导标签（嫩滑爽口/新品等）；含真实食材词的【招牌牛肉】不能凭字表认定是整道菜。
        while (true) {
            val tag = JD_LEADING_BRACKET_TAG.find(s) ?: break
            val inner = tag.groupValues[1]
            if (!JD_MARKETING_TAIL.matches(inner)) break
            s = s.substring(tag.range.last + 1).trim()
        }
        val leadClose = if (s.isNotEmpty() && s.first() in JD_OPEN_BRACKETS) {
            val rel = s.substring(1).indexOfFirst { it in JD_CLOSE_BRACKETS }
            if (rel >= 0) rel + 1 else -1
        } else -1
        if (leadClose > 1) {
            val inner = s.substring(1, leadClose)
            val after = s.substring(leadClose + 1).trim('|', '｜', ' ', '\u3000')
            val innerHasText = inner.any { it.isLetterOrDigit() }
            if (innerHasText) {
                // 只有闭括号后为空或仅包装/份量说明（[菜名<]汤面分离、[菜名]大份）才证明括号包住整道菜；
                // 后面还有实质正文时，括号是前导招牌/卖点（【招牌牛肉】酸汤肥牛面），必须保留后面的真实菜名。
                val afterDigitsGone = stripAddOnCounts(after)
                if (JD_SIZE_WORD.matches(inner) || JD_SERVING_TAIL_RX.matches(inner)) s = after
                else if (after.isEmpty() || isJdPackagingTail(after)) s = inner
                else if (JD_ADD_ON_TAIL.containsMatchIn(after)) s = inner + afterDigitsGone
                else if (after.any { it.isLetterOrDigit() }) {
                    // 括号内以招牌/秘制/现炒等宣传前缀开头：它是前导卖点，主体在after；
                    // 否则如【黑椒牛柳】铁板饭，括号内是主料，与after菜式组合保留，不能只剩“铁板饭”。
                    s = if (JD_PREFIX_LABEL.containsMatchIn(inner)) after else inner + stripAddOnCounts(after)
                }
            }
        }
        // 所有括号组（中置/尾随/多组）逐个独立判断：仅规格或能完整解释为口味营销才剥；真实加料、无法解释的原文保留。
        s = JD_BRACKET_GROUP.replace(s) { m ->
            val inner = m.groupValues[1].trim()
            if (JD_SIZE_WORD.matches(inner) || JD_SERVING_TAIL_RX.matches(inner) || JD_MARKETING_TAIL.matches(inner)) ""
            // 加料括号完整保留名称；括号里的个数/克重属于份量而非菜名，留给原rawName的结构化份量解析，展示句不夹数字。
            else stripAddOnCounts(m.value)
        }.trim('|', '｜', ' ', '\u3000')
        s = s.replace(Regex("""[\[\]<>〈〉《》【】く〔〕「」『』()（）]"""), "").replace(Regex("""\s+"""), "").trim()
        for (suffix in listOf("汤面分离", "汤粉分离", "面汤分离", "粉汤分离", "汤面分装", "汤粉分装", "汤粉不分离", "粉面分离")) {
            if (s.length > suffix.length && s.endsWith(suffix)) {
                s = s.dropLast(suffix.length).trim()
                break
            }
        }
        // 仅保留旧已校准的「前腿肉鲜肉小笼包」冗余修饰归一；不泛化成「肉鲜肉→肉」，否则牛肉鲜肉包会失真。
        val repaired = repairJdOcrDishGlyphs(tidy(s)).replace("前腿肉鲜肉", "前腿肉")
        return canonicalJdEllipsis(canonicalJdComboDish(repaired, shopHint))
    }

    private val JD_OPEN_BRACKETS = setOf('【', '［', '[', '「', '『', '《', '〈', 'く', '〔', '（', '(')
    private val JD_CLOSE_BRACKETS = setOf('】', '］', ']', '」', '』', '》', '〉', '〕', '）', ')', '>', '〉')
    private val JD_DISH_SUBSTANCE = Regex("""[粉面米饭粥饼汤菜肉锅煲串包饺卷条盒杯份蛋鱼鸡牛猪虾豆腐馄饨披萨汉堡]""")
    /** 整个括号里只有份量/重量才剥；从开头锚定，「（配卤蛋2个）」这类真实加料不能因为夹着数字被整段误删。 */
    private val JD_SIZE_ONLY_PAREN = Regex("""[（(]\s*(?:约?\s*\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|克|[gG](?:克)?|[mM][lL]|人份)|[大中小]份|标准份|常规份|加量份)\s*[）)]""")
    private val JD_SIZE_WORD = Regex("""(?:约?\s*\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|克|[gG](?:克)?|[mM][lL]|人份)|超大份|特大份|[大中小]份|标准份|常规份|加量份|[大中小]碗)\s*""")
    private val JD_ADD_ON_TAIL = Regex("""^[配加含赠附送].+""")
    /** 双人套餐/两人份/单人餐是套餐份量说明，不是必须替代主菜名的正文。 */
    private val JD_SERVING_TAIL_RX = Regex("""(?:[一二两三四五六七八九十\d]+人份|[双单多]人(?:套餐|餐|份)|家庭(?:套餐|装)|套餐|例牌)(?:[（(][^）)]*[）)])?""")
    private val JD_ADD_ON_COUNT_RX = Regex("""\d+(?:\.\d+)?\s*(?:个|只|枚|颗|粒|片|块|勺|根|棵|把|撮|滴|瓣|串|段|条|张|层|口|碗|杯|盒|瓶|罐|袋|包|克|[gG]|[mM][lL])""")
    private fun stripAddOnCounts(s: String): String = JD_ADD_ON_COUNT_RX.replace(s, "")
    /** 括号内是宣传/搭售前缀时只是标题卖点，主体在括号后的正文。 */
    private val JD_PREFIX_LABEL = Regex("""^(?:招牌|秘制|现炒|现熬|现做|手工|特色|推荐|热销|人气|新品|双拼|自选|经典|地道|正宗|新鲜|鲜嫩|嫩滑|爽口|新品|特制|配|加|含|赠).*""")
    /** 只认能完全由口味/宣传词素解释的括号内容；无法解释就保留原文在菜名中，不静默删真实配料。 */
    private val JD_MARKETING_TAIL = Regex("""^(?:新品|双拼|自选|店长|主厨|限量|限时|特惠|超值|必吃|爆款|热卖|上新|尝鲜|独家|软糯|软烂|鲜美|鲜嫩|嫩滑|爽口|酥脆|香脆|焦香|浓香|清香|醇香|鲜香|咸香|香辣|麻辣|酸甜|浓郁|多汁|入味|喷香|好吃|美味|可口|清甜|甘甜|香甜|肉香|骨汤|高汤|四溢|十足|满分|爆汁|拉丝|熬制|现熬|现做|手工|秘制|招牌|地道|正宗|经典|必点|推荐|热销|人气|特色|老店|古法|传统|匠心|新鲜|现炒|微辣|中辣|重辣|特辣|少辣|不辣|少油|少盐|的|与|又|香|鲜|嫩|糯|脆|滑|酥|甜|辣|湘西|川味|川香|东北|老北京|广式|港式|台式|韩式|日式){1,12}$""")

    /** 闭括号之后只有包装方式/份量/随餐说明，才可判定括号包的是整道菜；还有实质正文则是前导卖点。 */
    private fun isJdPackagingTail(after: String): Boolean {
        val t = after.trim('|', '｜', ' ', '\u3000')
        if (listOf("汤面分离", "汤粉分离", "面汤分离", "粉汤分离", "汤面分装", "汤粉分装", "汤粉不分离", "粉面分离").any { t.startsWith(it) }) return true
        if (listOf("分离", "分装", "分开").any { t.contains(it) } && t.length <= 12) return true
        if (JD_SERVING_TAIL_RX.matches(t)) return true
        // 份量全集复用解析侧JD_SIZE_PREFIX_RX（超大份/特大份/大碗等），不另维护会漏项的短清单。
        return JD_SIZE_PREFIX_RX.matches(t)
    }
    private val JD_LEADING_BRACKET_TAG = Regex("""^[【［\[「『《〈く〔（(]\s*([^【】［］\[\]「」『』《》〈〉く〔〕（）()]{1,20}?)\s*[】］\]」』》〉〕）)]\s*(?=\S)""")
    private val JD_BRACKET_GROUP = Regex("""[【［\[「『《〈く〔（(]\s*([^【】［］\[\]「」『』《》〈〉く〔〕（）()]{1,20}?)\s*[】］\]」』》〉〕）)]""")

    private fun isJdShopName(s: String): Boolean {
        if (s.length !in 2..32) return false
        if (!s.first().isLetterOrDigit() || s.any { it.isDigit() } || s.contains('¥') || s.contains('￥')) return false
        if (s == "外卖" || s == "新店" || s.contains("进店") || s.contains("外卖") || s.contains("周边")) return false
        if (NON_ORDER_LEXICON.any { s.contains(it) }) return false
        if (listOf("商品总价", "打包费", "合计", "实付", "预计", "骑手", "配送", "联系", "退款", "送达", "更多", "查看")
                .any { s.contains(it) }) return false
        return true
    }

    /**
     * 真实菜名可带品牌前缀/做法/配菜，旧上限 8 字把「品牌三字 + 六字菜名」整道丢弃。
     * 上界只防整段 OCR 文案；是否宣传由餐品词与多营销词密度判断，不再按短菜名假设误杀长菜名。
     */
    private const val MAX_JD_DISH_LEN = 32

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
        val clipped = s.endsWith("…")
        val stem = if (clipped) s.dropLast(1) else s
        if (stem.length < 2) return false
        if (stem.any { it.isDigit() || it == '×' || it == 'x' || it == 'X' }) return false
        // 用户口径（2026-12-29晚）：页面自身省略号遮住的尾部不可见，直接保留到省略号为止，绝不猜隐藏字；
        // 仅允许已归一化为末尾一个「…」。出现在中间/带英文句点的残片仍拒绝，避免把随机OCR断行当菜名。
        if (stem.any { it == '…' || it == '⋯' || it == '.' }) return false
        if (clipped && stem.length > MAX_JD_DISH_LEN) return false
        return true
    }

    /** 是否仍属于进行中且可续接的有限跟踪窗；到点后2小时内App的修正/终态可继续更新同一单。 */
    fun isTracking(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =
        eta.phase == DeliveryPhase.SCHEDULED && eta.etaAtMs > 0L && now <= eta.etaAtMs + ORDER_TRACKING_KEEP_MS

    /** 胶囊是否仍在展示有效期：到点后再保留 10 分钟。 */
    fun isVisible(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =
        isTracking(eta, now) && now <= eta.etaAtMs + AFTER_ETA_KEEP_MS

    /**
     * 手动关闭/确认终态后的进程内同单墓碑：Store清缓存后，用关闭时的稳定键、店菜、ETA指纹继续抑制同单旧帧。
     * 不同包或店/菜明确冲突的新单立即解除；TTL只是防止同名复购被无限抑制，有限时间后保守解除。只在内存，不写账。
     */
    class FollowGuard {
        private data class Mark(val eta: DeliveryEta, val untilMs: Long)
        private var mark: Mark? = null

        @Synchronized fun suppress(eta: DeliveryEta, now: Long, holdMs: Long) {
            mark = Mark(eta, now + holdMs)
        }

        @Synchronized fun shouldSuppress(partial: DeliveryEta, now: Long): Boolean {
            val m = mark ?: return false
            if (now > m.untilMs) { mark = null; return false }
            val d = m.eta
            if (d.pkg != partial.pkg) { mark = null; return false }
            val ds = d.shop.trim(); val ps = partial.shop.trim()
            val dd = d.dish.trim(); val pd = partial.dish.trim()
            // 明确换店/换菜/换订单号才是新单；只有ETA/骑手的迟到旧帧或缺字段帧继续抑制，避免清缓存后同单重弹。
            if ((ds.isNotEmpty() && ps.isNotEmpty() && ds != ps) || (dd.isNotEmpty() && pd.isNotEmpty() && dd != pd) ||
                (d.orderNo.isNotBlank() && partial.orderNo.isNotBlank() && !d.orderNo.equals(partial.orderNo, true))) {
                mark = null
                return false
            }
            return true
        }

        /** 仅观察到同一App的新收银台/提交订单/确认支付旅程时解除，让同店同菜真实复购正常显示；别App支付不清本包墓碑。 */
        @Synchronized fun onFreshJourney(pkg: String) { if (mark?.eta?.pkg == pkg) mark = null }

        @Synchronized fun clear() { mark = null }
    }
}
