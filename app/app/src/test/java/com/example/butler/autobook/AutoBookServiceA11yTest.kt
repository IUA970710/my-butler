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
