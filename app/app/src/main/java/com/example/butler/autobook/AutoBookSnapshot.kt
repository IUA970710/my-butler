package com.example.butler.autobook

import java.security.MessageDigest
import java.util.Locale
import kotlin.math.abs

/**
 * 六类高频金融页「资产 / 收益 / 待还」只读屏抓屏（纯 JVM，可单测）。
 *
 * 全部基于用户主动打开 App 后被动收到的窗口文本与坐标：
 * - 资产/待还页：锚点同行右侧或紧邻下一行同列的唯一金额 → 校准对应账户余额（BALANCE_SYNC）；
 * - 收益项：单独记录为 PROFIT_SNAPSHOT，不重复累加进余额；
 * - 遮蔽（****）或歧义一律拒绝；绝不新建账户、不拉行情/接口、不监听通知栏。
 */
object AutoBookSnapshot {

    data class SnapshotRule(
        val packageName: String,
        val label: String,
        val accountName: String,
        val balanceAnchors: List<String>,
        val profitAnchors: List<String>,
        val balanceSign: Int, // +1 资产余额，-1 待还负债
        val excludeLabels: List<String>
    )

    val RULES: List<SnapshotRule> = listOf(
        SnapshotRule(
            "com.eg.android.AlipayGphone", "支付宝基金", "支付宝基金",
            listOf("总资产(元)", "总资产（元）", "总资产"),
            listOf("昨日收益"),
            1,
            listOf("昨日收益", "持有收益", "累计收益", "今日收益", "昨日净值", "收益升级")
        ),
        SnapshotRule(
            "com.eastmoney.android.berlin", "东方财富", "东方财富",
            listOf("总资产(元)", "总资产（元）", "总资产"),
            listOf("当日盈亏"),
            1,
            listOf("当日盈亏", "持仓盈亏", "证券市值", "可用", "可取", "理财资产", "理财昨日收益", "仓位")
        ),
        SnapshotRule(
            "com.chinamworld.bocmbci", "中国银行", "中国银行储蓄卡",
            listOf("总资产(折算人民币元)", "总资产(折算人民币元)", "总资产"),
            listOf("昨日收益(元)", "昨日收益"),
            1,
            listOf("昨日收益", "账面余额", "余额", "理财", "中行卡")
        ),
        SnapshotRule(
            "com.sankuai.meituan", "美团月付", "美团月付",
            listOf("全部待还 (元)", "全部待还(元)", "全部待还"),
            emptyList(),
            -1,
            listOf("未计入账单", "可取现金额", "1月15日待还", "12月15日应还", "入账周期", "推荐期数")
        ),
        // 真机取证：美团外卖 App 内「我的 → 美团月付 → 全部账单」实际包名是 takeoutnew。
        SnapshotRule(
            "com.sankuai.meituan.takeoutnew", "美团月付", "美团月付",
            listOf("全部待还 (元)", "全部待还(元)", "全部待还"),
            emptyList(),
            -1,
            listOf("未计入账单", "可取现金额", "可取现金", "可用额度", "1月15日待还",
                "12月15日应还", "入账周期", "推荐期数", "有1笔", "借钱", "月付券", "免息")
        ),
        SnapshotRule(
            "com.jingdong.app.mall", "京东白条", "京东白条",
            listOf("全部待还账单 (元)", "全部待还账单(元)", "全部待还账单"),
            emptyList(),
            -1,
            listOf("1月15日待还", "12月14日待还", "未计入账单", "记账周期", "消费记录", "退款记录")
        ),
        SnapshotRule(
            "com.ss.android.ugc.aweme", "抖音月付", "抖音月付",
            listOf("全部账单"),
            emptyList(),
            -1,
            listOf("1月15日待还", "可用额度", "取现", "优先付款", "免息用",
                "未计入账单", "12月应还", "1月待还", "累计金额")
        )
    )

    fun ruleFor(packageName: String): SnapshotRule? = RULES.firstOrNull { it.packageName == packageName }

    /** 供服务判断「已到目标金额页但余额无变化」：命中锚点即算抓取完成，非目标页静默。 */
    fun hasBalanceAnchor(lines: List<CaptureLine>, packageName: String): Boolean {
        val rule = ruleFor(packageName) ?: return false
        val clean = lines.map { it.copy(text = it.text.trim().replace('\u00A0', ' ').replace(Regex("""\s+"""), " ")) }
            .filter { it.text.isNotEmpty() }
        return findAnchor(clean, rule.balanceAnchors) != null
    }

