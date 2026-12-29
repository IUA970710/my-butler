package com.example.butler.autobook

/** 内置手动识别测试的纯JVM结果；只描述当前解析值，不携带截图/原始OCR，不参与落账。 */
data class MealTestReport(
    val recognized: Boolean,
    val source: String,
    val shop: String = "",
    val dish: String = "",
    val portions: List<String> = emptyList(),
    val rawLineCount: Int = 0
) {
    /**
     * 测试悬浮卡片文案：先声明不改账，只显示店铺/菜品，便于按用户口径快速核对。
     * 结构化份量仍保留在portions供营养/持久化契约使用；测试卡不再显示数量/规格行（2026-12-29晚用户明确口径）。
     */
    fun text(): String {
        if (!recognized) return "识别测试（不记账） · 本屏$source\n未识别到店铺/菜品（$rawLineCount 行）"
        val out = ArrayList<String>(3)
        out.add("识别测试（不记账） · $source")
        out.add("店铺：" + shop.ifBlank { "未识别" })
        out.add("菜品：" + dish.ifBlank { "未识别" })
        return out.joinToString("\n")
    }
}

/** 测试模式只调用纯规则解析；绝不创建流水、改余额、写营养、回填商户或保存截图/OCR。 */
object AutoBookMealProbe {
    /** 共享纯过滤器：固定反馈直剔，动态标题/骑手/送达行必须由强标记或真实渲染上下文确认，避免误删真实订单行。 */
    fun withoutOwnIslandUi(input: List<String>, ownUiLines: Collection<String> = emptyList()): List<String> =
        AutoBookOwnUiFilter.withoutOwnIslandUi(input, ownUiLines)

    fun inspect(
        input: List<String>, pkg: String, now: Long = System.currentTimeMillis(), source: String,
        ownUiLines: Collection<String> = emptyList()
    ): MealTestReport {
        // 先剔除自身浮层且保留原始行数供诊断；只展示当前页真实解析值。
        val lines = withoutOwnIslandUi(input, ownUiLines)
        val eta = AutoBookDeliveryEta.parseOrder(lines, now, pkg)
        // isPollutedEta 用于拦截历史已落库值；其中首字符标点规则会误伤合法带【】菜名，不应用到当前帧新解析结果。
        if (eta == null) return MealTestReport(false, source, rawLineCount = input.size)
        val portions = eta.mealPortions.map { m ->
            val qty = m.quantity?.let { "×$it" } ?: ""
            val spec = m.specText.takeIf { it.isNotBlank() }?.let { "（$it）" } ?: ""
            m.name + qty + spec
        }
        return MealTestReport(true, source, eta.shop, eta.dish, portions, input.size)
    }
}
