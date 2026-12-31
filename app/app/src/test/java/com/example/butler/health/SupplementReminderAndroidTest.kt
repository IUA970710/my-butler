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
