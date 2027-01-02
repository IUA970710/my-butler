package com.example.butler.autobook

import java.security.MessageDigest
import java.util.Locale
import kotlin.math.abs

/**
 * 本地确定性识别规则引擎（纯 JVM，可单测）。
 *
 * 设计原则：
 * 1) 只对「白名单 App + 支付/账单结果页 + 明确金额 + 明确已有账户」落账；
 * 2) 任何歧义（多金额、账户不匹配、转账缺一端、置信度不足）一律不落账，只记诊断；
 * 3) 绝不自动新建账户，避免污染用户已验证的资产快照。
 */
object AutoBookRules {

    const val SMS_PACKAGE = "sms.bank"

    private data class AccountMatch(val account: String, val via: String, val bonus: Int)
    private data class TransferMatch(val from: String, val to: String, val via: String, val bonus: Int)

    /** 通用结果页正向信号。 */
    val POSITIVE_SCREEN = listOf(
        "支付成功", "交易成功", "付款成功", "支付完成", "已支付", "订单支付成功", "购买成功",
        "还款成功", "转账成功", "收款成功", "退款成功", "已退款", "支付凭证",
        "支付结果", "账单详情", "交易详情", "订单详情", "消费记录", "扣款成功",
        "提现成功", "已提现", "提现到账", "已支付", "支付完成", "已还款",
        "交易已完成", "银联交易详情", "当前状态",
        "已到账", "到账成功", "银行扣款", "支付通知", "交易通知"
    )

    /** 非结果页负向信号：命中即拒绝，防止在收银台/密码页误抓。 */
    val NEGATIVE_SCREEN = listOf(
        "支付失败", "交易失败", "付款失败", "取消支付", "已取消", "待支付", "未支付",
        "输入支付密码", "验证密码", "短信验证码", "收银台", "安全验证", "风控验证",
        "正在支付", "处理中", "订单失效", "支付超时", "确认支付", "立即支付", "放弃付款",
        // 钱包/额度总览页的「可用¥X / 收益率 / 分付」是授信额度与账户入口，不是消费或扣款结果。
        "可用¥", "可用￥", "可用额度", "分付", "支付分", "收益率", "亲属卡",
        // 京东首页/会员页营销文案「¥24.15万抽¥888」「今日必领」「PLUS会员」不是支付结果页。
        "万抽", "抽¥", "今日必领", "PLUS会员", "钻石会员"
    )

    /** 付款前收银台/确认页强信号：出现这些文案时还没有实际扣款，绝不能落账。 */
    private val PRE_PAYMENT_SIGNALS = listOf(
        "付款", "立即付款", "确认付款", "使用密码", "支付渠道说明", "信贷分期付款", "花呗分期"
    )

    /** 「支付成功得2积分 / 支付成功可领红包」是积分营销文案，不是支付结果态。 */
    private val PROMISE_RESULT_RX = Regex("""(?:支付|付款|交易|购买)(?:成功|完成)(?:可|再)?(?:得|享|送|领|赢|抽)""")
    /**
     * 权益待领取不是资金入账：京东订单列表「【返现金】您有一笔返现已到账,待领取」曾被当作收入。
     * 只忽略促销语义的到账句，不把整页判负（真实支付结果页也常带红包/抽奖宣传）。
     */
    private val BENEFIT_CLAIM_RX = Regex("""(?:返现金?|返利|奖励金?|红包|补贴|权益|优惠券?|京豆|金币|积分)[^。！？]{0,32}?(?:待领取|侍领取|待领|可领取|去领取|立即领取|点击领取|待使用|待生效|待激活|待提现)|(?:已到账|到账成功)[^。！？]{0,16}?(?:待领取|侍领取|可领取|待领)""")

    /** 独立结果态标题行（可同行带实付金额），如「支付成功」「支付成功￥9.92」。 */
    private val RESULT_HEADING_RX = Regex(
        """^(支付成功|交易成功|付款成功|支付完成|已支付|购买成功|还款成功|转账成功|收款成功|退款成功|订单支付成功)(?:\s*[!！:：,，、·\-—]?\s*[¥￥]?\s*[\d,]+(?:\.\d{1,2})?)?$"""
    )

    /** OCR 常把结果标题前的勾选图标识别成「。」等装饰标点，仅剥离标题边缘装饰，不动金额/文字。 */
    private val RESULT_HEADING_DECORATIONS = "。．.，,、·•✓✔√!！ "

    private fun cleanResultHeading(line: String): String =
        line.trim().trim { it in RESULT_HEADING_DECORATIONS }

    private fun isResultHeading(line: String): Boolean {
        val heading = cleanResultHeading(line)
        return heading.isNotEmpty() && RESULT_HEADING_RX.matches(heading) && !PROMISE_RESULT_RX.containsMatchIn(heading)
    }

    private fun isPromisedResult(line: String): Boolean = PROMISE_RESULT_RX.containsMatchIn(line)

    /** 供微信媒体门等调用方复用同一标题归一：前导装饰（。✓）、同行实付、支付完成/已支付/退款成功等不能各维护一份字面表。 */
    fun isPaymentResultHeading(line: String): Boolean = isResultHeading(line)

    /** 最高优先级：实际支付口径（主流记账工具共识：实付优先于订单金额）。 */
    private val ACTUAL_PAY_LABELS = listOf(
        "实付", "实付款", "实付金额", "实际支付", "实际付款", "支付金额", "付款金额",
        "扣款金额", "还款金额", "转账金额", "退款金额", "收款金额", "消费金额"
    )

    /** 次强金额标签：订单/交易总额。 */
    private val ORDER_AMOUNT_LABELS = listOf("订单金额", "交易金额", "合计", "总额", "共计", "人民币")

    /** 干扰金额标签：与强标签同屏时排除。 */
    private val NOISE_AMOUNT_LABELS = listOf(
        "原价", "优惠", "折扣", "立减", "红包", "优惠券", "抵用", "运费", "小计", "已省",
        "满减", "抵扣", "返现", "积分", "淘金币", "可选", "手续费", "利息", "分期金额",
        "累计待还", "月待还", "可用额度", "可取现金额"
    )

