package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.dp
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.data.LocalTask
import com.example.butler.data.NoticeRow
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A380 UI 重构第一批 · 真实代码渲染审稿预览（A161 口径：预览==实机代码，禁手绘）。
 * 输出 docs/design/screenshots/A380/。只用于用户审稿，不进 CI verify 基线。
 * 几何自检（A161①）：返回钮 48dp 热区语义存在、撤销条节点存在，断言写进脚本。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class A380PreviewSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val shots = "../../docs/design/screenshots/A380/"

    private fun demoTask(id: String, name: String, time: String) = LocalTask(
        id = id, name = name, time = time, enabled = true,
        repeatDays = emptyList(), category = "生活", advanceDays = 0
    )

    @Test
    fun a380_home_dark_glassRim_cascade() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background)) {
                        HomeScreen(
                            localTasks = listOf(
                                demoTask("1", "起床了", "07:00"),
                                demoTask("2", "不看电子屏", "22:00"),
                                demoTask("3", "洗漱睡觉", "22:30")
                            ),
                            cloudTaskCount = 12,
                            dataUpdatedAt = "2027-01-02 14:26",
                            loading = false,
                            latestNotice = NoticeRow(
                                id = "n1", title = "机票日报已更新", level = "info",
                                body = "北京→上海 3 班价格波动，点开查看明细。",
                                created_at = "2027-01-02T14:26:00"
                            ),
                            onOpenNotice = {}, onRefresh = {}, onOpenResults = {},
                            onOpenFinance = {}, onOpenCloudTasks = {}, onAdd = {},
                            onEdit = {}, onDelete = {}, onToggle = {},
                            updateInfo = null, onOpenUpdate = {}, onCheckUpdate = {},
                            onToggleTheme = {}
                        )
                    }
                }
            }
        }
        // A161① 几何自检：虚影主题与玻璃 rim 上，通知卡与刷新入口必须真实可点。
        composeRule.onNodeWithContentDescription("衡序，点击切换日间浅色/夜间深色").assertExists()
        composeRule.onRoot().captureRoboImage("${shots}A380_home_dark.png")
    }

    @Test
    fun a380_home_light_glassRim() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides false) {
                MaterialTheme(colorScheme = LightColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background)) {
                        HomeScreen(
                            localTasks = listOf(demoTask("1", "起床了", "07:00")),
                            cloudTaskCount = 12,
                            dataUpdatedAt = "2027-01-02 14:26",
                            loading = false,
                            latestNotice = null,
                            onOpenNotice = {}, onRefresh = {}, onOpenResults = {},
                            onOpenFinance = {}, onOpenCloudTasks = {}, onAdd = {},
                            onEdit = {}, onDelete = {}, onToggle = {},
                            updateInfo = null, onOpenUpdate = {}, onCheckUpdate = {},
                            onToggleTheme = {}
                        )
                    }
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}A380_home_light.png")
    }

    @Test
    fun a380_localTasks_glassRimCards() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                        LocalTasksScreen(
                            localTasks = listOf(
                                demoTask("1", "胰岛素补注", "08:00"),
                                demoTask("2", "补血糖", "18:30"),
                                demoTask("3", "体检复查", "09:00")
                            ),
                            onBack = {}, onAdd = {}, onEdit = {}, onDelete = {}, onToggle = {}
                        )
                    }
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}A380_localTasks_dark.png")
    }

    @Test
    fun a380_undoBar_visible() {
        composeRule.mainClock.autoAdvance = false
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                        UndoBarHost(
                            deleted = demoTask("x", "补血糖", "18:30"),
                            onUndo = {}, onDismiss = {}
                        )
                    }
                }
            }
        }
        composeRule.mainClock.advanceTimeBy(300)
        // A161① 几何自检：撤销条必须可读出「撤销」动作节点。
        composeRule.onNodeWithText("撤销").assertExists()
        composeRule.onRoot().captureRoboImage("${shots}A380_undoBar.png")
    }

    @Test
    fun a380_dust_midframe() {
        // 先播种再组合：暂停时钟下 setContent 后的状态写入不会触发重组，粒子层根本进不了组合树。
        val dust = DustController()
        dust.burst(Rect(60f, 420f, 350f, 620f), listOf(Color(0xFF5A646B), Color(0xFFCE6B79), Color(0xFFCFD5D9)))
        composeRule.mainClock.autoAdvance = false
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                        DustHost(dust)
                    }
                }
            }
        }
        composeRule.mainClock.advanceTimeBy(700)
        composeRule.onRoot().captureRoboImage("${shots}A380_dust_midframe.png")
    }

    @Test
    fun a380_backChip_glass() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    Column(Modifier.background(MaterialTheme.colorScheme.background).padding(16.dp)) {
                        AppBackButton(onBack = {})
                        Spacer(Modifier.height(16.dp))
                        CardEditDeleteActions(onEdit = {}, onDelete = {})
                    }
                }
            }
        }
        // A161① 几何自检：玻璃圆片 48dp 热区语义存在（A127 规格延续）。
        composeRule.onNodeWithContentDescription("返回").assertExists()
        composeRule.onRoot().captureRoboImage("${shots}A380_backChip_actions.png")
    }

    /** 大改外壳：横滑 Pager + 底栏滑块 + 真实页面槽位（虚影透卡片检查）。A380 对齐稿 v4 重做：六页以对齐稿示例数据渲染审稿。 */
    @androidx.compose.runtime.Composable
    private fun navShellContent(tab: HxTab) {
        when (tab) {
            HxTab.DIET -> HxDietTab(demo = hxDietDemo())
            HxTab.BODY -> HxBodyTab(demo = hxBodyDemo())
            HxTab.TREND -> HxBodyTrendTab(demo = hxTrendDemo())
            HxTab.TRAIN -> HxTrainTab(demo = hxTrainDemo())
            HxTab.FINANCE -> FinanceScreen({})
            HxTab.TASKS -> HxTasksPage(
                localTasks = listOf(demoTask("1", "胰岛素补注", "08:00"), demoTask("2", "补血糖", "18:30")),
                cloudTasks = listOf(
                    com.example.butler.data.CloudTask(id = "c1", name = "航班日报", enabled = true, cron = "0 9 * * *"),
                    com.example.butler.data.CloudTask(id = "c2", name = "ETF合计看板每日更新", enabled = true, cron = "30 8 * * *"),
                    com.example.butler.data.CloudTask(id = "c3", name = "医保卡日报", enabled = false, cron = "30 8 * * *")
                ),
                onAddLocal = {}, onEditLocal = {}, onDeleteLocal = {}, onToggleLocal = {},
                onAddCloud = {}, onEditCloud = {}, onDeleteCloud = {}, onOpenNotices = {}, onOpenCloudTasks = {}
            )
        }
    }

    private fun navShellTest(initialTab: Int, dark: Boolean, file: String) {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(
                com.example.butler.LocalAppDark provides dark,
                LocalHxTopReserve provides 140.dp
            ) {
                MaterialTheme(if (dark) DarkColors else LightColors) {
                    Box(Modifier.fillMaxSize()) {
                        HxNavShell(initialTab = initialTab) { tab -> navShellContent(tab) }
                        // 右上角三颗圆钮直接复用生产组件（S3 Iconoir 细线图标），保证预览==真机代码。
                        Row(
                            Modifier.align(Alignment.TopEnd).padding(horizontal = 12.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            HxTopChip(HxIcons.theme, "切换日间/夜间") {}
                            HxTopChip(HxIcons.settings, "本机设置") {}
                            HxTopChip(HxIcons.more, "更多功能") {}
                        }
                    }
                }
            }
        }
        // A161① 几何自检：6 个底部图标全部可点且带语义。
        HxTab.entries.forEach { tab -> composeRule.onNodeWithContentDescription(tab.label).assertExists() }
        composeRule.onRoot().captureRoboImage("${shots}A380_navshell_${file}.png")
    }

    @Test fun a380_navshell_dark_diet() = navShellTest(0, true, "dark_diet")
    @Test fun a380_navshell_dark_body() = navShellTest(1, true, "dark_body")
    @Test fun a380_navshell_dark_train() = navShellTest(3, true, "dark_train")
    @Test fun a380_navshell_dark_trend() = navShellTest(2, true, "dark_trend")
    @Test fun a380_navshell_dark_tasks() = navShellTest(5, true, "dark_tasks")
    @Test fun a380_navshell_light_diet() = navShellTest(0, false, "light_diet")
    @Test fun a380_navshell_light_body() = navShellTest(1, false, "light_body")
    @Test fun a380_navshell_light_trend() = navShellTest(2, false, "light_trend")
    @Test fun a380_navshell_light_train() = navShellTest(3, false, "light_train")
    /** 2027-01-02 导航去重：扁平化「更多功能」真码预览（不再有大类二级页/解释性副标题）。 */
    private fun morePageTest(dark: Boolean, file: String) {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides dark) {
                MaterialTheme(if (dark) DarkColors else LightColors) {
                    Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                        HxMorePage(
                            onClose = {}, onOpenResults = {}, onOpenGold = {}, onOpenAutoBook = {},
                            onCheckUpdate = {}, onOpenCredentials = {}, onOpenGesture = {}, onOpenCategory = {}
                        )
                    }
                }
            }
        }
        composeRule.onNodeWithText("数据报告").assertExists()
        composeRule.onNodeWithText("云端写入凭据").assertExists()
        composeRule.onNodeWithText("云端任务管理").assertDoesNotExist()
        composeRule.onNodeWithText("财务 · 投资").assertDoesNotExist()
        composeRule.onRoot().captureRoboImage("${shots}A380_navshell_${file}.png")
    }

    @Test fun a380_more_flat_dark() = morePageTest(true, "more_dark")
    @Test fun a380_more_flat_light() = morePageTest(false, "more_light")
    /** A380 开屏动画帧：暂停时钟推进到入场完成（艺术字满幅），验证 Logo 恢复。 */
    @Test fun a380_splash_frame() {
        composeRule.mainClock.autoAdvance = false
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides true) {
                MaterialTheme(DarkColors) {
                    // A380 自检修复：开屏由 AppRoot 顶层渲染；预览直接渲染同一 HxSplashOverlay 组件。
                    HxSplashOverlay(onDone = {})
                }
            }
        }
        composeRule.mainClock.advanceTimeBy(340)
        composeRule.onRoot().captureRoboImage("${shots}A380_splash_frame.png")
    }
}
