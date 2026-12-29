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
    // 真机 OCR 会把自身展开卡的细笔画标签读成形近字；这些仍只对应本应用自己渲染的固定标签。
    private val LABEL_PREFIXES = listOf("店铺：", "店铺:", "店辅：", "店辅:", "菜品：", "菜品:", "莱品：", "莱品:", "份量：", "份量:")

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

    private val OWN_CARD_LABEL = Regex("""^(店[铺辅舖]|菜[品莱]|莱品|份量)\s*[:：]\s*""")

    private fun compact(raw: String): String = norm(raw).filter { it.isLetterOrDigit() }.lowercase()

    /**
     * 带标签的自身详情先归一到带标签键；真实订单的无标签核心行是另一个键，绝不因“少了标签两字”被当自身回读删掉。
     * 标签形近字（店铺/店辅、菜品/莱品）归为同一标签，核心内容仍按下方有界编辑距离匹配。
     */
    private fun contextKey(raw: String): String {
        val line = norm(raw)
        val m = OWN_CARD_LABEL.find(line) ?: return compact(line)
        val label = when {
            m.groupValues[1].startsWith("店") -> "店铺"
            m.groupValues[1].startsWith("份") -> "份量"
            else -> "菜品"
        }
        return "label:$label:" + compact(line.substring(m.range.last + 1))
    }

    /** 仅用于和真实渲染上下文的整行比较：长行允许一个形近误字、较长行至多两个，不做菜单/订单语义猜测。 */
    private fun withinEdits(a: String, b: String, max: Int): Boolean {
        if (kotlin.math.abs(a.length - b.length) > max) return false
        val dp = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            var diagonal = dp[0]
            dp[0] = i
            for (j in 1..b.length) {
                val up = dp[j]
                dp[j] = minOf(dp[j] + 1, dp[j - 1] + 1, diagonal + if (a[i - 1] == b[j - 1]) 0 else 1)
                diagonal = up
            }
        }
        return dp[b.length] <= max
    }

    private val OCR_CLOCK_OR_COUNTDOWN = Regex("""\d{1,2}[:：]\d{2}|\d+\s*分钟""")

    /**
     * 时间/倒计时含易漂移数字，绝不能靠“差一个字”删真实新订单：
     * 仅在原始OCR已出现强自身标记时比对；数字必须逐位相同，只允许非数字字形混淆（还利/还剩）。
     */
    private fun echoOfContext(line: String, compactContext: List<String>, ownMarkerSeen: Boolean): Boolean {
        val c = contextKey(line)
        if (c.length < 6) return false
        val timed = !c.startsWith("label:") && OCR_CLOCK_OR_COUNTDOWN.containsMatchIn(norm(line))
        if (timed && !ownMarkerSeen) return false
        return compactContext.any { t ->
            if (t.length < 6 || kotlin.math.abs(c.length - t.length) > 2) return@any false
            val max = if (minOf(c.length, t.length) >= 10) 2 else 1
            if (!withinEdits(c, t, max)) return@any false
            if (!timed) return@any true
            if (c.length != t.length) return@any false
            // 时钟/倒计时数字不同=真实不同时间，绝不当自身回读；非数字误字才可容错。
            c.indices.filter { c[it] != t[it] }.all { !c[it].isDigit() && !t[it].isDigit() }
        }
    }

    /**
     * @param ownUiLines 调用方从当前真实渲染的悬浮层读出的标题/副标题/胶囊文字；只在OCR可能含浮层时传入。
     */
    fun withoutOwnIslandUi(input: List<String>, ownUiLines: Collection<String> = emptyList()): List<String> {
        val context = ownUiLines.map(::norm).filter { it.isNotEmpty() }.toSet()
        // 只有真实渲染的标题会拆成时间/倒计时片段；片段也必须近似对应上下文，不能见任何“预计送达”就往回删真实新订单。
        val compactContext = context.flatMap { it.split("·", "|").map(::norm) }.map(::contextKey).filter { it.length >= 6 }.distinct()
        val ownMarkerSeen = input.any { isStrongOwnUi(it) }
        fun isTimeLikeOwnLine(raw: String): Boolean {
            val line = norm(raw)
            return OCR_CLOCK_OR_COUNTDOWN.containsMatchIn(line) && OWN_CARD_LABEL.find(line) == null
        }
        // 只有带“还剩N分钟/取餐”等完整倒计时句才在上下文精确命中时作为自身证据；普通/单点ETA同值仍必须原始OCR有强自身标记。
        fun isExactCountdownContext(line: String): Boolean =
            line in context && (COUNTDOWN.matches(line) || line in ARRIVED_TITLES || line.contains("预计送达·还剩") || line.contains("预计迭达·还剩"))
        // 表面证据不能由普通订单动态词自我证明；只有原始强标记/非时间上下文命中/完整倒计时/有界形近回读可触发过滤。
        fun isSurfaceEvidence(raw: String): Boolean {
            val line = norm(raw)
            if (line.isEmpty()) return false
            if (isStrongOwnUi(line)) return true
            if (isExactCountdownContext(line)) return true
            if (isTimeLikeOwnLine(line) && !ownMarkerSeen) return false
            return line in context || echoOfContext(line, compactContext, ownMarkerSeen)
        }
        if (!input.any(::isSurfaceEvidence)) return input
        fun isOwnRendered(raw: String): Boolean {
            val line = norm(raw)
            if (line.isEmpty()) return false
            if (isStrongOwnUi(line)) return true
            if (isExactCountdownContext(line)) return true
            // 已有强自身表面证据同帧，动态/倒计时格式才按自身回读；否则普通订单的“骑手正在送货”等原样保留。
            if (isDynamicOwnUi(line) && (!isTimeLikeOwnLine(line) || ownMarkerSeen)) return true
            if (isTimeLikeOwnLine(line) && !ownMarkerSeen) return false
            return line in context || echoOfContext(line, compactContext, ownMarkerSeen)
        }
        return input.filterNot(::isOwnRendered)
    }
}