    /** 覆盖主流支付/电商/生活 App；包名可在设置页增减。 */
    val DEFAULT_PROFILES: List<AppProfile> = listOf(
        // 「零钱通」是账户名而非结果页信号，曾导致钱包总览页「可用¥3300.00」误记支出；只保留明细/凭证类结果信号。
        AppProfile("com.tencent.mm", "微信", listOf("支付成功", "交易成功", "转账成功", "收款成功", "退款成功", "提现成功", "账单详情", "支付凭证", "零钱明细", "财付通", "当前状态", "交易单号")),
        AppProfile("com.eg.android.AlipayGphone", "支付宝", listOf("支付成功", "交易成功", "还款成功", "转账成功", "退款成功", "账单详情", "支付凭证", "订单金额", "付款方式", "商品说明", "清算机构")),
        AppProfile("com.unionpay", "云闪付", listOf("支付成功", "交易成功", "还款成功", "账单详情")),
        AppProfile("com.jingdong.app.mall", "京东", listOf("支付成功", "订单提交成功", "订单支付成功", "白条支付", "账单详情", "还款成功", "交易成功", "已还款")),
        AppProfile("com.jd.jrapp", "京东金融", listOf("支付成功", "还款成功", "已还款", "账单详情", "白条支付", "交易成功")),
        AppProfile("com.meituan.waimai", "美团外卖", listOf("支付成功", "订单已支付", "订单提交成功", "交易成功")),
        // 真机取证：美团外卖实际包名是 takeoutnew，支付成功页也在此包内；
        // 仅配快照规则会让美团月付付款只校准余额、不记消费流水。
        AppProfile("com.sankuai.meituan.takeoutnew", "美团外卖", listOf("支付成功", "订单已支付", "订单提交成功", "交易成功")),
        AppProfile("com.sankuai.meituan", "美团", listOf("支付成功", "订单已支付", "交易成功", "账单详情")),
        // 真机淘宝闪购/饿了么共用 me.ele：ETA/OCR 早已支持，支付结果缺规则身份；历史已支付详情与刚支付文案重叠，Service 对该包只允许确认后落账。
        AppProfile("me.ele", "淘宝闪购（饿了么）", listOf("支付成功", "付款成功", "支付完成", "订单已支付", "交易成功")),
        // 真机拼多多包名是 com.xunmeng.pinduoduo；旧值 com.pinduoduo 会导致整条链路被 profileFor 拒绝。
        AppProfile("com.xunmeng.pinduoduo", "拼多多", listOf("支付成功", "订单支付成功", "交易成功")),
        AppProfile("com.ss.android.ugc.aweme", "抖音", listOf("支付成功", "订单支付成功", "交易成功", "退款成功")),
        // 真机取证：抖音月付支付成功页在独立壳包 com.larus.nova（白名单外则整链不触发）。
        AppProfile("com.larus.nova", "抖音", listOf("支付成功", "订单支付成功", "交易成功", "退款成功")),
        AppProfile("com.taobao.taobao", "淘宝", listOf("支付成功", "订单支付成功", "交易成功", "退款成功")),
        AppProfile("com.alibaba.wireless", "阿里", listOf("支付成功", "交易成功", "退款成功")),
        AppProfile("com.dianping.v1", "大众点评", listOf("支付成功", "订单已支付", "交易成功")),
        AppProfile("com.xiaomi.mipicks", "小米商城", listOf("支付成功", "订单支付成功", "交易成功")),
        AppProfile("com.bankcomm", "交通银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.chinamobile.cmbmobile", "招商银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.icbc", "工商银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.ccb.p2p", "建设银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.abchina", "农业银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.boc", "中国银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.chinamworld.bocmbci", "中国银行", listOf("交易成功", "支付成功", "转账成功", "还款成功", "交易详情")),
        AppProfile("com.eastmoney.android.berlin", "东方财富", listOf("银证转入成功", "银证转出成功", "买入成功", "卖出成功", "交易确认")),
        AppProfile(SMS_PACKAGE, "银行短信", listOf("支出", "收入", "消费", "扣款", "转账", "还款", "退款", "入账", "白条", "花呗", "尾号"))
    )

    /** 付款方式关键词 → 账户别名键（按特异性从高到低）。 */
    private val METHOD_KEYS: List<Pair<String, String>> = listOf(
        "京东白条" to "白条", "白条支付" to "白条", "白条" to "白条",
        "美团月付" to "美团月付", "抖音月付" to "抖音月付", "月付" to "月付",
        "花呗" to "花呗", "借呗" to "借呗",
        "余额宝" to "余额宝", "零钱通" to "零钱通",
        "京东小金库" to "小金库", "小金库" to "小金库",
        "数字人民币" to "数字人民币",
        "云闪付" to "云闪付",
        "微信零钱" to "零钱", "零钱" to "零钱",
        "支付宝余额" to "支付宝余额",
        "信用卡" to "信用卡", "贷记卡" to "信用卡",
        "储蓄卡" to "储蓄卡", "借记卡" to "储蓄卡",
        "余额" to "余额"
    )

    /** 别名键 → 账号名匹配规则（优先级从高到低）。 */
    private data class AliasRule(val keyword: String, val groupBlocking: Boolean = false, val groupPrefer: String? = null)

    private val ALIAS_RULES: Map<String, List<AliasRule>> = mapOf(
        "白条" to listOf(AliasRule("白条")),
        "抖音月付" to listOf(AliasRule("抖音月付")),
        "美团月付" to listOf(AliasRule("美团月付")),
        "月付" to listOf(AliasRule("月付")),
        "东方财富" to listOf(AliasRule("东方财富")),
        "支付宝基金" to listOf(AliasRule("支付宝基金")),
        "外汇黄金" to listOf(AliasRule("外汇黄金"), AliasRule("黄金")),
        "花呗" to listOf(AliasRule("花呗")),
        "借呗" to listOf(AliasRule("借呗")),
        "余额宝" to listOf(AliasRule("余额宝")),
        "零钱通" to listOf(AliasRule("零钱通")),
        "小金库" to listOf(AliasRule("小金库")),
        "数字人民币" to listOf(AliasRule("数字人民币"), AliasRule("数币")),
        "云闪付" to listOf(AliasRule("云闪付")),
        "零钱" to listOf(AliasRule("零钱"), AliasRule("微信")),
        "支付宝余额" to listOf(AliasRule("支付宝"), AliasRule("余额")),
        "信用卡" to listOf(AliasRule("信用卡"), AliasRule("信用", groupPrefer = "信用账户（负债）")),
        "储蓄卡" to listOf(AliasRule("储蓄卡"), AliasRule("借记卡")),
        "余额" to listOf(AliasRule("支付宝"), AliasRule("余额"))
    )

