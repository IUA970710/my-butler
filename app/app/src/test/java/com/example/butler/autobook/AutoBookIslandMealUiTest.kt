package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 灵动岛正式交互的纯JVM状态机：展示状态只由用户点击后的可信结果推进，绝不读取 DeliveryEta 的自动店名/菜品。 */
class AutoBookIslandMealUiTest {
    private val pkg = "com.sankuai.meituan.takeoutnew"
    private val etaAt = 1_800_000_000_000L

    private fun ready() = AutoBookIslandMealUi().forOrder(pkg, etaAt)

    @Test fun normalDeliveryShowsOnlyScanButtonAndPromptNeverShopDish() {
        val ui = ready()
        assertEquals("识别明细", ui.buttonLabel)
        assertFalse(ui.isBusy)
        assertFalse(ui.hasRecognizedDetails)
        assertFalse(ui.detailsExpanded)
        assertEquals("点上方「识别明细」查看店铺与菜品", ui.detailsText)
        assertEquals("", ui.status)
    }

    @Test fun explicitClickShowsBusyThenSuccessExpandsTrustedDetails() {
        val start = ready()
        val busy = start.beginRecognition()
        assertNotNull(busy)
        assertTrue(busy!!.isBusy)
        assertEquals("识别中…", busy.buttonLabel)
        val done = busy.recognitionSucceeded(start.orderKey, "示例面馆", "番茄牛肉面", updated = true)
        assertNotNull(done)
        assertEquals("识别明细", done!!.buttonLabel)
        assertFalse(done.isBusy)
        assertEquals("店铺：示例面馆\n菜品：番茄牛肉面", done.detailsText)
        assertEquals("已识别，明细已更新", done.status)
        assertTrue(done.detailsExpanded)
    }

    @Test fun recognizedButNoUpdatableTxnIsHonestAndStillShowsCurrentScreenOnly() {
        val busy = ready().beginRecognition()!!
        val done = busy.recognitionSucceeded(busy.orderKey, "示例面馆", "番茄牛肉面", updated = false)!!
        assertEquals("已识别，本次未更新流水", done.status)
        assertFalse(done.status.contains("已更新"))
        assertEquals("店铺：示例面馆\n菜品：番茄牛肉面", done.detailsText)
        assertTrue("明确点击后的当前屏可展开供核对", done.detailsExpanded)
    }

    @Test fun invalidOrUnsolicitedResultCannotWriteOrExpandCard() {
        val start = ready()
        assertNull("没点按钮的自动解析不得推进正式结果", start.recognitionSucceeded(start.orderKey, "示例面馆", "番茄牛肉面", true))
        val busy = start.beginRecognition()!!
        assertNull(busy.recognitionSucceeded(busy.orderKey, "", "番茄牛肉面", true))
        assertNull(busy.recognitionSucceeded(busy.orderKey, "示例面馆", "", true))
        assertNull(busy.recognitionSucceeded(busy.orderKey, "", "", false))
        assertFalse(busy.detailsExpanded)
        assertFalse(busy.hasRecognizedDetails)
        assertTrue(busy.isBusy)
    }

    @Test fun transientFailureKeepsLastValidDetailsAndOnlyButtonResetsItself() {
        val busy = ready().beginRecognition()!!
        val done = busy.recognitionSucceeded(busy.orderKey, "示例面馆", "番茄牛肉面", true)!!
        val retry = done.beginRecognition()!!
        assertEquals("识别中…", retry.buttonLabel)
        val failed = retry.recognitionFailed(retry.orderKey, "未识别")!!
        assertEquals("未识别", failed.buttonLabel)
        assertFalse(failed.isBusy)
        assertEquals("店铺：示例面馆\n菜品：番茄牛肉面", failed.detailsText)
        assertEquals("已识别，明细已更新", failed.status)
        assertTrue(failed.detailsExpanded)
        val expired = failed.failureExpired(failed.orderKey, "未识别")!!
        assertEquals("识别明细", expired.buttonLabel)
        assertEquals(failed.detailsText, expired.detailsText)
        assertNull("不同失败文案的旧定时器不得改掉新按钮", failed.failureExpired(failed.orderKey, "请重试"))
    }

