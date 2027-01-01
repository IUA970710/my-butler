package com.example.butler.health

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.example.butler.autobook.AutoBookStore
import com.example.butler.autobook.DeliveryEta
import com.example.butler.autobook.DeliveryPhase
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * 「实际到手」编排层真通道验证：只读本机订单送达记录 → 送达终态 → 真实通知通道；
 * 提前/延后都按证据投递，同一 capture 至多一次，缺证据/缺权限都不谎报。
 */
@RunWith(RobolectricTestRunner::class) @Config(sdk = [35])
class SupplementDeliveryConfirmAndroidTest {
    private val app get() = ApplicationProvider.getApplicationContext<Context>()
    private val healthPrefs get() = app.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val autoPrefs get() = app.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE)
    private val now = 30_000_000L
    private val eta = now + 600_000L
    private val plannedAt = eta + SupplementReminderRules.DELAY_MS
    private val capture = "pkg|order-1"

    @Before fun reset() {
        healthPrefs.edit().clear().commit()
        autoPrefs.edit().clear().commit()
        shadowOf(app as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
    }

    private fun enable() { assertEquals(HealthWriteResult.OK, HealthStore.setSupplementReminderEnabled(app, true)) }

    private fun seedPlan(at: Long = plannedAt, captureId: String = capture): ReminderState {
        val s = ReminderState(ReminderType.SUPPLEMENT, at, dedupKey = SupplementReminderRules.dedupKey(captureId, at))
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(app, ReminderTransition(listOf(s), emptySet(), false)))
        return s
    }

    private fun seedEta(phase: DeliveryPhase, orderKey: String = capture, etaAtMs: Long = eta) {
        AutoBookStore.saveEta(app, DeliveryEta(pkg = "pkg", shop = "店", dish = "餐", etaText = "12:00", etaAtMs = etaAtMs, phase = phase, orderKey = orderKey))
    }

    private fun notifications() = shadowOf(app.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).allNotifications

    @Test fun deliveredEvidenceDeliversOnceMarksFiredAndSecondConfirmDoesNotNotifyAgain() {
        enable()
        val s = seedPlan()
        seedEta(DeliveryPhase.DELIVERED)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt)
        assertEquals(DeliveryConfirmDecision.DELIVER, out.decision)
        assertTrue(out.delivered)
        assertEquals(plannedAt, HealthStore.reminderStates(app).single().firedAt)
        assertEquals(1, notifications().size)
        assertEquals("补剂提醒", notifications().single().extras.getString("android.title"))
        // 同一 capture 二次确认：幂等，不重复弹通知、不重复写触发证据。
        val again = SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt + 1_000L)
        assertEquals(DeliveryConfirmDecision.SKIP_ALREADY_HANDLED, again.decision)
        assertFalse(again.delivered)
        assertEquals(1, notifications().size)
        assertEquals(plannedAt, HealthStore.reminderStates(app).single().firedAt)
        assertEquals(s.dedupKey, HealthStore.reminderStates(app).single().dedupKey)
    }

    @Test fun canceledScheduledOrMissingRecordNeverDeliversOrMarksFired() {
        enable()
        seedPlan()
        seedEta(DeliveryPhase.SCHEDULED)
        assertEquals(DeliveryConfirmDecision.SKIP_NOT_RECEIVED, SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt).decision)
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        seedEta(DeliveryPhase.CANCELED)
        assertEquals(DeliveryConfirmDecision.SKIP_NOT_RECEIVED, SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt).decision)
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        AutoBookStore.clearEta(app)
        assertEquals(DeliveryConfirmDecision.SKIP_NO_EVIDENCE, SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt).decision)
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        assertTrue("没有终态证据不得弹通知", notifications().isEmpty())
    }

    @Test fun earlyReceiptBeforeEtaPlusThirtyDeliversAtEvidenceTime() {
        enable()
        val s = seedPlan()
        val earlyNow = eta + 60_000L
        assertTrue("提前到手的证据时刻早于 ETA+30 计划时刻", earlyNow < s.scheduledAt)
        seedEta(DeliveryPhase.DELIVERED)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, earlyNow)
        assertTrue(out.delivered)
        assertEquals(DeliveryTiming.BEFORE_PLAN, out.timing)
        assertEquals(earlyNow, HealthStore.reminderStates(app).single().firedAt)
        assertEquals(1, notifications().size)
    }

    @Test fun lateReceiptBeyondEtaWindowStillDeliversWhenEvidenceArrives() {
        enable()
        seedPlan()
        val lateNow = plannedAt + SupplementReminderRules.MAX_LATE_MS + 60_000L
        seedEta(DeliveryPhase.COMPLETED)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, lateNow)
        assertTrue(out.delivered)
        assertEquals(DeliveryTiming.AFTER_PLAN, out.timing)
        assertEquals(lateNow, HealthStore.reminderStates(app).single().firedAt)
        assertEquals(1, notifications().size)
    }

    @Test fun etaPathFiredFirstThenDeliveryEvidenceDoesNotNotifyAgain() {
        enable()
        val s = seedPlan()
        seedEta(DeliveryPhase.SCHEDULED)
        // ETA+30 既有路径先触发（行为未改）。
        assertTrue(SupplementReminderScheduler.deliver(app, s.dedupKey, s.scheduledAt))
        assertEquals(1, notifications().size)
        // 之后才读到送达终态证据：不得二次打扰。
        seedEta(DeliveryPhase.DELIVERED)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, s.scheduledAt + 60_000L)
        assertEquals(DeliveryConfirmDecision.SKIP_ALREADY_HANDLED, out.decision)
        assertFalse(out.delivered)
        assertEquals(1, notifications().size)
        assertEquals(s.scheduledAt, HealthStore.reminderStates(app).single().firedAt)
    }

    @Test fun missingNotificationPermissionNeverMarksFiredOrPosts() {
        enable()
        seedPlan()
        seedEta(DeliveryPhase.DELIVERED)
        shadowOf(app as Application).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt)
        assertEquals(DeliveryConfirmDecision.SKIP_DELIVERY_FAILED, out.decision)
        assertFalse(out.delivered)
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        assertTrue(notifications().isEmpty())
    }

    @Test fun disabledSupplementReminderNeverDeliversOnDeliveryEvidence() {
        seedPlan()
        seedEta(DeliveryPhase.DELIVERED)
        val out = SupplementDeliveryConfirm.confirmAndDeliver(app, plannedAt)
        assertEquals(DeliveryConfirmDecision.SKIP_DISABLED, out.decision)
        assertFalse(out.delivered)
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        assertTrue(notifications().isEmpty())
    }
}
