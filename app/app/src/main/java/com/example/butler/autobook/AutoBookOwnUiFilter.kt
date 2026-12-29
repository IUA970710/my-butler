package com.example.butler.autobook

/**
 * 纯 JVM 的自身浮层文案过滤器：正式/测试灵动岛被全屏 OCR 回读时，只剔除本应用自己画的UI，保留真实页面行。
 * 固定标签/状态可直接判定；标题倒计时、骑手副标题、送达时间等动态行须有明确自身标记或由调用方传入渲染上下文，
 * 避免把真实页面恰好同形的行无声删掉。无自身标记时原样返回，不做语义猜测。
 */
object AutoBookOwnUiFilter {
    private val STRONG_TOKENS = listOf(
        "识别测试", "不记账", "识别明细", "已识别，明细已更新", "本次未更新流水",
        "未找到可更新的流水", "点上方「识别明细」"
    )
    private val SHORT_FEEDBACK = setOf("识别中…", "识别中...", "未识别", "请重试", "未开启")
    private val ARRIVED_TITLES = setOf("已到 · 取餐", "预计时间已到 · 记得取餐", "预计时间已到，请留意取餐")
    private val COUNTDOWN = Regex(""".+ · 还剩 \d+ 分钟$""")
    private val CLOCK_DELIVERY = Regex("""\d{1,2}:\d{2} 送达$""")
    private val LABEL_PREFIXES = listOf("店铺：", "店铺:", "菜品：", "菜品:", "份量：", "份量:")

    private fun norm(raw: String): String = raw.trim().replace(Regex("""\s+"""), " ")

    /** 固定按钮/提示/卡片标签属于本应用浮层；正常订单原文不会整行采用这些输出格式。 */
    fun isStrongOwnUi(raw: String): Boolean {
        val line = norm(raw)
        if (line.isEmpty()) return false
        if (line in SHORT_FEEDBACK) return true
        if (STRONG_TOKENS.any { line.contains(it) }) return true
        return LABEL_PREFIXES.any { line.startsWith(it) }
    }

    private fun isDynamicOwnUi(line: String): Boolean {
        if (line in ARRIVED_TITLES || line == "骑手正在送货") return true
        if (COUNTDOWN.matches(line) || CLOCK_DELIVERY.matches(line)) return true
        return line.contains("预计送达·还剩") || line.contains("预计迭达·还剩")
    }

    /**
     * @param ownUiLines 调用方从当前真实渲染的悬浮层读出的标题/副标题/胶囊文字；只在OCR可能含浮层时传入。
     */
    fun withoutOwnIslandUi(input: List<String>, ownUiLines: Collection<String> = emptyList()): List<String> {
        val context = ownUiLines.map(::norm).filter { it.isNotEmpty() }.toSet()
        val hasOwnSurface = input.any { norm(it).let { line -> isStrongOwnUi(line) || line in context } }
        if (!hasOwnSurface) return input
        return input.filterNot { raw ->
            val line = norm(raw)
            line.isNotEmpty() && (isStrongOwnUi(line) || line in context || isDynamicOwnUi(line))
        }
    }
}