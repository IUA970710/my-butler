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

    /** 银行关键词必须在本机账户白名单中唯一命中；有歧义一律拒绝，绝不猜账户。 */
    fun resolveAccount(banks: List<String>, accounts: List<AccountRef>): String? {
        if (banks.size != 1) return null
        return accounts.filter { it.name.contains(banks.first(), true) }.singleOrNull()?.name
    }
}
