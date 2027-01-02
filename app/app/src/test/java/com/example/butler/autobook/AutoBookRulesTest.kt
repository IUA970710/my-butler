package com.example.butler.autobook

import org.junit.Assert.*
import org.junit.Test

/** 自动记账规则引擎纯 JVM 单测：多 App、多付款方式、退款/还款、误拒与歧义防护。 */
class AutoBookRulesTest {

    private val accounts = listOf(
        AccountRef("京东白条", -500.0, "信用账户（负债）"),
        AccountRef("花呗", -200.0, "信用账户（负债）"),
        AccountRef("招行储蓄卡", 12000.0, "现金 / 储蓄卡"),
        AccountRef("微信零钱", 800.0, "虚拟账户"),
        AccountRef("支付宝余额", 300.0, "虚拟账户"),
        AccountRef("中国银行储蓄卡", 5000.0, "现金 / 储蓄卡")
    )

    @Test
    fun jdWaimaiWithBaitiaoExpense() {
        val lines = listOf(
            "支付成功", "京东外卖", "商户：京东外卖", "实付 ¥35.60", "付款方式：京东白条", "订单号 123456789"
        )
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue(r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(35.60, tx.amount, 0.001)
        assertEquals("京东白条", tx.fromAccount)
        assertEquals(listOf(BalanceDelta("京东白条", -35.60)), tx.deltas)
        // 白条 -500 → -535.6，净资产同步减少 35.6
        assertEquals(-535.60, -500.0 + tx.deltas.first().delta, 0.001)
    }

    @Test
    fun wechatZeroChangeExpense() {
        val lines = listOf("支付成功", "商户：瑞幸咖啡", "支付金额：￥18.50", "付款方式：零钱")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertTrue(r.ok)
        assertEquals(18.50, r.txn!!.amount, 0.001)
        assertEquals("微信零钱", r.txn!!.fromAccount)
    }

    @Test
    fun alipayHuabeiExpense() {
        val lines = listOf("交易成功", "淘宝", "实付 ¥129.00", "付款方式：花呗", "商户：淘宝旗舰店")
        val r = AutoBookRules.analyze(lines, "com.taobao.taobao", accounts)
        assertTrue(r.ok)
        assertEquals("花呗", r.txn!!.fromAccount)
        assertEquals(-129.0, r.txn!!.deltas.first().delta, 0.001)
    }

    @Test
    fun elemeTaobaoFlashOcrSuccessUsesExistingPaymentRulesAndMarketingPromiseIsNotResult() {
        // 脱敏合成夹具，不含真机支付原文/商户/真实账户流水；仅验证规则身份已接入，不证明可静默落账。
        val lines = listOf("支付成功", "订单已支付", "支付优惠", "-¥2.00", "实付 ¥29.80", "支付方式", "支付宝余额", "商品金额 ¥31.80", "查看订单")
        val r = AutoBookRules.analyze(lines, "me.ele", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(29.80, r.txn!!.amount, 0.001)
        assertEquals("支付宝余额", r.txn!!.fromAccount)
        assertEquals("餐饮外卖", r.txn!!.category)
        for (bad in listOf("支付成功可领红包", "支付成功可享立减", "支付成功再送红包", "支付成功可抽大奖")) {
            assertFalse(bad, AutoBookRules.analyze(listOf(bad, "实付 ¥29.80", "付款方式：花呗"), "me.ele", accounts).ok)
        }
    }

    @Test
    fun refundAddsBackToAccount() {
        val lines = listOf("退款成功", "退款金额 ¥35.60", "退回至：京东白条", "商户：京东外卖")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue(r.ok)
        assertEquals(TxKind.REFUND, r.txn!!.kind)
        assertEquals(BalanceDelta("京东白条", 35.60), r.txn!!.deltas.first())
    }

    @Test
    fun repayBaitiaoFromDebitCardIsTransfer() {
        val lines = listOf("还款成功", "还款金额 ¥500.00", "付款方式：招行储蓄卡", "还白条")
        val r = AutoBookRules.analyze(lines, "com.eg.android.AlipayGphone", accounts)
        assertTrue(r.ok)
        assertEquals(TxKind.TRANSFER, r.txn!!.kind)
        assertEquals("招行储蓄卡", r.txn!!.fromAccount)
        assertEquals("京东白条", r.txn!!.toAccount)
        assertEquals(2, r.txn!!.deltas.size)
        // 净资产净变化 = 0
        assertEquals(0.0, r.txn!!.deltas.sumOf { it.delta }, 0.001)
    }

    @Test
    fun rejectsCheckoutScreen() {
        val lines = listOf("收银台", "待支付", "实付 ¥35.60", "付款方式：京东白条", "输入支付密码")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertFalse(r.ok)
        assertTrue(r.reason.contains("负向"))
    }

    @Test
    fun rejectsUnknownAccountInsteadOfCreatingOne() {
        val lines = listOf("支付成功", "实付 ¥88.00", "付款方式：某未知银行卡")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertFalse(r.ok)
        assertTrue(r.reason.contains("账户"))
    }

    @Test
    fun rejectsAmbiguousAmounts() {
        val lines = listOf("支付成功", "实付金额 ¥35.60", "支付金额 ¥40.00", "付款方式：京东白条")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertFalse(r.ok)
        assertTrue(r.reason.contains("金额"))
    }

    @Test
    fun rejectsTransferWithoutDestination() {
        val lines = listOf("转账成功", "转账金额 ¥100.00", "付款方式：微信零钱")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertFalse(r.ok)
    }

    @Test
    fun bankSmsIncome() {
        val lines = listOf("【招商银行】您尾号1234账户于12月22日收入人民币1200.00元，余额已更新")
        val r = AutoBookRules.analyze(lines, AutoBookRules.SMS_PACKAGE, accounts)
        assertTrue(r.ok)
        assertEquals(TxKind.INCOME, r.txn!!.kind)
        assertEquals(1200.0, r.txn!!.amount, 0.001)
    }

    @Test
    fun wechatWithdrawToBankCardIsTransfer() {
        val lines = listOf(
            "提现成功", "提现金额 ¥1.00", "到账账户：中国银行储蓄卡", "付款方式：微信零钱"
        )
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertTrue("应识别提现成功页，实际=${r.reason}", r.ok)
        assertEquals(TxKind.TRANSFER, r.txn!!.kind)
        assertEquals(1.00, r.txn!!.amount, 0.001)
        assertEquals("微信零钱", r.txn!!.fromAccount)
        assertEquals("中国银行储蓄卡", r.txn!!.toAccount)
        // 内部划转：两端一减一增，净资产不变
        assertEquals(0.0, r.txn!!.deltas.sumOf { it.delta }, 0.001)
    }

    @Test
    fun rejectsZeroChangeBalancePage() {
        val lines = listOf("零钱", "零钱余额 ¥800.00", "提现")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertFalse(r.ok)
    }

    @Test
    fun alipayBillDetailIgnoresCouponAndUsesOrderAmount() {
        val lines = listOf(
            "账单详情", "订单金额 ¥86.00", "立减 ¥5.00", "红包抵扣 ¥2.00",
            "实付 ¥79.00", "付款方式：花呗", "商品说明：餐饮", "交易状态：支付成功"
        )
        val r = AutoBookRules.analyze(lines, "com.eg.android.AlipayGphone", accounts)
        assertTrue("实际=${r.reason}", r.ok)
        assertEquals(79.00, r.txn!!.amount, 0.001)
        assertEquals("花呗", r.txn!!.fromAccount)
    }

    @Test
    fun rejectsConfirmPaymentScreen() {
        val lines = listOf("确认支付", "实付 ¥35.60", "付款方式：京东白条")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertFalse(r.ok)
        assertTrue(r.reason.contains("负向"))
    }

    @Test
    fun dedupKeyStableForSameEvidence() {
        val lines = listOf("支付成功", "实付 ¥35.60", "付款方式：京东白条")
        val a = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts, now = 1000L)!!
        val b = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts, now = 2000L)!!
        assertEquals(a.txn!!.dedupKey, b.txn!!.dedupKey)
        assertNotEquals(a.txn!!.id, b.txn!!.id)
    }

    // ---- 六类金融页快照抓屏（资产 / 收益 / 全部待还）----

    private val snapshotAccounts = accounts + listOf(
        AccountRef("东方财富", 10000.0, "投资账户"),
        AccountRef("支付宝基金", 5000.0, "投资账户"),
        AccountRef("中国银行储蓄卡", 5000.0, "现金 / 储蓄卡"),
        AccountRef("外汇黄金", 3000.0, "投资账户"),
        AccountRef("抖音月付", -28.83, "信用账户（负债）"),
        AccountRef("美团月付", -100.0, "信用账户（负债）"),
        AccountRef("出租屋押金", 2000.0, "手动资产"),
        AccountRef("现金", 300.0, "手动资产")
    )

    private fun cl(vararg pairs: Triple<String, Int, Int>) = pairs.map { CaptureLine(it.first, it.second, it.third) }
    private fun c(text: String, x: Int, y: Int) = Triple(text, x, y)
    private fun cb(text: String, x: Int, y: Int, right: Int) = CaptureLine(text, x, y, right)

    /** 合成值的东方财富「我的资产」明细表：表头与首行紧邻，右侧市值列与当日盈亏列同 y；不含真实账户金额。 */
    private fun eastmoneyAssetTable(profitTop: String, profitLeft: Int, stockProfit: String = "-30.00", fundProfit: String = "+47.20"): List<CaptureLine> = listOf(
        cb("我的资产", 449, 131, 625), cb("总资产(元)", 41, 272, 207), cb("230,000.00", 41, 327, 1039),
        cb("银证转账", 66, 464, 198), cb("可用资金", 44, 614, 212), cb("30,000.00", 814, 612, 998),
        cb("可取现金", 77, 748, 233), cb("0.00", 915, 749, 998),
        cb("昨日收益", 473, 837, 605), cb("天天宝", 77, 858, 194), cb("+0.83", 486, 882, 605), cb("30,000.00", 829, 859, 998),
        cb("当日盈亏", 473, 985, 605), cb("市值", 937, 985, 1003), cb("证券", 44, 1010, 128),
        cb(profitTop, profitLeft, 1030, 605), cb("200,000.00", 736, 1030, 998),
        cb("股票", 77, 1144, 155), cb(stockProfit, 469, 1145, 605), cb("197,000.00", 806, 1145, 998),
        cb("场内基金", 77, 1254, 233), cb(fundProfit, 481, 1255, 605), cb("3,000.00", 837, 1255, 998)
    )