    /** 兼容纯文本行（坐标未知），供单测与简化调用。 */
    fun analyze(
        lines: List<String>,
        packageName: String,
        accounts: List<AccountRef>,
        now: Long = System.currentTimeMillis()
    ): List<ParseResult> = analyzeCapture(lines.mapIndexed { i, s -> CaptureLine(s, 0, i * 100) }, packageName, accounts, now)

    /** 带坐标的完整抓屏解析：返回 0~2 条有效结果（资产校准 + 收益记录）。 */
    fun analyzeCapture(
        lines: List<CaptureLine>,
        packageName: String,
        accounts: List<AccountRef>,
        now: Long = System.currentTimeMillis()
    ): List<ParseResult> {
        val rule = ruleFor(packageName) ?: return emptyList()
        val clean = lines.map { it.copy(text = it.text.trim().replace('\u00A0', ' ').replace(Regex("""\s+"""), " ")) }
            .filter { it.text.isNotEmpty() }
        if (clean.isEmpty()) return emptyList()
        val account = accounts.firstOrNull { it.name == rule.accountName }
            ?: return listOf(ParseResult(false, "自动账户「${rule.accountName}」不存在或未纳入自动范围"))
        val out = mutableListOf<ParseResult>()

        // 1) 资产 / 待还余额校准
        val balanceAnchor = findAnchor(clean, rule.balanceAnchors)
        if (balanceAnchor != null) {
            val value = extractValue(balanceAnchor, rule.balanceAnchors, clean, rule, allowSigned = false)
            when {
                value == null -> out.add(ParseResult(false, "总资产/待还金额被隐藏或存在歧义"))
                else -> {
                    val target = round2(abs(value) * rule.balanceSign)
                    val delta = round2(target - account.amount)
                    if (abs(delta) >= 0.005) {
                        out.add(makeTxn(rule, account.name, "总资产抓屏", "资产校准",
                            target, listOf(BalanceDelta(account.name, delta)), clean, now))
                    }
                }
            }
        }

        // 2) 收益记录（独立存证，不改余额，避免与总资产重复计算）
        if (rule.profitAnchors.isNotEmpty()) {
            val profitAnchor = findAnchor(clean, rule.profitAnchors)
            if (profitAnchor != null) {
                val profit = extractValue(profitAnchor, rule.profitAnchors, clean, rule, allowSigned = true)
                if (profit != null && abs(profit) >= 0.005) {
                    val label = rule.profitAnchors.first { profitAnchor.text.contains(it, true) }
                    out.add(makeTxn(rule, account.name, "收益抓屏 · $label", "投资收益",
                        profit, emptyList(), clean, now, merchant = "$label（仅记录，不改余额）"))
                }
            }
        }
        return out
    }

    /** 长锚点优先，且排除按钮/提示行，避免「查看更多总资产」抢占「总资产(折算人民币元)」。 */
    private fun findAnchor(clean: List<CaptureLine>, anchors: List<String>): CaptureLine? {
        val uiNoise = listOf("查看更多", "点击", "已显示", "刷新", "取消关联", "资产说明")
        for (a in anchors.sortedByDescending { it.length }) {
            clean.firstOrNull { line ->
                line.text.contains(a, true) && !uiNoise.any { n -> line.text.contains(n, true) }
            }?.let { return it }
        }
        return null
    }

