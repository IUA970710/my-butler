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
    fun sentOrViewedScreenshotIsNotAWechatPaymentSurfaceButRealPayResultRemainsEligible() {
        val meituanPaymentOcr = listOf(
            "17:50", "外卖配送", "到店自取(减2元)", "交易成功 ¥27.36",
            "已计入【美团月付】账单，点击查看详情", "支付优惠", "-¥0.01", "支付方式", "月付 美团月付", "完成"
        )
        // 截图发送预览：微信树只给发送状态，OCR却把图片里的另一笔支付文案读出来。
        assertTrue("正在发送中的图片内支付文字不得被当成微信支付", AutoBookWechatHint.isImageTransferSurface(listOf("正在发送中"), meituanPaymentOcr))
        // 图片预览/重访控件与支付截图正文同帧，同样不能作为支付结果。
        assertTrue(AutoBookWechatHint.isImageTransferSurface(listOf(), listOf("最近项目", "交易成功¥27.36", "预览(2)", "发送2", "原图")))
        assertTrue(AutoBookWechatHint.isImageTransferSurface(listOf("原图", "发送(1)"), listOf("交易成功 ¥27.36", "完成")))
        // 复审反例：发送提示省略号、仅暴露发送按钮、仅暴露原图/查看原图、普通聊天图片气泡，都不构成支付界面。
        for (viewerTree in listOf(listOf("发送中…"), listOf("发送中..."), listOf("发送（1）"), listOf("发送[1]"), listOf("发送(1)"), listOf("原图"), listOf("查看原图", "完成"), listOf("微信", "好友", "图片"), listOf("微信", "文件传输助手"), listOf("微信", "好友", "输入框"), listOf("最近项目", "预览(2)"))) {
            assertTrue("媒体/聊天表面仍漏拦: $viewerTree", AutoBookWechatHint.isImageTransferSurface(viewerTree, meituanPaymentOcr))
        }
        // 发送后打开图片查看器：树只暴露保存/转发及通用导航按钮，没有媒体节点也只能得到这些控件，仍须拦截。OCR 的“提醒”词不能豁免。
        for (viewerChrome in listOf(listOf("保存图片", "转发给朋友"), listOf("返回", "更多", "保存图片", "转发给朋友"), listOf("完成", "保存图片", "转发给朋友", "编辑"))) {
            assertTrue("已发送图片查看器漏拦: $viewerChrome", AutoBookWechatHint.isImageTransferSurface(viewerChrome, meituanPaymentOcr))
        }
        val chatListWithBank = listOf("微信", "已登录Windows电脑", "示例联系人", "服务号", "微信支付", "已支付¥10.00", "中国银行微银行: 交易成功提醒", "10:23")
        assertTrue("媒体图片里的提醒词不能先于媒体门豁免", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "好友", "图片"), listOf("交易成功 ¥18.87", "支付方式", "美团月付", "交易提醒", "完成")))
        assertTrue("媒体节点先于严格补证豁免，会话列表截图也不得补账户", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "好友", "图片"), chatListWithBank))
        assertTrue("发送节点同样先于银行补证豁免", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "发送", "输入框"), chatListWithBank))
        assertTrue("完整标题规则须归一标题与金额间OCR感叹号", AutoBookRules.isPaymentResultHeading("交易成功!¥27.36"))
        assertTrue("标题尾叹号也应为装饰", AutoBookRules.isPaymentResultHeading("交易成功！"))
        assertTrue("正常支付结果正文可能含完成/交易成功，不能被当作发送控件", !AutoBookWechatHint.isImageTransferSurface(listOf(), listOf("收款方", "已完成付款", "交易成功¥27.36", "完成")))
        assertFalse("真实凭证页业务按钮不能单独封死OCR", AutoBookWechatHint.isImageTransferSurface(listOf(), listOf("支付成功", "商户：示例", "保存图片", "转发给朋友", "查看凭证预览", "完成")))
        // 话界面本身是正常OCR入口：会话列表的已支付+银行提醒必须继续给跨屏补账户作证；只有媒体壳叠加独立结果标题才是截图正文。
        assertFalse("会话列表银行补证不得被媒体门封死", AutoBookWechatHint.isImageTransferSurface(chatListWithBank, chatListWithBank))
        assertFalse("带真实底部tab通讯录的会话列表仍须放行银行补证", AutoBookWechatHint.isImageTransferSurface(chatListWithBank + listOf("通讯录", "聊天", "发现"), chatListWithBank))
        assertTrue("聊天/文件传输壳读到独立结果标题属于图片正文", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "文件传输助手"), meituanPaymentOcr))
        assertFalse("真实支付结果带微信标记但无媒体壳不能误拦", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "支付成功", "¥27.36", "完成"), listOf("支付成功", "¥27.36", "完成")))
        // 媒体壳里的结果标题必须复用 analyze 同一归一：前导装饰/同行金额/同义结果词都不能绕过门。
        for (heading in listOf("。交易成功¥27.36", "✓交易成功¥27.36", "交易成功。", "交易成功!¥27.36", "已支付¥27.36", "支付完成", "购买成功", "退款成功")) {
            assertTrue("媒体壳内结果标题绕过: $heading", AutoBookWechatHint.isImageTransferSurface(listOf("微信", "好友", "图片"), listOf(heading, "完成")))
        }
        // 真正微信支付结果页及普通会话列表保留原能力，不能靠关键词“交易成功/完成”误拦截。
        assertFalse(AutoBookWechatHint.isImageTransferSurface(listOf("支付成功", "交易成功", "¥10.00", "完成"), listOf("支付成功", "交易成功", "¥10.00", "完成")))
        assertFalse(AutoBookWechatHint.isImageTransferSurface(listOf("服务号", "中国银行微银行: 交易成功提醒"), listOf("已支付¥10.00", "服务号", "交易成功提醒")))
        // 单个常见字不能构成图片发送表面，避免把收款结果页的普通按钮当发送预览。
        assertFalse(AutoBookWechatHint.isImageTransferSurface(listOf("交易成功", "完成"), listOf("交易成功¥27.36", "完成")))
    }

    @Test
    fun onlyUniqueMissingAccountQueuesPendingForBothTreeAndOcr() {
        val page = listOf("支付成功", "示例航空", "￥4,321.50", "摇一摇，有优惠", "返回商家")
        val missing = AutoBookRules.analyze(page, "com.tencent.mm", accounts)
        assertEquals(4321.50, AutoBookWechatHint.pendingAmountForMissingAccount(page, "com.tencent.mm", missing) ?: -1.0, 0.001)
        // 有歧义金额/付款前页/其它App/已能解析都不得靠待补猜。
        val ambiguousLines = listOf("支付成功", "示例航空", "4,321.50", "12.00")
        val ambiguous = AutoBookRules.analyze(ambiguousLines, "com.tencent.mm", accounts)
        assertFalse("两个不同裸金额应保留歧义拒绝，reason=${ambiguous.reason}", ambiguous.ok)
        assertNull(AutoBookRules.extractedAmount(ambiguousLines))
        assertNull(AutoBookWechatHint.pendingAmountForMissingAccount(ambiguousLines, "com.tencent.mm", ambiguous))
        assertNull(AutoBookWechatHint.pendingAmountForMissingAccount(page, "com.eg.android.AlipayGphone", missing))
        assertNull(AutoBookWechatHint.pendingAmountForMissingAccount(page + "支付方式：中国银行储蓄卡", "com.tencent.mm", ParseResult(true)))
        assertNull(AutoBookWechatHint.pendingAmountForMissingAccount(listOf("加载中..."), "com.tencent.mm", ParseResult(false, "非结果页（未命中场景信号）")))
        // 待补成功后，正常可见树里的会话列表也可给 OCR 回调同一严格银行证据补全；无待补或金额不一致仍不落账。
        val chatList = listOf("微信", "服务号", "[2条通知]中国银行微银行: 交易成功提醒", "微信支付", "[2条] 已支付￥4,321.50", "通讯录", "发现")
        val hint = AutoBookWechatHint.parse(chatList)
        assertTrue(hint.isChatList)
        assertEquals(4321.50, hint.payAmount ?: -1.0, 0.001)
        assertEquals("中国银行储蓄卡", AutoBookWechatHint.resolveAccount(hint.banks, accounts))
    }

    @Test
    fun visiblePaymentResultWithWechatPayWordNeverGetsSwallowedAsChatList() {
        // 独立复审反例：结果页可能同时含渠道词「微信支付」与合法标题「已支付¥金额」。
        // 有显式付款方式时应直接走通用规则；缺付款方式时仍应保留待补，不能被聊天列表分支吃掉。
        val paid = listOf("微信支付", "支付成功", "已支付￥4,321.50", "付款方式：微信零钱", "返回商家")
        val hint = AutoBookWechatHint.parse(paid)
        assertFalse("真实结果页不能被误分类为会话列表", hint.isChatList)
        assertNull(hint.payAmount)
        val ok = AutoBookRules.analyze(paid, "com.tencent.mm", accounts)
        assertTrue("reason=${ok.reason}", ok.ok)
        assertEquals(4321.50, ok.txn!!.amount, 0.001)
        assertEquals("微信零钱", ok.txn!!.fromAccount)
        val missing = paid.filterNot { it.startsWith("付款方式") }
        val missingHint = AutoBookWechatHint.parse(missing)
        assertFalse(missingHint.isChatList)
        val failed = AutoBookRules.analyze(missing, "com.tencent.mm", accounts)
        assertFalse(failed.ok)
        assertTrue(failed.reason.startsWith("付款账户无法唯一匹配"))
        assertEquals(4321.50, AutoBookWechatHint.pendingAmountForMissingAccount(missing, "com.tencent.mm", failed) ?: -1.0, 0.001)
        // 正常会话列表仍是严格补证形状，不受上面结果页优先级修复影响。
        val list = listOf("微信", "微信支付", "已支付￥4,321.50", "中国银行微银行: 交易成功提醒", "通讯录")
        assertTrue(AutoBookWechatHint.parse(list).isChatList)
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
