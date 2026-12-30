package com.example.butler.autobook

import java.security.MessageDigest

/** 账目方向：支出 / 收入 / 退款 / 转账（含还款）/ 资产快照校准 / 收益快照（后两者不计入消费统计）。 */
enum class TxKind { EXPENSE, INCOME, REFUND, TRANSFER, BALANCE_SYNC, PROFIT_SNAPSHOT }

/** 带屏幕坐标与右边界（节点 bounds.right）的只读文本行，用于锚点与金额的同行/同列精确配对；坐标缺省仅供简化单测。 */
data class CaptureLine(val text: String, val x: Int, val y: Int, val right: Int = 0)

/**
 * 归一化 H5/无障碍把小数点读成「点」并逐位拆开的金额文本。
 * 例：「您的总资产折算人民币 1431点 6 9元」→「... 1431.69元」；「520点 3 0」→「520.30」。
 */
fun normalizeSpokenAmount(input: String): String {
    var s = input.map { ch ->
        when (ch) {
            in '\uFF10'..'\uFF19' -> ('0'.code + (ch - '\uFF10')).toChar()
            '，' -> ','
            '．' -> '.'
            '＋' -> '+'
            '－' -> '-'
            else -> ch
        }
    }.joinToString("")
    s = Regex("""\s*点\s*(\d)\s*(\d)""").replace(s, ".$1$2")
    s = Regex("""\s*点\s*(\d)""").replace(s, ".$1")
    return s
}

/** 通用手动账户名：自动记账双重过滤，绝不产生 delta。 */
val DEFAULT_MANUAL_ACCOUNTS: Set<String> = setOf("出租屋押金", "现金")

/** 含个人姓名的手动账户仅以不可逆 SHA-256 前缀标识；明文只留在本机账本，不进源码/公开仓库。 */
private val DEFAULT_MANUAL_HASHES: Set<String> = setOf(
    "fa3aff4af2ab0164", "4dde6d7ba0896786", "2b95ed31f75f465b"
)

fun manualHash(name: String): String =
    MessageDigest.getInstance("SHA-256").digest(name.toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it.toInt() and 0xff) }.take(16)

fun isDefaultManualAccount(name: String): Boolean =
    name in DEFAULT_MANUAL_ACCOUNTS || manualHash(name) in DEFAULT_MANUAL_HASHES

/** 从本机账本账户名中筛出默认手动账户的真实名称（明文不出本机）。 */
fun defaultManualAccounts(names: Collection<String>): Set<String> =
    DEFAULT_MANUAL_ACCOUNTS + names.filter { isDefaultManualAccount(it) }

/** 消费支出统计聚合结果（纯 JVM，可单测）。 */
data class ExpenseStats(
    val total: Double = 0.0,
    val count: Int = 0,
    val byCategory: Map<String, Double> = emptyMap(),
    val byAccount: Map<String, Double> = emptyMap(),
    val items: List<AutoTxn> = emptyList()
)

/** 对单个账户的余额修正量（正=增加，负=减少）。 */
data class BalanceDelta(val account: String, val delta: Double)

/** 账户最小视图：规则引擎纯 JVM，不依赖 Android Context。 */
data class AccountRef(val name: String, val amount: Double, val group: String)

/** 一条自动记账流水（含完整证据，可审计、可撤销）。 */
data class AutoTxn(
    val id: String,
    val ts: Long,
    val packageName: String,
    val appName: String,
    val screen: String,
    val kind: TxKind,
    val amount: Double,
    val merchant: String,
    val category: String,
    val fromAccount: String,
    val toAccount: String,
    val deltas: List<BalanceDelta>,
    val confidence: Int,
    val dedupKey: String,
    val evidence: String,
    val revoked: Boolean = false,
    /**
     * 绝对余额校准专用、仅本机的撤销结转（不是原始delta，不改金额/证据/去重键）。
     * 旧校准被较新校准取代时只标撤回，其未回滚的delta结转到下一条较新有效校准；
     * null=旧记录/从未结转，回滚按原始delta；非null=最终实际应回滚的金额（0表示只撤记录）。
     */
    val rollbackOverride: Double? = null
)

/** 未落账事件诊断（不修改余额，仅用于排查覆盖盲区）。 */
data class SkippedEvent(
    val ts: Long,
    val packageName: String,
    val reason: String,
    val evidence: String
)

/** 单个支付 App 的识别档案。 */
data class AppProfile(
    val packageName: String,
    val label: String,
    val screenHints: List<String>,
    val methodHints: List<String> = emptyList()
)

/** 自动记账运行参数。 */
data class AutoBookConfig(
    val enabled: Boolean = false,
    val packages: Set<String> = emptySet(),
    val minConfidence: Int = 75,
    val dedupWindowMs: Long = 60_000L,
    val smsEnabled: Boolean = false
)

/** 解析结果：ok=true 才有 txn；否则 reason 说明为何不落账。 */
data class ParseResult(
    val ok: Boolean,
    val reason: String = "",
    val txn: AutoTxn? = null,
    val confidence: Int = 0
)

/** 落账结果。 */
data class CommitResult(
    val committed: Boolean,
    val reason: String = "",
    val txn: AutoTxn? = null
)
