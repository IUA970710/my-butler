package com.example.butler.ui

import android.content.Context
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.core.app.ApplicationProvider
import androidx.work.WorkManager
import androidx.work.testing.WorkManagerTestInitHelper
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

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk=[35], qualifiers="w411dp-h891dp-normal")
class HealthReminderSettingsUiTest {
    @get:Rule val composeRule = createComposeRule()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    @Before fun reset() { ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit(); WorkManagerTestInitHelper.initializeTestWorkManager(ctx) }
    private fun setScreen() { composeRule.setContent { CompositionLocalProvider(LocalAppDark provides true, LocalContext provides ctx) { MaterialTheme(colorScheme=DarkColors) { HealthReminderSettingsScreen(onBack={}) } } } }
    private fun replace(tag: String, value: String) { composeRule.onNodeWithTag(tag).performScrollTo().performTextClearance(); composeRule.onNodeWithTag(tag).performTextInput(value) }
    private fun toggle(tag: String) { composeRule.onNodeWithTag(tag).performScrollTo().performClick(); composeRule.waitForIdle() }

    @Test fun userAdjustsAllThresholdsSavesAndArrangesPeriodicChecksWithHonestDeliveryBoundary() {
        val targets = DailyTargets(kcalMin=1500.0,kcalMax=2200.0,enabled=true)
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx,targets))
        setScreen()
        composeRule.onNodeWithText("提醒规则设置").assertIsDisplayed()
        composeRule.onNodeWithTag("reminder_not_wired_notice").assertTextContains("间隔至少15分钟", substring=true).assertTextContains("可能因省电/后台限制延迟",substring=true).assertTextContains("预览本身不发通知",substring=true).assertTextContains("训练页的恢复自述",substring=true).assertTextContains("手环恢复数据尚未接入",substring=true).assertTextContains("填写自述不会立即触发通知",substring=true)
        composeRule.onNodeWithText("你的热量上限：2200 kcal", substring=true).assertExists()
        assertEquals(HealthReminderConfig(), HealthStore.healthReminderConfig(ctx))
        for (tag in listOf("rem_enable_overeat","rem_enable_undereat","rem_enable_inactivity","rem_enable_recovery")) toggle(tag)
        replace("rem_undereat_after","20:30")
        replace("rem_inactivity_days","10")
        replace("rem_recovery_days","4")
        replace("rem_fatigue_threshold","8")
        replace("rem_cooldown","90")
        replace("rem_daily_cap","3")
        composeRule.onNodeWithTag("reminder_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val saved = HealthStore.healthReminderConfig(ctx)
        assertTrue(saved.overeatEnabled); assertTrue(saved.undereatEnabled); assertTrue(saved.inactivityEnabled); assertTrue(saved.recoveryEnabled); assertTrue(saved.quietEnabled)
        assertEquals(20*60+30,saved.undereatAfterMinute); assertEquals(10,saved.inactivityDays); assertEquals(4,saved.recoveryLoadDays); assertEquals(8,saved.recoveryFatigueThreshold); assertEquals(90,saved.cooldownMinutes); assertEquals(3,saved.maxPerTypePerDay)
        composeRule.onNodeWithTag("reminder_saved_message", useUnmergedTree=true).assertTextContains("规则已保存", substring=true).assertTextContains("后台检查已",substring=true)
        composeRule.onNodeWithTag("reminder_notification_settings").assertExists()
        val infos=WorkManager.getInstance(ctx).getWorkInfosForUniqueWork(HealthReminderWorker.WORK_NAME).get()
        assertEquals("真实保存后应入队一条周期检查",1,infos.size); assertFalse(infos.single().state.isFinished)
        // 设置页不偷改营养目标、不写其它证据。
        assertEquals(targets, HealthStore.dailyTargets(ctx)); assertTrue(HealthStore.reminderStates(ctx).isEmpty())
    }

    @Test fun invalidClockOrNonIntegerNeverOverwritesPreviouslySavedRules() {
        val old = HealthReminderConfig(inactivityEnabled=true,inactivityDays=9,quietEnabled=false)
        assertEquals(HealthWriteResult.OK, HealthStore.saveHealthReminderConfig(ctx,old))
        setScreen()
        replace("rem_undereat_after","25:99")
        composeRule.onNodeWithTag("reminder_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("时间请用24小时制 HH:mm（00:00–23:59），例如21:00或07:30").assertExists()
        assertEquals(old, HealthStore.healthReminderConfig(ctx))
        replace("rem_undereat_after","21:00")
        replace("rem_cooldown","abc")
        composeRule.onNodeWithTag("reminder_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("天数、评分、分钟与次数必须是完整整数，不支持小数或留空").assertExists()
        assertEquals(old, HealthStore.healthReminderConfig(ctx))
        replace("rem_cooldown","180")
        replace("rem_inactivity_days","0")
        composeRule.onNodeWithTag("reminder_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("久未训练天数应在1到60天").assertExists()
        assertEquals(old, HealthStore.healthReminderConfig(ctx))
        replace("rem_inactivity_days","12")
        composeRule.onNodeWithTag("reminder_save").performScrollTo().performClick(); composeRule.waitForIdle()
        assertEquals(old.copy(inactivityDays=12),HealthStore.healthReminderConfig(ctx))
    }

    @Test fun resetRequiresConfirmationAndRestoresDefaultsWithoutTouchingTargetsOrEvidence() {
        val custom = HealthReminderConfig(true,true,true,true,20*60,14,5,8,false,23*60,6*60,60,4)
        assertEquals(HealthWriteResult.OK, HealthStore.saveHealthReminderConfig(ctx,custom))
        val targets = DailyTargets(kcalMax=2100.0,enabled=true); assertEquals(HealthWriteResult.OK,HealthStore.saveNutritionTargets(ctx,targets))
        val prefs = ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
        prefs.edit().putString(HealthStore.KEY_REMINDER_STATE,"existing-evidence").commit()
        setScreen()
        composeRule.onNodeWithTag("rem_enable_overeat").performScrollTo().assertTextContains("已开启", substring=true)
        composeRule.onNodeWithTag("reminder_reset").performScrollTo().performClick(); composeRule.onNodeWithText("恢复默认提醒设置？").assertIsDisplayed()
        composeRule.onNodeWithText("不会改你的热量/营养目标、身体数据、训练或消费记录，也不会删除已保存的提醒证据", substring=true).assertExists()
        composeRule.onNodeWithTag("reminder_reset_cancel").performClick(); composeRule.waitForIdle(); assertEquals(custom,HealthStore.healthReminderConfig(ctx))
        composeRule.onNodeWithTag("reminder_reset").performScrollTo().performClick(); composeRule.onNodeWithTag("reminder_reset_confirm").performClick(); composeRule.waitForIdle()
        assertEquals(HealthReminderConfig(),HealthStore.healthReminderConfig(ctx)); assertEquals(targets,HealthStore.dailyTargets(ctx)); assertEquals("existing-evidence",prefs.getString(HealthStore.KEY_REMINDER_STATE,""))
        composeRule.onNodeWithTag("reminder_saved_message",useUnmergedTree=true).assertTextContains("已恢复默认", substring=true)
        composeRule.onNodeWithTag("rem_enable_overeat").performScrollTo().assertTextContains("未开启", substring=true)
        val cancelled=WorkManager.getInstance(ctx).getWorkInfosForUniqueWork(HealthReminderWorker.WORK_NAME).get()
        assertTrue("恢复默认应取消后台检查，不继续周期请求",cancelled.all{it.state.isFinished})
    }
    @Test fun savedRulesCanPreviewAgainstRealRecordsWithoutSendingOrRecordingDelivery() {
        val now=System.currentTimeMillis()
        val saved=HealthReminderConfig(overeatEnabled=true,recoveryEnabled=true,inactivityEnabled=false,quietEnabled=false)
        assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,saved))
        val targets=DailyTargets(kcalMax=2200.0,enabled=true); assertEquals(HealthWriteResult.OK,HealthStore.saveNutritionTargets(ctx,targets))
        HealthStore.addMeal(ctx,MealEntry("m-preview",now,null,"manual|rice","米饭",NutritionFacts(50.0,15.0,10.0,2300.0),NutritionPrecision.CALIBRATED,now))
        setScreen()
        composeRule.onNodeWithTag("reminder_preview").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("reminder_preview_OVEREAT",useUnmergedTree=true).assertTextContains("规则上建议提醒",substring=true).assertTextContains("超过你设置的上限",substring=true)
        composeRule.onNodeWithTag("reminder_preview_UNDEREAT",useUnmergedTree=true).assertTextContains("未开启",substring=true)
        composeRule.onNodeWithTag("reminder_preview_REST_DUE",useUnmergedTree=true).assertTextContains("数据不足或无效，不判断",substring=true)
        composeRule.onNodeWithText("本次预览仅判断是否建议提醒，不会发通知，也不写入已提醒记录。").assertExists()
        assertTrue("预览不能写提醒证据或发通知",HealthStore.reminderStates(ctx).isEmpty()); assertEquals(saved,HealthStore.healthReminderConfig(ctx)); assertEquals(targets,HealthStore.dailyTargets(ctx))
        assertEquals(2300.0,HealthStore.mealEntries(ctx).single().facts.kcal,0.0)
    }
}
