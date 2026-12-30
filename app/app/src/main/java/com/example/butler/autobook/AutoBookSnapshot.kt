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
        val excludeLabels: List<String>,
        /** 锚点候选行排除词：如「零钱」规则须排除「零钱通」行，避免两个账户互相抢占。 */
        val anchorExcludes: List<String> = emptyList(),
        /** 同行金额最大水平距离（超过则归入右对齐候选）；默认 320px。 */
        val rightAlignMaxPx: Int = 320,
        /** 命中这些锚点时只取锚点正下方同列金额，避免同行右侧其他指标（如「我的账单」旁的「总额度」）造成歧义。 */
        val belowOnlyAnchors: List<String> = emptyList(),
        /**
         * 多行多列资产表：只认表头正下方最近一行、且与本表头横向范围重叠的金额。
         * 用于东方财富「我的资产」明细：当日盈亏/市值并列，右侧市值与表头顶部 y 很近，但绝不属于收益列；
         * 盈亏列下证券汇总为第一行，股票/场内基金是更下方明细，也不属于另一个收益值或歧义候选。
         */
        val nearestBelowOnlyAnchors: List<String> = emptyList(),
        /**
         * 收益必须来自带「总资产」的账户总览：支付宝收益总览/下钻页也有昨日收益、东方财富两融持仓表也有当日盈亏，
         * 但它们不是本账户总收益，缺总资产上下文或命中明细页特征时只允许余额校准，绝不生成收益流水。
         */
        val profitRequiresBalanceAnchor: Boolean = true,
        /** 明确不属于账户总览的明细/交易页特征（如两融持仓表的重复列头、委托/担保品控件）。 */
        val profitPageExcludes: List<String> = emptyList()
    )

    val RULES: List<SnapshotRule> = listOf(
        SnapshotRule(
            "com.eg.android.AlipayGphone", "支付宝基金", "支付宝基金",
            listOf("总资产(元)", "总资产（元）", "总资产"),
            listOf("昨日收益"),
            1,
            listOf("昨日收益", "持有收益", "累计收益", "今日收益", "昨日净值", "收益升级"),
            anchorExcludes = listOf("总资产已显示")
        ),
        // 真机花呗「总计账单」：全部待还(元) 下一行同列 0.60（负债账户存负值）。
        SnapshotRule(
            "com.eg.android.AlipayGphone", "花呗", "花呗",
            listOf("全部待还(元)", "全部待还（元）", "全部待还"),
            emptyList(),
            -1,
            listOf("1月账单累计中(元)", "含未入账金额等", "更多记录", "退款记录", "还款记录",
                "提前还款", "备用金", "花呗周报", "账单助手", "花呗来电"),
            anchorExcludes = listOf("1月账单累计中")
        ),
        // 真机微信「钱包」：零钱 / 零钱通 两行同页、金额右对齐；锚点互斥防「零钱通」抢占「零钱」。
        SnapshotRule(
            "com.tencent.mm", "微信零钱", "微信零钱",
            listOf("零钱"),
            emptyList(),
            1,
            listOf("零钱通", "零钱明细", "分付", "银行卡", "亲属卡", "支付分", "支付设置", "账单", "客服中心"),
            anchorExcludes = listOf("零钱通", "零钱明细"),
            rightAlignMaxPx = 900
        ),
        SnapshotRule(
            "com.tencent.mm", "微信零钱通", "微信零钱通",
            listOf("零钱通"),
            emptyList(),
            1,
            listOf("零钱明细", "分付", "银行卡", "亲属卡", "支付分", "支付设置", "账单", "客服中心", "收益率"),
            rightAlignMaxPx = 900
        ),
        SnapshotRule(
            "com.eastmoney.android.berlin", "东方财富", "东方财富",
            listOf("总资产(元)", "总资产（元）", "总资产"),
            listOf("当日盈亏"),
            1,
            listOf("当日盈亏", "持仓盈亏", "证券市值", "可用", "可取", "理财资产", "理财昨日收益", "仓位"),
            nearestBelowOnlyAnchors = listOf("当日盈亏"),
            profitPageExcludes = listOf("融资融券", "两融", "融资买入", "融券卖出", "担保品", "委托成交", "撤单", "股票/市值", "持仓/可用")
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
        // 真机京东白条两处目标页：①「全部待还账单 (元)」②「账户设置 → 我的账单 501.99」（只取正下方同列，避开同行「总额度」）。
        SnapshotRule(
            "com.jingdong.app.mall", "京东白条", "京东白条",
            listOf("全部待还账单 (元)", "全部待还账单(元)", "全部待还账单", "我的账单"),
            emptyList(),
            -1,
            listOf("1月15日待还", "12月14日待还", "未计入账单", "记账周期", "消费记录", "退款记录",
                "总额度", "优惠券", "白条红包", "我的权益", "白条设置", "我的客服"),
            belowOnlyAnchors = listOf("我的账单")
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

    /** 同一 App 可能有多个目标账户（如微信钱包「零钱 / 零钱通」、支付宝「基金 / 花呗」）。 */
    fun rulesFor(packageName: String): List<SnapshotRule> = RULES.filter { it.packageName == packageName }

    fun ruleFor(packageName: String): SnapshotRule? = rulesFor(packageName).firstOrNull()

    /** 供服务判断「已到目标金额页但余额无变化」：命中任一账户锚点即算抓取完成，非目标页静默。 */
    fun hasBalanceAnchor(lines: List<CaptureLine>, packageName: String): Boolean {
        val rules = rulesFor(packageName)
        if (rules.isEmpty()) return false
        val clean = lines.map { it.copy(text = it.text.trim().replace('\u00A0', ' ').replace(Regex("""\s+"""), " ")) }
            .filter { it.text.isNotEmpty() }
        return rules.any { findAnchor(clean, it.balanceAnchors, it.anchorExcludes) != null }
    }

    /** 兼容纯文本行（坐标未知），供单测与简化调用。 */
    fun analyze(
        lines: List<String>,
        packageName: String,
        accounts: List<AccountRef>,
        now: Long = System.currentTimeMillis()
    ): List<ParseResult> = analyzeCapture(lines.mapIndexed { i, s -> CaptureLine(s, 0, i * 100) }, packageName, accounts, now)

    /** 带坐标的完整抓屏解析：同 App 多账户规则逐条执行，返回全部有效结果（余额校准 + 收益记录）。 */
    fun analyzeCapture(
        lines: List<CaptureLine>,
        packageName: String,
        accounts: List<AccountRef>,
        now: Long = System.currentTimeMillis()
    ): List<ParseResult> {
        val rules = rulesFor(packageName)
        if (rules.isEmpty()) return emptyList()
        val clean = lines.map { it.copy(text = it.text.trim().replace('\u00A0', ' ').replace(Regex("""\s+"""), " ")) }
            .filter { it.text.isNotEmpty() }
        if (clean.isEmpty()) return emptyList()
        val out = mutableListOf<ParseResult>()
        val seenKeys = HashSet<String>()
        for (rule in rules) {
            val account = accounts.firstOrNull { it.name == rule.accountName }
            if (account == null) {
                out.add(ParseResult(false, "自动账户「${rule.accountName}」不存在或未纳入自动范围"))
                continue
            }

            // 1) 资产 / 待还余额校准
            val balanceAnchor = findAnchor(clean, rule.balanceAnchors, rule.anchorExcludes)
            if (balanceAnchor != null) {
                val value = extractValue(balanceAnchor, rule.balanceAnchors, clean, rule, allowSigned = false)
                when {
                    value == null -> out.add(ParseResult(false, "总资产/待还金额被隐藏或存在歧义"))
                    else -> {
                        val target = round2(abs(value) * rule.balanceSign)
                        if (rule.packageName == "com.eastmoney.android.berlin" &&
                            !eastmoneyAssetConsistent(clean, target)
                        ) {
                            out.add(ParseResult(false, "总资产与证券市值/可用/理财资产之和不符，拒绝校准"))
                            continue
                        }
                        val delta = round2(target - account.amount)
                        if (abs(delta) >= 0.005) {
                            val txn = makeTxn(rule, account.name, "总资产抓屏", "资产校准",
                                target, listOf(BalanceDelta(account.name, delta)), clean, now)
                            if (seenKeys.add(txn.txn!!.dedupKey)) out.add(txn)
                        }
                    }
                }
            }

            // 2) 收益记录（独立存证，不改余额，避免与总资产重复计算）
            // 页内任意「昨日收益/当日盈亏」不等于本账户收益：收益总览/下钻/两融持仓的局部数值不得冒充总览收益。
            val profitPageText = clean.joinToString(" | ") { it.text }
            val profitPageAllowed = (!rule.profitRequiresBalanceAnchor || balanceAnchor != null) &&
                rule.profitPageExcludes.none { profitPageText.contains(it, true) }
            if (rule.profitAnchors.isNotEmpty() && profitPageAllowed) {
                val profitAnchor = findAnchor(clean, rule.profitAnchors, rule.anchorExcludes)
                if (profitAnchor != null) {
                    val profit = extractValue(profitAnchor, rule.profitAnchors, clean, rule, allowSigned = true)
                    if (profit != null && abs(profit) >= 0.005) {
                        val label = rule.profitAnchors.first { profitAnchor.text.contains(it, true) }
                        val txn = makeTxn(rule, account.name, "收益抓屏 · $label", "投资收益",
                            profit, emptyList(), clean, now, merchant = "$label（仅记录，不改余额）")
                        if (seenKeys.add(txn.txn!!.dedupKey)) out.add(txn)
                    }
                }
            }
        }
        return out
    }

    /** 长锚点优先，且排除按钮/提示行与互斥锚点，避免「查看更多总资产」抢占「总资产」「零钱通」抢占「零钱」。 */
    private fun findAnchor(
        clean: List<CaptureLine>,
        anchors: List<String>,
        anchorExcludes: List<String> = emptyList()
    ): CaptureLine? {
        val uiNoise = listOf("查看更多", "点击", "已显示", "刷新", "取消关联", "资产说明")
        for (a in anchors.sortedByDescending { it.length }) {
            clean.firstOrNull { line ->
                line.text.contains(a, true) &&
                    !uiNoise.any { n -> line.text.contains(n, true) } &&
                    !anchorExcludes.any { n -> line.text.contains(n, true) }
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
        // 部分锚点（如京东「我的账单」）同一行右侧是「总额度 32,100.00」等其他指标，只认正下方同列金额。
        // 表格锚点（东方财富新资产明细的当日盈亏）还必须按真实节点宽度判列、只取表头下最近一行。
        val nearestBelowOnly = rule.nearestBelowOnlyAnchors.any { anchor.text.contains(it, true) }
        val belowOnly = nearestBelowOnly || rule.belowOnlyAnchors.any { anchor.text.contains(it, true) }
        // 同行右侧：必须靠近锚点，禁止把远端另一列（如「家庭保障 2 份」）当成本项金额。
        val sameRow = if (belowOnly) emptyList() else eligible.filter { c ->
            abs(c.y - anchor.y) <= 45 && c.x > anchor.x + 20 && c.x - anchor.x <= rule.rightAlignMaxPx
        }.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()
        // 右对齐金额行（美团「全部待还」实测 691px，微信钱包「零钱/零钱通」同页右对齐）：
        // 仍要求计数单位排除且候选唯一。
        val rightAligned = if (!belowOnly && rule.balanceAnchors.any {
                it.contains("全部待还") || it == "零钱" || it == "零钱通"
            }) {
            eligible.filter { c ->
                abs(c.y - anchor.y) <= 45 && c.x - anchor.x in (rule.rightAlignMaxPx + 1)..(rule.rightAlignMaxPx + 440)
            }.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()
        } else emptyList()

        // 坐标全为 0 的纯文本调用：退化为锚点之后 1~3 行
        val textOnly = lines.all { it.x == 0 && it.y >= 0 }
        val belowRegion = eligible.filter { c ->
            val inColumn = if (textOnly) c.y > anchor.y && c.y - anchor.y <= 300
            else c.y >= anchor.y + 40 && c.y - anchor.y <= 180 && abs(c.x - anchor.x) <= 180
            // 锚点与候选之间若夹着别的指标标签（如「证券市值」），该金额属于下一组指标，不能配对给当前锚点。
            inColumn && !hasInterveningLabel(anchor, c, lines, rule)
        }
        val belowCells = if (nearestBelowOnly && belowRegion.isNotEmpty()) {
            // 表头实际节点范围决定它属于哪一列：右侧市值列即使顶边只差45px也不是同行/同列收益。
            val ownColumn = belowRegion.filter { sharesColumnSpan(anchor, it) }
            // 先确定紧挨表头的第一行（包括 --/0.00 等非数值单元格），再解析该行金额；
            // 若该行本身是占位符或无值，不能跳到股票/基金等更下方明细行拿另一个数。
            val firstRowY = ownColumn.minOfOrNull { it.y }
            if (firstRowY == null) emptyList() else ownColumn.filter { it.y == firstRowY }
        } else belowRegion
        val below = belowCells.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()

        // 同行与下一行同列合并判歧义：两个方向都出现金额且不同则一律拒绝，绝不猜。
        val candidates = (sameRow + below).distinct()
        val resolved = (candidates + rightAligned).distinct()
        if (hasMask && resolved.isEmpty()) return null
        return if (resolved.size == 1) resolved.first() else null
    }

    /** left/top 来自节点 bounds；right 为旧简化夹具缺省时退化为点坐标，真实采集始终带节点右边界。 */
    private fun rightEdge(line: CaptureLine): Int = if (line.right > line.x) line.right else line.x

    /** 金额节点与表头锚点横向范围有交集才属于同一列；跨到右侧「市值」列的点坐标/数值一律不算。 */
    private fun sharesColumnSpan(anchor: CaptureLine, candidate: CaptureLine): Boolean {
        val anchorRight = rightEdge(anchor)
        val candidateRight = rightEdge(candidate)
        return candidate.x <= anchorRight && candidateRight >= anchor.x
    }

    /** 锚点与下方同列金额之间夹着别的指标标签时，该金额归属于下一组指标，不可配对给当前锚点。 */
    private fun hasInterveningLabel(
        anchor: CaptureLine,
        candidate: CaptureLine,
        lines: List<CaptureLine>,
        rule: SnapshotRule
    ): Boolean {
        val labels = rule.excludeLabels + rule.balanceAnchors + rule.profitAnchors +
            listOf("证券市值", "持仓盈亏", "可用", "可取", "理财资产", "总资产", "当日盈亏", "仓位")
        return lines.any { l ->
            l !== anchor && l !== candidate &&
                l.y > anchor.y && l.y < candidate.y &&
                abs(l.x - anchor.x) <= 120 &&
                labels.any { w -> l.text.contains(w, true) }
        }
    }

    /**
     * 东方财富资产正证据：持仓/总资产标签可能有「(元)」、市值、可用资金等真机变体。
     * 出现任一分项列就读其同列(左对齐或右边界对齐的下一行/同行值)，读不到或歧义时拒绝，不能 fail-open。
     * 读到可用资金时须满足 总资产≈证券市值+可用+理财资产(未出现理财列视为0)；
     * 旧首页只有总资产+证券市值且未出现可用列时，总资产须严格高于持仓值，等于或更低不能区分持仓冒充故拒记。
     * 新「我的资产」表的市值/可用资金正例走恒等式；不能因收紧而误杀既有正常总览。
     */
    private fun eastmoneyAssetConsistent(lines: List<CaptureLine>, target: Double): Boolean {
        fun normalized(text: String): String =
            text.trim().replace(Regex("""\s+"""), " ").replace(Regex("""\s*[（(]元[）)]$"""), "")
        fun hasLabel(aliases: List<String>): Boolean = lines.any { normalized(it.text) in aliases }
        /** 别名按优先级取第一组真实出现的标签，避免页内无关「市值」卡污染已明确的「证券市值」列。 */
        fun valuesFor(aliases: List<String>): List<Double> {
            for (alias in aliases) {
                val out = mutableListOf<Double>()
                var present = false
                for (lab in lines) {
                    if (normalized(lab.text) != alias) continue
                    present = true
                    for (c in lines) {
                        if (c === lab) continue
                        val amount = parseAmount(c.text, allowSigned = false) ?: continue
                        val below = c.y >= lab.y + 40 && c.y - lab.y <= 95 && (
                            abs(c.x - lab.x) <= 60 ||
                                (rightEdge(lab) > lab.x && rightEdge(c) > c.x && abs(rightEdge(c) - rightEdge(lab)) <= 60)
                            )
                        val sameRow = abs(c.y - lab.y) <= 45 && (
                            (c.x > lab.x && c.x - lab.x <= 80) ||
                                (rightEdge(lab) > lab.x && rightEdge(c) > c.x && abs(rightEdge(c) - rightEdge(lab)) <= 60) ||
                                c.x >= lab.x + 300
                            )
                        if (below || sameRow) out.add(amount)
                    }
                }
                // 高优先级标签已出现但值不可读/歧义时立即返回空，绝不回退到低优先级别名的诱饵数值。
                if (present) return out.distinct()
            }
            return emptyList()
        }
        val securitiesLabels = listOf("证券市值", "市值")
        val availableLabels = listOf("可用", "可用资金")
        val wealthLabels = listOf("理财资产")
        val hasSecurities = hasLabel(securitiesLabels)
        val hasAvailable = hasLabel(availableLabels)
        val hasWealth = hasLabel(wealthLabels)
        // 正证据优先：没有任何可核对的持仓/资金列时，不再因出现裸「总资产」就 fail-open 绝对校准。
        if (!hasSecurities && !hasAvailable && !hasWealth) return false
        // 出现持仓/资金分项但读不到唯一证券市值：证据残缺或布局歧义，不能拿任意候选当总资产。
        val securities = valuesFor(securitiesLabels).singleOrNull() ?: return false
        if (hasAvailable) {
            val available = valuesFor(availableLabels).singleOrNull() ?: return false
            val wealth = if (hasWealth) valuesFor(wealthLabels).singleOrNull() ?: return false else 0.0
            return abs(target - (securities + available + wealth)) <= 0.02
        }
        val wealth = if (hasWealth) valuesFor(wealthLabels).singleOrNull() ?: return false else null
        if (wealth != null && target + 0.02 < securities + wealth) return false
        // 没读到可用资金列(旧首页)：总资产须严格大于持仓市值，不能把持仓值本身校准为总资产。
        return target > securities + 0.004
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
