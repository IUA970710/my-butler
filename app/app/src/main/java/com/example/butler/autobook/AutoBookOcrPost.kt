package com.example.butler.autobook

/**
 * 端侧 OCR 文本后处理（纯 JVM，可单测）。
 *
 * 借鉴行业成熟做法：UI 条带剔除（避免状态栏数字被当金额）+ 形近字混淆集（系统性错字按业务词典修复）
 * + 数值域形近字归一（只在金额上下文做 O→0 / S→5 / l→1）。不联网、不落盘、不绑定单个订单。
 */
object AutoBookOcrPost {
    data class BoxedLine(val text: String, val top: Int, val bottom: Int)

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