    @Test
    fun eastmoneyHomeTotalAssetAndProfitSync() {
        // 蓝框：第一行「总资产  仓位89.2%  当日盈亏」，第二行两列金额
        val lines = cl(
            c("总资产", 20, 500), c("仓位 89.2%", 120, 500), c("当日盈亏", 300, 500),
            c("12,345.67", 20, 560), c("+128.50", 300, 560),
            c("证券市值", 20, 640), c("10,000.00", 20, 700)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", snapshotAccounts, 1000L)
        val bal = rs.first { it.txn?.kind == TxKind.BALANCE_SYNC }.txn!!
        assertEquals("东方财富", bal.fromAccount)
        assertEquals(12345.67, bal.amount, 0.001)
        assertEquals(listOf(BalanceDelta("东方财富", 2345.67)), bal.deltas)
        val profit = rs.first { it.txn?.kind == TxKind.PROFIT_SNAPSHOT }.txn!!
        assertEquals(128.50, profit.amount, 0.001)
        assertTrue(profit.deltas.isEmpty())
    }

    @Test
    fun alipayFundHomeTotalAssetAndProfitSync() {
        val lines = cl(
            c("总资产(元)", 20, 120), c("免费升级保障", 140, 120), c("昨日收益", 300, 120),
            c("4,860.20", 20, 185), c("+12.30", 300, 185),
            c("持有收益", 20, 260), c("+300.00", 20, 320)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eg.android.AlipayGphone", snapshotAccounts, 1000L)
        val bal = rs.first { it.txn?.kind == TxKind.BALANCE_SYNC }.txn!!
        assertEquals("支付宝基金", bal.fromAccount)
        assertEquals(4860.20, bal.amount, 0.001)
        assertEquals(BalanceDelta("支付宝基金", -139.80), bal.deltas.first())
        assertEquals(12.30, rs.first { it.txn?.kind == TxKind.PROFIT_SNAPSHOT }.txn!!.amount, 0.001)
    }

    @Test
    fun bocHomeTotalAssetAndProfitSync() {
        val lines = cl(
            c("总资产(折算人民币元)", 40, 140), c("8,888.88", 40, 200),
            c("昨日收益(元)", 40, 260), c("+3.21", 220, 260),
            c("账面余额", 40, 480), c("人民币元 520.30", 260, 480)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.chinamworld.bocmbci", snapshotAccounts, 1000L)
        val bal = rs.first { it.txn?.kind == TxKind.BALANCE_SYNC }.txn!!
        assertEquals("中国银行储蓄卡", bal.fromAccount)
        assertEquals(8888.88, bal.amount, 0.001)
        assertEquals(3.21, rs.first { it.txn?.kind == TxKind.PROFIT_SNAPSHOT }.txn!!.amount, 0.001)
    }

    @Test
    fun meituanAllPendingIsNegativeDebt() {
        val lines = cl(
            c("1月15日待还 (元)", 40, 300), c("226.45", 40, 360),
            c("未计入账单 (元)", 40, 560), c("0.00", 360, 560),
            c("全部待还 (元)", 40, 840), c("226.45", 340, 840)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.sankuai.meituan", snapshotAccounts, 1000L)
        val bal = rs.first().txn!!
        assertEquals(TxKind.BALANCE_SYNC, bal.kind)
        assertEquals("美团月付", bal.fromAccount)
        assertEquals(-226.45, bal.amount, 0.001)
        assertEquals(BalanceDelta("美团月付", -126.45), bal.deltas.first())
    }

    @Test
    fun jdAllPendingBillIsNegativeDebt() {
        val lines = cl(
            c("1月15日待还 (元)", 40, 240), c("450.46", 40, 300),
            c("全部待还账单 (元)", 40, 410), c("501.99", 40, 460)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.jingdong.app.mall", snapshotAccounts, 1000L)
        val bal = rs.first().txn!!
        assertEquals("京东白条", bal.fromAccount)
        assertEquals(-501.99, bal.amount, 0.001)
        assertEquals(BalanceDelta("京东白条", -1.99), bal.deltas.first())
    }

    @Test
    fun douyinAllBillIsNegativeDebt() {
        val lines = cl(
            c("1月15日待还 (元)", 60, 560), c("28.83", 160, 600),
            c("全部账单 134.61", 40, 900), c("查看", 360, 900)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.ss.android.ugc.aweme", snapshotAccounts, 1000L)
        val bal = rs.first().txn!!
        assertEquals("抖音月付", bal.fromAccount)
        assertEquals(-134.61, bal.amount, 0.001)
        assertEquals(BalanceDelta("抖音月付", -105.78), bal.deltas.first())
    }

    @Test
    fun snapshotRejectsHiddenMaskedAmount() {
        val lines = cl(c("总资产(元)", 20, 120), c("****", 20, 185), c("昨日收益", 300, 120), c("****", 300, 185))
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eg.android.AlipayGphone", snapshotAccounts)
        assertTrue(rs.all { it.txn == null })
    }

    @Test
    fun snapshotSkipsUnchangedBalance() {
        // 正证据合同：总资产=证券市值+可用，三项均同列可读；参考账户余额也恰为10000，因此无流水。
        val lines = cl(c("总资产", 20, 500), c("10000.0", 20, 560),
            c("证券市值", 20, 640), c("6,789.12", 20, 700), c("可用", 400, 640), c("3,210.88", 400, 700))
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", snapshotAccounts)
        assertTrue(rs.isEmpty())
    }

    @Test
    fun snapshotRejectsMissingTargetAccount() {
        val lines = cl(c("总资产", 20, 500), c("12345.67", 20, 560))
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", accounts)
        assertFalse(rs.first().ok)
        assertTrue(rs.first().reason.contains("账户"))
    }

    @Test
    fun expenseStatsOnlyCountsActiveExpenses() {
        val mk = { kind: TxKind, amt: Double, cat: String, acc: String, revoked: Boolean ->
            AutoTxn("id", 1L, "p", "a", "s", kind, amt, "m", cat, acc, acc,
                if (kind == TxKind.PROFIT_SNAPSHOT) emptyList() else listOf(BalanceDelta(acc, -amt)),
                90, "k", "e", revoked)
        }
        val txns = listOf(
            mk(TxKind.EXPENSE, 35.60, "餐饮外卖", "京东白条", false),
            mk(TxKind.EXPENSE, 18.50, "餐饮外卖", "微信零钱", false),
            mk(TxKind.EXPENSE, 99.00, "购物消费", "花呗", true),
            mk(TxKind.TRANSFER, 100.00, "转账还款", "微信零钱", false),
            mk(TxKind.BALANCE_SYNC, 2345.67, "资产校准", "东方财富", false),
            mk(TxKind.PROFIT_SNAPSHOT, 128.50, "投资收益", "东方财富", false)
        )
        val st = AutoBookStore.expenseStats(txns, 1L)
        assertEquals(54.10, st.total, 0.001)
        assertEquals(2, st.count)
        assertEquals(54.10, st.byCategory["餐饮外卖"]!!, 0.001)
        assertEquals(18.50, st.byAccount["微信零钱"]!!, 0.001)
        assertFalse(st.byAccount.containsKey("东方财富"))
        assertFalse(st.byAccount.containsKey("花呗"))
    }

    @Test
    fun manualAccountsNeverAppearInAutoAccountNames() {
        val names = AutoBookStore.autoAccountNames(snapshotAccounts)
        assertFalse(names.contains("出租屋押金"))
        assertFalse(names.contains("现金"))
        assertTrue(names.contains("东方财富"))
        assertTrue(names.contains("支付宝基金"))
        assertTrue(names.contains("微信零钱"))
    }

    @Test
    fun defaultManualAccountsMatchWithoutPlaintextPii() {
        assertEquals(16, manualHash("测试账户").length)
        assertTrue(isDefaultManualAccount("出租屋押金"))
        assertTrue(isDefaultManualAccount("现金"))
        assertFalse(isDefaultManualAccount("微信零钱"))
        val manual = defaultManualAccounts(listOf("出租屋押金", "现金", "微信零钱"))
        assertEquals(setOf("出租屋押金", "现金"), manual)
    }

    @Test
    fun windowGateRejectsMismatchedPackageOrWindowId() {
        assertTrue(AutoBookWindowGate.matches("com.eastmoney.android.berlin", 101, "com.eastmoney.android.berlin", 101))
        assertTrue(AutoBookWindowGate.matches("com.eastmoney.android.berlin", 0, "com.eastmoney.android.berlin", null))
        assertFalse(AutoBookWindowGate.matches("com.eastmoney.android.berlin", 101, "com.example.butler", 101))
        assertFalse(AutoBookWindowGate.matches("com.eastmoney.android.berlin", 101, "com.eastmoney.android.berlin", 102))
        assertFalse(AutoBookWindowGate.matches("com.eastmoney.android.berlin", 101, null, 101))
        assertTrue(AutoBookWindowGate.isNoisePackage("com.android.systemui"))
        assertTrue(AutoBookWindowGate.isNoisePackage("com.miui.home"))
        assertFalse(AutoBookWindowGate.isNoisePackage("com.eastmoney.android.berlin"))
    }

    @Test
    fun bocTotalAssetIgnoresButtonNoiseAndMaskedCardNumbersEvenInReverseOrder() {
        // 真机 HyperOS 节点树逆序：按钮「查看更多总资产」排在真标签之前，下方卡号含 ******。
        val lines = listOf(
            Triple("全球账户服务 查看您的全球账户、资产情况", 44, 2184),
            Triple("6217 ****** 4780", 275, 828),
            Triple("查看更多收益", 528, 529),
            Triple("查看更多总资产", 412, 430),
            Triple("1,431.69", 110, 394),
            Triple("资产说明", 918, 309),
            Triple("总资产已显示", 110, 309),
            Triple("点击隐藏总资产", 495, 309),
            Triple("总资产(折算人民币元)", 110, 309)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.chinamworld.bocmbci", accounts)
        val sync = snaps.mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull(sync)
        assertEquals(1431.69, sync!!.amount, 0.001)
        assertEquals(listOf(BalanceDelta("中国银行储蓄卡", -3568.31)), sync.deltas)
    }

    @Test
    fun snapshotRejectsMaskedAmountNearAnchor() {
        val lines = listOf(
            CaptureLine("总资产(折算人民币元)", 110, 309),
            CaptureLine("****", 110, 394)
        )
        val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.chinamworld.bocmbci", accounts)
        assertTrue(snaps.mapNotNull { it.txn }.isEmpty())
    }

    @Test
    fun spokenChineseDotAmountIsParsedFromRealBocScreen() {
        // 真机 HyperOS 账户总览：H5 无障碍把小数点读成「点」并逐位拆开，金额就在锚点行内。
        val lines = listOf(
            Triple("您的总资产折算人民币 1431点 6 9元", 110, 314),
            Triple("点击隐藏总资产", 495, 309),
            Triple("总资产已显示", 110, 309),
            Triple("资产说明", 918, 309),
            Triple("您的总资产折算人民币 1431点 6 9元", 110, 394),
            Triple("查看更多总资产", 412, 430),
            Triple("昨日收益 暂未更新", 110, 529),
            Triple("查看更多收益", 528, 529),
            Triple("尾号为4 7 8 0的长城电子借记卡 (1类账户)", 275, 828),
            Triple("人民币元、 520点 3 0", 665, 1040)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.chinamworld.bocmbci", accounts)
        val sync = snaps.mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull(sync)
        assertEquals(1431.69, sync!!.amount, 0.001)
        assertEquals(listOf(BalanceDelta("中国银行储蓄卡", -3568.31)), sync.deltas)
        assertTrue(snaps.mapNotNull { it.txn }.none { it.kind == TxKind.PROFIT_SNAPSHOT })
    }

    @Test
    fun alipayFundNeverConfusesCountUnitWithTotalAsset() {
        // 真机支付宝基金页坐标：总资产(元) 在左列，9,363.91 在正下方同列；「家庭保障 2 份」在右侧远端。
        val aliAccounts = accounts + AccountRef("支付宝基金", 2.0, "投资账户")
        for (amountY in listOf(321, 322)) {
            val lines = listOf(
                Triple("总资产(元)", 36, 276),
                Triple("免费升级保障", 403, 281),
                Triple("昨日收益", 684, 276),
                Triple("家庭保障", 900, 276),
                Triple("9,363.91", 36, amountY),
                Triple("-55.49", 533, amountY),
                Triple("2", 931, amountY),
                Triple("份", 977, 352)
            ).map { CaptureLine(it.first, it.second, it.third) }
            val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.eg.android.AlipayGphone", aliAccounts)
            val sync = snaps.mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
            assertNotNull("amountY=$amountY 应校准总资产", sync)
            assertEquals(9363.91, sync!!.amount, 0.001)
            assertEquals(listOf(BalanceDelta("支付宝基金", 9361.91)), sync.deltas)
            val profit = snaps.mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.PROFIT_SNAPSHOT }
            assertNotNull(profit)
            assertEquals(-55.49, profit!!.amount, 0.001)
        }
    }

    @Test
    fun normalizeSpokenAmountHandlesFullWidthAndSpacedDigits() {
        assertEquals("1431.69元", normalizeSpokenAmount("1431点 6 9元"))
        assertEquals("人民币元、 520.30", normalizeSpokenAmount("人民币元、 520点 3 0"))
        assertEquals("1234.56", normalizeSpokenAmount("１２３４点 ５ ６"))
        assertEquals("点击查看", normalizeSpokenAmount("点击查看"))
    }

    @Test
    fun meituanTakeoutAllDueIsCalibratedDespiteWideHorizontalGap() {
        // 真机美团外卖「我的 → 美团月付 → 全部账单」：锚点左端、金额右端，水平距 691px。
        val mtAccounts = accounts + AccountRef("美团月付", -150.47, "信用账户（负债）")
        val lines = listOf(
            Triple("全部账单", 440, 185),
            Triple("12月15日应还 (元)", 112, 479),
            Triple("已还清", 830, 485),
            Triple("1月15日待还 (元)", 112, 663),
            Triple("226.45", 112, 768),
            Triple("全部待还 (元)", 112, 1926),
            Triple("226.45", 803, 1931)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.sankuai.meituan.takeoutnew", mtAccounts)
        val sync = snaps.mapNotNull { it.txn }.singleOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull("美团月付全部待还应被校准", sync)
        assertEquals(-226.45, sync!!.amount, 0.001)
        assertEquals(listOf(BalanceDelta("美团月付", -75.98)), sync.deltas)
    }

    @Test
    fun douyinBillPageNeverTreatsPageTitleAsAmountAnchor() {
        val dyAccounts = accounts + AccountRef("抖音月付", -134.61, "信用账户（负债）")
        // 详情页：顶部标题「全部账单」不应被误读，下方累计金额含中文前缀也不应误判。
        val detail = listOf(
            Triple("全部账单", 434, 115),
            Triple("累计金额134.61元", 404, 187),
            Triple("未计入账单", 85, 363),
            Triple("累计44.40元，收货/券使用后计入账单，暂无需还款", 85, 431),
            Triple("12月应还", 85, 577),
            Triple("1月待还", 85, 792),
            Triple("28.83", 85, 869)
        ).map { CaptureLine(it.first, it.second, it.third) }
        assertTrue(AutoBookSnapshot.analyzeCapture(detail, "com.ss.android.ugc.aweme", dyAccounts)
            .mapNotNull { it.txn }.isEmpty())
        // 月付主页：「全部账单 134.61」同行剥离锚点后正是目标金额。
        val home = listOf(
            Triple("抖音月付", 434, 129),
            Triple("1月15日", 390, 1223),
            Triple("待还 (元)", 528, 1223),
            Triple("28.83", 404, 1298),
            Triple("全部账单", 132, 2010),
            Triple("134.61", 302, 2015)
        ).map { CaptureLine(it.first, it.second, it.third) }
        // 余额已一致时不应产生冗余校准；故意给一个不同余额验证锚点确实命中 134.61。
        val dyPending = accounts + AccountRef("抖音月付", -50.0, "信用账户（负债）")
        val sync = AutoBookSnapshot.analyzeCapture(home, "com.ss.android.ugc.aweme", dyPending)
            .mapNotNull { it.txn }.singleOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull("抖音月付全部账单应命中 134.61", sync)
        assertEquals(-134.61, sync!!.amount, 0.001)
        assertTrue(AutoBookSnapshot.analyzeCapture(home, "com.ss.android.ugc.aweme", dyAccounts)
            .mapNotNull { it.txn }.isEmpty())
    }

    @Test
    fun eastmoneyTotalAssetAndDailyProfitAreParsed() {
        val emAccounts = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        val lines = listOf(
            Triple("总资产", 28, 1241),
            Triple("233,070.87", 28, 1313),
            Triple("当日盈亏", 702, 1241),
            Triple("-1,125.85", 702, 1313),
            Triple("证券市值", 28, 1442),
            Triple("207,891.00", 28, 1511),
            Triple("持仓盈亏", 388, 1442),
            Triple("-9,734.87", 388, 1511)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val snaps = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", emAccounts)
        val sync = snaps.mapNotNull { it.txn }.singleOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull(sync)
        assertEquals(233070.87, sync!!.amount, 0.001)
        val profit = snaps.mapNotNull { it.txn }.singleOrNull { it.kind == TxKind.PROFIT_SNAPSHOT }
        assertNotNull(profit)
        assertEquals(-1125.85, profit!!.amount, 0.001)
        assertTrue(profit.deltas.isEmpty())
    }

    @Test
    fun eastmoneyNewAssetTablePlaceholderProfitNeverBecomesMarketValue() {
        // 盘前「当日盈亏」列显示 --，右侧「市值」列首行有数；旧解析把相距263px的市值当成表头同行收益。
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        val lines = eastmoneyAssetTable("--", 571, stockProfit = "--", fundProfit = "--")
        val txns = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", accs).mapNotNull { it.txn }
        val balance = txns.singleOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull("总资产仍应正常校准", balance)
        assertEquals(230000.0, balance!!.amount, 0.001)
        assertTrue("占位符 -- 不得用市值列生成收益流水: " + txns.joinToString { it.kind.name + ":" + it.amount }, txns.none { it.kind == TxKind.PROFIT_SNAPSHOT })
    }

    @Test
    fun eastmoneyNewAssetTableProfitReadsOwnColumnNearestSummaryRow() {
        // 交易时段同列：表头下第一行是证券汇总，再下才是股票/基金明细；右侧市值列同时有数字，不得抢占。
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        val cases = listOf(Triple("+17.20", 481, 17.20), Triple("-30.00", 469, -30.00))
        for ((cell, left, expected) in cases) {
            val lines = eastmoneyAssetTable(cell, left, stockProfit = if (expected > 0) "-30.00" else "-80.00", fundProfit = if (expected > 0) "+47.20" else "+50.00")
            val txns = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", accs).mapNotNull { it.txn }
            val profit = txns.singleOrNull { it.kind == TxKind.PROFIT_SNAPSHOT }
            assertNotNull("应读到当日盈亏列首行汇总 $cell", profit)
            assertEquals(expected, profit!!.amount, 0.001)
            assertEquals("当日盈亏", profit.screen.removePrefix("收益抓屏 · "))
            assertTrue("盈亏仅记录不改余额", profit.deltas.isEmpty())
            val balance = txns.single { it.kind == TxKind.BALANCE_SYNC }
            assertEquals(230000.0, balance.amount, 0.001)
        }
    }

    @Test
    fun eastmoneyNewAssetTableZeroProfitDoesNotFallThroughToMarketOrDetailRows() {
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        val lines = eastmoneyAssetTable("0.00", 550)
        val txns = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", accs).mapNotNull { it.txn }
        assertEquals(230000.0, txns.single { it.kind == TxKind.BALANCE_SYNC }.amount, 0.001)
        assertTrue("当日盈亏为0不得记市值或下钻明细的盈亏", txns.none { it.kind == TxKind.PROFIT_SNAPSHOT })
    }

    @Test
    fun wechatWalletParsesLingqianAndLingqiantongOnSamePage() {
        val accs = snapshotAccounts + AccountRef("微信零钱通", 12.34, "现金 / 储蓄卡")
        // 真机微信「钱包」：零钱/零钱通两行同列标签 + 右对齐金额（约 780px）
        val lines = cl(
            c("钱包", 460, 120), c("零钱", 70, 270), c("¥0.00", 850, 270),
            c("零钱通 收益率0.86%", 70, 420), c("¥0.00", 850, 420),
            c("银行卡", 70, 580), c("分付", 70, 730), c("可用¥3300.00", 690, 730)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.tencent.mm", accs, 1000L)
            .mapNotNull { it.txn }.filter { it.kind == TxKind.BALANCE_SYNC }
        assertEquals(2, rs.size)
        val lq = rs.single { it.fromAccount == "微信零钱" }
        val lqt = rs.single { it.fromAccount == "微信零钱通" }
        assertEquals(0.0, lq.amount, 0.001)
        assertEquals(-800.0, lq.deltas.first().delta, 0.001)
        assertEquals(0.0, lqt.amount, 0.001)
        assertEquals(-12.34, lqt.deltas.first().delta, 0.001)
        assertTrue(AutoBookSnapshot.hasBalanceAnchor(lines, "com.tencent.mm"))
    }

    @Test
    fun huabeiTotalBillParsesNegativeDebt() {
        // 真机花呗「总计账单」dump 坐标：「全部待还(元)」(69,1092) + 「0.60」(69,1154)
        val lines = cl(
            c("总计账单", 107, 129), c("1月账单累计中(元)", 69, 475), c("0.60", 69, 549),
            c("全部待还(元)", 69, 1092), c("0.60", 69, 1154), c("含未入账金额等", 69, 1202)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.eg.android.AlipayGphone", snapshotAccounts, 1000L)
            .mapNotNull { it.txn }.filter { it.kind == TxKind.BALANCE_SYNC }
        assertEquals(1, rs.size)
        assertEquals("花呗", rs.first().fromAccount)
        assertEquals(-0.60, rs.first().amount, 0.001)
        assertEquals(199.40, rs.first().deltas.first().delta, 0.001)
        assertTrue(AutoBookSnapshot.hasBalanceAnchor(lines, "com.eg.android.AlipayGphone"))
    }

    @Test
    fun jdAccountSettingsMyBillIgnoresCreditLimitOnSameRow() {
        // 真机京东白条「账户设置」：「我的账单 501.99」同排还有「总额度 32,100.00」，只取正下方同列
        val lines = cl(
            c("账户设置", 460, 120),
            c("我的账单", 67, 480), c("501.99", 67, 550),
            c("总额度", 300, 480), c("32,100.00", 300, 550),
            c("优惠券", 600, 480), c("0", 600, 550),
            c("白条红包", 850, 480), c("0.00", 850, 550)
        )
        val rs = AutoBookSnapshot.analyzeCapture(lines, "com.jingdong.app.mall", snapshotAccounts, 1000L)
            .mapNotNull { it.txn }.filter { it.kind == TxKind.BALANCE_SYNC }
        assertEquals(1, rs.size)
        assertEquals("京东白条", rs.first().fromAccount)
        assertEquals(-501.99, rs.first().amount, 0.001)
        assertEquals(-1.99, rs.first().deltas.first().delta, 0.001)
        assertTrue(AutoBookSnapshot.hasBalanceAnchor(lines, "com.jingdong.app.mall"))
    }

    @Test
    fun meituanWaimaiTakeoutnewMonthPayExpense() {
        // 真机美团外卖包名 takeoutnew，支付成功页与月付快照同包；月付付款必须记消费流水并扣减负债账户。
        val myAccounts = accounts + AccountRef("美团月付", -226.45, "信用账户（负债）")
        val lines = listOf(
            "支付成功", "美团外卖", "商户：老乡鸡（中关村店）", "菜品：肥西老母鸡汤、米饭",
            "实付 ¥28.90", "付款方式：美团月付", "订单号 123456789"
        )
        val r = AutoBookRules.analyze(lines, "com.sankuai.meituan.takeoutnew", myAccounts)
        assertTrue(r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(28.90, tx.amount, 0.001)
        assertEquals("餐饮外卖", tx.category)
        assertTrue(tx.merchant.contains("老乡鸡（中关村店）"))
        assertTrue(tx.merchant.contains("肥西老母鸡汤"))
        assertEquals("美团月付", tx.fromAccount)
        assertEquals(listOf(BalanceDelta("美团月付", -28.90)), tx.deltas)
        assertEquals(-255.35, -226.45 + tx.deltas.first().delta, 0.001)
    }

    @Test
    fun takeoutnewAlwaysClassifiedAsFoodEvenWithoutKeyword() {
        val lines = listOf("支付成功", "实付 ¥21.00", "付款方式：中国银行储蓄卡", "全额抵扣 ¥5 神券")
        val r = AutoBookRules.analyze(lines, "com.sankuai.meituan.takeoutnew", accounts)
        assertTrue(r.ok)
        assertEquals("餐饮外卖", r.txn!!.category)
        assertEquals("中国银行储蓄卡", r.txn!!.fromAccount)
    }

    @Test
    fun expenseStatsCarriesItemsForCategoryBreakdown() {
        val mk = { amt: Double, cat: String, merchant: String ->
            AutoTxn("id", 1L, "p", "a", "s", TxKind.EXPENSE, amt, merchant, cat, "花呗", "花呗",
                listOf(BalanceDelta("花呗", -amt)), 90, "k", "e", false)
        }
        val st = AutoBookStore.expenseStats(listOf(
            mk(28.90, "餐饮外卖", "老乡鸡 · 肥西老母鸡汤"),
            mk(12.00, "餐饮外卖", "瑞幸咖啡"),
            mk(100.00, "购物消费", "京东")
        ), 1L)
        assertEquals(140.90, st.total, 0.001)
        assertEquals(3, st.items.size)
        assertEquals(2, st.items.count { it.category == "餐饮外卖" })
        assertEquals(40.90, st.byCategory["餐饮外卖"]!!, 0.001)
        assertEquals(40.90 / 140.90 * 100.0, st.byCategory["餐饮外卖"]!! / st.total * 100.0, 0.001)
    }

    @Test
    fun takeoutnewRealPaymentSuccessPageWithSeparatedDiscountLine() {
        // 真机美团外卖支付成功页取证：优惠被拆成独立节点「支付优惠」「-¥0.01」，
        // 与实付「¥10.19」同层，不能判为多金额歧义而拒记。
        val myAccounts = accounts + AccountRef("美团月付", -226.45, "信用账户（负债）")
        val lines = listOf(
            "支付成功", "交易成功", "¥10.19", "已计入【美团月付】账单，点击查看详情",
            "arrow-black", "支付优惠", "-¥0.01", "➤", "支付方式", "美团月付",
            "今日下单奖励", "2", "张", "待领取：", "2", "张券", "仅此1次", "领取", "1", "张",
            "神券可兑换", "限时奖励", "消费已达标(22/22)单", "领取", "完成"
        )
        val r = AutoBookRules.analyze(lines, "com.sankuai.meituan.takeoutnew", myAccounts)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(10.19, tx.amount, 0.001)
        assertEquals("美团月付", tx.fromAccount)
        assertEquals("餐饮外卖", tx.category)
        assertEquals(listOf(BalanceDelta("美团月付", -10.19)), tx.deltas)
    }

    @Test
    fun negativeOnlyAmountStillParsedAsFallback() {
        val lines = listOf("支付成功", "-¥10.19", "付款方式：美团月付")
        val myAccounts = accounts + AccountRef("美团月付", -226.45, "信用账户（负债）")
        val r = AutoBookRules.analyze(lines, "com.sankuai.meituan.takeoutnew", myAccounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(10.19, r.txn!!.amount, 0.001)
    }

    @Test
    fun separatedDiscountWithoutMinusSignStillPicksActualAmount() {
        // 优惠几分钱场景很常见：标签与金额拆行、中间夹图标节点、且金额不带负号。
        val myAccounts = accounts + AccountRef("美团月付", -236.64, "信用账户（负债）")
        val lines = listOf(
            "支付成功", "交易成功", "支付优惠", "arrow-black", "¥0.01",
            "¥10.19", "支付方式", "美团月付", "原价 ¥10.20", "满减优惠", "¥1.00"
        )
        val r = AutoBookRules.analyze(lines, "com.sankuai.meituan.takeoutnew", myAccounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(10.19, r.txn!!.amount, 0.001)
        assertEquals("美团月付", r.txn!!.fromAccount)
    }

    @Test
    fun eastmoneyTransientLayoutDoesNotPairSecuritiesValueWithTotalAssetLabel() {
        // 真机 17:21:20 误抓复现：加载瞬态下总资产标签下移，真实总资产金额跑到锚点上方，
        // 下方 180px 同列只剩「证券市值」的 207,741.20，且两者之间夹着「证券市值」标签。
        val emAccounts = accounts + AccountRef("东方财富", 232921.67, "投资账户")
        val lines = cl(
            c("232,921.67", 28, 1217),
            c("总资产", 28, 1250),
            c("证券市值", 28, 1346),
            c("207,741.20", 28, 1415),
            c("可用", 748, 1346),
            c("25,180.47", 748, 1415)
        )
        val sync = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", emAccounts)
            .mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNull("证券市值不得被配对为总资产", sync)
    }

    @Test
    fun eastmoneyTotalAssetRejectedWhenInconsistentWithComponents() {
        // 恒等式兜底：总资产必须等于证券市值 + 可用 + 理财资产，不一致（抓成证券市值）一律拒记。
        val emAccounts = accounts + AccountRef("东方财富", 232921.67, "投资账户")
        val lines = cl(
            c("总资产", 28, 1145), c("当日盈亏", 702, 1145),
            c("207,741.20", 28, 1217), c("-131.80", 702, 1217),
            c("证券市值", 28, 1346), c("持仓盈亏", 388, 1346), c("可用", 748, 1346),
            c("207,741.20", 28, 1415), c("-9,884.67", 388, 1415), c("25,180.47", 748, 1415),
            c("理财资产", 28, 1498), c("可取", 748, 1498),
            c("0.00", 28, 1567), c("0.00", 388, 1567), c("0.00", 748, 1567)
        )
        val sync = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", emAccounts)
            .mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNull("与分项之和不符的总资产应拒记", sync)
    }

    @Test
    fun eastmoneyTotalAssetAcceptedWhenConsistentWithComponents() {
        val emAccounts = accounts + AccountRef("东方财富", 232771.67, "投资账户")
        val lines = cl(
            c("总资产", 28, 1145), c("当日盈亏", 702, 1145),
            c("232,921.67", 28, 1217), c("-131.80", 702, 1217),
            c("证券市值", 28, 1346), c("持仓盈亏", 388, 1346), c("可用", 748, 1346),
            c("207,741.20", 28, 1415), c("-9,884.67", 388, 1415), c("25,180.47", 748, 1415),
            c("理财资产", 28, 1498), c("可取", 748, 1498),
            c("0.00", 28, 1567), c("0.00", 388, 1567), c("0.00", 748, 1567)
        )
        val sync = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", emAccounts)
            .mapNotNull { it.txn }.firstOrNull { it.kind == TxKind.BALANCE_SYNC }
        assertNotNull("分项一致的总资产应正常校准", sync)
        assertEquals(232921.67, sync!!.amount, 0.001)
    }

    @Test
    fun jdPaySuccessWithChannelPrefixAndRecommendedProductPrices() {
        // 真机 18:10 京东支付成功页：白条付款¥15.99 与下方推荐商品 ¥244 / ¥417.92 同屏，不得判金额歧义。
        val lines = listOf(
            "返回", "支付成功", "回首页", "白条付款¥15.99", "查看订单",
            "已省0.81元，剩余26张可用", "去预订", "下单抽抽乐", "恭喜你，抽中3项奖励",
            "满15减10", "立即兑奖", "满35减10", "超级餐补券", "立即使用",
            "满30减8", "¥244", "到手价", "已售5000+", "¥417.92"
        )
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(15.99, r.txn!!.amount, 0.001)
        assertEquals("京东白条", r.txn!!.fromAccount)
        assertEquals(TxKind.EXPENSE, r.txn!!.kind)
    }

    @Test
    fun jdPaySuccessInlineDiscountDoesNotHideChannelPaidAmount() {
        // 真机 12-27 18:57：无障碍树把实付与共优惠合成同一节点「白条付款¥15.28，共优惠¥0.02」；
        // 旧逻辑因整行含「优惠」丢弃15.28，又看到下方推荐价格，报「未提取到唯一金额」。重复节点亦按真机保留。
        val lines = listOf(
            "返回", "支付成功", "支付成功", "回首页", "白条付款¥15.28，共优惠¥0.02",
            "查看订单", "查看订单", "分享祝福", "12元宝藏金券", "下单抽抽乐", "下单抽抽乐",
            "活动规则", "恭喜你，抽中3项奖励", "满15减10", "满15减10", "满40减12", "满40减12",
            "满50减16", "满50减16", "¥14", "已售200万+", "¥269", "已售5000+", "¥417.92", "到手价"
        )
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(15.28, r.txn!!.amount, 0.001)
        assertEquals("京东白条", r.txn!!.fromAccount)
        assertEquals(TxKind.EXPENSE, r.txn!!.kind)
        assertEquals("支付成功", r.txn!!.screen)
    }

    @Test
    fun explicitPayOptionalDiscountMatrixAlwaysUsesPaidAmountNotDiscount() {
        // 优惠可有可无、金额大小不同、文案/标点/渠道不同，都只落实付；推荐价、订单原价、共优惠额不得抢金额。
        val paid15_28 = listOf(
            "白条付款¥15.28", // 不优惠
            "白条付款¥15.28，共优惠¥0.02",
            "白条付款 ¥15.28 ， 优惠 ¥0.02",
            "白条付款¥15.28，已优惠¥0.02",
            "白条付款¥15.28，立减¥0.02",
            "白条付款¥15.28，共减¥0.02",
            "白条付款¥15.28（含红包¥0.02）",
            "白条付款¥15.28，共优惠¥0.00",
            "白条付款￥15.28，共优惠￥0.02，推荐商品¥269",
            "微信支付¥15.28，随机立减¥0.02",
            "微信零钱支付¥15.28，已省¥0.02",
            "支付宝付款¥15.28，优惠¥0.02",
            "实付¥15.28",
            "实付¥15.28，共优惠¥0.02",
            "实付 ¥15.28（原价¥20.00，已优惠¥4.72）",
            "实付款¥15.28，已优惠¥0.02",
            "实付金额：¥15.28，优惠¥0.02",
            "实际支付¥15.28，立减¥0.02",
            "实际付款￥15.28（共优惠￥0.02）",
            "订单金额¥20.00，优惠¥4.72，实付¥15.28",
            "共优惠¥0.02，白条付款¥15.28",
            "支付优惠¥0.02，实付金额：￥15.28",
            "已优惠¥0.02，实付¥15.28，推荐商品¥269"
        )
        for (line in paid15_28) {
            val paid = AutoBookRules.extractedAmount(listOf("支付成功", "商品优惠前 ¥999", line, "推荐商品 ¥269"))
            assertEquals("行=$line", 15.28, paid ?: -1.0, 0.001)
        }
        // 千分位实付、优惠额带千分位也不得混入。
        assertEquals(1015.28, AutoBookRules.extractedAmount(listOf("支付成功", "实付金额¥1,015.28，共优惠¥0.02", "推荐商品¥2,269.00"))!!, 0.001)
        // 纯优惠节点（含单独一行/只有优惠金额）绝不能成为实付，更不能用推荐价补位。
        // 注：只有负号金额的旧降级路径另由 negativeOnlyAmountStillParsedAsFallback 锁定，不在此改变。
        for (line in listOf("支付优惠¥0.02", "立减¥0.02", "已优惠¥0.02", "共优惠¥0.02", "优惠金额¥0.02", "支付优惠")) {
            assertNull("纯优惠被当实付: $line", AutoBookRules.extractedAmount(listOf("支付成功", line)))
        }
        // 未发生扣款的标签即使同行带优惠后缀，也不能被新规则提升为实付。
        for (line in listOf(
            "待付款¥15.28，共优惠¥0.02", "待支付金额¥15.28，共优惠¥0.02", "未支付¥15.28，共优惠¥0.02",
            "应付款金额¥15.28，共优惠¥0.02", "需支付¥15.28，共优惠¥0.02", "取消支付¥15.28，共优惠¥0.02"
        )) {
            assertNull("未扣款被当实付: $line", AutoBookRules.extractedAmount(listOf(line)))
        }
        // 两个明确实付互相矛盾时拒绝猜测，不偷偷取其中一个。
        assertNull(AutoBookRules.extractedAmount(listOf("优惠前实付¥20.00，优惠后实付¥15.28")))
    }

    @Test
    fun channelPayPrefixIsActualAmountAmidOtherCurrencyLines() {
        val lines = listOf("支付成功", "微信零钱支付¥28.50", "到手价", "¥199", "满减券¥5")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(28.50, r.txn!!.amount, 0.001)
    }

    @Test
    fun jdFoodExpenseReclassifiedWhenOcrMerchantBackfilled() {
        val lines = listOf("支付成功", "白条付款¥15.99", "查看订单", "超级餐补券")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals("购物消费", tx.category)

        val backfilled = AutoBookRules.reclassifyWithMerchant(tx, "示例面馆·羊肉烩面（示例店） · 麻油、鸡蛋炒手擀面")
        assertEquals("餐饮外卖", backfilled)
        assertEquals("餐饮外卖", tx.copy(category = backfilled).category)
    }

    @Test
    fun jdNonFoodMerchantStaysInShoppingCategory() {
        val lines = listOf("支付成功", "白条付款¥99.00", "查看订单")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals("购物消费", AutoBookRules.reclassifyWithMerchant(r.txn!!, "示例家居专卖店"))
    }

    @Test
    fun jdTakeoutBackfillAlwaysReclassifiesToFoodEvenWithUnusualDishNames() {
        val lines = listOf("支付成功", "白条付款¥12.20", "查看订单")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals("购物消费", tx.category)
        val backfilled = AutoBookRules.reclassifyWithMerchant(
            tx, "示例爆炒牛肉饭(示例店) · 【嫩滑爽口】腐竹炒鲜切、默认", fromDeliveryOrder = true
        )
        assertEquals("餐饮外卖", backfilled)
    }

    @Test
    fun jdFoodKeywordsInPaymentEvidenceClassifyAsFood() {
        val lines = listOf("支付成功", "白条付款¥12.20", "示例爆炒牛肉饭(示例店)", "【嫩滑爽口】腐竹炒鲜切")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals("餐饮外卖", r.txn!!.category)
    }

    @Test
    fun deepseekApiTopUpIsServiceExpenseNotTransfer() {
        val lines = listOf("支付成功", "DeepSeek 充值", "商户：北京深度求索人工智能基础技术研究有限公司",
            "支付金额：¥10.00", "付款方式：零钱")
        val r = AutoBookRules.analyze(lines, "com.tencent.mm", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(10.00, tx.amount, 0.001)
        assertEquals("微信零钱", tx.fromAccount)
        assertEquals("购物消费", tx.category)
    }

    @Test
    fun genericTopUpDoesNotMisclassifyAsTransfer() {
        val phone = AutoBookRules.analyze(
            listOf("支付成功", "话费充值 ¥50.00", "付款方式：零钱"),
            "com.tencent.mm", accounts
        )
        assertTrue("reason=${phone.reason}", phone.ok)
        assertEquals("生活缴费", phone.txn!!.category)

        val unknown = AutoBookRules.analyze(
            listOf("支付成功", "某平台充值 ¥20.00", "付款方式：零钱"),
            "com.tencent.mm", accounts
        )
        assertTrue("reason=${unknown.reason}", unknown.ok)
        assertEquals("其他支出", unknown.txn!!.category)
    }

    @Test
    fun wechatWalletAndCreditQuotaOverviewNeverBecomesExpense() {
        val wallet = listOf(
            "账单", "钱包", "零钱", "¥0.00", "零钱通收益率0.86%", "银行卡", "亲属卡",
            "分付", "可用¥3300.00", "支付分", "支付设置", "身份信息", "客服中心"
        )
        val r = AutoBookRules.analyze(wallet, "com.tencent.mm", accounts)
        assertFalse("reason=${r.reason}", r.ok)

        val credit = AutoBookRules.analyze(
            listOf("支付成功", "分付", "可用¥5000.00", "¥12.00", "付款方式：零钱"),
            "com.tencent.mm", accounts
        )
        assertFalse("reason=${credit.reason}", credit.ok)
    }

    @Test
    fun pinduoduoRealPackageParsesAsShoppingExpense() {
        val lines = listOf(
            "订单支付成功", "拼多多", "实付 ¥28.90", "付款方式：中国银行储蓄卡(1431)"
        )
        val r = AutoBookRules.analyze(lines, "com.xunmeng.pinduoduo", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(28.90, tx.amount, 0.001)
        assertEquals("中国银行储蓄卡", tx.fromAccount)
        assertEquals("购物消费", tx.category)
    }

    @Test
    fun jdMarketingHomepageNeverBecomesIncome() {
        val lines = listOf(
            "客戶服务", "地址", "设置", "钻石会员", "PLUS会员", "今日必领极益",
            "¥24.15万抽¥888", "更多", "秒送外卖", "京豆", "优惠券", "备用金", "红包",
            "已到账", "京东白条"
        )
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertFalse("reason=${r.reason}", r.ok)
    }

    @Test
    fun wanUnitMarketingAmountNeverBecomesExpenseOrIncome() {
        val lines = listOf("已到账", "京东白条", "¥24.15万抽奖", "秒送外卖")
        val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts)
        assertFalse("reason=${r.reason}", r.ok)
    }

    @Test
    fun douyinPayRealPackageParsesAsExpenseWithMonthPayAccount() {
        val lines = listOf(
            "支付成功", "实付 ¥38.90", "抖音月付", "示例商品"
        )
        val refs = accounts + AccountRef("抖音月付", -300.0, "信用账户（负债）")
        val r = AutoBookRules.analyze(lines, "com.larus.nova", refs)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(38.90, tx.amount, 0.001)
        assertEquals("抖音月付", tx.fromAccount)
        assertEquals(listOf(BalanceDelta("抖音月付", -38.90)), tx.deltas)
    }

    @Test
    fun ecommercePurchaseSuccessTreeParsesExactPayAmountNotRecommendationPrices() {
        // 真机无障碍树 content-desc 结构：顶部「确认收货后抖音月付付款¥18.81」+「购买成功」，
        // 下方为商品推荐价碎片（¥6.9 / ¥0.5 / ¥9.8 / ¥16.8），绝不能误抓推荐价。
        val lines = listOf(
            "确认收货后抖音月付付款¥18.81", "购买成功",
            "¥", "6", ".9", "大促价", "¥", "0", ".5", "券后价",
            "¥", "9", ".8", "券后价", "¥", "16", ".8"
        )
        val refs = accounts + AccountRef("抖音月付", -300.0, "信用账户（负债）")
        val r = AutoBookRules.analyze(lines, "com.larus.nova", refs)
        assertTrue("reason=${r.reason}", r.ok)
        val tx = r.txn!!
        assertEquals(TxKind.EXPENSE, tx.kind)
        assertEquals(18.81, tx.amount, 0.001)
        assertEquals("抖音月付", tx.fromAccount)
        assertEquals(listOf(BalanceDelta("抖音月付", -18.81)), tx.deltas)
        assertEquals("购物消费", tx.category)
        assertEquals("购物消费", AutoBookRules.reclassifyWithMerchant(tx, "巴西固体棕榈蜡漆面美容上光"))
    }

    @Test
    fun alipayCashierConfirmPageNeverBooksBeforePayment() {
        // 真机 22:53 支付确认页（图1）：有「付款」按钮与「支付成功得2积分」营销文案，尚未扣款。
        val lines = listOf(
            "关闭", "使用密码", "烧烤", "支付金额9.92元", "支付成功得2积分",
            "订单金额,¥ 10.50", "订单金额", "¥ 10.50", "花呗立减,-¥ 0.58", "花呗立减", "-¥ 0.58",
            "已选中,花呗,支付渠道说明内容: 信贷 | 由蚂蚁消金等机构提供渠道", "花呗", "立减0.58元",
            "信贷", "由蚂蚁消金等机构提供", "求助反馈", "反馈与投诉",
            "未选中,中国银行储蓄卡,尾号(4780)", "花呗分期", "¥ 3.58×3期", "信贷分期付款", "付款"
        )
        val r = AutoBookRules.analyze(lines, "com.eg.android.AlipayGphone", accounts)
        assertFalse("付款前收银台绝不能落账，reason=${r.reason}", r.ok)
    }

    @Test
    fun alipayRealPaymentSuccessPageStillBooksExactPayAmount() {
        // 真机 22:53 支付成功页（图2）：独立「支付成功」行 +「完成」按钮 +「交易方式」。
        val lines = listOf(
            "支付成功", "回首页", "¥9.92", "烧烤", "¥10.50", "花呗立减", "-¥0.58",
            "交易方式", "花呗", "完成"
        )
        val r = AutoBookRules.analyze(lines, "com.eg.android.AlipayGphone", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(9.92, r.txn!!.amount, 0.001)
        assertEquals("花呗", r.txn!!.fromAccount)
    }

    @Test
    fun deliveryMerchantOverridesChannelNameInCategory() {
        // 京东外卖回填店名/菜品后，渠道名「京东」不得压过餐饮属性。
        val txn = AutoTxn(
            id = "ab_test", ts = 0L, packageName = "com.jingdong.app.mall", appName = "京东",
            screen = "支付成功", kind = TxKind.EXPENSE, amount = 18.43,
            merchant = "示例木桶饭 · 牛腩土豆饭", category = "购物消费",
            fromAccount = "京东白条", toAccount = "", deltas = emptyList(),
            confidence = 90, dedupKey = "k", evidence = "支付成功 | 京东白条 | 18.43"
        )
        assertEquals("餐饮外卖", AutoBookRules.reclassifyWithMerchant(txn, "示例木桶饭 · 牛腩土豆饭"))
    }

    @Test
    fun wechatMedicalPaymentOcrResultStillQueuesForUniqueAccountSupplement() {
        // 真机同形态 OCR（合成脱敏值）：支付成功标题带前导装饰句点，金额行没有货币符号。
        // 先复现旧规则断链：应能提取唯一实付 368.40，并只因缺付款账户进入跨屏补证，不得猜账户。
        val realOcr = listOf("。支付成功", "示例市税务局", "368.40", "返回商家")
        assertEquals(368.40, AutoBookRules.extractedAmount(realOcr) ?: -1.0, 0.001)
        val missing = AutoBookRules.analyze(realOcr, "com.tencent.mm", accounts)
        assertFalse("缺付款账户必须拒绝而非猜零钱，reason=${missing.reason}", missing.ok)
        assertTrue("应进入待补付款账户，reason=${missing.reason}", missing.reason.startsWith("付款账户无法唯一匹配"))
        // 会话列表补证命中本机唯一中国银行储蓄卡后，保留真实 OCR 行也能完整落账并正确分类生活缴费。
        val ok = AutoBookRules.analyze(realOcr + "支付方式：中国银行储蓄卡", "com.tencent.mm", accounts)
        assertTrue("reason=${ok.reason}", ok.ok)
        val tx = ok.txn!!
        assertEquals(368.40, tx.amount, 0.001)
        assertEquals("中国银行储蓄卡", tx.fromAccount)
        assertEquals(listOf(BalanceDelta("中国银行储蓄卡", -368.40)), tx.deltas)
        assertEquals("生活缴费", tx.category)
    }


    @Test
    fun wechatFlightResultWithCurrencyAmountQueuesPendingAndClassifiesTransport() {
        // 合成脱敏机票结果页：大字带千分位货币实付、未标商户名、摇一摇促销与返回商家。
        // 页面本身没有付款账户，必须先进入内存待补，不能猜零钱；唯一银行提醒补齐后落正确交通出行。
        val resultPage = listOf("支付成功", "示例航空", "￥4,321.50", "摇一摇，有优惠", "返回商家")
        assertEquals(4321.50, AutoBookRules.extractedAmount(resultPage) ?: -1.0, 0.001)
        val missing = AutoBookRules.analyze(resultPage, "com.tencent.mm", accounts)
        assertFalse("缺付款账户必须拒绝，reason=${missing.reason}", missing.ok)
        assertTrue("应是唯一缺账户，reason=${missing.reason}", missing.reason.startsWith("付款账户无法唯一匹配"))
        assertEquals(4321.50, AutoBookWechatHint.pendingAmountForMissingAccount(resultPage, "com.tencent.mm", missing) ?: -1.0, 0.001)
        val ok = AutoBookRules.analyze(resultPage + "支付方式：中国银行储蓄卡", "com.tencent.mm", accounts)
        assertTrue("补齐唯一账户后应能落账，reason=${ok.reason}", ok.ok)
        val tx = ok.txn!!
        assertEquals(4321.50, tx.amount, 0.001)
        assertEquals("中国银行储蓄卡", tx.fromAccount)
        assertEquals("交通出行", tx.category)
        assertEquals(listOf(BalanceDelta("中国银行储蓄卡", -4321.50)), tx.deltas)
        assertEquals(TxKind.EXPENSE, tx.kind)
    }

    @Test
    fun orderOnlyOcrDriftKeepsSamePaymentDedupKeyButDifferentReceiptRefDoesNot() {
        val myAccounts = accounts + AccountRef("美团月付", -100.0, "信用账户（负债）")
        val ref = "0123456789abcdef0123456789abcdef"
        val a = listOf(
            "支付成功", "交易成功", "¥28.80", "已计入【美团月付】账单，点击查看详情", "支付优惠", "-¥0.01", "支付方式", ref,
            "美团月付", "今日下单奖励", "领取", "完成"
        )
        val reordered = listOf(
            "支付成功", "交易成功", "¥28.80", "已计入【美团月付】账单，点击查看详情", "-¥0.01", "支付优惠", "支付方式", ref,
            "美团月付", "今日下单奖励", "完成", "领取"
        )
        val r1 = AutoBookRules.analyze(a, "com.sankuai.meituan.takeoutnew", myAccounts, now = 1000L)!!
        val r2 = AutoBookRules.analyze(reordered, "com.sankuai.meituan.takeoutnew", myAccounts, now = 2000L)!!
        assertTrue(r1.ok && r2.ok)
        assertNotEquals("证据展示保留原顺序便于审计", r1.txn!!.evidence, r2.txn!!.evidence)
        assertEquals("同一支付凭证的OCR节点顺序漂移不得改变去重键", r1.txn!!.dedupKey, r2.txn!!.dedupKey)
        // 另一笔同额同账户真实付款的回执引用不同，必须生成不同去重键，不能被当作上一单。
        val fresh = AutoBookRules.analyze(a.map { if (it == ref) "fedcba9876543210fedcba9876543210" else it },
            "com.sankuai.meituan.takeoutnew", myAccounts, now = 3000L)!!
        assertTrue(fresh.ok)
        assertNotEquals(r1.txn!!.dedupKey, fresh.txn!!.dedupKey)
    }

    @Test
    fun bareResultAmountOnlyTrustedOnUniqueResultPage() {
        // 非结果页裸数字不提升为金额。
        val notResult = listOf("示例市税务局", "368.40")
        assertNull(AutoBookRules.extractedAmount(notResult))
        assertFalse(AutoBookRules.analyze(notResult, "com.tencent.mm", accounts).ok)
        // 结果页出现多个不同的裸小数金额：歧义，拒绝。
        val ambiguous = listOf("。支付成功", "示例市税务局", "368.40", "25.00", "返回商家")
        assertNull(AutoBookRules.extractedAmount(ambiguous))
        assertFalse(AutoBookRules.analyze(ambiguous + "支付方式：中国银行储蓄卡", "com.tencent.mm", accounts).ok)
        // 有 ¥ 的正常页面仍按原货币/标签层提取，不被裸金额兜底干扰。
        val normal = listOf("支付成功", "商户：瑞幸咖啡", "支付金额：￥18.50", "付款方式：零钱")
        val r = AutoBookRules.analyze(normal, "com.tencent.mm", accounts)
        assertTrue("reason=${r.reason}", r.ok)
        assertEquals(18.50, r.txn!!.amount, 0.001)
        assertEquals("微信零钱", r.txn!!.fromAccount)
    }

    @Test
    fun treeResultWithoutAcceptedAmountOrAccountRequestsVisualFallbackOnlyOnPaymentResult() {
        val meituan = "com.sankuai.meituan.takeoutnew"
        val withCredit = accounts + AccountRef("美团月付", -100.0, "信用账户（负债）")
        // 真机形态：树已有多行含可见支付结果标题与推荐流，却未给出可见支付弹层的金额；不能因为树行数多就放弃可见OCR。
        // 不含订单态“订单详情/交易成功”等，确保旧 AutoBookOrderDetail.needsOcr 入口为 false，由新补读决策真实接管。
        val treeWithoutAmount = listOf(
            "支付成功", "完成", "支付成功", "预计18:05-18:20送达", "商家已接单",
            "新人福利红包", "立享惊喜特惠", "点我领取", "示例推荐烤鸭店（测试店）", "月售500+", "人均40"
        )
        // 必须真实绕过旧入口：行数>=3 且旧订单详情入口为false，否则证明不了新补读分支接管了这类事故帧。
        assertTrue(treeWithoutAmount.size >= 3)
        assertFalse("夹具若让旧入口已OCR，新补读测试就是假绿", AutoBookOrderDetail.needsOcr(treeWithoutAmount))
        val missingAmount = AutoBookRules.analyze(treeWithoutAmount, meituan, withCredit)
        assertFalse(missingAmount.ok)
        assertEquals("未提取到唯一金额", missingAmount.reason)
        assertTrue(AutoBookRules.needsOcrAfterTreeMiss(treeWithoutAmount, meituan, missingAmount.reason))
        assertTrue(AutoBookRules.needsSupplementalOcr(treeWithoutAmount, meituan, missingAmount.reason, ocrAtEntry = false, ocrSupported = true))
        assertFalse("入口OCR已发生时不得重复请求", AutoBookRules.needsSupplementalOcr(treeWithoutAmount, meituan, missingAmount.reason, ocrAtEntry = true, ocrSupported = true))
        assertFalse("离线OCR不支持时不得请求", AutoBookRules.needsSupplementalOcr(treeWithoutAmount, meituan, missingAmount.reason, ocrAtEntry = false, ocrSupported = false))

        val noBoundAccount = listOf("支付成功", "完成", "支付成功", "实付 ¥27.36", "支付方式", "美团月付", "完成", "满38减18")
        assertFalse(AutoBookOrderDetail.needsOcr(noBoundAccount))
        val missingAccount = AutoBookRules.analyze(noBoundAccount, meituan, accounts)
        assertFalse(missingAccount.ok)
        assertTrue(missingAccount.reason.startsWith("付款账户无法唯一匹配"))
        assertTrue(AutoBookRules.needsOcrAfterTreeMiss(noBoundAccount, meituan, missingAccount.reason))
        assertTrue(AutoBookRules.needsSupplementalOcr(noBoundAccount, meituan, missingAccount.reason, ocrAtEntry = false, ocrSupported = true))

        // 同一批树文本现在由真实可见像素补全：金额与付款方式来自本机离线OCR，仍走原有账户/方向/分类规则。
        val visible = listOf(
            "17:50", "外卖配送", "到店自取(减2元)", "交易成功 ¥27.36",
            "已计入【美团月付】账单，点击查看详情", "支付优惠", "-¥0.01", "支付方式", "月付 美团月付", "完成"
        )
        val recovered = AutoBookRules.analyze(visible, meituan, withCredit)
        assertTrue("reason=${recovered.reason}", recovered.ok)
        assertEquals(27.36, recovered.txn!!.amount, 0.001)
        assertEquals("美团月付", recovered.txn!!.fromAccount)
        assertEquals(TxKind.EXPENSE, recovered.txn!!.kind)
        assertEquals("餐饮外卖", recovered.txn!!.category)
        assertEquals(listOf(BalanceDelta("美团月付", -27.36)), recovered.txn!!.deltas)

        // 付款前收银台、评论/聊天、普通订单页不得因一句“支付成功”就扩大OCR频率或无据补账。
        val cashier = listOf("收银台", "待支付", "支付方式", "美团月付", "确认支付")
        val chat = listOf("聊天", "张三", "昨天说支付成功了", "晚上吃什么", "输入框")
        val delivered = listOf("订单已完成", "免配送费", "示例肠粉店（测试店）", "月售400+")
        for ((badPkg, badLines) in listOf(meituan to cashier, meituan to chat, "com.tencent.mm" to chat, meituan to delivered)) {
            val rr = AutoBookRules.analyze(badLines, badPkg, withCredit)
            assertFalse(rr.ok)
            assertFalse("非支付结果或非目标App不得触发补偿OCR: ${rr.reason}", AutoBookRules.needsOcrAfterTreeMiss(badLines, badPkg, rr.reason))
        }
        assertFalse(AutoBookRules.needsOcrAfterTreeMiss(treeWithoutAmount, "com.other.app", missingAmount.reason))
        // 复审反例：普通已完成订单详情不是支付弹层。没有独立结果态标题时不得补读，否则整页OCR会把旧单实付/账户再记一遍。
        val completedOldOrder = listOf("订单详情", "商品总价", "优惠", "完成", "示例麻辣鱼粉")
        val old = AutoBookRules.analyze(completedOldOrder, meituan, withCredit)
        assertFalse(old.ok)
        assertFalse("普通订单页缺独立结果标题", AutoBookRules.isPaymentResultSurface(completedOldOrder, meituan))
        assertFalse("旧单详情不得补读OCR", AutoBookRules.needsOcrAfterTreeMiss(completedOldOrder, meituan, old.reason))
        // 微信普通聊天气泡里的独立标题也不补读；真实微信结果只保留旧树<3的OCR入口及其补账户路径。
        val chatReceipt = listOf("微信", "好友", "支付成功", "图片")
        val chatRes = AutoBookRules.analyze(chatReceipt, "com.tencent.mm", accounts)
        assertFalse(chatRes.ok)
        assertFalse("微信聊天不补读OCR", AutoBookRules.needsOcrAfterTreeMiss(chatReceipt, "com.tencent.mm", chatRes.reason))
        assertFalse(AutoBookRules.needsSupplementalOcr(chatReceipt, "com.tencent.mm", chatRes.reason, ocrAtEntry = false, ocrSupported = true))
        // 支付结果标题（含同行实付）才是补读依据，付款前信号仍否决。
        assertTrue(AutoBookRules.isPaymentResultSurface(listOf("订单详情", "支付成功", "完成"), meituan))
        assertFalse(AutoBookRules.isPaymentResultSurface(listOf("收银台", "待支付", "支付成功", "确认支付"), meituan))
        assertFalse(AutoBookRules.isPaymentResultSurface(listOf("支付成功得2积分"), meituan))

        // OCR落账后的驻留绑定具体交易语义，不是“同包一律拦”：动态促销变化仍同笔，同包新金额必须是新交易。
        val ocrMutatedTree = treeWithoutAmount + listOf("限时红包已到账", "猜你喜欢", "示例推荐饮品第二杯半价")
        val first = recovered.txn!!
        val hold = AutoBookRules.OcrPageHold(meituan, AutoBookRules.ocrTxnIdentity(first))
        assertEquals("同包同支付表面且动态变化仍保留交易驻留", hold, AutoBookRules.retainedOcrHold(hold, meituan, ocrMutatedTree))
        assertEquals("原树帧仍保留交易驻留", hold, AutoBookRules.retainedOcrHold(hold, meituan, treeWithoutAmount))
        assertNull("离开支付表面后解除", AutoBookRules.retainedOcrHold(hold, meituan, cashier))
        assertNull("切到别的包解除", AutoBookRules.retainedOcrHold(hold, "com.jingdong.app.mall", ocrMutatedTree))
        assertNull("进程初始无驻留状态", AutoBookRules.retainedOcrHold(null, meituan, treeWithoutAmount))
        assertEquals("同一OCR交易重读（即使换id/时间/证据噪声）仍判同页重复",
            AutoBookRules.OcrHoldVerdict.SAME_PAGE_DUPLICATE,
            AutoBookRules.ocrHoldVerdict(hold, meituan, first.copy(id = "rescan", ts = first.ts + 120_000L, evidence = first.evidence + " | 推荐刷新")))
        // 纯自绘/Canvas页可能没有任何树文本：驻留只需包名+交易身份，不依赖树存在或表面判定。
        val emptyTreeHold = AutoBookRules.OcrPageHold(meituan, AutoBookRules.ocrTxnIdentity(first))
        assertEquals("空树OCR落账后的同交易复读同样抑制", AutoBookRules.OcrHoldVerdict.SAME_PAGE_DUPLICATE,
            AutoBookRules.ocrHoldVerdict(emptyTreeHold, meituan, first.copy(id = "empty-tree-rescan", ts = first.ts + 120_000L)))
        val newOrderSamePkg = first.copy(id = "new-order", ts = first.ts + 120_000L, amount = 99.00, deltas = listOf(BalanceDelta("美团月付", -99.00)))
        assertEquals("同包新单新金额必须放行，绝不能被旧OCR锁吞掉",
            AutoBookRules.OcrHoldVerdict.NEW_TRANSACTION, AutoBookRules.ocrHoldVerdict(hold, meituan, newOrderSamePkg))
        assertEquals("另一账户同额是新交易", AutoBookRules.OcrHoldVerdict.NEW_TRANSACTION,
            AutoBookRules.ocrHoldVerdict(hold, meituan, first.copy(id = "other-account", fromAccount = "微信零钱")))
        assertEquals("首次无驻留状态正常处理", AutoBookRules.OcrHoldVerdict.NONE, AutoBookRules.ocrHoldVerdict(null, meituan, first))
        // Store判重返回false时也须登记驻留（只在OCR路径，由Service接线）；非去重拒绝不得误锁页。
        assertTrue(AutoBookRules.isOcrPageDedupReason("证据去重命中"))
        assertTrue(AutoBookRules.isOcrPageDedupReason("同来源同金额时间窗去重"))
        assertFalse(AutoBookRules.isOcrPageDedupReason("目标账户不在自动记账范围"))
        assertTrue("仍缺字段时新帧本应可补读，只有该交易登记驻留后才抑制复读", AutoBookRules.needsOcrAfterTreeMiss(ocrMutatedTree, meituan, missingAmount.reason))
    }
    @Test
    fun jdOrderListPendingCashbackNeverBecomesIncomeAcrossNoisyOcr() {
        val withCash = accounts + AccountRef("现金", 300.0, "现金")
        val variants = listOf(
            listOf("全部 购物 秒送外卖", "待付款", "待收货", "待使用", "外卖示例酸菜鱼（示例店）", "*16.28", "示例豆腐煲+米饭1人份",
                "【返现金】您有一笔返现已到账,侍领取", "查看发票", "退款/售后", "再次购买", "外卖示例炒米粉（示例店）", "¥16.11", "示例麻辣炒米粉1人份", "共1件"),
            listOf("全部 购物 秒送外实", "服务维修", "智能筛选", "待付款 待收货", "待使用", "外卖示例酸菜鱼（示例店）", "*16.28",
                "【返现金】您有一笔返现已到账,待领取", "退款/售后", "再次购买", "外卖示例炒米粉（示例店）", "¥16.11", "示例麻辣炒米粉1人份"),
            listOf("全部 购物 秒送外卖", "待收货", "待使便用", "【返黄金】您有一笔返现已到账,侍领取", "外卖示例炒米粉（示例店）", "¥16.11", "示例炒米粉1人份", "超级月卡")
        )
        for ((i, lines) in variants.withIndex()) {
            val r = AutoBookRules.analyze(lines, "com.jingdong.app.mall", withCash)
            assertFalse("订单列表待领取权益的OCR变体${i}不得入账，实际=${r.txn?.kind}:${r.txn?.amount}", r.ok)
            assertFalse("不得以任何现金到账/收入方向记账: 变体$i kind=${r.txn?.kind}", r.txn?.kind == TxKind.INCOME)
        }
        // 对照：真实京东支付结果页即使同时带大量抽奖/红包促销，仍必须保留正常消费记账（不能靠整页负向误杀）。
        val paid = listOf("返回", "支付成功", "回首页", "白条付款¥19.50", "查看订单", "12元宝藏金券", "下单抽抽乐", "活动规则",
            "限时红包已到账", "满15减10", "满4.01减4元", "抽奖中", "倒计时", "谢谢参与", "满15减10")
        val good = AutoBookRules.analyze(paid, "com.jingdong.app.mall", accounts)
        assertTrue("真实支付结果页不得被权益词误拒: ${good.reason}", good.ok)
        assertEquals(TxKind.EXPENSE, good.txn!!.kind)
        assertEquals(19.50, good.txn!!.amount, 0.001)
        assertEquals("京东白条", good.txn!!.fromAccount)
    }

    @Test
    fun eastmoneyMarginHoldingsValueEqualToCandidateTotalWithoutCashProofIsRejected() {
        // 合成脱敏的加载瞬态：总资产锚点下方只剩与证券市值同值的候选，可用标签已出现但没有可核对的值。
        // 旧恒等式遇到缺失可用值直接放行，会把持仓市值吞成总资产；无正证据不得校准。
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        val wrong = cl(
            c("总资产", 28, 1145), c("135,790.00", 28, 1217),
            c("证券市值", 28, 1346), c("135,790.00", 28, 1415),
            c("可用", 748, 1346)
        )
        val oldError = AutoBookSnapshot.analyzeCapture(wrong, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.filter { it.kind == TxKind.BALANCE_SYNC }
        assertTrue("持仓市值在缺少可用证明时不得作为总资产校准: " + oldError.joinToString { it.amount.toString() }, oldError.isEmpty())
        // 对照一：明细确曾完整读到资金，可核对 证券市值+可用=总资产 时即使数值相等也允许。
        val zeroCash = cl(
            c("总资产", 28, 1145), c("135,790.00", 28, 1217),
            c("证券市值", 28, 1346), c("135,790.00", 28, 1415),
            c("可用", 748, 1346), c("0.00", 748, 1415)
        )
        val verified = AutoBookSnapshot.analyzeCapture(zeroCash, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.single { it.kind == TxKind.BALANCE_SYNC }
        assertEquals(135790.00, verified.amount, 0.001)
        // 对照二：旧版首页只暴露总资产与证券市值时，总资产严格大于持仓市值且有当日盈亏结构，仍按既有行为允许。
        val home = cl(
            c("总资产", 20, 500), c("仓位 89.2%", 120, 500), c("当日盈亏", 300, 500),
            c("12,345.67", 20, 560), c("+128.50", 300, 560),
            c("证券市值", 20, 640), c("10,000.00", 20, 700)
        )
        assertEquals(12345.67, AutoBookSnapshot.analyzeCapture(home, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.single { it.kind == TxKind.BALANCE_SYNC }.amount, 0.001)
    }

    @Test
    fun eastmoneyTotalBelowObservedSecuritiesOrWithUnreadableComponentsIsRejected() {
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        // 总资产不得小于同页可读的证券市值；小于时不是正常总览，不拿来做绝对校准。
        val below = cl(
            c("总资产", 28, 1145), c("120,000.00", 28, 1217),
            c("证券市值", 28, 1346), c("135,790.00", 28, 1415),
            c("可用", 748, 1346)
        )
        assertTrue(AutoBookSnapshot.analyzeCapture(below, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
        // 明细标签出现却读不到证券市值数值：不能用其它列/加载残帧兜底。
        val noSecurities = cl(
            c("总资产", 28, 1145), c("135,790.00", 28, 1217),
            c("证券市值", 28, 1346), c("可用", 748, 1346), c("10,000.00", 748, 1415)
        )
        assertTrue(AutoBookSnapshot.analyzeCapture(noSecurities, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
    }

    @Test
    fun eastmoneySecurityValueAliasesAndUnreadableAvailableCannotBypassOverviewIdentity() {
        val accs = accounts + AccountRef("东方财富", 200000.0, "投资账户")
        // 复审P2：真机新表使用「市值/可用资金」等别名；只认三个精确标签会漏过与持仓同额的伪总资产。
        val aliases = cl(
            c("总资产", 28, 1145), c("135,790.00", 28, 1217),
            c("市值", 28, 1346), c("135,790.00", 28, 1415), c("可用资金", 748, 1346)
        )
        assertTrue("市值/可用资金别名不得绕过正证据", AutoBookSnapshot.analyzeCapture(aliases, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
        val withYuan = cl(
            c("总资产(元)", 28, 1145), c("135,790.00", 28, 1217),
            c("证券市值(元)", 28, 1346), c("135,790.00", 28, 1415), c("可用(元)", 748, 1346)
        )
        assertTrue("带(元)后缀的分项同样须校验", AutoBookSnapshot.analyzeCapture(withYuan, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
        // 可用标签出现但数值未与列对齐/不可读：不得退化为只看“总资产略高于市值”就放行。
        val unreadableCash = cl(
            c("总资产", 28, 1145), c("100,000.01", 28, 1217),
            c("证券市值", 28, 1346), c("100,000.00", 28, 1415),
            c("可用", 748, 1346), c("0.00", 920, 1415)
        )
        assertTrue("可用数值不可对齐读取时应拒绝而非fail-open", AutoBookSnapshot.analyzeCapture(unreadableCash, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
        // 复审残余：持仓/资金列出现未知别名时不满足“可核对正证据”，不得因三个标签都未命中就fail-open。
        val unknownAliases = cl(
            c("总资产", 28, 1145), c("135,790.00", 28, 1217),
            c("持仓市值", 28, 1346), c("135,790.00", 28, 1415), c("可取资金", 748, 1346)
        )
        assertTrue("无可核对分项正证据时裸总资产不校准", AutoBookSnapshot.analyzeCapture(unknownAliases, "com.eastmoney.android.berlin", accs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
        // 对照：真正「我的资产」明细表(市值列右对齐/可用资金同行右值)满足恒等式，仍须正常校准与记收益。
        val full = eastmoneyAssetTable("+432.10", 481)
        val good = AutoBookSnapshot.analyzeCapture(full, "com.eastmoney.android.berlin", accs).mapNotNull { it.txn }
        assertEquals(230000.00, good.single { it.kind == TxKind.BALANCE_SYNC }.amount, 0.001)
        assertEquals(432.10, good.single { it.kind == TxKind.PROFIT_SNAPSHOT }.amount, 0.001)
    }

    @Test
    fun alipayFundReturnsOverviewWithoutTotalAssetNeverBecomesProfit() {
        // 合成脱敏的收益总览下钻形态：页面只有昨日收益/上周/本年等卡片，没有总资产概览；旧锚点把下方的长周期收益配给昨日收益。
        val lines = listOf(
            c("全部", 40, 100), c("本年", 120, 100), c("-56.78", 250, 100),
            c("昨日收益(元)", 40, 300), c("-1,234.56", 40, 400), c("本年收益(元)", 220, 400),
            c("收益总览", 40, 520), c("跟市场对比", 240, 520), c("上周", 40, 640),
            c("你的收益报告待查收", 40, 760), c("收益率", 40, 880), c("-13.36%", 160, 880), c("近一年", 40, 1000)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val out = AutoBookSnapshot.analyzeCapture(lines, "com.eg.android.AlipayGphone", snapshotAccounts, 1000L).mapNotNull { it.txn }
        assertTrue("无总资产总览上下文，收益总览/下钻卡片不得生成收益快照: " + out.joinToString { it.kind.name + ":" + it.amount }, out.isEmpty())
    }

    @Test
    fun eastmoneyMarginPositionColumnsNeverMasqueradeAsAccountDailyProfit() {
        // 合成脱敏的两融持仓表：很多同名列头/交易控件与单列金额；不是「我的资产」总览，任一局部列不得记成东方财富总收益。
        val lines = listOf(
            c("资金持仓", 40, 100), c("撤单", 160, 100), c("担保品", 280, 100), c("融券卖出", 400, 100), c("融资买入", 540, 100),
            c("委托成交", 40, 220), c("融资融券学堂", 240, 220), c("股票/市值", 40, 480), c("现价/成本", 220, 480),
            c("持仓/可用", 400, 480), c("持仓盈亏", 580, 480), c("当日盈亏", 760, 480),
            c("示例证券", 40, 600), c("+432.10", 760, 600), c("+120.00", 580, 600), c("银证转账", 40, 800)
        ).map { CaptureLine(it.first, it.second, it.third) }
        val out = AutoBookSnapshot.analyzeCapture(lines, "com.eastmoney.android.berlin", snapshotAccounts, 1000L).mapNotNull { it.txn }
        assertTrue("两融明细页不得生成东方财富收益/资产校准: " + out.joinToString { it.kind.name + ":" + it.amount }, out.isEmpty())
        // 对照：真正的我的资产总览仍有同列当日盈亏与资产校准。
        val good = AutoBookSnapshot.analyzeCapture(eastmoneyAssetTable("+432.10", 481), "com.eastmoney.android.berlin", snapshotAccounts, 1000L).mapNotNull { it.txn }
        assertEquals(432.10, good.single { it.kind == TxKind.PROFIT_SNAPSHOT }.amount, 0.001)
        assertEquals(230000.0, good.single { it.kind == TxKind.BALANCE_SYNC }.amount, 0.001)
    }
    @Test
    fun jdPaidResultReplayKeepsStableReceiptAcrossLotteryNoiseAndRequiresFreshCheckoutForNewPayment() {
        val fresh = listOf("返回", "支付成功", "回首页", "白条付款¥19.50", "查看订单", "12元宝藏金券", "下单抽抽乐", "活动规则",
            "1元包邮", "10元话费券", "满4.01减4元", "试用领取", "抽奖中", "满3.9减2.9", "倒计时", "3", "5京豆", "谢谢参与", "满15减10")
        val revisited = listOf("返回", "支付成功", "回首页", "白条付款¥19.50", "查看订单", "12元宝藏金券", "下单抽抽乐", "活动规则",
            "恭喜你，抽中3项奖励", "满15减10", "满4.01减4元", "满3.9减2.9", "示例餐补券", "立即领取", "不感兴趣")
        val a = AutoBookRules.analyze(fresh, "com.jingdong.app.mall", accounts).txn
        val b = AutoBookRules.analyze(revisited, "com.jingdong.app.mall", accounts).txn
        assertNotNull(a); assertNotNull(b)
        assertNotEquals("促销尾部变化会让整页证据键不同，原本无法靠去重键拦", a!!.dedupKey, b!!.dedupKey)
        val ka = AutoBookRules.stablePaymentReceiptKey(a)
        assertNotNull("完整支付成功+渠道付款行应得到稳定重访凭据", ka)
        assertEquals("25分钟后回看同一结果页仍同凭据", ka, AutoBookRules.stablePaymentReceiptKey(b))
        assertEquals("另一金额是不同支付", false, ka == AutoBookRules.stablePaymentReceiptKey(b.copy(amount = 20.50)))
        assertEquals("另一扣款渠道是不同支付", false, ka == AutoBookRules.stablePaymentReceiptKey(b.copy(fromAccount = "微信零钱")))
        assertNull("缺少完整结果标题/渠道付款行不得生成重访凭据",
            AutoBookRules.stablePaymentReceiptKey(a.copy(evidence = "全部 | 购物 | 秒送外卖 | 待付款 | ¥16.11 | 待领取")))
        assertTrue("新支付的真实收银台/确认页观察是重新开启会话的依据",
            AutoBookRules.isFreshCheckoutObservation(listOf("收银台", "待支付", "应付金额 ¥19.50", "确认支付", "付款方式：京东白条")))
        assertTrue(AutoBookRules.isFreshCheckoutObservation(listOf("提交订单", "选择支付方式")))
        assertFalse("旧支付结果页不是新支付旅程", AutoBookRules.isFreshCheckoutObservation(fresh))
        assertFalse("订单列表包含待付款/立即支付入口也不算新支付旅程",
            AutoBookRules.isFreshCheckoutObservation(listOf("全部", "购物", "秒送外卖", "待付款", "立即支付", "待收货", "再次购买")))
    }
    @Test
    fun pendingBenefitSplitAcrossOcrLinesStillNeverIncomeAndLegitimateCreditsKeepDirection() {
        val withCash = accounts + AccountRef("现金", 300.0, "现金")
        // 复审P2：OCR把「返现已到账」和「待领取」拆成相邻节点/行，仍必须剔除整段待领取营销。
        val split = listOf("全部", "购物", "待收货", "待使用", "外卖示例炒米粉（示例店）", "¥16.11", "示例炒米粉1人份",
            "【返现金】您有一笔返现已到账", "侍领取", "查看发票", "再次购买")
        val pending = AutoBookRules.analyze(split, "com.jingdong.app.mall", withCash)
        assertFalse("跨行待领取权益不得入账: ${pending.txn?.kind}/${pending.reason}", pending.ok)
        assertNotEquals(TxKind.INCOME, pending.txn?.kind)
        // 合法银行入账：补贴/奖励金到账不能因「已到账」+权益词被误拒，更不能方向反转。
        for (extra in listOf("补贴已到账", "奖励金已到账", "工资已到账")) {
            val r = AutoBookRules.analyze(listOf("【招商银行】您尾号1234账户于12月30日收入人民币200.00元，$extra，余额已更新"), AutoBookRules.SMS_PACKAGE, accounts)
            assertTrue("真实入账不得拒记: $extra (${r.reason})", r.ok)
            assertEquals("真实入账方向: $extra", TxKind.INCOME, r.txn!!.kind)
            assertEquals(200.0, r.txn!!.amount, 0.001)
        }
        // 红包提现到账若可解析为已有账户间转账应为TRANSFER（或账户证据不足拒绝），不能落成EXPENSE。
        val redPacketWithdraw = AutoBookRules.analyze(listOf("红包提现到账成功", "提现金额 ¥8.88", "到账账户：中国银行储蓄卡", "付款方式：支付宝余额"), "com.eg.android.AlipayGphone", accounts)
        assertTrue("红包提现不得记成支出: ${redPacketWithdraw.txn?.kind}/${redPacketWithdraw.reason}", !redPacketWithdraw.ok || redPacketWithdraw.txn!!.kind == TxKind.TRANSFER)
        // 只有「红包已到账」而无支付标题/银行入账凭证：证据不够应拒绝，不得静默落成支出或收入。
        val ambiguous = AutoBookRules.analyze(listOf("微信零钱", "红包已到账", "¥8.88"), "com.jingdong.app.mall", accounts)
        assertFalse("孤立红包到账不得记成支出: ${ambiguous.txn?.kind}/${ambiguous.reason}", ambiguous.ok)
        // 真实支付结果页同屏/同行带红包促销：仍是消费，不因促销被拒或被当收入。
        val paid = listOf("返回", "支付成功！红包已到账", "白条付款¥19.50", "查看订单", "下单抽抽乐", "抽奖中", "满15减10")
        val good = AutoBookRules.analyze(paid, "com.jingdong.app.mall", accounts)
        assertTrue("真实支付页不得被红包营销误拒: ${good.reason}", good.ok)
        assertEquals(TxKind.EXPENSE, good.txn!!.kind)
        assertEquals(19.50, good.txn!!.amount, 0.001)
    }

    @Test
    fun receiptRemembersOnlyCommittedOrTrueDedupNeverTransientFailure() {
        val key = "jd-ocr-result-v1|白条付款|19.50|京东白条|"
        assertTrue(AutoBookRules.shouldRememberPaymentReceipt(true, "ok", null, null))
        assertTrue(AutoBookRules.shouldRememberPaymentReceipt(false, "证据去重命中", null, key))
        assertTrue(AutoBookRules.shouldRememberPaymentReceipt(false, "同来源同金额时间窗去重", "com.jingdong.app.mall", null))
        for (failure in listOf("自动记账未启用", "上一笔落账尚未恢复完成", "落账暂存失败", "落账写入未完成，已保留恢复日志", "目标账户不在自动记账范围", "来源不在白名单", "付款账户无法唯一匹配")) {
            assertFalse("失败后必须允许原页重试，不得登记已处理: $failure", AutoBookRules.shouldRememberPaymentReceipt(false, failure, "com.jingdong.app.mall", key))
            assertFalse(AutoBookRules.shouldRememberPaymentReceipt(false, failure, null, key))
        }
        assertFalse("没有OCR/结果凭据的去重不登记", AutoBookRules.shouldRememberPaymentReceipt(false, "证据去重命中", null, null))
    }
}


