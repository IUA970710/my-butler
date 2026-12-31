package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** OCR拒绝请求时必须回调终态，不能让依赖onError复位的正式手动按钮永久停在识别中。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookOcrTerminalCallbackTest {
    private fun service(): AutoBookService = Robolectric.buildService(AutoBookService::class.java).create().get()

    @Test @Config(sdk = [28]) fun unsupportedPreAndroid11ReturnsTerminalErrorInsteadOfSilentReturn() {
        var error = ""
        var result: List<String>? = null
        AutoBookOcr.request(service(), AutoBookDeliveryEta.MEITUAN_PKG, -1, onResult = { result = it }, onError = { error = it }, manual = true)
        assertEquals("当前系统或页面不支持OCR", error)
        assertNull(result)
    }

    @Test fun wechatTransparentLiteUsesCompositedDisplayNotWindowOnlyCapture() {
        // 微信支付结果由 WxaLiteAppTransparentLiteUI 透明壳承载，按窗口截图可能只有透明层；
        // 微信固定用整屏合成截图，普通外卖/京东继续用更精确的窗口范围，不改权限或OCR模型。
        assertFalse(AutoBookOcr.windowScopedCaptureAllowed("com.tencent.mm"))
        assertTrue(AutoBookOcr.windowScopedCaptureAllowed("com.jingdong.app.mall"))
        assertTrue(AutoBookOcr.windowScopedCaptureAllowed("com.sankuai.meituan.takeoutnew"))
    }

    @Test fun foregroundAlreadyChangedReturnsTerminalErrorAndDoesNotStartRequest() {
        var error = ""
        var result: List<String>? = null
        AutoBookOcr.request(service(), AutoBookDeliveryEta.MEITUAN_PKG, -1, onResult = { result = it }, onError = { error = it }, isForeground = { false }, manual = true)
        assertEquals("已离开目标页面", error)
        assertNull(result)
    }
}