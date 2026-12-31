package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class HealthReminderSettingsStoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    @Before fun reset() { prefs.edit().clear().commit() }

    @Test fun missingOrCorruptSettingsReadSafeAllOffDefaultsAndNeverTouchOtherData() {
        assertEquals(HealthReminderConfig(), HealthStore.healthReminderConfig(ctx))
        assertTrue(prefs.getString(HealthStore.KEY_HEALTH_REMINDER_CONFIG, "")!!.isEmpty())
        val other = "saved reminder evidence"
        prefs.edit().putString(HealthStore.KEY_REMINDER_STATE, other).commit()
        val corrupt = listOf("broken", "true" + 1.toChar() + "true", "true" + 1.toChar().toString().repeat(12), List(13){"maybe"}.joinToString(1.toChar().toString()))
        for (x in corrupt) {
            prefs.edit().putString(HealthStore.KEY_HEALTH_REMINDER_CONFIG, x).commit()
            assertEquals("损坏配置只能回安全全关默认", HealthReminderConfig(), HealthStore.healthReminderConfig(ctx))
            assertEquals(other, prefs.getString(HealthStore.KEY_REMINDER_STATE, ""))
        }
    }

    @Test fun userSavedAdjustmentsRoundTripAndResetOnlyWhenRequested() {
        val custom = HealthReminderConfig(true,false,true,true,20*60+15,10,4,8,true,23*60,6*60+30,90,3)
        assertEquals(emptyList<String>(), HealthReminderRules.validate(custom))
        assertEquals(HealthWriteResult.OK, HealthStore.saveHealthReminderConfig(ctx, custom))
        assertEquals(custom, HealthStore.healthReminderConfig(ctx))
        for (bad in listOf(custom.copy(inactivityDays=0), custom.copy(quietStartMinute=60,quietEndMinute=60), custom.copy(cooldownMinutes=-1), custom.copy(maxPerTypePerDay=99), custom.copy(recoveryFatigueThreshold=11))) {
            assertEquals(HealthWriteResult.FAILED, HealthStore.saveHealthReminderConfig(ctx,bad)); assertEquals(custom, HealthStore.healthReminderConfig(ctx))
        }
        assertEquals(HealthWriteResult.OK, HealthStore.resetHealthReminderConfig(ctx))
        assertEquals(HealthReminderConfig(), HealthStore.healthReminderConfig(ctx))
        assertFalse(HealthStore.healthReminderConfig(ctx).overeatEnabled)
    }

    @Test fun failedCommitRollsBackPreviousUserSettings() {
        val custom = HealthReminderConfig(inactivityEnabled=true,inactivityDays=14,quietEnabled=false)
        assertEquals(HealthWriteResult.OK, HealthStore.saveHealthReminderConfig(ctx,custom))
        val failed = FailingWriteContext(ctx)
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveHealthReminderConfig(failed, custom.copy(inactivityDays=30)))
        assertEquals(custom, HealthStore.healthReminderConfig(ctx))
        assertEquals(HealthWriteResult.OK, HealthStore.resetHealthReminderConfig(ctx))
        assertEquals(HealthReminderConfig(), HealthStore.healthReminderConfig(ctx))
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase: Context = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences = FailingPrefs(realBase.getSharedPreferences(name, mode))
    }
    private class FailingPrefs(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key,value); return this }
                override fun commit(): Boolean { real.commit(); return false }
            }
        }
    }
}
