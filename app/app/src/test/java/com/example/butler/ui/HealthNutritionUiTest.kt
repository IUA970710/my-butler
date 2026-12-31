package com.example.butler.ui

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import android.view.WindowManager
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.core.app.ApplicationProvider
import com.example.butler.DarkColors
import com.example.butler.LocalAppDark
import com.example.butler.health.DailyTargets
import com.example.butler.health.FoodItem
import com.example.butler.health.HealthStore
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowDialog

/** A375 P1-B：通过真实 Compose 界面点按/输入/弹层验证 CRUD、删除二次确认、校验与持久化。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class HealthNutritionUiTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)

    @Before
    fun reset() {
        prefs.edit().clear().commit()
    }

    private fun setScreen(context: Context = ctx) {
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides true, LocalContext provides context) {
                MaterialTheme(colorScheme = DarkColors) { HealthNutritionScreen(onBack = {}) }
            }
        }
    }

    @Test
    fun emptyLibraryShowsNoSeedAndThreeTabsSwitch() {
        setScreen()
        composeRule.onNodeWithTag("tab_food").assertIsSelected()
        composeRule.onNodeWithText("我的食物").assertIsDisplayed()
        composeRule.onNodeWithText("还没有食物").assertIsDisplayed()
        assertTrue(HealthStore.foodLibrary(ctx).isEmpty())

        composeRule.onNodeWithTag("tab_supplements").performClick()
        composeRule.onNodeWithTag("tab_supplements").assertIsSelected()
        composeRule.onNodeWithText("我的补剂").assertIsDisplayed()
        composeRule.onNodeWithText("还没有补剂").assertIsDisplayed()
        assertTrue(HealthStore.supplementLibrary(ctx).isEmpty())

        composeRule.onNodeWithTag("tab_targets").performClick()
        composeRule.onNodeWithText("每日达标线").assertIsDisplayed()
        composeRule.onNodeWithTag("targets_enabled").assertIsOff()
        assertEquals(DailyTargets(), HealthStore.dailyTargets(ctx))
        // 预览里的示例只用于审稿，真实首进必须为空库且达标线默认关闭。
        assertTrue(prefs.getAll().isEmpty())
    }

    @Test
    fun foodAddValidateEditDeleteCancelAndConfirmThroughRealUi() {
        setScreen()
        composeRule.onNodeWithTag("add_food_button").performClick()
        composeRule.onNodeWithText("新增食物").assertIsDisplayed()
        composeRule.onNodeWithTag("save_food_button").performScrollTo().performClick()
        composeRule.onNodeWithText("请填写食物名称").assertIsDisplayed()
        assertTrue(HealthStore.foodLibrary(ctx).isEmpty())

        composeRule.onNodeWithTag("food_name").performTextInput("全麦面包")
        composeRule.onNodeWithTag("food_carb").performTextInput("15")
        composeRule.onNodeWithTag("food_protein").performTextInput("4")
        composeRule.onNodeWithTag("food_fat").performTextInput("1.5")
        composeRule.onNodeWithTag("food_kcal").performTextInput("88")
        composeRule.onNodeWithTag("save_food_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val saved = HealthStore.foodLibrary(ctx).single()
        assertEquals("全麦面包", saved.name)
        assertEquals(15.0, saved.facts.carbG, 0.0)
        assertEquals(4.0, saved.facts.proteinG, 0.0)
        assertEquals(1.5, saved.facts.fatG, 0.0)
        assertEquals(88.0, saved.facts.kcal, 0.0)
        composeRule.onNodeWithText("全麦面包").assertIsDisplayed()

        composeRule.onNodeWithTag("food_item_${saved.id}").performClick()
        composeRule.onNodeWithText("编辑食物").assertIsDisplayed()
        composeRule.onNodeWithTag("food_carb").performTextReplacement("20")
        composeRule.onNodeWithTag("save_food_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val edited = HealthStore.foodLibrary(ctx).single()
        assertEquals(saved.id, edited.id)
        assertEquals(20.0, edited.facts.carbG, 0.0)
        assertEquals("全麦面包", edited.name)

        composeRule.onNodeWithTag("food_item_${saved.id}").performClick()
        composeRule.onNodeWithTag("delete_food_button").performScrollTo().performClick()
        composeRule.onNodeWithText("删除这个食物？").assertIsDisplayed()
        composeRule.onNodeWithTag("cancel_delete_food").performClick()
        composeRule.onNodeWithText("编辑食物").assertIsDisplayed()
        assertNotNull(HealthStore.foodLibrary(ctx).firstOrNull { it.id == saved.id })

        composeRule.onNodeWithTag("delete_food_button").performScrollTo().performClick()
        composeRule.onNodeWithTag("confirm_delete_food").performClick()
        composeRule.waitForIdle()
        assertTrue(HealthStore.foodLibrary(ctx).isEmpty())
        composeRule.onNodeWithText("还没有食物").assertIsDisplayed()
    }

    @Test
    fun supplementOptionalTargetValidationEditAndDeleteThroughRealUi() {
        setScreen()
        composeRule.onNodeWithTag("tab_supplements").performClick()
        composeRule.onNodeWithTag("add_supplement_button").performClick()
        composeRule.onNodeWithText("新增补剂").assertIsDisplayed()
        composeRule.onNodeWithTag("save_supplement_button").performScrollTo().performClick()
        composeRule.onNodeWithText("请填写补剂名称").assertIsDisplayed()

        composeRule.onNodeWithTag("supplement_name").performTextInput("甘氨酸镁")
        composeRule.onNodeWithTag("supplement_dosage").performTextInput("200")
        composeRule.onNodeWithTag("supplement_unit").performTextInput("mg")
        composeRule.onNodeWithTag("save_supplement_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val saved = HealthStore.supplementLibrary(ctx).single()
        assertEquals("甘氨酸镁", saved.name)
        assertEquals(200.0, saved.dosage, 0.0)
        assertEquals("mg", saved.unit)
        assertEquals(0.0, saved.targetAmount, 0.0)
        composeRule.onNodeWithText("甘氨酸镁").assertIsDisplayed()

        composeRule.onNodeWithTag("supplement_item_${saved.id}").performClick()
        composeRule.onNodeWithText("编辑补剂").assertIsDisplayed()
        composeRule.onNodeWithTag("supplement_dosage").performScrollTo().performTextReplacement("0")
        composeRule.onNodeWithTag("save_supplement_button").performScrollTo().performClick()
        composeRule.onNodeWithText("单次剂量须大于 0").assertExists()
        assertEquals(200.0, HealthStore.supplementLibrary(ctx).single().dosage, 0.0)

        composeRule.onNodeWithTag("supplement_dosage").performScrollTo().performTextReplacement("100")
        composeRule.onNodeWithTag("supplement_target").performScrollTo().performTextInput("50")
        composeRule.onNodeWithTag("save_supplement_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val edited = HealthStore.supplementLibrary(ctx).single()
        assertEquals(saved.id, edited.id)
        assertEquals(100.0, edited.dosage, 0.0)
        assertEquals(50.0, edited.targetAmount, 0.0)
        assertEquals("mg", edited.unit)

        composeRule.onNodeWithTag("supplement_item_${saved.id}").performClick()
        composeRule.onNodeWithTag("delete_supplement_button").performScrollTo().performClick()
        composeRule.onNodeWithText("删除这个补剂？").assertIsDisplayed()
        composeRule.onNodeWithTag("confirm_delete_supplement").performClick()
        composeRule.waitForIdle()
        assertTrue(HealthStore.supplementLibrary(ctx).isEmpty())
        composeRule.onNodeWithText("还没有补剂").assertIsDisplayed()
    }

    @Test
    fun targetsUiRejectsReversedBoundsThenPersistsManualEnabledValues() {
        setScreen()
        composeRule.onNodeWithTag("tab_targets").performClick()
        composeRule.onNodeWithTag("targets_enabled").assertIsOff()
        composeRule.onNodeWithTag("targets_enabled").performClick()
        composeRule.onNodeWithTag("targets_enabled").assertIsOn()
        composeRule.onNodeWithTag("target_kcal_min").performScrollTo().performTextInput("2300")
        composeRule.onNodeWithTag("target_kcal_max").performScrollTo().performTextInput("1800")
        composeRule.onNodeWithTag("save_targets_button").performClick()
        composeRule.onNodeWithText("热量下限不能高于上限").assertExists()
        assertEquals(DailyTargets(), HealthStore.dailyTargets(ctx))

        composeRule.onNodeWithTag("target_kcal_min").performScrollTo().performTextReplacement("1800")
        composeRule.onNodeWithTag("target_kcal_max").performScrollTo().performTextReplacement("2200")
        composeRule.onNodeWithTag("save_targets_button").performClick()
        composeRule.waitForIdle()
        val saved = HealthStore.dailyTargets(ctx)
        assertEquals(DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, enabled = true), saved)
        composeRule.onNodeWithText("已保存到本机").assertIsDisplayed()
    }

    @Test
    fun failedDiskWriteKeepsSheetOpenAndShowsHonestErrorWithoutChangingStore() {
        val failing = FailingWriteContext(ctx)
        setScreen(failing)
        composeRule.onNodeWithTag("add_food_button").performClick()
        composeRule.onNodeWithTag("food_name").performTextInput("全麦面包")
        composeRule.onNodeWithTag("food_carb").performTextInput("15")
        composeRule.onNodeWithTag("food_protein").performTextInput("4")
        composeRule.onNodeWithTag("food_fat").performTextInput("1.5")
        composeRule.onNodeWithTag("food_kcal").performTextInput("88")
        composeRule.onNodeWithTag("save_food_button").performScrollTo().performClick()
        composeRule.onNodeWithText("保存失败，本机数据未改动，请重试").assertExists()
        composeRule.onNodeWithText("新增食物").assertIsDisplayed()
        assertTrue(HealthStore.foodLibrary(ctx).isEmpty())
        assertNull(HealthStore.foodLibrary(ctx).firstOrNull())
    }

    @Test
    @Config(qualifiers = "w360dp-h480dp-normal")
    fun shortViewportKeepsSheetScrollableToSaveButton() {
        // 键盘弹出会压缩可用高度；用短视口模拟，验证不是只能看到表单却够不到保存。
        setScreen()
        composeRule.onNodeWithTag("add_food_button").performClick()
        composeRule.onNodeWithTag("food_name").performScrollTo().performTextInput("全麦面包")
        composeRule.onNodeWithTag("food_carb").performScrollTo().performTextInput("15")
        composeRule.onNodeWithTag("food_protein").performScrollTo().performTextInput("4")
        composeRule.onNodeWithTag("food_fat").performScrollTo().performTextInput("1.5")
        composeRule.onNodeWithTag("food_kcal").performScrollTo().performTextInput("88")
        composeRule.onNodeWithTag("save_food_button").performScrollTo().assertIsDisplayed().performClick()
        composeRule.waitForIdle()
        assertEquals("全麦面包", HealthStore.foodLibrary(ctx).single().name)
    }

    @Test
    fun modalUsesRealResizeSoftInputModeSoKeyboardCannotCoverTheActions() {
        // A375真机发现：仅 imePadding() 在默认 Dialog 窗口里收不到有效IME避让，Sogou弹出直接盖住保存。
        // 锁定原生 Dialog 窗口的可调整大小模式；decorFitsSystemWindows=false 由源码守卫/真机再验。
        setScreen()
        composeRule.onNodeWithTag("add_food_button").performClick()
        composeRule.waitForIdle()
        val window = ShadowDialog.getLatestDialog().window
        assertNotNull(window)
        assertEquals(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE,
            window!!.attributes.softInputMode and WindowManager.LayoutParams.SOFT_INPUT_MASK_ADJUST)
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase: Context = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences =
            FailingWritePreferences(realBase.getSharedPreferences(name, mode))
    }

    private class FailingWritePreferences(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor {
                    real.putString(key, value)
                    return this
                }
                override fun commit(): Boolean {
                    // 模拟真实失败：内存/磁盘先接受写入，但 commit 报告失败；生产代码必须自己恢复旧值。
                    real.commit()
                    return false
                }
            }
        }
    }
}
