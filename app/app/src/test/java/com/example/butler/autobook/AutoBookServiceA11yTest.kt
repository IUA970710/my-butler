package com.example.butler.autobook

import android.content.Context
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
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
        val chat = listOf("聊天", "张三", "晚上吃什么", "文件传输助手", "输入框")
        val product = listOf("商品详情", "加入购物车", "好评 99%", "规格选择", "店铺推荐")
        val takeout = listOf("外卖点餐", "热销榜", "满减券", "购物车", "提交订单")
        val cashier = listOf("收银台", "待支付", "支付方式", "美团月付", "确认支付")
        val result = listOf("支付成功", "交易成功", "¥10.19", "支付方式", "美团月付")
        // 非支付上下文绝不 arm：普通聊天/京东商品/美团点餐保持原节拍。
        assertFalse(AutoBookService.shouldArmFastPay(wechat, chat, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay("com.jingdong.app.mall", product, now, 0L, "", ""))
        assertFalse(AutoBookService.shouldArmFastPay(meituan, takeout, now, 0L, "", ""))
        // 支付页/收银台/结果态立即 arm，且支持 OCR 白名单包。
        assertTrue(AutoBookService.shouldArmFastPay(meituan, cashier, now, 0L, "", ""))
        assertTrue(AutoBookService.shouldArmFastPay(meituan, result, now, 0L, "", ""))
        assertTrue(AutoBookService.shouldArmFastPay(wechat, result, now, 0L, "", ""))
        // 已在加速窗内绝不续期（旧实现 120ms 循环反复 arm 导致 8.3 次/秒常驻）。
        assertFalse(AutoBookService.shouldArmFastPay(meituan, result, now + 120L, now + 20_000L, meituan, meituan))
        // 20s 预算耗尽后，同页普通轮询不得立刻重启加速。
        assertFalse(AutoBookService.shouldArmFastPay(meituan, result, now + 20_001L, 0L, "", meituan))
        // 落账/真正离页释放预算后，下一单可重新加速。
        assertTrue(AutoBookService.shouldArmFastPay(meituan, cashier, now + 20_002L, 0L, "", ""))
        // 非 OCR 支持包不 arm。
        assertFalse(AutoBookService.shouldArmFastPay("com.other.app", cashier, now, 0L, "", ""))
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
