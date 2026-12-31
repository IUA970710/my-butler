package com.example.butler.ui

import android.content.Context
import android.content.Intent
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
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
import org.robolectric.Shadows.shadowOf
import java.util.UUID

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class WorkoutPlanUiTest {
    @get:Rule val composeRule = createAndroidComposeRule<ComponentActivity>()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val today get() = HealthStore.dayKey(System.currentTimeMillis())
    private val weekday get() = WorkoutPlanRules.weekday(today)!!
    @Before fun reset() { ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit() }
    private fun setScreen() {
        composeRule.setContent { CompositionLocalProvider(LocalAppDark provides true, LocalContext provides ctx, LocalActivityResultRegistryOwner provides composeRule.activity) { MaterialTheme(colorScheme = DarkColors) { WorkoutPlanScreen(onBack = {}) } } }
    }

    @Test fun explicitFitImportButtonOpensReadOnlySystemChooserWithoutTouchingLogs() {
        setScreen()
        composeRule.onNodeWithTag("workout_fit_import").performScrollTo().assertIsDisplayed().assertTextContains("只读汇总，不自动同步",substring=true)
        assertTrue("导入前没有任何设备记录或伪造成功提示",HealthStore.workoutLogs(ctx).isEmpty());composeRule.onNodeWithTag("workout_fit_import_notice").assertDoesNotExist()
        composeRule.onNodeWithTag("workout_fit_import").performClick();composeRule.waitForIdle()
        val chooser=shadowOf(composeRule.activity).nextStartedActivity
        assertNotNull("必须由用户点击后通过系统选择器选择，不私自读共享存储",chooser);assertEquals(Intent.ACTION_OPEN_DOCUMENT,chooser.action);assertEquals("*/*",chooser.type)
        assertTrue("不请求写原文件授权",(chooser.flags and Intent.FLAG_GRANT_WRITE_URI_PERMISSION)==0);assertEquals("取消或尚未返回绝不写日志",0,HealthStore.workoutLogs(ctx).size)
    }

    @Test fun importedFitSummaryRequiresExplicitConfirmationToRemoveOnlyLedgerRecordAndCanBeReimported() {
        val ts=System.currentTimeMillis();val day=HealthStore.dayKey(ts);val id="igpsport-fit-"+day+"-0123456789abcdef"
        val imported=WorkoutLog(id,ts,WorkoutType.CYCLING,0,0,null,33.9,15.18,548.0,"IGPSPORT_FIT")
        assertEquals(HealthWriteResult.OK,HealthStore.importDeviceCyclingLogChecked(ctx,imported))
        setScreen()
        composeRule.onNodeWithTag("workout_file_card_"+id).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("workout_file_summary_"+id,useUnmergedTree=true).assertTextContains("时长 33.9 分钟",substring=true).assertTextContains("距离 15.18 km",substring=true).assertTextContains("设备上报 548 kcal（非本应用公式）",substring=true)
        composeRule.onNodeWithTag("workout_file_boundary_"+id,useUnmergedTree=true).assertTextContains("移除本机汇总不会删除手机里的原FIT文件",substring=true)
        composeRule.onNodeWithTag("workout_file_delete_"+id).performScrollTo().performClick()
        composeRule.onNodeWithText("移除这条FIT导入记录？").assertIsDisplayed();composeRule.onNodeWithText("不影响训练计划、手动骑行、其它导入或财务",substring=true).assertExists()
        composeRule.onNodeWithTag("workout_file_delete_cancel").performClick();composeRule.waitForIdle()
        assertEquals("取消确认绝不删账",listOf(imported),HealthStore.workoutLogs(ctx))
        composeRule.onNodeWithTag("workout_file_delete_"+id).performScrollTo().performClick();composeRule.onNodeWithTag("workout_file_delete_confirm").performClick();composeRule.waitForIdle()
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty());composeRule.onNodeWithTag("workout_file_card_"+id).assertDoesNotExist()
        composeRule.onNodeWithTag("workout_fit_import_notice").performScrollTo().assertTextContains("手机里的原FIT文件未改动",substring=true)
        assertEquals("移除本机汇总后再次选同一文件可重新导入",HealthWriteResult.OK,HealthStore.importDeviceCyclingLogChecked(ctx,imported));assertEquals(listOf(imported),HealthStore.workoutLogs(ctx))
    }

    @Test fun userCreatesAdjustsWeightedPlanChecksAndUndoesTodayThenDeletesPreservingHistory() {
        setScreen(); composeRule.onNodeWithText("训练计划与打卡").assertIsDisplayed()
        composeRule.onNodeWithText("还没有训练计划。可以新建徒手或负重计划，自己决定练什么、练多少、哪天练；应用不会根据体重或手环替你开训练处方。").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_new").performScrollTo().performClick()
        composeRule.onNodeWithText("新建训练计划").assertIsDisplayed()
        // 空表单不静默填0/保存。
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("请填写计划名称").assertIsDisplayed(); composeRule.onNodeWithText("请选择每周训练日（周一至周日，不重复）").assertIsDisplayed()
        assertTrue(HealthStore.workoutPlans(ctx).isEmpty())
        composeRule.onNodeWithTag("workout_input_name").performTextInput("自重训练")
        composeRule.onNodeWithTag("workout_input_sets").performTextInput("4"); composeRule.onNodeWithTag("workout_input_reps").performTextInput("8")
        composeRule.onNodeWithTag("workout_day_chip_" + weekday).performScrollTo().performClick()
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val first = HealthStore.workoutPlans(ctx).single()
        assertEquals("自重训练", first.name); assertEquals(WorkoutType.BODYWEIGHT, first.type); assertEquals(4, first.sets); assertEquals(8, first.reps); assertNull(first.weightKg); assertEquals(weekday.toString(), first.targetDays)
        assertEquals("plan:" + first.id + ":" + today, WorkoutPlanRules.logId(first.id, today))
        composeRule.onNodeWithTag("workout_toggle_" + first.id).performScrollTo().performClick(); composeRule.waitForIdle()
        val done = HealthStore.workoutLogs(ctx).single()
        assertEquals("PLAN", done.source); assertNull(done.kcal); assertEquals(4, done.sets); assertEquals(8, done.reps)
        composeRule.onNodeWithTag("workout_toggle_" + first.id).performScrollTo().performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        // 改为负重并调整组次/名称：原ID、位置不变。
        composeRule.onNodeWithTag("workout_edit_" + first.id).performScrollTo().performClick()
        composeRule.onNodeWithText("调整训练计划").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_type_WEIGHTED").performClick()
        composeRule.onNodeWithTag("workout_input_weight").performScrollTo().performTextInput("20.5")
        composeRule.onNodeWithTag("workout_input_reps").performTextClearance(); composeRule.onNodeWithTag("workout_input_reps").performTextInput("10")
        composeRule.onNodeWithTag("workout_input_name").performTextClearance(); composeRule.onNodeWithTag("workout_input_name").performTextInput("负重训练")
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val edited = HealthStore.workoutPlans(ctx).single(); assertEquals(first.id, edited.id); assertEquals("负重训练", edited.name); assertEquals(WorkoutType.WEIGHTED, edited.type); assertEquals(20.5, edited.weightKg!!, 0.0); assertEquals(10, edited.reps)
        composeRule.onNodeWithTag("workout_toggle_" + edited.id).performScrollTo().performClick(); composeRule.waitForIdle()
        val history = HealthStore.workoutLogs(ctx).single(); assertEquals(20.5, history.weightKg!!, 0.0); assertEquals(10, history.reps); assertNull(history.kcal)
        // 删除计划保留过去打卡历史；历史明确没有热量估算。
        composeRule.onNodeWithTag("workout_edit_" + edited.id).performScrollTo().performClick(); composeRule.onNodeWithTag("workout_delete").performScrollTo().performClick()
        composeRule.onNodeWithText("删除这个训练计划？").assertIsDisplayed(); composeRule.onNodeWithText("不会删除过去已发生的打卡历史", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("workout_delete_confirm").performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.workoutPlans(ctx).isEmpty()); assertEquals(listOf(history), HealthStore.workoutLogs(ctx))
        composeRule.onNodeWithTag("workout_history_" + history.id).performScrollTo().assertTextContains("消耗未估算", substring = true)
    }

    @Test fun invalidWeightedZeroAndOutOfRangeInputsNeverOverwriteExistingPlan() {
        val original = WorkoutPlan("p-safe", "原计划", WorkoutType.WEIGHTED, 3, 12, 15.0, weekday.toString(), "", 100L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, original))
        setScreen()
        composeRule.onNodeWithTag("workout_edit_p-safe").performScrollTo().performClick()
        composeRule.onNodeWithTag("workout_input_weight").performScrollTo().performTextClearance(); composeRule.onNodeWithTag("workout_input_weight").performTextInput("0")
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("负重请填不小于0.01且不超过1000公斤").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_input_weight").performTextClearance(); composeRule.onNodeWithTag("workout_input_weight").performTextInput("abc")
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        assertEquals(listOf(original), HealthStore.workoutPlans(ctx)); assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        // 取消删除不改原记录。
        composeRule.onNodeWithTag("workout_delete").performScrollTo().performClick(); composeRule.onNodeWithTag("workout_delete_cancel").performClick(); composeRule.waitForIdle()
        assertEquals(listOf(original), HealthStore.workoutPlans(ctx))
    }
    @Test fun optionalEnergyEstimateNeedsActualDurationShowsMetSourceAndSavesOnlyWhenConfirmed() {
        HealthStore.saveBodyProfile(ctx, BodyProfile(heightCm=175.0, weightKg=70.0, updatedAt=100L))
        val plan = WorkoutPlan("p-energy", "自重训练", WorkoutType.BODYWEIGHT, 3, 10, null, weekday.toString(), "", 100L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan))
        setScreen()
        composeRule.onNodeWithTag("workout_toggle_p-energy").performScrollTo().performClick(); composeRule.waitForIdle()
        val base = HealthStore.workoutLogs(ctx).single(); assertNull("打卡不得自动估算", base.kcal); assertEquals("PLAN", base.source)
        composeRule.onNodeWithTag("workout_energy_status_p-energy", useUnmergedTree = true).performScrollTo().assertTextContains("消耗未估算", substring=true)
        composeRule.onNodeWithTag("workout_energy_edit_p-energy").performScrollTo().performClick()
        composeRule.onNodeWithText("估算这次训练消耗（可选）").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_energy_weight").assertTextContains("70", substring=true)
        // 没有实际时长：展示不可用，不默认/不猜，不写0 kcal。
        composeRule.onNodeWithTag("workout_energy_unavailable", useUnmergedTree = true).performScrollTo().assertTextContains("不用组数猜时长", substring=true)
        composeRule.onNodeWithTag("workout_energy_save").performScrollTo().performClick(); composeRule.waitForIdle()
        assertEquals(listOf(base), HealthStore.workoutLogs(ctx))
        composeRule.onNodeWithTag("workout_energy_duration").performScrollTo().performTextInput("30"); composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_energy_preview", useUnmergedTree = true).performScrollTo().assertTextContains("139.7", substring=true)
        composeRule.onNodeWithTag("workout_energy_disclaimer", useUnmergedTree = true).performScrollTo().assertTextContains("不是实测消耗", substring=true)
        composeRule.onNodeWithText("MET=3.8（COMPENDIUM_2024:02022）", substring=true).assertExists()
        // 未确认保存前仍是未估算。
        assertNull(HealthStore.workoutLogs(ctx).single().kcal)
        composeRule.onNodeWithTag("workout_energy_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val estimated = HealthStore.workoutLogs(ctx).single()
        assertEquals(base.id, estimated.id); assertEquals(139.7, estimated.kcal!!, 0.0); assertEquals(30.0, estimated.durationMin!!, 0.0); assertEquals("PLAN_ESTIMATED", estimated.source)
        assertEquals(3, estimated.sets); assertEquals(10, estimated.reps); assertNull(estimated.weightKg)
        composeRule.waitUntil(5000) { composeRule.onAllNodesWithText("粗略估算，不是实测", substring=true).fetchSemanticsNodes().isNotEmpty() }
        composeRule.onNodeWithText("粗略估算，不是实测", substring=true).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("workout_energy_edit_p-energy").performScrollTo().assertTextContains("重新估算", substring=true)
        // 身体数据只用于默认预填，测试输入不写回；财务不受影响。
        assertEquals(70.0, HealthStore.bodyProfile(ctx).weightKg!!, 0.0)
    }
    @Test fun manualCyclingFallbackIsExplicitlyUserReportedAllowsUnknownValuesAndUndoLeavesPlans() {
        val plan = WorkoutPlan("plan-keep", "不要删的训练", WorkoutType.BODYWEIGHT, 3, 10, null, weekday.toString(), "", 100L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan))
        setScreen()
        val yesterday=java.time.LocalDate.now().minusDays(1).toString()
        composeRule.onNodeWithTag("workout_prev_day").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_manual_new").performScrollTo().performClick()
        composeRule.onNodeWithText("手动补录骑行").assertIsDisplayed()
        composeRule.onNodeWithText("只记录你自己看到的已发生骑行", substring=true).assertExists()
        // 空时长必填，不默认为0；只记录必填错误，不写日志。
        composeRule.onNodeWithTag("manual_ride_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("骑行时长须大于0且不超过1440分钟").assertExists()
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        composeRule.onNodeWithTag("manual_ride_time").performTextClearance(); composeRule.onNodeWithTag("manual_ride_time").performTextInput("06:30")
        composeRule.onNodeWithTag("manual_ride_duration").performTextInput("33.9")
        composeRule.onNodeWithTag("manual_ride_distance").performTextInput("abc"); composeRule.onNodeWithTag("manual_ride_kcal").performTextInput("548")
        composeRule.onNodeWithTag("manual_ride_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("距离或卡路里填写了非数字，请改为有效数值或留空；未保存").assertExists()
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        composeRule.onNodeWithTag("manual_ride_distance").performTextClearance(); composeRule.onNodeWithTag("manual_ride_distance").performTextInput("15.18")
        composeRule.onNodeWithTag("manual_ride_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val saved = HealthStore.workoutLogs(ctx).single()
        assertTrue(saved.id.startsWith("manual-")); assertEquals(WorkoutType.CYCLING,saved.type); assertEquals("MANUAL",saved.source)
        assertEquals(33.9,saved.durationMin!!,0.0); assertEquals(15.18,saved.distanceKm!!,0.0); assertEquals(548.0,saved.kcal!!,0.0); assertEquals(0,saved.sets); assertEquals(0,saved.reps); assertNull(saved.weightKg)
        assertEquals(java.text.SimpleDateFormat("yyyy-MM-dd HH:mm",java.util.Locale.CHINA).apply{isLenient=false}.parse(yesterday+" 06:30")!!.time,saved.ts); assertEquals(yesterday,WorkoutPlanRules.storedLocalDate(saved)); assertTrue(saved.id.startsWith("manual-"+yesterday+"-"))
        composeRule.onNodeWithTag("workout_manual_card_" + saved.id).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("手动上报 · 骑行").assertExists(); composeRule.onNodeWithText("非设备自动读取").assertExists()
        composeRule.onNodeWithTag("workout_manual_summary_" + saved.id, useUnmergedTree=true).assertTextContains("06:30", substring=true).assertTextContains("距离 15.18 km", substring=true).assertTextContains("手动上报 548 kcal（非公式估算）", substring=true)
        composeRule.onNodeWithTag("workout_manual_delete_" + saved.id).performScrollTo().performClick()
        composeRule.onNodeWithText("撤销这条手动骑行？").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_manual_delete_cancel").performClick(); composeRule.waitForIdle()
        assertEquals(listOf(saved),HealthStore.workoutLogs(ctx))
        composeRule.onNodeWithTag("workout_manual_delete_" + saved.id).performScrollTo().performClick(); composeRule.onNodeWithTag("workout_manual_delete_confirm").performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty()); assertEquals(listOf(plan),HealthStore.workoutPlans(ctx))
    }

    @Test fun manualCyclingWithUnknownDistanceAndCaloriesSavesNullNotInventedZero() {
        setScreen()
        composeRule.onNodeWithTag("workout_prev_day").performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_manual_new").performScrollTo().performClick()
        composeRule.onNodeWithTag("manual_ride_duration").performTextInput("45")
        composeRule.onNodeWithTag("manual_ride_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val saved=HealthStore.workoutLogs(ctx).single(); assertNull(saved.distanceKm); assertNull(saved.kcal); assertEquals(45.0,saved.durationMin!!,0.0); assertEquals("MANUAL",saved.source)
        composeRule.onNodeWithTag("workout_manual_summary_"+saved.id, useUnmergedTree=true).performScrollTo().assertTextContains("距离未填",substring=true).assertTextContains("热量未填（不当作0）",substring=true)
    }
    @Test fun dailyRecoverySelfReportStaysUserEnteredPartialAndNeverChangesPlansOrSettings() {
        val plan = WorkoutPlan("p-safe-recovery", "训练保留", WorkoutType.BODYWEIGHT, 3, 10, null, weekday.toString(), "", 100L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveWorkoutPlanChecked(ctx, plan))
        val config = HealthReminderConfig(recoveryEnabled=true); assertEquals(HealthWriteResult.OK, HealthStore.saveHealthReminderConfig(ctx,config))
        setScreen()
        composeRule.onNodeWithTag("workout_recovery_summary",useUnmergedTree=true).performScrollTo().assertTextContains("没有自述",substring=true).assertTextContains("不会补0",substring=true)
        composeRule.onNodeWithTag("workout_recovery_edit").performScrollTo().performClick()
        composeRule.onAllNodesWithText("填写当日恢复自述").assertCountEquals(2)
        // 两项都空不保存、不当作0疲劳/0天。
        composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("至少填写一项，两项都空不作记录").assertExists()
        assertEquals(HealthStore.workoutLogs(ctx),emptyList<WorkoutLog>())
        composeRule.onNodeWithTag("recovery_fatigue").performTextInput("11"); composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("自我疲劳评分应为0到10的整数；没填请留空").assertExists(); composeRule.onNodeWithTag("recovery_fatigue").performTextClearance(); composeRule.onNodeWithTag("recovery_fatigue").performTextInput("6")
        composeRule.onNodeWithTag("recovery_note").performScrollTo().performTextInput("  自己感觉有点累  ")
        composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick(); composeRule.waitForIdle()
        val saved=HealthStore.recoveryCheckInFor(ctx,today)!!; assertNull("未填连续天数不补0",saved.consecutiveTrainingDays); assertEquals(6,saved.fatigueScore); assertEquals("自己感觉有点累",saved.note)
        assertEquals(plan,HealthStore.workoutPlans(ctx).single()); assertEquals(config,HealthStore.healthReminderConfig(ctx)); assertTrue(HealthStore.workoutLogs(ctx).isEmpty()); assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        composeRule.onNodeWithTag("workout_recovery_summary",useUnmergedTree=true).performScrollTo().assertTextContains("连续训练天数未填",substring=true).assertTextContains("自我疲劳 6/10",substring=true)
        composeRule.onNodeWithTag("workout_recovery_edit").performScrollTo().performClick()
        composeRule.onNodeWithTag("recovery_days").performTextInput("4"); composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick(); composeRule.waitForIdle()
        assertEquals(4,HealthStore.recoveryCheckInFor(ctx,today)!!.consecutiveTrainingDays); assertEquals(1,HealthStore.recoveryCheckIns(ctx).size)
        composeRule.onNodeWithTag("workout_recovery_edit").performScrollTo().performClick(); composeRule.onNodeWithTag("recovery_clear").performScrollTo().performClick()
        composeRule.onNodeWithText("清除这一天的恢复自述？").assertIsDisplayed(); composeRule.onNodeWithTag("recovery_clear_cancel").performClick(); composeRule.waitForIdle()
        assertEquals(4,HealthStore.recoveryCheckInFor(ctx,today)!!.consecutiveTrainingDays)
        composeRule.onNodeWithTag("recovery_clear").performScrollTo().performClick(); composeRule.onNodeWithTag("recovery_clear_confirm").performClick(); composeRule.waitForIdle()
        assertNull(HealthStore.recoveryCheckInFor(ctx,today)); assertEquals(plan,HealthStore.workoutPlans(ctx).single()); assertEquals(config,HealthStore.healthReminderConfig(ctx)); assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }
    @Test fun reminderRulesAreReachableFromTrainingPageAndStatePeriodicBestEffortBoundary() {
        setScreen()
        composeRule.onNodeWithTag("workout_open_reminder_settings").performScrollTo().performClick(); composeRule.waitForIdle()
        composeRule.onNodeWithText("提醒规则设置").assertIsDisplayed()
        composeRule.onNodeWithTag("reminder_not_wired_notice").assertTextContains("间隔至少15分钟",substring=true).assertTextContains("预览本身不发通知",substring=true).assertTextContains("填写自述不会立即触发通知",substring=true)
        composeRule.onNodeWithText("我的训练计划").assertDoesNotExist()
        assertEquals(HealthReminderConfig(),HealthStore.healthReminderConfig(ctx)); assertTrue(HealthStore.reminderStates(ctx).isEmpty()); assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }

    @Test fun recoveryRejectsNonNumericTextInsteadOfSilentlyDroppingUserEntry(){
        setScreen()
        composeRule.onNodeWithTag("workout_recovery_edit").performScrollTo().performClick()
        composeRule.onNodeWithTag("recovery_days").performTextInput("7天")
        composeRule.onNodeWithTag("recovery_fatigue").performTextInput("8")
        composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick();composeRule.waitForIdle()
        composeRule.onNodeWithText("连续训练天数请填完整整数或留空",substring=true).assertExists()
        assertNull("非空文字不能静默当未填保存",HealthStore.recoveryCheckInFor(ctx,today))
        composeRule.onNodeWithTag("recovery_days").performTextClearance();composeRule.onNodeWithTag("recovery_days").performTextInput("5")
        composeRule.onNodeWithTag("recovery_save").performScrollTo().performClick();composeRule.waitForIdle()
        val saved=HealthStore.recoveryCheckInFor(ctx,today)!!
        assertEquals(5,saved.consecutiveTrainingDays);assertEquals(8,saved.fatigueScore)
    }
}