    /** 分类仅用于流水展示与检索，不改动 AssetStore 分组。 */
    private val CATEGORY_RULES: List<Pair<String, List<String>>> = listOf(
        "餐饮外卖" to listOf(
            "外卖", "美团", "饿了么", "餐饮", "餐厅", "饭店", "菜馆", "饭馆", "食堂", "小吃", "快餐", "夜宵",
            "面馆", "粉面", "拉面", "烩面", "汤粉", "米粉", "米线", "螺蛳粉", "炒饭", "盖饭", "饺子", "馄饨",
            "包子", "烧烤", "火锅", "麻辣烫", "冒菜", "汉堡", "炸鸡", "披萨", "寿司", "粥铺", "奶茶", "咖啡",
            "茶饮", "烘焙", "甜品", "肯德基", "麦当劳", "星巴克",
            "牛肉饭", "烤肉饭", "拌饭", "盖浇", "便当", "爆炒", "小炒", "黄焖鸡", "麻辣香锅", "麻辣拌", "炒粉", "炒面",
            // 主食类店名/菜品：外卖回填后须压过渠道名「京东」，避免归入购物消费。
            "木桶饭", "土豆饭", "牛腩饭", "排骨饭", "卤肉饭", "鸡腿饭", "烧腊饭", "肥牛饭", "盖浇饭", "汤饭", "饭馆"
        ),
        // 机票结果页常只显示航司名（如「XX航空」）而不出现「机票」，航司/航班/民航词同样属于交通出行。
        "交通出行" to listOf("打车", "滴滴", "地铁", "公交", "高铁", "机票", "火车", "加油", "停车", "共享单车", "航空", "航班", "民航", "航司"),
        "购物消费" to listOf("京东", "淘宝", "天猫", "拼多多", "超市", "商城", "便利店", "服饰", "数码", "DeepSeek", "深度求索",
            // 电商通用结果信号：抖音月付「购买成功」页无渠道名，具体商品名也不含业态词，归购物消费而非其他支出。
            "购买成功", "抖音月付", "确认收货"),
        "生活缴费" to listOf("水电", "燃气", "话费", "宽带", "物业", "学费", "房租", "医保", "社保", "缴费", "税务", "缴税", "税款"),
        "娱乐休闲" to listOf("电影", "游戏", "会员", "视频", "音乐", "旅游", "酒店"),
        "医疗健康" to listOf("医院", "药房", "药店", "挂号", "体检", "诊所"),
        "转账还款" to listOf("还款", "转账", "转入", "转出", "提现", "零钱充值", "余额充值", "红包"),
        "退款收入" to listOf("退款", "退货", "收款", "工资", "报销", "到账")
    )

    /** 页面文本指纹（与流水 evidence 同源，供「同一结果页防重复落账」使用）；保留原始顺序供审计。 */
    fun evidenceOf(lines: List<String>): String =
        lines.map { normalize(it) }.filter { it.isNotEmpty() }.distinct().joinToString(" | ").take(600)

    /** 防重比较用顺序无关的多重集合：同一帧仅 OCR 节点返回顺序不同，不得视为另一笔支付。 */
    fun canonicalEvidenceOf(evidence: String): String =
        evidence.split(" | ").map { it.trim() }.filter { it.isNotEmpty() }.distinct().sorted().joinToString(" | ")

    /** 支付凭证页上的高熵十六进制引用（如交易/会话锚点）；仅用于本机同单防重，不落日志、不上传。 */
    private val RECEIPT_REFERENCE_RX = Regex("""(?i)(?<![0-9a-f])[0-9a-f]{24,}(?![0-9a-f])""")

    fun receiptReferences(evidence: String): Set<String> =
        RECEIPT_REFERENCE_RX.findAll(evidence).map { it.value.lowercase(Locale.ROOT) }.toSet()

    /**
     * 落账/OCR驻留登记只在真正已落账或 Store 命中去重时发生；配置未启用、账户未匹配、暂存/恢复失败必须允许原页面重试。
     */
    fun shouldRememberPaymentReceipt(committed: Boolean, reason: String, holdOcrPkg: String?, stableReceiptKey: String?): Boolean =
        committed || (isOcrPageDedupReason(reason) && (holdOcrPkg != null || stableReceiptKey != null))

    /**
     * 京东白条等完整结果页可能没有高熵交易号，且重访时抽奖/推荐尾部会变化；只认稳定的结果标题与渠道付款行生成重访凭据。
     * 这不是新的账户权限，只用于本进程支付会话防同一结果页重放；必须与本笔入参金额一致，普通订单列表/营销页面不生成。
     */
    private val RESULT_CHANNEL_PAY_RX = Regex("""(白条付款|白条支付|京东支付|微信支付|支付宝付款|花呗付款|银行卡付款|云闪付付款|美团月付付款|抖音月付付款)\s*[¥￥]\s*([\d,]+(?:\.\d{1,2})?)""")
    fun stablePaymentReceiptKey(txn: AutoTxn): String? {
        if (txn.packageName != "com.jingdong.app.mall" || txn.kind != TxKind.EXPENSE) return null
        val clean = canonicalEvidenceOf(txn.evidence).split(" | ").map { it.trim() }.filter { it.isNotEmpty() }
        if (clean.none { it == "支付成功" || it == "订单支付成功" || it == "交易成功" || it == "付款成功" }) return null
        val m = clean.asSequence().mapNotNull { RESULT_CHANNEL_PAY_RX.find(it) }.firstOrNull() ?: return null
        val paid = m.groupValues[2].replace(",", "").toDoubleOrNull() ?: return null
        if (abs(paid - txn.amount) > 0.005) return null
        return listOf(txn.packageName, "jd-ocr-result-v1", m.groupValues[1], String.format(Locale.US, "%.2f", paid), txn.fromAccount, txn.toAccount).joinToString("|")
    }

