package com.example.butler.health

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class) @Config(sdk = [35])
class SupplementReminderAndroidTest {
    private val app get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = app.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val now = 20_000_000L
    @Before fun reset() { prefs.edit().clear().commit(); shadowOf(app as Application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS) }
    private fun seed(scheduled: Long = now): ReminderState {
        val key = SupplementReminderRules.dedupKey("c1", scheduled)
        val s = ReminderState(ReminderType.SUPPLEMENT, scheduled, dedupKey = key)
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(app, ReminderTransition(listOf(s), emptySet(), false)))
        return s
    }

    @Test fun duePendingDeliversOnceMarksFiredAndRepeatedAlarmDoesNotNotifyAgain() {
        val s = seed()
        assertTrue(SupplementReminderScheduler.deliver(app, s.dedupKey, now + 1))
        val fired = HealthStore.reminderStates(app).single()
        assertEquals(now + 1, fired.firedAt); assertNull(fired.ackedAt)
        val nm = app.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        assertEquals(1, shadowOf(nm).allNotifications.size)
        val posted = shadowOf(nm).allNotifications.single()
        assertEquals("补剂提醒", posted.extras.getString("android.title"))
        assertEquals(com.example.butler.ui.SupplementIntakeActivity::class.java.name, shadowOf(posted.contentIntent).savedIntent.component?.className)
        assertFalse("重复广播不得二次通知", SupplementReminderScheduler.deliver(app, s.dedupKey, now + 2))
        assertEquals(1, shadowOf(nm).allNotifications.size)
        assertEquals(now + 1, HealthStore.reminderStates(app).single().firedAt)
    }

    @Test fun earlyOrCancelledKeyNeverFiresOrForksUnknownNotification() {
        val s = seed(now + 60_000L)
        assertFalse(SupplementReminderScheduler.deliver(app, s.dedupKey, now))
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        assertFalse(SupplementReminderScheduler.deliver(app, "unknown-key", now + 60_000L))
        val nm = app.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        assertTrue(shadowOf(nm).allNotifications.isEmpty())
    }

    @Test fun coordinatorDefaultOffDoesNothingAndEnabledEtaChangeReplacesSameStableOrderPlan() {
        assertFalse(HealthStore.supplementReminderEnabled(app))
        assertEquals(0, HealthStore.reminderStates(app).size)
        val eta = now + 600_000L
        assertFalse(SupplementReminderCoordinator.onMealDetected(app, "店", "餐", "pkg", eta, now, "pkg|order-stable"))
        assertTrue(HealthStore.reminderStates(app).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.setSupplementReminderEnabled(app, true))
        assertTrue(SupplementReminderCoordinator.onMealDetected(app, "店", "餐", "pkg", eta, now, "pkg|order-stable"))
        val first = HealthStore.reminderStates(app).single()
        assertEquals(eta + SupplementReminderRules.DELAY_MS, first.scheduledAt)
        // 同单ETA修正：同捕获键替换旧pending，仅一条且新时间；不能再插第二条。
        val newEta = eta + 1_200_000L
        assertTrue(SupplementReminderCoordinator.onMealDetected(app, "店", "餐", "pkg", newEta, now + 1000L, "pkg|order-stable"))
        val changed = HealthStore.reminderStates(app).single()
        assertEquals(newEta + SupplementReminderRules.DELAY_MS, changed.scheduledAt)
        assertNotEquals(first.dedupKey, changed.dedupKey)
        // 关闭后新送达不排；旧pending已取消保留状态可供审计但不再投递。
        assertEquals(HealthWriteResult.OK, SupplementReminderCoordinator.setEnabled(app, false))
        assertFalse(HealthStore.supplementReminderEnabled(app))
        assertFalse(SupplementReminderCoordinator.onMealDetected(app, "店2", "餐2", "pkg", eta, now + 2000L, "pkg|order-other"))
    }

    @Test fun explicitCanceledOrderWithdrawsOnlyOwnPendingAndNeverDeletesOtherOrderOrFiredEvidence() {
        assertEquals(HealthWriteResult.OK, HealthStore.setSupplementReminderEnabled(app, true))
        val eta = now + 600_000L
        assertTrue(SupplementReminderCoordinator.onMealDetected(app, "店", "餐", "pkg", eta, now, "pkg|order-a"))
        assertTrue(SupplementReminderCoordinator.onMealDetected(app, "店", "餐", "pkg", eta, now, "pkg|order-b"))
        val a = HealthStore.reminderStates(app).single { SupplementReminderRules.dedupKey("pkg|order-a", eta + SupplementReminderRules.DELAY_MS) == it.dedupKey }
        val fired = SupplementReminderRules.markFired(a, a.dedupKey, a.scheduledAt + 1)!!
        assertEquals(HealthWriteResult.OK, HealthStore.applyReminderChanges(app, ReminderTransition(listOf(fired), emptySet(), false)))
        assertFalse("已触发证据不能随取消删除", SupplementReminderCoordinator.cancelOrder(app, "pkg|order-a"))
        assertEquals(2, HealthStore.reminderStates(app).size)
        assertTrue(SupplementReminderCoordinator.cancelOrder(app, "pkg|order-b"))
        val left = HealthStore.reminderStates(app).single()
        assertEquals(fired, left)
        assertFalse(SupplementReminderCoordinator.cancelOrder(app, "pkg|order-unknown"))
    }

    @Test fun missingPostNotificationPermissionNeverMarksFiredOrPosts() {
        val s = seed()
        shadowOf(app as Application).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertFalse(SupplementReminderScheduler.notificationsAllowed(app))
        assertFalse(SupplementReminderScheduler.deliver(app, s.dedupKey, now + 1))
        assertNull(HealthStore.reminderStates(app).single().firedAt)
        val nm = app.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        assertTrue(shadowOf(nm).allNotifications.isEmpty())
    }
}
