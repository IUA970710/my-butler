package com.example.butler.autobook

import android.content.Context
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import com.example.butler.data.AssetStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** 无障碍真实激活状态自检：全局开关与组件列表必须同时为真。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookServiceA11yTest {

    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()

    @Test
    fun disabledGlobalSwitchIsNotEnabledEvenIfComponentListed() {
        Settings.Secure.putString(
            ctx.contentResolver,
            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            AutoBookService.COMPONENT
        )
        Settings.Secure.putInt(ctx.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 0)
        assertFalse(AutoBookService.isEnabled(ctx))
    }

    @Test
    fun enabledGlobalSwitchWithoutComponentIsNotEnabled() {
        Settings.Secure.putString(ctx.contentResolver, Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES, "")
        Settings.Secure.putInt(ctx.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 1)
        assertFalse(AutoBookService.isEnabled(ctx))
    }

    @Test
    fun paymentContextFastPathGateNeverArmsNormalPagesOrRenewsWindow() {
        val meituan = "com.sankuai.meituan.takeoutnew"
        val wechat = "com.tencent.mm"
        val now = 1_000_000L
        val budget = AutoBookService.FAST_PAY_WINDOW_MS
        // 旧20s预算会在美团H5收银链路出结果前过期；一次支付会话须覆盖密码/结果页且有界不续期。
        assertTrue(budget in 120_000L..180_000L)
        val chat = listOf("聊天", "张三", "晚上吃什么", "文件传输助手", "输入框")
        val product = listOf("商品详情", "加入购物车", "好评 99%", "规格选择", "店铺推荐")
        val takeout = listOf("外卖点餐", "热销榜", "满减券", "购物车", "提交订单")
        val cashier = listOf("收银台", "待支付", "支付方式", "美团月付", "确认支付")
        val result = listOf("支付成功", "交易成功", "¥10.19", "支付方式", "美团月付")
        // 非支付上下文绝不 arm：普通聊天/京东商品/美团点餐保持原节拍。
        assertFalse(AutoBookService.shouldArmFastPay(wechat, chat, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay("com.jingdong.app.mall", product, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay(meituan, takeout, now, 0L, "", ""))
        // 只有明确收银台交互才 arm；成功结果页不得在落账释放预算后重开扫描。
        assertTrue(AutoBookService.shouldArmFastPay(meituan, cashier, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay(meituan, result, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay(wechat, result, now, 0L, "", ""))
        // 待付款订单列表、历史订单详情、钱包付款码是真实普通页，不能因状态/金额/支付方式词消耗支付预算。
        val unpaidOrders = listOf("待付款", "订单列表", "立即支付", "美团月付", "查看详情")
        val historyDetail = listOf("订单详情", "已支付", "实付金额 ¥10.19", "支付方式", "美团月付", "查看订单")
        val walletCode = listOf("付款码", "零钱", "微信支付")
        for ((name, page) in listOf("待付款订单" to unpaidOrders, "历史订单详情" to historyDetail, "钱包付款码" to walletCode)) {
            assertFalse("普通页面误入快速路: $name", AutoBookService.shouldArmFastPay(meituan, page, now, 0L, "", ""))
            assertFalse("微信普通页面误入快速路: $name", AutoBookService.shouldArmFastPay(wechat, page, now, 0L, "", ""))
        }
        // H5收银台只认确认/输入/验证/选择支付方式的明确动作，渠道名/支付设置不单独启动。
        for (line in listOf("请确认付款", "确认支付", "输入支付密码", "请输入支付密码", "验证支付密码", "选择支付方式")) {
            assertTrue("遗漏真实收银台信号: $line", AutoBookService.shouldArmFastPay(meituan, listOf(line, "订单信息"), now, 0L, "", ""))
        }
        assertFalse(AutoBookService.shouldArmFastPay(meituan, listOf("限时支付优惠", "满20减5", "立即下单"), now, 0L, "", ""))
        // 成功页可展示付款渠道/免密营销；即使含渠道词也必须被结果语义否决，支付设置页也不得arm。
        for (page in listOf(listOf("支付成功", "指纹支付", "已开启免密支付，下次更便捷", "扣款方式 美团月付"), listOf("支付设置", "指纹支付", "面容支付", "免密支付", "修改支付密码"))) {
            assertFalse("结果页/支付设置误入快速路", AutoBookService.shouldArmFastPay(meituan, page, now, 0L, "", ""))
            assertFalse("微信结果页/支付设置误入快速路", AutoBookService.shouldArmFastPay(wechat, page, now, 0L, "", ""))
        }
        // 已在加速窗内绝不续期（旧实现 120ms 循环反复 arm 导致 8.3 次/秒常驻）。
        assertFalse(AutoBookService.shouldArmFastPay(meituan, cashier, now + 120L, now + budget, meituan, meituan))
        // 固定会话预算耗尽后，同页普通轮询不得立刻重启加速。
        assertFalse(AutoBookService.shouldArmFastPay(meituan, cashier, now + budget + 1L, 0L, "", meituan))
        // 落账/真正离页释放预算后，下一单可重新加速。
        assertTrue(AutoBookService.shouldArmFastPay(meituan, cashier, now + budget + 2L, 0L, "", ""))
        // 非 OCR 支持包不 arm。
        assertFalse(AutoBookService.shouldArmFastPay("com.other.app", cashier, now, 0L, "", ""))
    }

    @Test
    fun settledAfterExpiredBudgetClearsSpentAndResultPageNeverRearms() {
        val meituan = "com.sankuai.meituan.takeoutnew"
        val svc = Robolectric.buildService(AutoBookService::class.java).create().get()
        fun raw(name: String): Any? = AutoBookService::class.java.getDeclaredField(name).apply { isAccessible = true }.get(svc)
        val arm = AutoBookService::class.java.getDeclaredMethod("armFastPay", String::class.java, List::class.java).apply { isAccessible = true }
        val disarm = AutoBookService::class.java.getDeclaredMethod("disarmFastPay", String::class.java).apply { isAccessible = true }
        val cashier = listOf("收银台", "确认支付")
        val result = listOf("支付成功", "交易成功", "实付金额 ¥10.19", "支付方式", "美团月付")
        try {
            arm.invoke(svc, meituan, cashier)
            assertTrue((raw("fastPayUntilMs") as Long) > System.currentTimeMillis())
            // 模拟预算耗尽：保留spent禁止同页普通轮询复活；随后走慢路才真正落账，结算必须仍能清掉spent。
            disarm.invoke(svc, "超时或离页")
            assertEquals(0L, raw("fastPayUntilMs"))
            assertEquals(meituan, raw("fastPaySpentPkg"))
            disarm.invoke(svc, "已落账")
            assertEquals("", raw("fastPaySpentPkg"))
            // 已落账结果页虽然仍有支付成功/实付金额/支付方式，也不能再次arm。
            arm.invoke(svc, meituan, result)
            assertEquals(0L, raw("fastPayUntilMs"))
            // 同包真正下一次收银台交互才能重新获得一轮固定预算。
            arm.invoke(svc, meituan, cashier)
            assertTrue((raw("fastPayUntilMs") as Long) > System.currentTimeMillis())
            assertEquals(meituan, raw("fastPaySpentPkg"))
        } finally { disarm.invoke(svc, "已落账") }
    }

    @Test
    fun elemeCandidateNeverSilentlyCommitsAndWaitsForUserConfirmation() {
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_assets_v1", Context.MODE_PRIVATE).edit().clear().commit()
        AssetStore.save(ctx, listOf(AssetStore.Item("支付宝余额", 100.0, "虚拟账户")))
        AutoBookStore.setManualAccounts(ctx, emptySet())
        AutoBookStore.setEnabled(ctx, true)
        AutoBookStore.setOverlayEnabled(ctx, true)
        val svc = Robolectric.buildService(AutoBookService::class.java).create().get()
        val resolved = AutoBookService::class.java.getDeclaredMethod("handleResolved", AutoTxn::class.java, String::class.java).apply { isAccessible = true }
        val candidate = AutoTxn(
            id = "ab_eleme_confirm_only", ts = System.currentTimeMillis(), packageName = "me.ele",
            appName = "淘宝闪购（饿了么）", screen = "支付成功", kind = TxKind.EXPENSE, amount = 29.80,
            merchant = "合成测试餐饮", category = "餐饮外卖", fromAccount = "支付宝余额", toAccount = "",
            deltas = listOf(BalanceDelta("支付宝余额", -29.80)), confidence = 92,
            dedupKey = "synthetic-eleme-confirm-only", evidence = "合成夹具：支付成功 | 实付 ¥29.80 | 支付方式 支付宝余额"
        )
        try {
            // 此实例尚未连接服务，overlay=null：必须拒绝自动提交，不能把历史已支付详情静默扣账。
            resolved.invoke(svc, candidate, null)
            assertEquals("无确认通道不得改余额", 100.0, AssetStore.load(ctx).single().amount, 0.001)
            assertTrue("无确认通道不得生成自动流水", AutoBookStore.loadTxns(ctx).isEmpty())
        } finally { svc.onDestroy() }
    }

    @Test
    fun bothGlobalSwitchAndComponentListedAreEnabled() {
        Settings.Secure.putString(
            ctx.contentResolver,
            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            "com.other/.A11y:${AutoBookService.COMPONENT}"
        )
        Settings.Secure.putInt(ctx.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 1)
        assertTrue(AutoBookService.isEnabled(ctx))
    }
}
