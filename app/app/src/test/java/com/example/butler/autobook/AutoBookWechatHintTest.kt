package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoBookWechatHintTest {

    private val accounts = listOf(
        AccountRef("中国银行储蓄卡", 1000.0, "储蓄卡"),
        AccountRef("微信零钱", 100.0, "现金账户"),
        AccountRef("花呗", 500.0, "信用账户")
    )

    @Test
    fun readsWechatPayAmountAndBankServiceNoticeFromChatList() {
        val lines = listOf(
            "微信", "已登录Windows电脑", "吴志昊", "10:39",
            "公众号", "叶若天天开心",
            "服务号", "[5条通知]", "中国银行微银行: 交易成功提醒", "10:23",
            "微信支付", "已支付¥10.00", "10:23"
        )
        val hint = AutoBookWechatHint.parse(lines)
        assertTrue(hint.isChatList)
        assertEquals(10.0, hint.payAmount ?: -1.0, 0.001)
        assertEquals(listOf("中国银行"), hint.banks)
        assertEquals("中国银行储蓄卡", AutoBookWechatHint.resolveAccount(hint.banks, accounts))
    }

    @Test
    fun splitLinesStillYieldBankAndAmount() {
        val lines = listOf(
            "服务号", "[5条通知]", "中国银行微银行", "交易成功提醒", "10:23",
            "微信支付", "已支付￥10.00", "10:23"
        )
        val hint = AutoBookWechatHint.parse(lines)
        assertEquals(10.0, hint.payAmount ?: -1.0, 0.001)
        assertEquals("中国银行储蓄卡", AutoBookWechatHint.resolveAccount(hint.banks, accounts))
    }

    @Test
    fun ambiguousOrUnknownBankNeverGuesses() {
        assertNull(AutoBookWechatHint.resolveAccount(emptyList(), accounts))
        assertNull(AutoBookWechatHint.resolveAccount(listOf("中国银行", "工商银行"), accounts))
        assertNull(AutoBookWechatHint.resolveAccount(listOf("建设银行"), accounts))
        val twoCards = accounts + AccountRef("中国银行信用卡", 200.0, "信用账户")
        assertNull(AutoBookWechatHint.resolveAccount(listOf("中国银行"), twoCards))
    }

    @Test
    fun paymentResultPageIsNotMistakenForChatList() {
        val hint = AutoBookWechatHint.parse(listOf("支付成功", "杭州深度求索", "10.00", "完成"))
        assertFalse(hint.isChatList)
        assertNull(hint.payAmount)
    }

    @Test
    fun combinedLinesResolveAccountWithExistingRules() {
        val base = listOf("支付成功", "杭州深度求索", "¥10.00", "完成")
        val failed = AutoBookRules.analyze(base, "com.tencent.mm", accounts)
        assertFalse(failed.ok)
        assertTrue("reason=${failed.reason}", failed.reason.startsWith("付款账户无法唯一匹配"))

        val amount = AutoBookRules.extractedAmount(base)
        assertEquals(10.0, amount ?: -1.0, 0.001)
        val ok = AutoBookRules.analyze(base + "支付方式：中国银行储蓄卡", "com.tencent.mm", accounts)
        assertTrue("reason=${ok.reason}", ok.ok)
        assertEquals("中国银行储蓄卡", ok.txn!!.fromAccount)
        assertEquals("购物消费", ok.txn!!.category)
    }
}
