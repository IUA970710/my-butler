package com.example.butler.autobook

import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.util.concurrent.TimeUnit

/** 真实Android View集成：正常ETA只进度，金色按钮只识别，成功才展开，失败轻提示不覆盖旧明细。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookEtaIslandTest {
    private val pkg = AutoBookDeliveryEta.MEITUAN_PKG
    private fun eta(at: Long) = DeliveryEta(
        pkg = pkg, shop = "自动解析幽灵店", dish = "自动解析幽灵菜", etaText = "18:30送达",
        etaAtMs = at, riderInfo = "骑手距你300米", capturedAtMs = System.currentTimeMillis()
    )
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()

    @Suppress("UNCHECKED_CAST")
    private fun <T : View> field(island: AutoBookEtaIsland, name: String): T {
        val f = AutoBookEtaIsland::class.java.getDeclaredField(name)
        f.isAccessible = true
        return f.get(island) as T
    }

    private fun service(): AutoBookService = Robolectric.buildService(AutoBookService::class.java).create().get()

    @Test fun normalDeliveryRendersOnlyGoldScanButtonAndProgressPromptNeverAutoShopDish() {
        val island = AutoBookEtaIsland(service())
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.show(eta(at))
            idle()
            val button = field<TextView>(island, "scanButton")
            val details = field<TextView>(island, "cardDetails")
            val status = field<TextView>(island, "statusView")
            val card = field<LinearLayout>(island, "card")
            val label = field<TextView>(island, "pillA")
            assertEquals("识别明细", button.text.toString())
            assertEquals("18:30 送达", label.text.toString())
            assertEquals(Color.parseColor("#FF211A06"), button.currentTextColor)
            val bg = button.background as GradientDrawable
            assertEquals(Color.parseColor("#FFE7C44A"), bg.color?.defaultColor)
            assertNotNull("按钮必须带真实扫描框drawable，不退化为纯文字/纯色块", button.compoundDrawables[0])
            assertTrue(button.compoundDrawables[0]!!.intrinsicWidth > 0)
            assertEquals("点上方「识别明细」查看店铺与菜品", details.text.toString())
            assertEquals(View.GONE, status.visibility)
            assertEquals(View.GONE, card.visibility)
            assertEquals("未识别时状态行不得提前出现或泄露任何自动店菜", "", status.text.toString())
            assertFalse("未识别时界面任何可见文案都不得泄露自动解析店名", details.text.toString().contains("幽灵"))
            assertFalse("未识别时界面任何可见文案都不得泄露自动解析菜品", label.text.toString().contains("幽灵"))
            val root = field<LinearLayout>(island, "root")
            root.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.AT_MOST), View.MeasureSpec.makeMeasureSpec(2400, View.MeasureSpec.AT_MOST))
            root.layout(0, 0, root.measuredWidth, root.measuredHeight)
            val a = label.parent as View
            val pill = a.parent as View
            val cap = (188 * root.resources.displayMetrics.density).toInt()
            assertTrue("收起胶囊必须真实排版且不超188dp安全宽", pill.width in 1..cap)
            assertTrue("金色识别按钮必须完整落在胶囊内", button.width > 0 && button.right <= pill.width)
            assertEquals("识别明细完整显示，不允许截断成省略号", 0, button.layout.getEllipsisCount(button.lineCount - 1))
            assertTrue("平台图标/送达时间仍实际渲染", label.width > 0)
        } finally { island.hide(); idle() }
    }

    @Test fun buttonClickOnlyRecognizesThenSuccessAutoExpandsAndFailureKeepsLastValidDetails() {
        var clicks = 0
        val island = AutoBookEtaIsland(service(), onRecognize = { clicks++ })
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.show(eta(at))
            idle()
            val button = field<TextView>(island, "scanButton")
            val details = field<TextView>(island, "cardDetails")
            val status = field<TextView>(island, "statusView")
            val card = field<LinearLayout>(island, "card")
            button.performClick()
            idle()
            assertEquals("点右侧按钮只触发识别回调", 1, clicks)
            assertEquals("点击/回调本身不得展开配送卡", View.GONE, card.visibility)
            val key = island.beginRecognition()!!
            assertEquals("识别中…", button.text.toString())
            button.performClick()
            assertEquals("忙碌中重复点击不重复触发", 1, clicks)
            assertEquals(View.GONE, card.visibility)
            island.showRecognitionSuccess(key, "示例面馆", "番茄牛肉面", updated = true)
            idle()
            assertEquals("识别明细", button.text.toString())
            assertEquals(View.VISIBLE, card.visibility)
            assertEquals("店铺：示例面馆\n菜品：番茄牛肉面", details.text.toString())
            assertEquals("已识别，明细已更新", status.text.toString())
            assertEquals(View.VISIBLE, status.visibility)
            val renderedContext = island.ownUiLines()
            assertTrue("已真实渲染的店菜行必须进入自回读上下文，OCR 形变近似才可剔除", renderedContext.any { it.contains("示例面馆") })
            assertTrue("已真实渲染的菜品行必须进入自回读上下文", renderedContext.any { it.contains("番茄牛肉面") })

            val retryKey = island.beginRecognition()!!
            island.showRecognitionFailure(retryKey, "未识别")
            idle()
            assertEquals("未识别", button.text.toString())
            assertEquals("轻失败不覆盖上次有效明细", "店铺：示例面馆\n菜品：番茄牛肉面", details.text.toString())
            assertEquals("已识别，明细已更新", status.text.toString())
            assertEquals(View.VISIBLE, card.visibility)
            shadowOf(Looper.getMainLooper()).idleFor(1_800, TimeUnit.MILLISECONDS)
            assertEquals("短暂未识别提示后按钮自动恢复，不永久卡在失败态", "识别明细", button.text.toString())
            assertEquals(View.VISIBLE, card.visibility)

            island.show(eta(at + 60_000L))
            idle()
            assertEquals("换单清空旧菜，不把旧有效明细冒充新单结果", "点上方「识别明细」查看店铺与菜品", details.text.toString())
            assertEquals(View.GONE, card.visibility)
            assertEquals(View.GONE, status.visibility)
            assertEquals("识别明细", button.text.toString())
        } finally { island.hide(); idle() }
    }

    @Test fun noUpdatableTxnSuccessExpandsCurrentDetailsWithHonestStatusNotUpdated() {
        val island = AutoBookEtaIsland(service())
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.show(eta(at))
            idle()
            val key = island.beginRecognition()!!
            island.showRecognitionSuccess(key, "示例面馆", "番茄牛肉面", updated = false)
            idle()
            val card = field<LinearLayout>(island, "card")
            val details = field<TextView>(island, "cardDetails")
            val status = field<TextView>(island, "statusView")
            val button = field<TextView>(island, "scanButton")
            assertEquals(View.VISIBLE, card.visibility)
            assertEquals("店铺：示例面馆\n菜品：番茄牛肉面", details.text.toString())
            assertEquals("已识别，本次未更新流水", status.text.toString())
            assertFalse(status.text.toString().contains("已更新"))
            assertEquals("识别明细", button.text.toString())
        } finally { island.hide(); idle() }
    }

    @Test fun rawTapOnButtonOnlyRecognizesAndHorizontalSwipeStartingOnButtonStillDismisses() {
        var clicks = 0
        var dismissed: DeliveryEta? = null
        val island = AutoBookEtaIsland(service(), onRecognize = { clicks++ }, onDismiss = { dismissed = it })
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.show(eta(at))
            idle()
            val button = field<TextView>(island, "scanButton")
            val label = field<TextView>(island, "pillA")
            val root = field<LinearLayout>(island, "root")
            root.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.AT_MOST), View.MeasureSpec.makeMeasureSpec(2400, View.MeasureSpec.AT_MOST))
            root.layout(0, 0, root.measuredWidth, root.measuredHeight)
            val a = label.parent as View
            val pill = a.parent as View
            val x = (button.left + button.width / 2).toFloat()
            val y = (button.top + button.height / 2).toFloat()
            val t = SystemClock.uptimeMillis()
            fun send(action: Int, atX: Float, eventTime: Long) {
                val ev = MotionEvent.obtain(t, eventTime, action, atX, y, 0)
                pill.dispatchTouchEvent(ev); ev.recycle()
            }
            send(MotionEvent.ACTION_DOWN, x, t)
            send(MotionEvent.ACTION_UP, x, t + 20)
            idle()
            assertEquals("物理轻点按钮只走标准点击回调，不切卡", 1, clicks)
            assertEquals(View.GONE, field<LinearLayout>(island, "card").visibility)
            send(MotionEvent.ACTION_DOWN, x, t + 100)
            send(MotionEvent.ACTION_MOVE, x - 80f, t + 140)
            assertTrue("拖动时整个胶囊跟随位移", pill.translationX < 0f)
            send(MotionEvent.ACTION_UP, x - 80f, t + 180)
            idle()
            assertEquals("横滑关闭不得误触发识别", 1, clicks)
            assertEquals("从按钮起始的横滑仍可关闭当前订单岛", at, dismissed?.etaAtMs)
            val rootField = AutoBookEtaIsland::class.java.getDeclaredField("root").apply { isAccessible = true }
            assertNull("关闭后悬浮根视图已移除", rootField.get(island))
        } finally { island.hide(); idle() }
    }

    @Test fun leftAreaTapStillTogglesCardWhileButtonDoesNotToggle() {
        var clicks = 0
        val island = AutoBookEtaIsland(service(), onRecognize = { clicks++ })
        try {
            island.show(eta(System.currentTimeMillis() + 600_000L))
            idle()
            val card = field<LinearLayout>(island, "card")
            val button = field<TextView>(island, "scanButton")
            val label = field<TextView>(island, "pillA")
            val root = field<LinearLayout>(island, "root")
            // Robolectric不跑真实测量/布局，手动按手机宽度排版后再投递物理坐标事件。
            root.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.AT_MOST), View.MeasureSpec.makeMeasureSpec(2400, View.MeasureSpec.AT_MOST))
            root.layout(0, 0, root.measuredWidth, root.measuredHeight)
            val a = label.parent as View
            val pill = a.parent as View
            assertTrue("左侧送达时间必须真实排版出宽度", label.width > 0 && label.height > 0)
            val x = (a.left + label.left + label.width / 2).toFloat()
            val y = (a.top + label.top + label.height / 2).toFloat()
            val now = SystemClock.uptimeMillis()
            fun tap() {
                val down = MotionEvent.obtain(now, now, MotionEvent.ACTION_DOWN, x, y, 0)
                val up = MotionEvent.obtain(now, now + 20, MotionEvent.ACTION_UP, x, y, 0)
                pill.dispatchTouchEvent(down); pill.dispatchTouchEvent(up)
                down.recycle(); up.recycle(); idle()
            }
            tap()
            assertEquals("左区轻点仍可展开配送进度/提示卡", View.VISIBLE, card.visibility)
            tap()
            assertEquals("再点左区收起", View.GONE, card.visibility)
            button.performClick()
            idle()
            assertEquals(1, clicks)
            assertEquals("右侧按钮绝不触发展开", View.GONE, card.visibility)
        } finally { island.hide(); idle() }
    }
    @Test fun appConfirmedTerminalReplacesCountdownShowsHonestCompletionAndAutoHidesAfterEightSeconds() {
        val svc = service()
        val island = AutoBookEtaIsland(svc)
        fun rawField(name: String): Any? = AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island)
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.show(eta(at).copy(phase = DeliveryPhase.COMPLETED, phaseText = "订单已完成", orderKey = "completed-order"))
            idle()
            assertEquals("订单已完成", field<TextView>(island, "cardTitle").text.toString())
            assertEquals("配送已完成，及时取餐", field<TextView>(island, "cardSub").text.toString())
            assertEquals("已完成", field<TextView>(island, "pillA").text.toString())
            assertEquals("识别明细", field<TextView>(island, "scanButton").text.toString())
            assertEquals("终态不自动展开不可信自动店菜", View.GONE, field<LinearLayout>(island, "card").visibility)
            assertFalse(field<TextView>(island, "cardTitle").text.contains("预计时间已到"))
            // 短暂可见窗口内不能提前收起；到8秒由真实计时器自动清缓存并隐藏。
            shadowOf(Looper.getMainLooper()).idleFor(7_000, TimeUnit.MILLISECONDS)
            assertNotNull("终态提示应短暂停留而非闪现", rawField("root"))
            shadowOf(Looper.getMainLooper()).idleFor(1_500, TimeUnit.MILLISECONDS)
            assertNull("8秒后自动收起", rawField("root")); assertNull(rawField("current"))
            island.show(eta(at).copy(phase = DeliveryPhase.DELIVERED, phaseText = "已送达", orderKey = "delivered-order"))
            idle()
            assertEquals("已送达", field<TextView>(island, "cardTitle").text.toString())
            assertEquals("已送达", field<TextView>(island, "pillA").text.toString())
            assertEquals("配送状态已更新，请留意取餐", field<TextView>(island, "cardSub").text.toString())
            island.show(eta(at).copy(phase = DeliveryPhase.CANCELED, phaseText = "订单已取消", orderKey = "canceled-order"))
            idle()
            assertEquals("订单已取消", field<TextView>(island, "cardTitle").text.toString())
            assertEquals("已取消", field<TextView>(island, "pillA").text.toString())
            assertEquals("配送已结束", field<TextView>(island, "cardSub").text.toString())
            // 到点但没有App终态：仍保留原来取餐提醒，不伪装已送达。
            island.show(eta(System.currentTimeMillis() - 1_000L).copy(orderKey = "scheduled-order"))
            idle()
            assertEquals("预计时间已到 · 记得取餐", field<TextView>(island, "cardTitle").text.toString())
            assertEquals("已到 · 取餐", field<TextView>(island, "pillA").text.toString())
        } finally { island.hide(); idle() }
    }
    @Test fun oldEtaDisplayExpiryOnlyHidesIslandAndKeepsSameOrderTrackingForRevisedTime() {
        val svc = service()
        AutoBookStore.clearEta(svc)
        val island = AutoBookEtaIsland(svc)
        val now = System.currentTimeMillis()
        // 构造刚被旧倒计时tick发现已超过10分钟展示窗的缓存（真实墙钟不随Robolectric idleFor推进，故直接给过期ETA观察同一路径）。
        val saved = eta(now - AutoBookDeliveryEta.AFTER_ETA_KEEP_MS - 60_000L).copy(orderKey = "stable-follow-1", shop = "示例面馆（测试店）", dish = "示例番茄牛肉面")
        try {
            AutoBookStore.saveEta(svc, saved)
            island.show(saved)
            idle()
            assertEquals("预计时间已到 · 记得取餐", field<TextView>(island, "cardTitle").text.toString())
            shadowOf(Looper.getMainLooper()).idleFor(20_100, TimeUnit.MILLISECONDS)
            val rawField = { name: String -> AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island) }
            assertNull("到点+保留期后旧倒计时收起", rawField("root"))
            assertNotNull("只收起UI，不擦同单跟踪身份", AutoBookStore.loadEta(svc))
            assertEquals("stable-follow-1", AutoBookStore.loadEta(svc)!!.orderKey)
            // 模拟Service在前台收到App明确延后的新ETA：从仍保留的saved重构，不能丢键/店菜或重新弹旧倒计时。
            val revisedPartial = DeliveryEta(pkg, saved.shop, saved.dish, "预计19:30送达", System.currentTimeMillis() + 600_000L, "骑手正在送货", System.currentTimeMillis() + 1L)
            val revised = AutoBookDeliveryEta.mergePartial(AutoBookStore.loadEta(svc), pkg, revisedPartial, System.currentTimeMillis() + 1L)
            assertEquals("stable-follow-1", revised.orderKey)
            island.show(revised)
            idle()
            val title = field<TextView>(island, "cardTitle").text.toString()
            assertTrue("延后应重新显示修正后的新ETA倒计时: $title", title.contains("还剩") && title.contains("19:30送达"))
            assertFalse(title.contains("预计时间已到"))
            assertEquals("stable-follow-1", AutoBookStore.loadEta(svc)!!.orderKey)
        } finally {
            island.hide(); idle(); AutoBookStore.clearEta(svc)
        }
    }
    @Test fun staleWorkerOfferAlreadyQueuedIsRejectedOnMainThreadAfterManualDismissGenerationChanges() {
        val island = AutoBookEtaIsland(service())
        fun rawField(name: String): Any? = AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island)
        try {
            val at = System.currentTimeMillis() + 600_000L
            var generation = 1L
            // worker入队show时还是当前代次；主线程尚未执行该offer，用户横滑关闭使generation递增。
            island.show(eta(at), { generation == 1L })
            generation = 2L
            idle()
            assertNull("复审P1-7：已排队但关闭后才到的旧show不得重新attach当前岛", rawField("root"))
            assertNull(rawField("current"))
            // 新代次的真实新单offer仍可显示，不把整个岛永久禁用。
            island.show(eta(at + 60_000L).copy(orderKey = "new-after-dismiss"), { generation == 2L })
            idle()
            assertNotNull(rawField("root")); assertNotNull(rawField("current"))
        } finally { island.hide(); idle() }
    }

    @Test fun committedExpenseShowsCenteredTopReceiptWithoutEtaThenAutoHidesAfterThreeSeconds() {
        val island = AutoBookEtaIsland(service())
        fun rawField(name: String): Any? = AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island)
        try {
            val title = "✓ 衡序已记账 ¥4,321.50"
            island.showCommitReceipt(title)
            idle()
            val pill = field<TextView>(island, "receiptRoot")
            assertEquals(title, pill.text.toString())
            assertTrue("渲染中的确认文案必须进入OCR自回读过滤", island.ownUiLines().contains(title))
            assertNull("记账确认不伪造送达ETA", rawField("current"))
            assertNull("此时没有送达岛抢占位置", rawField("root"))
            pill.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.AT_MOST), View.MeasureSpec.makeMeasureSpec(2400, View.MeasureSpec.AT_MOST))
            pill.layout(0, 0, pill.measuredWidth, pill.measuredHeight)
            val cap = (188 * pill.resources.displayMetrics.density).toInt()
            assertTrue("确认胶囊必须真实渲染且不超188dp安全宽: ${pill.width}", pill.width in 1..cap)
            assertEquals("合成金额完整显示", 0, pill.layout.getEllipsisCount(pill.lineCount - 1))
            assertTrue("真实TextView金框深底可绘制", pill.background is GradientDrawable)
            shadowOf(Looper.getMainLooper()).idleFor(2_000, TimeUnit.MILLISECONDS)
            assertNotNull("3秒内保持可见", rawField("receiptRoot"))
            val longTitle = "✓ 衡序已记账 ¥123,456.78"
            island.showCommitReceipt(longTitle)
            idle()
            val updated = field<TextView>(island, "receiptRoot")
            assertEquals("连续真实入账更新同一胶囊文字", longTitle, updated.text.toString())
            updated.measure(View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.AT_MOST), View.MeasureSpec.makeMeasureSpec(2400, View.MeasureSpec.AT_MOST))
            updated.layout(0, 0, updated.measuredWidth, updated.measuredHeight)
            assertTrue("长金额不得撑破188dp安全宽: ${updated.width}", updated.width in 1..cap)
            assertEquals("长金额自动缩字完整显示而非截断尾数", 0, updated.layout.getEllipsisCount(updated.lineCount - 1))
            assertTrue("更新后的确认文案仍在自回读上下文", island.ownUiLines().contains(longTitle))
            shadowOf(Looper.getMainLooper()).idleFor(2_000, TimeUnit.MILLISECONDS)
            assertNotNull("新回执重新计时，不被旧计时器提前收起", rawField("receiptRoot"))
            shadowOf(Looper.getMainLooper()).idleFor(1_100, TimeUnit.MILLISECONDS)
            assertNull("约3秒后确认胶囊自动移除", rawField("receiptRoot"))
            assertTrue("自动收起后不再过滤旧确认文案", island.ownUiLines().isEmpty())
            island.showCommitReceipt("✓ 衡序已记账 ¥9.90") { false }
            idle()
            assertNull("服务已销毁或开关关闭后的迟到确认不得挂载", rawField("receiptRoot"))
        } finally { island.hide(); idle() }
    }

    @Test fun realDeliveryEtaPreemptsReceiptAndExistingIslandNeverStacksSecondWindow() {
        val island = AutoBookEtaIsland(service())
        fun rawField(name: String): Any? = AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island)
        try {
            val at = System.currentTimeMillis() + 600_000L
            island.showCommitReceipt("✓ 衡序已记账 ¥4,321.50")
            idle()
            assertNotNull(rawField("receiptRoot"))
            island.show(eta(at))
            idle()
            assertNull("正式送达信息到达立即让位，不叠第二个窗", rawField("receiptRoot"))
            assertNotNull(rawField("root"))
            assertNotNull(rawField("current"))
            shadowOf(Looper.getMainLooper()).idleFor(3_100, TimeUnit.MILLISECONDS)
            assertEquals("旧确认计时器已取消，不能收起送达岛", at, (rawField("current") as DeliveryEta).etaAtMs)
            island.showCommitReceipt("✓ 衡序已记账 ¥6.30")
            idle()
            assertNull("送达岛已占位时不另开成功确认窗", rawField("receiptRoot"))
            assertEquals(at, (rawField("current") as DeliveryEta).etaAtMs)
        } finally { island.hide(); idle() }
    }

    @Test @Config(sdk = [24])
    fun receiptDoesNotCrashOrLeakOnAndroidSevenWithoutFrameworkAutoSize() {
        val island = AutoBookEtaIsland(service())
        fun rawField(name: String): Any? = AutoBookEtaIsland::class.java.getDeclaredField(name).apply { isAccessible = true }.get(island)
        try {
            island.showCommitReceipt("✓ 衡序已记账 ¥4,321.50")
            idle()
            val pill = field<TextView>(island, "receiptRoot")
            assertEquals("✓ 衡序已记账 ¥4,321.50", pill.text.toString())
            assertNotNull(rawField("receiptDismiss"))
            shadowOf(Looper.getMainLooper()).idleFor(3_001, TimeUnit.MILLISECONDS)
            assertNull("API24低版本也必须可正常自动收起", rawField("receiptRoot"))
            assertNull("计时器随之清理", rawField("receiptDismiss"))
        } finally { island.hide(); idle() }
    }
}