    /** 观察到新的收银台/确认支付/密码页才是新支付旅程，可清上一笔结果页的会话凭据；订单列表/历史结果页不清。 */
    fun isFreshCheckoutObservation(lines: List<String>): Boolean {
        val clean = lines.map { normalize(it) }.filter { it.isNotEmpty() }
        if (clean.isEmpty()) return false
        if (clean.any { isResultHeading(it) || it.contains("支付成功") || it.contains("付款成功") || it.contains("交易成功") }) return false
        val joined = clean.joinToString(" | ")
        // 「立即支付」也会出现在待付款订单列表的每个按钮上，不能单独证明新支付旅程；只认可确认/收银台/密码等明确阶段。
        return listOf("收银台", "确认支付", "输入支付密码", "使用密码", "选择支付方式", "应付金额", "应付总额",
            "提交订单", "确认订单", "支付渠道说明", "信贷分期付款").any { joined.contains(it) }
    }

    /** 同一完整结果页重访的会话驻留窗口；真实新支付须在收银台/确认页重新开启，不靠等窗口过期猜复购。 */
    const val OCR_RECEIPT_REPLAY_MS = 2 * 60 * 60_000L

    fun profileFor(packageName: String): AppProfile? =
        DEFAULT_PROFILES.firstOrNull { it.packageName == packageName }

    /**
     * 核心解析。
     * @param lines 从屏幕/短信采集的有序文本行
     * @param packageName 来源包名（或 [SMS_PACKAGE]）
     * @param accounts 用户本机已有账户（AssetStore 当前快照）
     * @param minConfidence 置信度门槛
     */
    fun analyze(
        lines: List<String>,
        packageName: String,
        accounts: List<AccountRef>,
        minConfidence: Int = 75,
        now: Long = System.currentTimeMillis()
    ): ParseResult {
        val profile = profileFor(packageName) ?: return ParseResult(false, "未在白名单: $packageName")
        val clean = lines.map { normalize(it) }.filter { it.isNotEmpty() }.distinct()
        if (clean.isEmpty()) return ParseResult(false, "无可读文本")
        val joined = clean.joinToString(" | ")

        // 1. 负向信号优先：绝不在非结果页落账。
        val neg = NEGATIVE_SCREEN.firstOrNull { joined.contains(it) }
        if (neg != null) return ParseResult(false, "负向界面信号: $neg")

        // 1b. 付款前收银台/确认页：按钮「付款」、密码/支付渠道选择等出现且无独立结果态标题时拒绝。
        // 支付宝确认页把「支付成功得2积分」当积分宣传，不能用它判定已付款。
        val hasResultHeading = clean.any { isResultHeading(it) }
        if (!hasResultHeading && (
                clean.any { it.trim() in PRE_PAYMENT_SIGNALS } ||
                listOf("支付渠道说明", "使用密码", "信贷分期付款").any { joined.contains(it) }
            )
        ) return ParseResult(false, "付款前收银台/确认页")

        // 2. 正向结果页信号（App 专属或通用）；积分营销文案不算结果态。
        val hints = profile.screenHints + POSITIVE_SCREEN
        // 在整页事务文本上剔除『权益…待领取』片段：OCR把营销拆成相邻两行时仍不把其中的已到账当入账；其他真实支付行保留。
        val hintText = BENEFIT_CLAIM_RX.replace(joined, " ")
        val hitHint = hints.firstOrNull { hint -> hintText.split(" | ").any { line -> line.contains(hint) && !isPromisedResult(line) } }
        if (hitHint == null) return ParseResult(false, "非结果页（未命中场景信号）")

        // 3. 金额提取（分层，歧义即拒绝）。
        val amountResult = extractAmount(clean) ?: return ParseResult(false, "未提取到唯一金额")
        val amount = amountResult.first
        val amountTier = amountResult.second

        // 4. 账目方向。权益到账若有支付成功标题仍是消费；无标题且方向不明则拒绝，绝不静默落成支出。
        val kind = detectKind(joined) ?: return ParseResult(false, "到账权益方向不明确，未记账")
        val transfer = kind == TxKind.TRANSFER

        // 5. 账户解析（必须已存在，绝不自动新建）。
        val accountResult = if (transfer) {
            resolveTransfer(clean, joined, accounts)
        } else {
            val primary = resolvePrimaryAccount(clean, joined, accounts)
            primary?.let { TransferMatch(it.account, it.account, it.via, it.bonus) }
        }
        if (accountResult == null) {
            return ParseResult(false, if (transfer) "转账/还款账户端无法唯一匹配" else "付款账户无法唯一匹配（需先在财务统计建好账户）")
        }
        val (fromAccount, toAccount, _, accountBonus) = accountResult

        // 6. 置信度门槛。
        var confidence = 55
        if (profile.screenHints.any { joined.contains(it) }) confidence += 20
        else confidence += 8
        confidence += when (amountTier) { 4 -> 12; 3 -> 10; 2 -> 8; else -> 0 }
        confidence += accountBonus
        val merchant = extractMerchant(clean, profile.label)
        if (merchant != profile.label) confidence += 6
        if (confidence < minConfidence) return ParseResult(false, "置信度不足($confidence<$minConfidence)", confidence = confidence)

        // 7. 余额修正量：资产/负债统一口径（负=债务，totals() 自动算净资产）。
        val deltas = when (kind) {
            TxKind.EXPENSE -> listOf(BalanceDelta(fromAccount, -amount))
            TxKind.INCOME, TxKind.REFUND -> listOf(BalanceDelta(toAccount, amount))
            TxKind.TRANSFER -> listOf(BalanceDelta(fromAccount, -amount), BalanceDelta(toAccount, amount))
            // 资产校准由 AutoBookSnapshot 直接计算 delta，不经过支付结果页解析。
            TxKind.BALANCE_SYNC, TxKind.PROFIT_SNAPSHOT -> emptyList()
        }

        // 分类以屏幕文本为主、App 标签兜底：美团外卖即使支付页未写「外卖/美团」也稳定归入「餐饮外卖」。
        val category = classify("$joined | ${profile.label}", kind)
        val evidence = evidenceOf(clean)
        val dedupKey = dedupKey(packageName, kind, amount, fromAccount, toAccount, evidence)
        val txn = AutoTxn(
            id = "ab_${now}_${dedupKey.take(12)}",
            ts = now,
            packageName = packageName,
            appName = profile.label,
            screen = hitHint,
            kind = kind,
            amount = amount,
            merchant = merchant,
            category = category,
            fromAccount = fromAccount,
            toAccount = toAccount,
            deltas = deltas,
            confidence = confidence,
            dedupKey = dedupKey,
            evidence = evidence
        )
        return ParseResult(true, "ok", txn, confidence)
    }

