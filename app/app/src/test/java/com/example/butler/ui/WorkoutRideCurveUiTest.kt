package com.example.butler.ui

import android.content.Context
import androidx.activity.ComponentActivity
import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.text.AnnotatedString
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

/**
 * A378 P1 骑行逐点全量分页 + 速度摘要的 UI 接线行为测试。
 * 不依赖真实 FIT 文件：直接用 HealthStore.importDeviceCyclingLogChecked(ctx, log, samples)
 * 造出本机逐点状态（同一路径正是真实导入后 UI 读取的数据源）。
 * 断言：>120 条逐点能翻页到最后一页、速度摘要可见、缺失项显示未知而不是 0、边界诚实文案仍在。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class WorkoutRideCurveUiTest {
    @get:Rule val composeRule = createAndroidComposeRule<ComponentActivity>()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val day get() = HealthStore.dayKey(System.currentTimeMillis())

    @Before fun reset() { ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit() }

    private fun setScreen() {
        composeRule.setContent { CompositionLocalProvider(LocalAppDark provides true, LocalContext provides ctx, LocalActivityResultRegistryOwner provides composeRule.activity) { MaterialTheme(colorScheme = DarkColors) { WorkoutPlanScreen(onBack = {}) } } }
    }

    /** 取某个 testTag 节点自身的文本（不合并子节点），用于"不得出现 0"这类否定断言。 */
    private fun textOf(tag: String): String =
        composeRule.onAllNodesWithTag(tag, useUnmergedTree = true).fetchSemanticsNodes()
            .mapNotNull { node -> node.config[SemanticsProperties.Text] as? List<AnnotatedString> }
            .flatten()
            .joinToString("") { part -> part.text }

    @Test fun rideFileSamplesPaginateThroughAllPointsWithSpeedSummaryAndKeepUnknownsAsUnknown() {
        val ts = System.currentTimeMillis()
        val idA = "igpsport-fit-" + day + "-0123456789abcdef"
        val idB = "igpsport-fit-" + day + "-fedcba9876543210"
        // A：250 条逐点（>120 → 3 页）。偶数点有速度、奇数点速度缺失；距离/心率/踏频/功率齐全。
        val samplesA = (0 until 250).map { i ->
            FitCyclingImporter.RideSample(
                offsetSec = i * 60L,
                distanceKm = i * 0.25,
                heartRateBpm = 120 + (i % 30),
                cadenceRpm = 80,
                powerW = 200,
                speedKmh = if (i % 2 == 0) 20.0 + (i % 10) else null
            )
        }
        val logA = WorkoutLog(idA, ts, WorkoutType.CYCLING, 0, 0, null, 260.0, 62.25, 500.0, "IGPSPORT_FIT")
        assertEquals("A 导入应写入本机账本", HealthWriteResult.OK, HealthStore.importDeviceCyclingLogChecked(ctx, logA, samplesA))
        assertEquals("本机应真实落库 250 条逐点", 250, HealthStore.rideSamples(ctx, idA).size)
        // B：3 条逐点全部字段缺失（无速度/距离/心率/踏频/功率），用于验证"未知"而不是 0。
        val samplesB = (0 until 3).map { i -> FitCyclingImporter.RideSample(i * 60L, null, null, null, null, null) }
        val logB = WorkoutLog(idB, ts, WorkoutType.CYCLING, 0, 0, null, 10.0, null, null, "IGPSPORT_FIT")
        assertEquals("B 导入应写入本机账本", HealthWriteResult.OK, HealthStore.importDeviceCyclingLogChecked(ctx, logB, samplesB))
        setScreen()
        composeRule.waitForIdle()

        // —— 摘要（未展开即可见）：总点数/距离/平均速度/最大速度/有速度点数/心率/功率/踏频 ——
        val sumA = textOf("workout_file_samples_summary_" + idA)
        assertTrue("摘要缺总点数：" + sumA, sumA.contains("总点数 250"))
        assertTrue("摘要缺距离：" + sumA, sumA.contains("距离 62.25 km"))
        assertTrue("摘要缺最大速度：" + sumA, sumA.contains("最大速度 28 km/h"))
        assertTrue("摘要缺有速度值的点数：" + sumA, sumA.contains("有速度值的点数 125 / 250"))
        assertTrue("摘要缺平均速度：" + sumA, sumA.contains("平均速度 "))
        assertFalse("平均速度不得显示 0：" + sumA, sumA.contains("平均速度 0"))
        assertTrue("摘要缺心率：" + sumA, sumA.contains("心率 "))
        assertTrue("摘要缺功率：" + sumA, sumA.contains("功率 "))
        assertTrue("摘要缺踏频：" + sumA, sumA.contains("踏频 "))

        // —— 展开后分页浏览全量逐点 ——
        composeRule.onNodeWithTag("workout_file_samples_toggle_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).performScrollTo().assertTextContains("共 250 条 · 第 1/3 页", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_0", useUnmergedTree = true).assertTextContains("偏移 0 秒", substring = true).assertTextContains("速度 20 km/h", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_1", useUnmergedTree = true).assertTextContains("速度 未知", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_119", useUnmergedTree = true).assertExists()
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_120", useUnmergedTree = true).assertDoesNotExist()
        // 下一页 → 第 2/3 页 → 第 3/3 页（末页再点仍夹在最后一页）
        composeRule.onNodeWithTag("workout_file_samples_page_next_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).assertTextContains("共 250 条 · 第 2/3 页", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_page_next_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).assertTextContains("共 250 条 · 第 3/3 页", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_page_next_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).assertTextContains("共 250 条 · 第 3/3 页", substring = true)
        // 末页 10 条（偏移 14400..14940 秒）
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_9", useUnmergedTree = true).assertTextContains("偏移 14940 秒", substring = true).assertTextContains("速度 未知", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_row_" + idA + "_10", useUnmergedTree = true).assertDoesNotExist()
        // 上一页翻回首页；首页再点上一页仍夹在第一页
        composeRule.onNodeWithTag("workout_file_samples_page_prev_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).assertTextContains("共 250 条 · 第 2/3 页", substring = true)
        composeRule.onNodeWithTag("workout_file_samples_page_prev_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_prev_" + idA).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idA, useUnmergedTree = true).assertTextContains("共 250 条 · 第 1/3 页", substring = true)

        // —— 另一条全缺失记录：摘要与逐点都必须显示"未知"，绝不显示 0 ——
        val sumB = textOf("workout_file_samples_summary_" + idB)
        assertTrue("B 摘要缺总点数：" + sumB, sumB.contains("总点数 3"))
        assertTrue("B 距离应未知：" + sumB, sumB.contains("距离 未知"))
        assertTrue("B 平均速度应未知：" + sumB, sumB.contains("平均速度 未知"))
        assertTrue("B 最大速度应未知：" + sumB, sumB.contains("最大速度 未知"))
        assertTrue("B 有速度点数应为 0/3：" + sumB, sumB.contains("有速度值的点数 0 / 3"))
        assertTrue("B 心率应未知：" + sumB, sumB.contains("心率 未知"))
        assertTrue("B 功率应未知：" + sumB, sumB.contains("功率 未知"))
        assertTrue("B 踏频应未知：" + sumB, sumB.contains("踏频 未知"))
        assertFalse("B 距离不得显示 0：" + sumB, sumB.contains("距离 0"))
        assertFalse("B 平均速度不得显示 0：" + sumB, sumB.contains("平均速度 0"))
        assertFalse("B 最大速度不得显示 0：" + sumB, sumB.contains("最大速度 0"))
        assertFalse("B 心率不得显示 0：" + sumB, sumB.contains("心率 0"))
        assertFalse("B 功率不得显示 0：" + sumB, sumB.contains("功率 0"))
        assertFalse("B 踏频不得显示 0：" + sumB, sumB.contains("踏频 0"))
        composeRule.onNodeWithTag("workout_file_samples_toggle_" + idB).performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithTag("workout_file_samples_page_info_" + idB, useUnmergedTree = true).assertTextContains("共 3 条 · 第 1/1 页", substring = true)
        val rowB = textOf("workout_file_samples_row_" + idB + "_0")
        assertTrue("B 逐点距离应未知：" + rowB, rowB.contains("距离 未知"))
        assertTrue("B 逐点速度应未知：" + rowB, rowB.contains("速度 未知"))
        assertTrue("B 逐点心率应未知：" + rowB, rowB.contains("心率 未知"))
        assertTrue("B 逐点踏频应未知：" + rowB, rowB.contains("踏频 未知"))
        assertTrue("B 逐点功率应未知：" + rowB, rowB.contains("功率 未知"))
        assertFalse("B 逐点速度不得显示 0：" + rowB, rowB.contains("速度 0"))

        // —— 诚实文案与边界说明仍在 ——
        val boundaryA = textOf("workout_file_boundary_" + idA)
        assertTrue("缺只存本机逐点字段说明：" + boundaryA, boundaryA.contains("只存本机逐点时间/距离/心率/踏频/功率/速度"))
        assertTrue("缺GPS边界：" + boundaryA, boundaryA.contains("不读不存GPS经纬度或设备名"))
        assertTrue("缺移除不删原文件说明：" + boundaryA, boundaryA.contains("移除本机记录不会删除原FIT文件"))
        val speedNote = textOf("workout_file_samples_speed_note_" + idA)
        assertTrue("速度须说明来自设备上报：" + speedNote, speedNote.contains("设备上报"))
        assertTrue("速度须说明不是实测生理指标：" + speedNote, speedNote.contains("不是实测生理指标"))
        val note = textOf("workout_file_samples_note_" + idA)
        assertTrue("摘要 note 未展示：" + note, note.contains("设备"))
        composeRule.onNodeWithTag("workout_fit_import").assertTextContains("只读汇总+逐点，不自动同步", substring = true)
        composeRule.onNodeWithText("App自动采集尚未开放", substring = true).assertExists()
    }
}