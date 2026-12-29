package com.example.butler.autobook

/**
 * 微信会话列表的跨屏辅助证据：OCR 读到「已支付¥X」与「XX银行…交易成功提醒」时，
 * 仅用于给稍前支付结果页补唯一付款账户，绝不单独落账；不存磁盘、不联网、不监听通知栏。
 */
object AutoBookWechatHint {
    private val PAY_AMOUNT = Regex("""已支付\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)""")
    private val BANKS = listOf(
        "中国银行", "工商银行", "建设银行", "农业银行", "招商银行", "交通银行",
        "邮储银行", "邮政储蓄", "平安银行", "中信银行", "民生银行", "浦发银行",
        "兴业银行", "广发银行", "华夏银行", "光大银行", "浙商银行", "渤海银行"
    )
    private val REMINDER = listOf("交易成功提醒", "扣款提醒", "支出提醒", "交易提醒")
    private val CHAT_SIGNALS = listOf("微信支付", "服务号", "通讯录", "已登录")

    data class Hint(val payAmount: Double?, val banks: List<String>) {
        val isChatList: Boolean get() = payAmount != null || banks.isNotEmpty()
    }

    fun parse(lines: List<String>): Hint {
        var amount: Double? = null
        val found = LinkedHashSet<String>()
        val windows = lines.mapIndexed { i, l -> l + " " + lines.getOrNull(i + 1).orEmpty() }
        for (w in windows) {
            PAY_AMOUNT.find(w)?.groupValues?.get(1)?.toDoubleOrNull()?.let { amount = it }
            if (REMINDER.any { w.contains(it) }) {
                for (b in BANKS) if (w.contains(b)) found.add(b)
            }
        }
        val chatLike = lines.any { l -> CHAT_SIGNALS.any { l.contains(it) } }
        return if (chatLike) Hint(amount, found.toList()) else Hint(null, emptyList())
    }

    private fun compact(raw: String): String = raw.replace(Regex("""\s+"""), "")

    private val SEND_BUTTON = Regex("""^发送[（(【\[]?\d*[）)】\]]?$""")
    private val PREVIEW_BUTTON = Regex("""^预览(?:[（(【\[]?\d+[）)】\]]?)?$""")
    private val MEDIA_NODES = setOf("图片", "视频", "文件", "发送", "表情")
    private val CHAT_DETAIL_OR_SHELL = setOf("聊天", "好友", "输入框", "文件传输助手")
    private val VIEWER_CHROME_ONLY = setOf("返回", "更多", "完成", "关闭", "保存图片", "转发给朋友", "编辑", "删除", "分享", "发送给朋友")

    /**
     * 微信的图片发送预览/原图查看会把图片里的另一笔支付截图读成整屏OCR文字；图片内像素不是微信支付结果。
     * 任何明确的发送中/发送按钮、预览、原图、最近项目都是媒体界面直接证据，不要求同时读到多个控件。
     * 真机发送提示或查看器树可能只暴露其中一个；真实微信支付结果/银行提醒的正文不含这些控件，不靠交易结果词判断。
     */
    fun isImageTransferSurface(treeLines: List<String>, ocrLines: List<String> = emptyList()): Boolean {
        val tree = treeLines.map(::compact).filter { it.isNotEmpty() }
        val all = (treeLines + ocrLines).map(::compact).filter { it.isNotEmpty() }
        if (all.any { s -> s.contains("正在发送") || s.startsWith("发送中") || SEND_BUTTON.matches(s) || PREVIEW_BUTTON.matches(s) || s.contains("最近项目") }) return true
        // 图片查看器中的原图按钮是强控件；普通支付凭证页的“保存图片/转发给朋友/查看凭证预览”等业务按钮不单独拒绝真实支付。
        if (all.any { s -> s == "原图" || s == "查看原图" || s.startsWith("原图(") || s.startsWith("原图（") }) return true
        // 发送后查看已发送图片：树只暴露保存/转发及通用导航按钮，也属于图片查看器；单独一个业务按钮不拦真实支付凭证。
        if (tree.all { it in VIEWER_CHROME_ONLY } && tree.any { it == "保存图片" } && tree.any { it == "转发给朋友" }) return true
        // 明确的媒体节点（图片/视频/文件/发送/表情）即使OCR含提醒词或整张会话列表截图也是图片正文，必须先于补证豁免。
        if (tree.any { it in MEDIA_NODES }) return true
        // 只有树无媒体节点，且OCR是“会话列表的已支付¥X + 银行名/提醒 + 聊天信号”严格补证形状才豁免；普通提醒词截图不能提前放行。
        val strictHint = AutoBookWechatHint.parse(ocrLines)
        if (strictHint.isChatList && strictHint.payAmount != null && strictHint.banks.isNotEmpty()) return false
        // 复用 analyze 自己的标题归一：前导。✓!、同行实付、支付完成/退款成功等不能漏。仅疑似聊天详情/壳才启用，不碰真实支付结果。
        val chatDetailOrShell = tree.any { it in CHAT_DETAIL_OR_SHELL }
        if (chatDetailOrShell && ocrLines.any { AutoBookRules.isPaymentResultHeading(it) }) return true
        return false
    }

    /** 银行关键词必须在本机账户白名单中唯一命中；有歧义一律拒绝，绝不猜账户。 */
    fun resolveAccount(banks: List<String>, accounts: List<AccountRef>): String? {
        if (banks.size != 1) return null
        return accounts.filter { it.name.contains(banks.first(), true) }.singleOrNull()?.name
    }
}