    /**
     * 无障碍树已先被完整解析但仍缺少金额/账户时才允许对同帧做一次离线OCR补充：
     * 命中支付结果标题且失败原因是可见字段缺失，排除付款前、负向结果与普通聊天。
     * 只返回“可补读”决策；调用方仍须在AutoBookOcr支持范围内，OCR像素仍必须经过原有账号、金额、方向、去重与质量规则，不直接改账。
     */
    /** 已由OCR页面识别出的同一笔交易；身份是语义字段，不含随机id/时间/会抖动的OCR展示串。 */
    data class OcrPageHold(val pkg: String, val txnIdentity: String)

    enum class OcrHoldVerdict { NONE, SAME_PAGE_DUPLICATE, NEW_TRANSACTION }

    /** 同源同向同额同账户；携带回执引用时必须以同一引用为证，不同引用/新金额/新账户均是新交易。 */
    fun ocrTxnIdentity(txn: AutoTxn): String = listOf(
        txn.packageName, txn.kind.name, String.format(Locale.US, "%.2f", txn.amount),
        txn.fromAccount, txn.toAccount, receiptReferences(txn.evidence).sorted().joinToString(",")
    ).joinToString("|")

    /**
     * 纯驻留状态机：OCR页成功后只按具体交易身份判同页，不再“同包就拦”。
     * 驻留本身可跨过默认去重窗/树签名抖动而续存；新金额、新账户或新回执引用必须放行并替换旧驻留。
     */
    fun ocrHoldVerdict(hold: OcrPageHold?, packageName: String, txn: AutoTxn): OcrHoldVerdict = when {
        hold == null || hold.pkg != packageName -> OcrHoldVerdict.NONE
        hold.txnIdentity == ocrTxnIdentity(txn) -> OcrHoldVerdict.SAME_PAGE_DUPLICATE
        else -> OcrHoldVerdict.NEW_TRANSACTION
    }

    /** 页面切换信号：同包但已不再呈支付结果表面时解除；同包仍驻留时由具体交易身份决定放行/去重。 */
    fun retainedOcrHold(held: OcrPageHold?, packageName: String, lines: List<String>): OcrPageHold? =
        held?.takeIf { it.pkg == packageName && isPaymentResultSurface(lines, packageName) }

    /** Store返回这两种原因都说明同一笔已经在账：首次OCR恰逢历史流水也要登记驻留，否则超窗后会重复落账。 */
    fun isOcrPageDedupReason(reason: String): Boolean =
        reason == "证据去重命中" || reason == "同来源同金额时间窗去重"

    /**
     * 只有树自己出现独立支付结果标题才是补读表面。普通已完成订单详情（订单详情+商品总价+完成）不是支付弹层证据：
     * 对旧单OCR会读到旧实付/付款方式，超窗后再记一次；不能用通用订单锚点推断。
     * 微信补读明确不做（其真实结果仍走树<3的既有OCR入口），普通聊天气泡“支付成功”也不算。
     */
    fun isPaymentResultSurface(lines: List<String>, packageName: String): Boolean {
        if (profileFor(packageName) == null) return false
        val clean = lines.map { normalize(it) }.filter { it.isNotEmpty() }.distinct()
        if (clean.isEmpty()) return false
        val joined = clean.joinToString(" | ")
        if (NEGATIVE_SCREEN.any { joined.contains(it) }) return false
        if (!clean.any { isResultHeading(it) }) return false
        // 付款前/承诺型语句不得做补读表面（NEGATIVE/PROMISE已在标题判定内，付款信号兜底防标题混排）。
        return !(clean.any { it.trim() in PRE_PAYMENT_SIGNALS } ||
            listOf("支付渠道说明", "使用密码", "信贷分期付款").any { joined.contains(it) })
    }

    fun needsOcrAfterTreeMiss(lines: List<String>, packageName: String, reason: String): Boolean {
        if (profileFor(packageName) == null || packageName == "com.tencent.mm") return false
        if (reason != "未提取到唯一金额" && !reason.startsWith("付款账户无法唯一匹配")) return false
        return isPaymentResultSurface(lines, packageName)
    }

    /** 纯决策：入口树不足/订单详情已走OCR时绝不再补读；仅未走入口OCR且树解析缺字段时补一次。 */
    fun needsSupplementalOcr(
        lines: List<String>, packageName: String, reason: String, ocrAtEntry: Boolean, ocrSupported: Boolean
    ): Boolean = !ocrAtEntry && ocrSupported && needsOcrAfterTreeMiss(lines, packageName, reason)

    /** 优惠/减免行拆成独立节点时的负号金额，如「支付优惠」+「-¥0.01」。 */
    private val NEGATIVE_AMOUNT_RX = Regex("""[-−–—]\s*[¥￥$]""")

    /** 渠道直付句式：「白条付款¥15.99」「微信支付¥28.50」，等同于实付口径。 */
    private val CHANNEL_PAY_AMOUNT_RX = Regex("""(?:付款|支付|扣款|扣费)\s*[¥￥]\s*([\d,]+(?:\.\d{1,2})?)""")

    /** 实付标签后直接跟金额（可带冒号），用于从含同行优惠的长句中只取实付。 */
    private val EXPLICIT_PAY_AMOUNT_RX = Regex(
        "(?:" + ACTUAL_PAY_LABELS.sortedByDescending { it.length }.joinToString("|") { Regex.escape(it) } + ")" +
            """\s*[：:]?\s*[¥￥]\s*([\d,]+(?:\.\d{1,2})?)"""
    )

    private val NEGATED_PAY_PREFIXES = listOf("未", "待", "应", "需", "无需", "取消", "免")

    private fun payAmounts(rx: Regex, normalized: String): List<Double> =
        rx.findAll(normalized).mapNotNull { m ->
            val before = normalized.substring(0, m.range.first).takeLast(6).trimEnd()
            if (NEGATED_PAY_PREFIXES.any { before.endsWith(it) }) return@mapNotNull null
            val v = m.groupValues[1].replace(",", "").toDoubleOrNull() ?: return@mapNotNull null
            v.takeIf { it > 0.0 && it <= 10_000_000.0 }
        }.toList()

