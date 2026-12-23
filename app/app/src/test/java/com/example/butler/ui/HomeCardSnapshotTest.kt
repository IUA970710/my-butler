package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.DarkColors
import com.example.butler.data.CloudTask
import com.example.butler.data.LocalTask
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A152 截图测试：预览由真实 Compose 代码渲染，不再手绘 HTML。
 * 这些 PNG 与实机是同一份代码在 JVM+真 Skia(Roborazzi) 的渲染，
 * 交给用户看的预览就是它，物理上保证「预览==实机代码」。
 *
 * 输出路径基准是 app 模块目录（Gradle projectDir），故用 ../../ 回到仓库根 docs/design/screenshots/。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class HomeCardSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val shots = "../../docs/design/screenshots/"

    @Test
    fun cardEditDeleteActions_renderedFromRealCode() {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                    Text("编辑删除按钮 · 代码渲染", color = MaterialTheme.colorScheme.onBackground)
                    Spacer(Modifier.height(16.dp))
                    CardEditDeleteActions(onEdit = {}, onDelete = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}HomeCard_actions.png")
    }

    @Test
    fun workspaceStatsAndButtons_renderedFromRealCode() {
        // A153：直接调用真实 HomeScreen 组件，不再自拼布局——预览与实机同一份代码。
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                    WorkspaceStatCard(localCount = 10, cloudCountText = "5", onOpenCloudTasks = {})
                    Spacer(Modifier.height(12.dp))
                    WorkspacePrimaryButtons(onOpenResults = {}, onOpenFinance = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}HomeCard_workspace.png")
    }

    @Test
    fun fullLocalTaskCard_renderedFromRealCode() {
        val task = LocalTask(
            id = "demo", name = "借呗还一万元", time = "08:00",
            category = "居住", enabled = true, advanceDays = 3,
            repeatRule = "monthly_day", monthDay = 13, note = ""
        )
        // 固定"现在"到 2026-12-09，使"还有N天"快照确定性（不随真实日期漂移）。
        val fixedNow = java.util.Calendar.getInstance().apply {
            set(2026, 11, 9, 12, 0, 0)
        }
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(12.dp)) {
                    LocalTaskCard(task = task, onEdit = {}, onDelete = {}, onToggle = {}, now = fixedNow)
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}HomeCard_task.png")
    }

    @Test
    fun lunarTaskCard_singleLine_renderedFromRealCode() {
        // A322：农历生日任务卡「农历3月27日 · 每年」须单行不换行（真机截图反馈）。
        val task = LocalTask(
            id = "lunar-demo", name = "老爹生日", time = "09:00",
            repeatRule = "yearly", yearMonth = 3, monthDay = 27,
            calendarType = "lunar", category = "人情"
        )
        val fixedNow = java.util.Calendar.getInstance().apply {
            set(2026, 11, 23, 12, 0, 0)
        }
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(12.dp)) {
                    LocalTaskCard(task = task, onEdit = {}, onDelete = {}, onToggle = {}, now = fixedNow)
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}HomeCard_lunar.png")
    }

    @Test
    fun cloudTaskCard_renderedFromRealCode() {
        val task = CloudTask(
            id = "cloud-demo", name = "骑行+居家天气日报",
            enabled = true, cron = "0 8 * * *"
        )
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(12.dp)) {
                    CloudTaskCard(t = task, onEdit = {}, onDelete = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}HomeCard_cloud.png")
    }

    @Test
    fun cloudTaskEditScreen_renderedFromRealCode() {
        // A225：新建云端任务页真预览（深色），直接调用生产组件，保证预览==实机代码。
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background)) {
                    CloudTaskEditScreen(editing = null, onSave = {}, onCancel = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}CloudTaskEdit_dark.png")
    }

    @Test
    fun wheelTimePicker_renderedFromRealCode() {
        // A230：滚轮时间选择器真渲染（深色），内部验证用——确认时/分两列、
        // 选中行高对比、渐隐层次与实机代码一致（非交付预览）。
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                    WheelTimePicker(hour = 16, minute = 50, onTimeChange = { _, _ -> })
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}WheelTimePicker_dark.png")
    }

    @Test
    fun appStateView_renderedFromRealCode() {
        // A232：统一空/错误状态视图真渲染（深色），内部验证对比度/布局，非交付预览。
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                    AppStateView(
                        glyph = "◇", title = "云端暂无任务",
                        reason = "可在下方新增并上传，由云端定时执行",
                        actionText = "新增云端任务", onAction = {}
                    )
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}AppStateView_dark.png")
    }

    @Test
    fun forceRefreshCard_dark_renderedFromRealCode() {
        // A271：机票渠道降级「重抓报价」按钮真渲染（深色），与报告页共用同一个 ForceRefreshCard。
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(12.dp)) {
                    Text("机票监控 · 渠道降级", color = MaterialTheme.colorScheme.error,
                        fontSize = 13.sp)
                    Spacer(Modifier.height(10.dp))
                    ForceRefreshCard(refreshing = false, onClick = {})
                    Spacer(Modifier.height(8.dp))
                    ForceRefreshCard(refreshing = true, onClick = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}ForceRefreshCard_dark.png")
    }

    @Test
    fun forceRefreshCard_light_renderedFromRealCode() {
        composeRule.setContent {
            MaterialTheme(colorScheme = LightColorsProposal) {
                Column(Modifier.background(MaterialTheme.colorScheme.background).padding(12.dp)) {
                    Text("机票监控 · 渠道降级", color = MaterialTheme.colorScheme.error,
                        fontSize = 13.sp)
                    Spacer(Modifier.height(10.dp))
                    ForceRefreshCard(refreshing = false, onClick = {})
                    Spacer(Modifier.height(8.dp))
                    ForceRefreshCard(refreshing = true, onClick = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}ForceRefreshCard_light.png")
    }
}
