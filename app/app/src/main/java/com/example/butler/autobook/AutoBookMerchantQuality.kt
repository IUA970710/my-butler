package com.example.butler.autobook

/**
 * 外卖店名/菜品文本质量闸门（纯 JVM）。
 *
 * OCR 读到的费用标签、支付平台提示、优惠/规格文案不是菜名。这里只做确定性拒绝/清洗，
 * 不凭语义猜菜名；历史流水清洗只改展示用 merchant，不动金额、账户、证据与去重键。
 */
object AutoBookMerchantQuality {
    /** 费用、优惠、规格、支付/营销页面控件文案：整词出现即不可以作为菜品。 */
    private val NON_DISH_MARKERS = listOf(
        "应付", "实付", "付款", "支付", "到手", "剁手", "剃手", "合计", "小计", "总额", "原价", "优惠", "已减", "立减", "满减", "默认",
        "红包", "折扣", "抵用", "抵扣", "返现", "券", "余额", "账单", "信用", "分期", "手续费", "利息",
        "已计入", "点击", "查看详情", "收录", "奖励", "领取", "抽奖", "倒计时", "谢谢参与", "活动规则",
        "免单", "待领取", "今日下单", "达标", "商品总价", "商品费用", "商品清单", "打包费", "配送费", "运费",
        "餐盒费", "订单号", "交易成功", "支付成功", "支付优惠", "备注", "发票", "申请退款", "联系",
        "规格", "口味", "份量", "人份", "微辣", "微微辣", "中辣", "特辣", "变态辣", "不辣", "免辣",
        "少冰", "去冰", "加冰", "常温", "不要", "多放", "少放",
        "月售", "起送", "人均", "好评", "销量", "已售", "热销", "排行", "推荐", "商家", "商家推荐"
    )
    /** 仅本应用展开卡会用的行首标签；OCR形近字也不得作为店铺/菜品进入可信字段或历史展示。 */
    private val OWN_CARD_LABEL_PREFIX = Regex("""^(?:店[铺辅舖]|菜[品莱]|莱品|份量)\s*[:：]\s*""")
    /** 历史展示只剥“店铺/店辅”商户标签；菜品/份量标签属于自身卡回读，不能剥成看似合法商户。 */
    private val OWN_CARD_SHOP_PREFIX = Regex("""^店[铺辅舖]\s*[:：]\s*""")
    private val NAVIGATION_BUTTON_RX = Regex("""^去.{0,3}用$""")
    /** 口味调节项须整项匹配；不能把“加辣椒油/少辣酱”等真实食材误认成子串“加辣/少辣”。 */
    private val FLAVOR_OPTION_ONLY_RX = Regex("""^(?:加辣|少辣|多辣|多加辣|少放辣|多放辣)$""")

    /** 页面/费用/规格/支付控件文案或 OCR 形变的「去使用」导航按钮。 */
    fun isUiOrFeeNoise(raw: String): Boolean {
        val s = raw.trim()
        if (s.isEmpty()) return true
        if (s.any { it == '¥' || it == '￥' || it == '×' || it == '✕' }) return true
        if (NON_DISH_MARKERS.any { s.contains(it) }) return true
        if (NAVIGATION_BUTTON_RX.matches(s) || FLAVOR_OPTION_ONLY_RX.matches(s)) return true
        if (OWN_CARD_LABEL_PREFIX.containsMatchIn(s)) return true
        return false
    }

    /** 单个展示用菜品名的确定性合法性；营养份量的数字/克重已在解析时拆出，展示名不允许混入数字。 */
    fun isPlausibleDishName(raw: String): Boolean {
        val s = raw.trim()
        if (s.length !in 2..60) return false
        if (s.any { it.isDigit() }) return false
        if (isUiOrFeeNoise(s)) return false
        return true
    }

    // 套餐/团购菜名常以【】「」等包裹，属于合法装饰；仅首字符规则校验时忽略这些确定的前导装饰符。
    private val DECORATIVE_LEADERS = charArrayOf('【', '［', '[', '（', '(', '「', '『', '《', '〈', '{', '〔')

    /**
     * 正式手动识别的展示/回填共同信任标准：清洗并验证店名、菜品与合并文案，与 Store 手动回填判定保持一致。
     * 返回规范化后的原始 (店名, 菜品)；垃圾、费用/规格/营销、过短/数字或同词仍拒绝，仅不因合法的前导包裹符误杀。
     */
    fun trustedMealDetail(shop: String, dish: String): Pair<String, String>? {
        // 先在原始输入拒绝自身卡标签，不能先剥前缀再把回读文案当真实订单/菜品接受。
        if (OWN_CARD_LABEL_PREFIX.containsMatchIn(shop.trim()) || OWN_CARD_LABEL_PREFIX.containsMatchIn(dish.trim())) return null
        val cleanShop = cleanStoredMerchant(shop)
        val cleanDish = if (isPlausibleDishName(dish)) dish.trim() else ""
        if (cleanShop.isBlank() || cleanDish.isBlank() || cleanShop == cleanDish) return null
        val shopProbe = cleanShop.trimStart(*DECORATIVE_LEADERS).trim()
        val dishProbe = cleanDish.trimStart(*DECORATIVE_LEADERS).trim()
        if (shopProbe.isBlank() || dishProbe.isBlank()) return null
        // 复用同一污染词典，只对校验收窄首字符装饰误伤；保存/展示仍保留用户实际看到的店菜原文。
        if (AutoBookDeliveryEta.isOcrNoiseMerchant("$shopProbe · $dishProbe")) return null
        return cleanShop to cleanDish
    }

    /**
     * 清洗已落库的「店名 · 菜品」备注：只去除确定性非菜品后缀；合法店名保留，若整段都是平台提示则返回空串。
     * 不改财务字段。典型脏值：「应付总额」「收录6年」「已计入【…】账单…」「一人份，微微辣、已减」「去使用」。
     */
    fun cleanStoredMerchant(raw: String): String {
        // 历史版本可能把自身展开卡的误读标签写进展示商户；只剥固定行首标签，不碰真实店名/菜品/钱。
        val value = raw.trim().replaceFirst(OWN_CARD_SHOP_PREFIX, "").trim()
        if (value.isEmpty()) return ""
        val parts = value.split(" · ").map { it.trim() }.filter { it.isNotEmpty() }
        if (parts.size <= 1) return if (isUiOrFeeNoise(value)) "" else value
        val shop = parts.first().takeUnless { isUiOrFeeNoise(it) }.orEmpty()
        val dish = parts.drop(1).joinToString(" · ").takeIf { isPlausibleDishName(it) }.orEmpty()
        return listOf(shop, dish).filter { it.isNotEmpty() }.joinToString(" · ")
    }
}