    /**
     * 从一行中取明确标注的实付金额，不把同一行后面的优惠额当候选。
     * 真机京东可把两者并成同一节点：「白条付款¥15.28，共优惠¥0.02」（也可能没有优惠后缀）。
     * 先认「实付/实付金额/实际支付…」等标签（含冒号写法），再认「白条付款/微信支付…」渠道直付。
     * 同类明确金额若互相矛盾则返回 null，交给上层按歧义拒绝，绝不猜优惠后的数字。
     */
    private fun explicitPayAmount(line: String): Double? {
        val normalized = normalizeSpokenAmount(line)
        val explicit = payAmounts(EXPLICIT_PAY_AMOUNT_RX, normalized).distinct()
        if (explicit.isNotEmpty()) return explicit.singleOrNull()
        return payAmounts(CHANNEL_PAY_AMOUNT_RX, normalized).distinct().singleOrNull()
    }

    /** 判断行是否只是优惠/减免标签（用于跨行金额归组）。 */
    private fun isNoiseLine(line: String): Boolean = NOISE_AMOUNT_LABELS.any { line.contains(it) }

    private fun headingAmount(line: String): Double? {
        if (!isResultHeading(line)) return null
        val m = Regex("""[¥￥]\s*([\d,]+(?:\.\d{1,2})?)$""").find(line.trim()) ?: return null
        return m.groupValues[1].replace(",", "").toDoubleOrNull()
    }

    /** OCR 丢货币符号后的裸金额行：整行必须是两位小数金额，才允许在已确证结果页内兜底。 */
    private val BARE_RESULT_AMOUNT_RX = Regex("""^(\d{1,7}(?:,\d{3})*)\.(\d{2})$""")

    /** 真实支付结果页：标题同行金额或紧随其后的首个货币金额即实付额，优先于订单总额明细。 */
    private fun resultPayAmount(lines: List<String>): Double? {
        val idx = lines.indexOfFirst { isResultHeading(it) }
        if (idx < 0) return null
        headingAmount(lines[idx])?.let { return it }
        val bare = LinkedHashSet<Double>()
        for (j in idx + 1 until minOf(idx + 4, lines.size)) {
            val l = lines[j]
            explicitPayAmount(l)?.let { return it }
            if (isNoiseLine(l) || NEGATIVE_AMOUNT_RX.containsMatchIn(l)) continue
            if (ORDER_AMOUNT_LABELS.any { l.contains(it) }) break
            if (l.contains("¥") || l.contains("￥")) {
                firstAmount(l)?.takeIf { it > 0.0 }?.let { return it }
            }
            // ML Kit 偶发把大号货币符号整个漏识（真机微信医保页：标题成「。支付成功」，金额行只剩独立两位小数）。
            // 只在独立结果态标题后、无标签/无货币候选时收集整行裸两位小数；多个不同金额仍按歧义拒绝。
            val bareMatch = BARE_RESULT_AMOUNT_RX.matchEntire(l.trim()) ?: continue
            val value = (bareMatch.groupValues[1].replace(",", "") + "." + bareMatch.groupValues[2]).toDoubleOrNull() ?: continue
            if (value > 0.0 && value <= 10_000_000.0) bare.add(value)
        }
        return bare.singleOrNull()
    }

    /** @return Pair(金额, 分层 4=实付标签 3=订单总额 2=¥符号 1=弱金额标签) */
    private fun extractAmount(lines: List<String>): Pair<Double, Int>? {
        val candidates = mutableListOf<Triple<Double, Int, String>>()
        val discountCandidates = mutableListOf<Triple<Double, Int, String>>()
        val resultPay = resultPayAmount(lines)
        var lastDiscountLine = -1
        for (i in lines.indices) {
            val line = lines[i].take(160)
            // 同一行同时写实付与优惠时，明确标注的实付是无歧义的最高优先级；先取它，
            // 不能让「共优惠¥0.02」把整行标成噪声，也不能再让 firstAmount 取出优惠额。
            val explicitPaid = explicitPayAmount(line)
            if (explicitPaid != null) {
                candidates.add(Triple(explicitPaid, 4, line))
                continue
            }
            val noise = isNoiseLine(line)
            if (noise) lastDiscountLine = i
            val value = firstAmount(line) ?: continue
            if (value <= 0.0 || value > 10_000_000.0) continue
            val actual = ACTUAL_PAY_LABELS.any { line.contains(it) }
            val order = ORDER_AMOUNT_LABELS.any { line.contains(it) }
            val currency = line.contains("¥") || line.contains("￥") || line.contains("CNY", true) || line.contains("RMB", true)
            val weak = line.contains("金额") || line.contains("元")
            val tier = when {
                actual && !noise -> 4
                resultPay != null && value == resultPay && !noise -> 4
                order && !noise -> 3
                currency && !noise -> 2
                weak && !noise && line.contains('.') -> 1
                else -> continue
            }
            // 优惠/减免在支付页常被拆成独立节点，且中间可能夹图标文本：
            // 「支付优惠 | arrow-black | -¥0.01」或「支付优惠 | ¥0.01」。
            // 负号金额、或紧跟优惠标签后 2 行内的弱/货币金额归入优惠候选，
            // 消费一次即清零，避免波及后面的实付金额；无实付候选时才回退优惠候选。
            val nearDiscountLabel = lastDiscountLine >= 0 && i - lastDiscountLine <= 2 &&
                tier <= 2 && !actual && !order
            val isDiscount = NEGATIVE_AMOUNT_RX.containsMatchIn(line) || nearDiscountLabel
            val pool = if (isDiscount) discountCandidates else candidates
            pool.add(Triple(value, tier, line))
            if (nearDiscountLabel) lastDiscountLine = -1
        }
        val pool = if (candidates.isNotEmpty()) candidates else discountCandidates
        if (pool.isEmpty()) return null
        val bestTier = pool.maxOf { it.second }
        val top = pool.filter { it.second == bestTier }.map { it.first }.distinct()
        if (top.size != 1) return null // 同层多金额 → 歧义，拒绝
        return top.first() to bestTier
    }

