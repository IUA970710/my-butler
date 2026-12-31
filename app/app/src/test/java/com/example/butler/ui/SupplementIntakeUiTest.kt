package com.example.butler.ui

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.core.app.ApplicationProvider
import com.example.butler.DarkColors
import com.example.butler.LocalAppDark
import com.example.butler.health.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class) @GraphicsMode(GraphicsMode.Mode.NATIVE) @Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class SupplementIntakeUiTest {
    @get:Rule val composeRule = createComposeRule()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val mg = SupplementItem("mg", "甘氨酸镁", 200.0, "mg", 400.0, 1L)
    private val vc = SupplementItem("vc", "维生素C", 100.0, "mg", 0.0, 2L)
    private val today = HealthStore.dayKey(System.currentTimeMillis())
    @Before fun reset() { prefs.edit().clear().commit() }
    private fun setScreen(context: Context = ctx) { composeRule.setContent { CompositionLocalProvider(LocalAppDark provides true, LocalContext provides context) { MaterialTheme(colorScheme = DarkColors) { SupplementIntakeScreen(onBack = {}) } } } }

    @Test fun emptyLibraryShowsNoSeedAndNoCheckIn() {
        setScreen()
        composeRule.onNodeWithTag("supp_empty").assertIsDisplayed().assertTextContains("补剂库还是空的", substring = true)
        composeRule.onNodeWithTag("supp_summary_text").assertTextContains("还没有登记补剂", substring = true)
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
    }

    @Test fun checkInUsesOwnDoseUndoRemovesOnlyThatLogAndSameDayCannotDouble() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, mg)); assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, vc))
        setScreen()
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("未打卡")
        composeRule.onNodeWithTag("supp_toggle_mg").performClick(); composeRule.waitForIdle()
        assertEquals(listOf(SupplementLog(today, "mg", HealthStore.supplementLogs(ctx).single().takenAt, 200.0)), HealthStore.supplementLogs(ctx))
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("已打卡未到目标", substring = true)
        composeRule.onNodeWithTag("supp_toggle_mg").assertTextContains("撤销这次打卡").performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("未打卡")
        // 另一补剂未设目标：打卡后只是已打卡，不冒充达标。
        composeRule.onNodeWithTag("supp_toggle_vc").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("supp_status_vc").assertTextContains("已打卡未设目标", substring = true)
        composeRule.onNodeWithTag("supp_summary_text").assertTextContains("未打卡 1", substring = true).assertTextContains("已打卡未设目标 1", substring = true)
    }

    @Test fun reachingSelfSetTargetAchievesAndDaySwitchKeepsOtherDayUntaken() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, mg.copy(targetAmount = 200.0)))
        setScreen()
        composeRule.onNodeWithTag("supp_toggle_mg").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("达到自设目标", substring = true)
        composeRule.onNodeWithTag("supp_prev_day").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("未打卡")
        composeRule.onNodeWithTag("supp_summary_text").assertTextContains("未打卡 1", substring = true)
        assertEquals(1, HealthStore.supplementLogs(ctx).size)
    }

    @Test fun failedCheckedLogKeepsHonestNoticeAndNoLog() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, mg))
        setScreen(FailingWriteContext(ctx))
        composeRule.onNodeWithTag("supp_toggle_mg").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("supp_notice").assertIsDisplayed().assertTextContains("打卡失败，本机数据未改动，请重试", substring = true)
        composeRule.onNodeWithTag("supp_status_mg").assertTextContains("未打卡")
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences = FailingPrefs(realBase.getSharedPreferences(name, mode))
    }
    private class FailingPrefs(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor { val real = base.edit(); return object : SharedPreferences.Editor by real {
            override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key, value); return this }
            override fun commit(): Boolean { real.commit(); return false }
        } }
    }
}