    /** 锚点同行右侧优先，其次紧邻下一行同列；遮蔽或歧义返回 null。 */
    private fun extractValue(
        anchor: CaptureLine,
        anchors: List<String>,
        lines: List<CaptureLine>,
        rule: SnapshotRule,
        allowSigned: Boolean
    ): Double? {
        // 同行剥离锚点后直接是金额（如「全部账单 134.61」）
        val stripped = anchors.sortedByDescending { it.length }
            .fold(anchor.text) { acc, a -> acc.replace(a, "", true) }
            .replace("(元)", "").replace("（元）", "")
            .replace(Regex("""您的|折算人民币|人民币|折算|点击隐藏|点击显示|已显示"""), "")
            .replace("元", "").trim()
        parseAmount(stripped, allowSigned)?.let { return it }

        // 只检查锚点附近区域：银行卡号 6217 ****** 4780 在页面下方，不应否决上方清晰的总资产。
        val hasMask = lines.any { c ->
            (c.text.contains("*") || c.text.contains("＊")) &&
                abs(c.y - anchor.y) <= 220 && abs(c.x - anchor.x) <= 400
        }
        val eligible = lines.filter { c ->
            c !== anchor &&
                !rule.excludeLabels.any { c.text.contains(it, true) } &&
                !anchors.any { c.text.contains(it, true) } &&
                !isCountUnit(c, lines)
        }
        // 同行右侧：必须靠近锚点，禁止把远端另一列（如「家庭保障 2 份」）当成本项金额。
        val sameRow = eligible.filter { c ->
            abs(c.y - anchor.y) <= 45 && c.x > anchor.x + 20 && c.x - anchor.x <= 320
        }.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()
        // 仅「全部待还」类右对齐金额行（美团实测 691px）放宽到 760px，仍要求计数单位排除且候选唯一。
        val rightAligned = if (rule.balanceAnchors.any { it.contains("全部待还") }) {
            eligible.filter { c ->
                abs(c.y - anchor.y) <= 45 && c.x - anchor.x in 321..760
            }.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()
        } else emptyList()

        // 坐标全为 0 的纯文本调用：退化为锚点之后 1~3 行
        val textOnly = lines.all { it.x == 0 && it.y >= 0 }
        val below = eligible.filter { c ->
            if (textOnly) c.y > anchor.y && c.y - anchor.y <= 300
            else c.y >= anchor.y + 40 && c.y - anchor.y <= 180 && abs(c.x - anchor.x) <= 180
        }.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()

        // 同行与下一行同列合并判歧义：两个方向都出现金额且不同则一律拒绝，绝不猜。
        val candidates = (sameRow + below).distinct()
        val resolved = (candidates + rightAligned).distinct()
        if (hasMask && resolved.isEmpty()) return null
        return if (resolved.size == 1) resolved.first() else null
    }

    /** 排除「2 份」「3 笔」这类计数数字：纯整数且右侧紧邻计数单位，不是资产金额。 */
    private fun isCountUnit(c: CaptureLine, lines: List<CaptureLine>): Boolean {
        if (Regex("""^\d+$""").matches(c.text.trim())) {
            val unit = lines.any { u ->
                u !== c && abs(u.y - c.y) <= 45 && u.x >= c.x && u.x - c.x <= 80 &&
                    Regex("""^(份|笔|个|张|项|件|条|次|人|天|年|月|期)$""").matches(u.text.trim())
            }
            if (unit) return true
        }
        return c.text.contains(Regex("""\d+\s*(份|笔|个|张|项|件|条|次)"""))
    }

    /** 纯金额（允许 ¥ / 千分位 / 小数 / 正负号 / 尾缀元；拒绝百分比、标签与遮蔽）。 */
    private fun parseAmount(line: String, allowSigned: Boolean): Double? {
        if (line.contains("%") || line.contains("％") || line.contains("*") || line.contains("＊")) return null
        val normalized = normalizeSpokenAmount(line)
        val sign = if (allowSigned) """[+-]?""" else ""
        val rx = Regex("""^$sign[¥￥]?\s*(\d{1,3}(?:,\d{3})*|\d+)(?:\.\d{1,2})?\s*元?$""")
        val m = rx.find(normalized) ?: return null
        return m.value.replace(Regex("""[¥￥\s,元]"""), "").toDoubleOrNull()
    }

    private fun makeTxn(
        rule: SnapshotRule, accountName: String, screen: String, category: String,
        amount: Double, deltas: List<BalanceDelta>, lines: List<CaptureLine>,
        now: Long, merchant: String = rule.label
    ): ParseResult {
        val evidence = lines.take(24).joinToString(" | ") { it.text }.take(600)
        val raw = listOf(rule.packageName, screen, String.format(Locale.US, "%.2f", amount), accountName, evidence)
            .joinToString("\u0002")
        val dedupKey = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray(Charsets.UTF_8))
            .take(16).joinToString("") { "%02x".format(it) }
        val txn = AutoTxn(
            id = "ab_${now}_${dedupKey.take(12)}",
            ts = now,
            packageName = rule.packageName,
            appName = rule.label,
            screen = screen,
            kind = if (deltas.isEmpty()) TxKind.PROFIT_SNAPSHOT else TxKind.BALANCE_SYNC,
            amount = amount,
            merchant = merchant,
            category = category,
            fromAccount = accountName,
            toAccount = accountName,
            deltas = deltas,
            confidence = 95,
            dedupKey = dedupKey,
            evidence = evidence
        )
        return ParseResult(true, "ok", txn, 95)
    }

    private fun round2(v: Double): Double = kotlin.math.round(v * 100.0) / 100.0
}
