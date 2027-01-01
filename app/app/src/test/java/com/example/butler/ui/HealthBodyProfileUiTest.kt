package com.example.butler.ui

import android.content.Context
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.SemanticsProperties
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

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class HealthBodyProfileUiTest {
    @get:Rule val composeRule = createComposeRule()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()

    @Before
    fun reset() { ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit() }

    private fun setScreen() {
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides true, LocalContext provides ctx) {
                MaterialTheme(colorScheme = DarkColors) { HealthBodyScreen(onBack = {}) }
            }
        }
    }

    /** 取该 testTag 节点上的真实显示文本；不做任何默认值兜底。 */
    private fun text(tag: String): String =
        composeRule.onNodeWithTag(tag).fetchSemanticsNode().config[SemanticsProperties.Text]
            .joinToString("") { it.text }

    private fun replace(tag: String, value: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performTextClearance()
        composeRule.onNodeWithTag(tag).performTextInput(value)
        composeRule.waitForIdle()
    }

    private fun click(tag: String) {
        composeRule.onNodeWithTag(tag).performScrollTo().performClick()
        composeRule.waitForIdle()
    }

    @Test
    fun bodyProfileSexActivityAndBodyFatTrendStayUnknownWhenMissingAndSaveRealValues() {
        // 档案里先给出身高/体重/出生日期，但故意不给性别、不给体脂率。
        HealthStore.saveBodyProfile(ctx, BodyProfile(
            heightCm = 175.0, weightKg = 70.0,
            updatedAt = System.currentTimeMillis(), birthDate = "1995-06-15",
            sex = null, activityLevel = null))
        setScreen()

        // 1) 没设性别且没有体脂率 → 基础代谢与每日消耗都保持「未知」，绝不按 0 显示。
        assertEquals("未知", text("body_bmr_value"))
        assertTrue("基础代谢必须显示未知而不是 0，实际=" + text("body_bmr_value"),
            !text("body_bmr_value").contains("0"))
        assertEquals("未知", text("body_tdee_value"))
        assertTrue(text("body_bmr_reason").contains("性别与体脂率"))
        assertTrue(text("body_bmr_reason").contains("不按 0 计算"))
        assertTrue("未设置时活动水平应说明保持未设置", text("body_activity_hint").contains("未设置"))
        assertTrue(text("body_profile_summary").contains("性别 未设置"))

        // 2) 选性别 + 活动水平并保存 → 读回本机档案一致；估算随之从「未知」变成有值。
        click("body_sex_female")
        click("body_activity_light")
        click("body_profile_save")
        val saved = HealthStore.bodyProfile(ctx)
        assertEquals("女", saved.sex)
        assertEquals("轻度活动", saved.activityLevel)
        assertNull("年龄不缓存", saved.age)
        assertEquals(175.0, saved.heightCm!!, 0.001)
        assertEquals(70.0, saved.weightKg!!, 0.001)
        assertTrue(text("body_profile_summary").contains("性别 女"))
        assertTrue(text("body_profile_summary").contains("轻度活动"))
        assertTrue("设了性别后基础代谢应有数值：" + text("body_bmr_value"), text("body_bmr_value").contains("kcal"))
        assertTrue(text("body_tdee_value").contains("kcal"))

        // 3) 录入一条体脂/体重样本 → 本机存储与趋势卡都显示真实值。
        replace("body_sample_date", "2026-03-15")
        replace("body_sample_fat", "22.5")
        replace("body_sample_weight", "69.8")
        click("body_sample_save")
        val samples = HealthStore.bodyFatSamples(ctx)
        assertEquals(1, samples.size)
        assertEquals("2026-03-15", samples[0].date)
        assertEquals(22.5, samples[0].bodyFatPct!!, 0.001)
        assertEquals(69.8, samples[0].weightKg!!, 0.001)
        assertTrue(text("body_sample_note").contains("已记录"))
        assertTrue("最新体脂应显示真实值：" + text("body_trend_latest_fat"), text("body_trend_latest_fat").contains("22.5"))
        assertTrue("最新体重应显示真实值：" + text("body_trend_latest_weight"), text("body_trend_latest_weight").contains("69.8"))
        // 只有一条样本时变化量与方向仍是「未知」，不补 0、不假装有趋势。
        assertEquals("未知", text("body_trend_fat_change"))
        assertEquals("未知", text("body_trend_weight_change"))
        assertEquals("未知", text("body_trend_direction"))

        // 4) 越界体脂率 → 按规则给中文原因，绝不写库、绝不覆盖已有样本。
        replace("body_sample_fat", "99")
        click("body_sample_save")
        assertTrue("应提示体脂率越界原因：" + text("body_sample_error"),
            text("body_sample_error").contains("体脂率") && text("body_sample_error").contains("60.0"))
        val after = HealthStore.bodyFatSamples(ctx)
        assertEquals("非法输入不得写库", 1, after.size)
        assertEquals(22.5, after[0].bodyFatPct!!, 0.001)
        assertTrue(text("body_trend_latest_fat").contains("22.5"))
    }

    @Test
    fun bodyFatSampleCanBeDeletedAndNothingElseIsTouched() {
        HealthStore.saveBodyProfile(ctx, BodyProfile(heightCm = 175.0, weightKg = 70.0,
            updatedAt = System.currentTimeMillis(), birthDate = "1995-06-15"))
        assertEquals(HealthWriteResult.OK,
            HealthStore.saveBodyFatSampleChecked(ctx, BodyFatSample("2026-03-15", 22.5, 69.8)))
        setScreen()
        click("body_sample_delete_2026-03-15")
        assertTrue("删除后本机样本应为空", HealthStore.bodyFatSamples(ctx).isEmpty())
        assertEquals("档案不该被样本删除影响", 70.0, HealthStore.bodyProfile(ctx).weightKg!!, 0.001)
        assertEquals("未知", text("body_trend_latest_fat"))
    }
}