    /** 从单行抽取首个合理金额：支持 ¥ / 逗号千分位 / 全角数字 / 小数。 */
    private fun firstAmount(line: String): Double? {
        val normalized = normalizeSpokenAmount(line)
        val rx = Regex("""(?:[¥￥$]\s*)?(\d{1,7}(?:,\d{3})*(?:\.\d{1,2})?)""")
        for (m in rx.findAll(normalized)) {
            val before = normalized.substring(0, m.range.first).takeLast(14)
            val after = normalized.substring(m.range.last + 1).take(8)
            // 排除尾号/卡号/订单号/日期等非金额数字
            if (listOf("尾号", "卡号", "账号", "订单号", "交易号", "编号", "日期", "时间", "单号")
                    .any { before.contains(it) }) continue
            if (after.startsWith("号") || after.startsWith("账户") || after.startsWith("月") || after.startsWith("日")) continue
            // 「¥24.15万抽¥888」是抽奖噱头量级，不是金额；紧跟万/亿的数字一律跳过。
            if (after.startsWith("万") || after.startsWith("亿")) continue
            val token = m.groupValues[1].replace(",", "")
            val v = token.toDoubleOrNull() ?: continue
            if (v > 0.0 && v <= 10_000_000.0) return v
        }
        return null
    }

    private fun detectKind(joined: String): TxKind? {
        // 去掉「返现待领取」等权益营销整体，不能让其中的「到账成功/已到账/收入」参与方向判定；真实交易字段仍保留。
        val transactionText = BENEFIT_CLAIM_RX.replace(joined, " ")
        if (transactionText.contains("退款成功") || transactionText.contains("已退款") || transactionText.contains("退款到账")) return TxKind.REFUND
        if (transactionText.contains("还款成功") || transactionText.contains("已还款") || transactionText.contains("还白条") ||
            transactionText.contains("还花呗") || transactionText.contains("还信用卡") || transactionText.contains("转账成功") ||
            transactionText.contains("转入成功") || transactionText.contains("转出成功") || transactionText.contains("提现成功") ||
            transactionText.contains("已提现") || transactionText.contains("提现到账")) return TxKind.TRANSFER
        val payTitle = listOf("支付成功", "付款成功", "购买成功", "交易成功", "已支付", "订单支付成功").any { transactionText.contains(it) }
        if (transactionText.contains("收款成功") || transactionText.contains("已收款") ||
            transactionText.contains("收入") || transactionText.contains("入账") ||
            transactionText.contains("工资") || transactionText.contains("报销")) return TxKind.INCOME
        val creditBenefit = listOf("京豆", "红包", "优惠券", "抽", "会员", "积分").any { transactionText.contains(it) }
        if (transactionText.contains("到账成功") || transactionText.contains("已到账")) {
            return when {
                !creditBenefit -> TxKind.INCOME
                payTitle -> TxKind.EXPENSE // 真实支付结果页同屏有「红包已到账」促销，不改变消费方向。
                else -> null // 只剩权益到账但无独立支付结果：证据不够，拒绝，不得记成收入或支出。
            }
        }
        return TxKind.EXPENSE
    }

    /** 解析主账户：必须命中已有账户且唯一。 */
    private fun resolvePrimaryAccount(
        lines: List<String>,
        joined: String,
        accounts: List<AccountRef>
    ): AccountMatch? {
        if (accounts.isEmpty()) return null
        // 1) 屏幕上直接出现完整账户名，最可靠。
        // 「返现金」「现金红包」「可取现金额」里的现金是营销词素，不是用户拥有名为「现金」的账户。
        val accountText = joined.replace(Regex("""返现金|返现红包|现金红包|现金奖励|可取现金额|取现金额"""), "")
        val exact = accounts.filter { it.name.isNotBlank() && accountText.contains(it.name, true) }
        if (exact.size == 1) return AccountMatch(exact.first().name, "exact", 18)

        // 2) 付款方式标签行优先。
        val methodLine = lines.firstOrNull { l ->
            listOf("付款方式", "支付方式", "支付渠道", "扣款方式", "扣款账户", "使用", "来自", "付款账户").any { l.contains(it) }
        }
        val searchText = if (methodLine != null) "$methodLine | $joined" else joined
        for ((keyWord, aliasKey) in METHOD_KEYS) {
            if (!searchText.contains(keyWord, true)) continue
            val match = matchAlias(aliasKey, accounts)
            if (match != null) return match
        }
        return null
    }

    /** 解析转账/还款的两端账户：任一端不唯一即拒绝。 */
    private fun resolveTransfer(
        lines: List<String>,
        joined: String,
        accounts: List<AccountRef>
    ): TransferMatch? {
        if (accounts.isEmpty()) return null
        val targetAlias = when {
            joined.contains("还白条") || joined.contains("白条还款") -> "白条"
            joined.contains("还花呗") || joined.contains("花呗还款") -> "花呗"
            joined.contains("还信用卡") || joined.contains("信用卡还款") -> "信用卡"
            joined.contains("提现成功") || joined.contains("已提现") || joined.contains("提现到账") -> "储蓄卡"
            joined.contains("余额宝") -> "余额宝"
            joined.contains("零钱通") -> "零钱通"
            else -> null
        }
        // 到账/收款行里若明确写出完整账户名，优先精确命中（多张储蓄卡时避免别名歧义）。
        val toLine = lines.firstOrNull { l ->
            listOf("到账账户", "收款账户", "转入账户", "提现至", "收款银行", "到账银行").any { l.contains(it) }
        }
        val exactTo = if (toLine != null) accounts.filter { it.name.isNotBlank() && toLine.contains(it.name, true) } else emptyList()
        val to: AccountMatch? = when {
            exactTo.size == 1 -> AccountMatch(exactTo.first().name, "exact", 18)
            targetAlias != null -> matchAlias(targetAlias, accounts)
            else -> {
                val exact = accounts.filter { it.name.isNotBlank() && joined.contains(it.name, true) }
                if (exact.size == 1) AccountMatch(exact.first().name, "exact", 18) else null
            }
        }
        if (to == null) return null

        val methodLine = lines.firstOrNull { l ->
            listOf("付款方式", "支付方式", "扣款方式", "扣款账户", "转出", "付款账户", "使用").any { l.contains(it) }
        }
        val fromText = if (methodLine != null) "$methodLine | $joined" else joined
        var from: AccountMatch? = null
        // 优先：扣款行里直接出现完整账户名。
        val exactFrom = accounts.filter { it.name.isNotBlank() && fromText.contains(it.name, true) && it.name != to.account }
        if (exactFrom.size == 1) {
            from = AccountMatch(exactFrom.first().name, "exact", 18)
        }
        if (from == null) for ((keyWord, aliasKey) in METHOD_KEYS) {
            if (!fromText.contains(keyWord, true)) continue
            if (aliasKey == targetAlias) continue // 避免收付款两端落到同一账户
            val m = matchAlias(aliasKey, accounts) ?: continue
            if (m.account == to.account) continue
            from = m
            break
        }
        if (from == null) {
            // 目标以外只剩一个账户时也不猜：必须命中文案线索。
            return null
        }
        return TransferMatch(from.account, to.account, "transfer:${from.via}+${to.via}", minOf(from.bonus, to.bonus))
    }