    @Test fun firstFailureIsLightweightCollapsedHintWithNoInventedShopOrDish() {
        val busy = ready().beginRecognition()!!
        val failed = busy.recognitionFailed(busy.orderKey, "未识别")!!
        assertEquals("未识别", failed.buttonLabel)
        assertFalse(failed.detailsExpanded)
        assertEquals("", failed.status)
        assertFalse(failed.hasRecognizedDetails)
        assertEquals("点上方「识别明细」查看店铺与菜品", failed.detailsText)
        assertTrue("失败后可立即再点重测", failed.beginRecognition()!!.isBusy)
        val busyForCancel = ready().beginRecognition()!!
        val cancelled = busyForCancel.cancelBusy()
        assertEquals("识别明细", cancelled.buttonLabel)
        assertFalse(cancelled.isBusy)
        assertFalse(cancelled.hasRecognizedDetails)
        assertFalse(cancelled.detailsExpanded)
        assertEquals("非忙碌态取消不改变任何内容", doneForCancel(), doneForCancel().cancelBusy())
    }

    private fun doneForCancel(): AutoBookIslandMealUi = ready().beginRecognition()!!.recognitionSucceeded(pkg + "|" + etaAt, "示例面馆", "番茄牛肉面", true)!!

    @Test fun staleCallbackFromOldOrderOrOldAttemptCannotOverwriteNewState() {
        val old = ready().beginRecognition()!!
        val newOrder = old.forOrder(pkg, etaAt + 60_000L)
        assertFalse(newOrder.isBusy)
        assertFalse(newOrder.hasRecognizedDetails)
        assertFalse(newOrder.detailsExpanded)
        assertNull(old.recognitionSucceeded("$pkg|0", "旧店", "旧菜", true))
        assertNull(newOrder.recognitionSucceeded(old.orderKey, "旧店", "旧菜", true))
        val retryBusy = newOrder.beginRecognition()!!
        assertNull(retryBusy.recognitionFailed(old.orderKey, "未识别"))
        assertNull(retryBusy.recognitionSucceeded(old.orderKey, "旧店", "旧菜", true))
        val done = retryBusy.recognitionSucceeded(retryBusy.orderKey, "新店", "新菜", true)!!
        assertEquals("店铺：新店\n菜品：新菜", done.detailsText)
    }

    @Test fun sameOrderProgressKeepsDetailsButCardCanBeCollapsedAndReopened() {
        val busy = ready().beginRecognition()!!
        val done = busy.recognitionSucceeded(busy.orderKey, "示例面馆", "番茄牛肉面", true)!!
        val refreshed = done.forOrder(pkg, etaAt)
        assertEquals(done, refreshed)
        val collapsed = refreshed.toggleDetails()
        assertFalse(collapsed.detailsExpanded)
        assertEquals("示例面馆", collapsed.shop)
        val reopened = collapsed.toggleDetails()
        assertTrue(reopened.detailsExpanded)
        assertEquals(done.detailsText, reopened.detailsText)
        val again = reopened.forOrder(pkg, etaAt)
        assertTrue("同单进度更新保留用户当前展开态；识别中仍为忙碌", again.isBusy || again.detailsExpanded)
        assertEquals(done, reopened.forOrder(pkg, etaAt))
    }
    @Test fun stableOrderKeyKeepsTrustedDetailsAndBusyExpansionAcrossEtaRevisionButNewOrderStillResets() {
        val stable = "stable-island-order"
        val old = AutoBookIslandMealUi().forOrder(pkg, etaAt, stable)
        val busy = old.beginRecognition()!!
        val revisedBusy = busy.forOrder(pkg, etaAt + 600_000L, stable)
        assertTrue("修正预计时间不改订单键，在途识别不取消", revisedBusy.isBusy)
        assertEquals(busy.orderKey, revisedBusy.orderKey)
        val done = busy.recognitionSucceeded(busy.orderKey, "示例面馆", "番茄牛肉面", true)!!
        val collapsed = done.toggleDetails()
        val revised = collapsed.forOrder(pkg, etaAt + 600_000L, stable)
        assertEquals("同单修正时间保留店菜/状态/用户收起态", collapsed, revised)
        assertEquals("示例面馆", revised.shop); assertEquals("番茄牛肉面", revised.dish)
        assertFalse(revised.detailsExpanded)
        // 真新订单换稳定键=>旧明细/忙碌/展开态全部清空，迟到旧回调拒绝。
        val newOrder = done.forOrder(pkg, etaAt + 600_000L, "another-real-order")
        assertFalse(newOrder.hasRecognizedDetails)
        assertEquals("", newOrder.status)
        assertNull(done.recognitionSucceeded(busy.orderKey, "旧店", "旧菜", true))
    }
}
