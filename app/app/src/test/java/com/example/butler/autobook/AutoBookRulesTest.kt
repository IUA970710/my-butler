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
        AccountRef("支付宝余额", 300.0, "虚拟账户")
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
        val lines = listOf("支付成功", "订单金额 ¥35.60", "实付 ¥40.00", "付款方式：京东白条")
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
    fun dedupKeyStableForSameEvidence() {
        val lines = listOf("支付成功", "实付 ¥35.60", "付款方式：京东白条")
        val a = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts, now = 1000L)!!
        val b = AutoBookRules.analyze(lines, "com.jingdong.app.mall", accounts, now = 2000L)!!
        assertEquals(a.txn!!.dedupKey, b.txn!!.dedupKey)
        assertNotEquals(a.txn!!.id, b.txn!!.id)
    }
}
