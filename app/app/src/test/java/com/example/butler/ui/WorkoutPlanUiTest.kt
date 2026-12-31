package com.example.butler.ui

import android.content.Context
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
import java.util.UUID

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class WorkoutPlanUiTest {
    @get:Rule val composeRule = createComposeRule()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val today get() = HealthStore.dayKey(System.currentTimeMillis())
    private val weekday get() = WorkoutPlanRules.weekday(today)!!
    @Before fun reset() { ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit() }
    private fun setScreen() {
        composeRule.setContent { CompositionLocalProvider(LocalAppDark provides true, LocalContext provides ctx) { MaterialTheme(colorScheme = DarkColors) { WorkoutPlanScreen(onBack = {}) } } }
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
        composeRule.onNodeWithText("负重请填大于0且不超过1000公斤").assertIsDisplayed()
        composeRule.onNodeWithTag("workout_input_weight").performTextClearance(); composeRule.onNodeWithTag("workout_input_weight").performTextInput("abc")
        composeRule.onNodeWithTag("workout_editor_save").performScrollTo().performClick(); composeRule.waitForIdle()
        assertEquals(listOf(original), HealthStore.workoutPlans(ctx)); assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
        // 取消删除不改原记录。
        composeRule.onNodeWithTag("workout_delete").performScrollTo().performClick(); composeRule.onNodeWithTag("workout_delete_cancel").performClick(); composeRule.waitForIdle()
        assertEquals(listOf(original), HealthStore.workoutPlans(ctx))
    }
}
