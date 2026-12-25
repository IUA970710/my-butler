package com.example.butler.autobook

/**
 * 端侧 OCR 文本后处理（纯 JVM，可单测）。
 *
 * 借鉴行业成熟做法：UI 条带剔除（避免状态栏数字被当金额）+ 形近字混淆集（系统性错字按业务词典修复）
 * + 数值域形近字归一（只在金额上下文做 O→0 / S→5 / l→1）。不联网、不落盘、不绑定单个订单。
 */
object AutoBookOcrPost {
    data class Rect(val left: Int, val top: Int, val right: Int, val bottom: Int)
    data class BoxedLine(val text: String, val top: Int, val bottom: Int, val left: Int = 0, val right: Int = 0)

    /** 常见形近字系统性错误 → 业务词典正确写法；只替换有上下文锚点的片段，避免全局误伤。 */
    private val CONTEXT_FIXES = listOf(
        Regex("抗州|杬州|航州") to "杭州",
        Regex("深度求[素米系]") to "深度求索",
        Regex("預计|予计|顶计") to "预计",
        Regex("预[讨汁]送达|预计迭达|预计逹达") to "预计送达",
        Regex("支付或功|支忖成功") to "支付成功",
        Regex("付款或功|付款欺") to "付款成功",
        Regex("收款欺") to "收款方",
        Regex("全融理财") to "金融理财",
        Regex("帐单|胀单") to "账单",
        Regex("余[金额]宝") to "余额宝",
        Regex("白条付欺") to "白条付款"
    )

    /** 剔除状态栏 / 底部导航条区域的行：实测 ML Kit 会把状态栏图标与数字识别成文字。 */
    fun dropUiBands(lines: List<BoxedLine>, height: Int): List<String> {
        if (height <= 0) return lines.map { it.text.trim() }.filter { it.isNotEmpty() }
        val topBand = height * 0.045f
        val bottomBand = height * 0.955f
        return lines.filter { it.bottom > topBand && it.top < bottomBand }
            .map { it.text.trim() }.filter { it.isNotEmpty() }
    }

    /**
     * 剔除落在图片节点矩形内的 OCR 行：外卖菜品图 / 商品宣传图上的 baked-in 文字
     * （如「到手价」「买贵双倍赔」「包邮」）不是 UI 控件文本，绝不能进入记账证据。
     * 行框 ≥55% 面积落在任一图片矩形内即判为图片内嵌文字。
     */
    fun dropInsideImages(lines: List<BoxedLine>, images: List<Rect>): List<BoxedLine> {
        if (images.isEmpty()) return lines
        return lines.filterNot { ln ->
            val area = (ln.right - ln.left).coerceAtLeast(1) * (ln.bottom - ln.top).coerceAtLeast(1)
            images.any { img ->
                val ox = maxOf(0, minOf(ln.right, img.right) - maxOf(ln.left, img.left))
                val oy = maxOf(0, minOf(ln.bottom, img.bottom) - maxOf(ln.top, img.top))
                ox * oy * 100 >= area * 55
            }
        }
    }

    /** 图片内嵌营销文案的通用兜底（树未暴露 ImageView 时仍生效），不绑定具体商家/商品/金额。 */
    private val IMAGE_PROMO = Regex(
        "到手价|买[贵责]双倍赔|包邮|已售[0-9]|人已被店铺圈粉|限时抢|立即抢购|大促价|券后价|扫码[领购]|点击领取"
    )

    /** 菜品/商品宣传图上的味觉口号（如「得香」「鲜香…」），不含餐品字时不是真实菜品名。 */
    private val PROMO_SLOGAN = Regex(
        "得香|[鲜鮮]香|[咸鹹]香|香辣|飘[香飄]|回味|美味|好吃|地道|正宗|秘[制製]|现炒|現炒|招牌|入口|唇[齿齒]"
    )
    private val DISH_WORD = Regex("[粉面米饭粥饼汤菜肉锅煲串包饺卷条盒杯份蛋鱼鸡牛猪虾豆腐馄饨披萨汉堡]")

    fun isPromoSlogan(s: String): Boolean =
        s.length <= 10 && PROMO_SLOGAN.containsMatchIn(s) && !DISH_WORD.containsMatchIn(s)

    fun dropImagePromo(lines: List<String>): List<String> =
        lines.filterNot { IMAGE_PROMO.containsMatchIn(it) || isPromoSlogan(it) }

    /** 店名尾部与菜品尾部粘连时的烹饪动词（仅折叠重复菜名尾段，不写死具体商家）。 */
    private val COOK_TAIL = Regex("""(?:炒|煮|拌|蒸|煎|烤)(?:米粉|面|饭|菜|饼|粥|粉)$""")

    /** 历史流水迁移：剥离「店名 · 菜品、宣传口号」里混入的图片口号、门店括号与粘连菜名，保留店名与真实菜品。 */
    fun stripImageSlogansFromMerchant(merchant: String): String {
        val sep = " · "
        val i = merchant.indexOf(sep)
        if (i < 0) return merchant
        var shop = merchant.substring(0, i).replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()
        val keep = merchant.substring(i + sep.length).split("、")
            .filterNot { isPromoSlogan(it.trim()) || IMAGE_PROMO.containsMatchIn(it) }
        // 页面把菜品尾段粘到店名后（如「XX炒米粉」+「麻辣香锅炒米粉」）：折叠掉重复的烹饪动词。
        val tail = COOK_TAIL.find(shop)?.value
        if (tail != null && keep.any { it.endsWith(tail) }) {
            shop = shop.dropLast(tail.length) + tail.drop(1)
        }
        return if (keep.isEmpty()) shop else shop + sep + keep.joinToString("、")
    }

    /** 数值域形近字归一：只改货币金额片段内的字符，绝不全局替换商户/按钮文字。 */
    private val AMOUNT_TOKEN = Regex("""(?:[¥￥]\s*[0-9OoSslI][0-9OoSslI.,]*|[0-9OoSslI][0-9OoSslI.,]*\s*元)""")

    private fun fixDigits(line: String): String =
        AMOUNT_TOKEN.replace(line) { m ->
            m.value.map { c -> when (c) {
                'O', 'o' -> '0'; 'S', 's' -> '5'; 'l', 'I' -> '1'; else -> c
            } }.joinToString("")
        }

    fun fix(lines: List<String>): List<String> = lines.map { raw ->
        var s = raw.trim()
        for ((rx, to) in CONTEXT_FIXES) s = rx.replace(s, to)
        fixDigits(s)
    }.filter { it.isNotEmpty() }.distinct()
}