    /** 别名唯一匹配；多条命中视为歧义，绝不降级猜一个。 */
    private fun matchAlias(aliasKey: String, accounts: List<AccountRef>): AccountMatch? {
        val rules = ALIAS_RULES[aliasKey] ?: return null
        for (rule in rules) {
            val hits = accounts.filter { acc ->
                val nameHit = acc.name.contains(rule.keyword, true)
                val groupHit = rule.groupPrefer == null || acc.group.contains(rule.groupPrefer)
                val blockHit = !rule.groupBlocking || !acc.group.contains("信用账户")
                nameHit && groupHit && blockHit
            }
            if (hits.size == 1) {
                return AccountMatch(hits.first().name, "alias:$aliasKey", 12)
            }
            // 多条命中时不再降级模糊匹配，直接视为歧义。
            if (hits.size > 1) return null
        }
        return null
    }

    private val DISH_NOISE = listOf(
        "支付", "订单", "金额", "优惠", "红包", "配送", "运费", "包装", "合计", "实付", "付款",
        "账户", "月付", "花呗", "白条", "发票", "评价", "退款", "备注", "预计", "送达", "商家",
        "商户", "神券", "满减", "立减", "折扣", "余额", "银行", "信用卡", "交易", "状态", "编号"
    )

    private fun extractMerchant(lines: List<String>, fallback: String): String {
        var shop = ""
        for (line in lines) {
            val m = Regex("""(?:商户|收款方|商家|收款人|交易对方|商品名称|订单名称)\s*[:：]?\s*([^\s|]{2,30})""")
                .find(line) ?: continue
            val v = m.groupValues[1].trim().trim('"', '「', '」')
            if (v.isNotBlank() && !v.all { it.isDigit() }) { shop = v; break }
        }
        val dish = extractDishSummary(lines.filterNot { shop.isNotBlank() && it.contains(shop) })
        val parts = listOf(shop, dish).filter { it.isNotBlank() }
        return if (parts.isEmpty()) fallback else parts.joinToString(" · ").take(60)
    }

    /** 供跨屏账户补全使用：走与 analyze 完全相同的唯一金额提取，歧义返回 null。 */
    fun extractedAmount(lines: List<String>): Double? =
        extractAmount(lines.map { normalize(it) }.filter { it.isNotEmpty() }.distinct())?.first

    /** 同屏菜品/商品摘要：有明确标签或「菜名 ×N」才取，避免把优惠/券/金额误当吃了什么。 */
    private fun extractDishSummary(lines: List<String>): String {
        val out = mutableListOf<String>()
        for (raw in lines) {
            val line = raw.trim().take(80)
            if (line.length < 2) continue
            if (line.contains("¥") || line.contains("￥") || line.contains("元")) continue
            if (NOISE_AMOUNT_LABELS.any { line.contains(it) }) continue
            val m = Regex("""(?:菜品|餐品|商品(?:名称|详情|清单)?|点了)\s*[:：]?\s*(.{2,50})""").find(line)
                ?: Regex("""^(.{2,24})\s*[x×]\s*\d+$""").find(line) ?: continue
            val v = m.groupValues[1].trim().trim('"', '「', '」', '，', ',', '、').take(40)
            if (v.isBlank() || v.all { it.isDigit() }) continue
            if (DISH_NOISE.any { v.contains(it, true) }) continue
            if (!AutoBookMerchantQuality.isPlausibleDishName(v)) continue
            if (v !in out) out.add(v)
            if (out.size >= 2) break
        }
        return out.joinToString("、")
    }

    private fun classify(joined: String, kind: TxKind): String {
        if (kind == TxKind.TRANSFER) return "转账还款"
        if (kind == TxKind.REFUND) return "退款收入"
        for ((cat, keys) in CATEGORY_RULES) {
            if (keys.any { joined.contains(it, true) }) return cat
        }
        return if (kind == TxKind.INCOME) "其他收入" else "其他支出"
    }

    /**
     * 支付结果页常只有渠道名（如「京东」），OCR 从订单页补回商户/菜品后才暴露餐饮属性。
     * 用合并后的商户重算分类，渠道名不再压过餐饮信号；非餐饮商户保持原分类。
     */
    fun reclassifyWithMerchant(
        txn: AutoTxn, merchant: String, fromDeliveryOrder: Boolean = false
    ): String {
        // 来自外卖订单页回填的店名/菜品本身就是外卖强证据，不受渠道名「京东」压过。
        if (fromDeliveryOrder && txn.kind == TxKind.EXPENSE && AutoBookDeliveryEta.supports(txn.packageName)) {
            return "餐饮外卖"
        }
        return classify("${txn.evidence} | $merchant | ${txn.appName} | ${txn.merchant}", txn.kind)
    }

    private fun dedupKey(
        packageName: String, kind: TxKind, amount: Double,
        from: String, to: String, evidence: String
    ): String {
        val raw = listOf(packageName, kind.name, String.format(Locale.US, "%.2f", amount), from, to, canonicalEvidenceOf(evidence))
            .joinToString("\u0002")
        val md = MessageDigest.getInstance("SHA-256").digest(raw.toByteArray(Charsets.UTF_8))
        return md.take(16).joinToString("") { "%02x".format(it) }
    }

    private fun normalize(s: String): String = s.trim()
        .replace('\u00A0', ' ')
        .replace(Regex("""\s+"""), " ")
        .filter { it != '\u0000' }

    /** 账户名/金额一致性校验，供落账前二次兜底。 */
    fun deltasApplyCleanly(deltas: List<BalanceDelta>, accounts: List<AccountRef>): Boolean =
        deltas.isNotEmpty() && deltas.all { d ->
            abs(d.delta) > 0.0 && accounts.any { it.name == d.account }
        }
}
