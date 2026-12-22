package com.example.butler.autobook

/** 账目方向：支出 / 收入 / 退款 / 转账（含还款）。 */
enum class TxKind { EXPENSE, INCOME, REFUND, TRANSFER }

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
    val revoked: Boolean = false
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
