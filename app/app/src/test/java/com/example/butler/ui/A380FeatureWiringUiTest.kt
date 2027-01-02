package com.example.butler.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.butler.DarkColors
import com.example.butler.LocalAppDark
import com.example.butler.data.CloudTask
import com.example.butler.data.LocalTask
import com.example.butler.data.NoticeRow
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** A380 自检：新外壳任务页的真实 Compose 点按回环（最新提醒/刷新/云端卡/动态/管理/删除即时回传）。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class A380FeatureWiringUiTest {
    @get:Rule
    val composeRule = createComposeRule()

    private fun task(id: String, name: String) = LocalTask(
        id = id, name = name, time = "08:00", enabled = true,
        repeatDays = emptyList(), category = "生活", advanceDays = 0
    )

    private val cloudTask = CloudTask(id = "c1", name = "云端早报", enabled = true, cron = "0 7 * * *")

    private val notice = NoticeRow(
        id = "n1", title = "机票日报已更新", body = "北京→上海 3 班价格波动", level = "info",
        created_at = "2027-01-02T14:26:00", task_id = "flight"
    )

    @Test
    fun tasksPageRestoresNoticeRefreshAndCloudEntryPoints() {
        var noticesOpened = 0
        var openedNotice: NoticeRow? = null
        var refreshed = 0
        var feedOpened = 0
        var cloudManageOpened = 0
        var editedCloud: CloudTask? = null
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    HxTasksPage(
                        localTasks = emptyList(),
                        cloudTasks = listOf(cloudTask),
                        onAddLocal = {}, onEditLocal = {}, onDeleteLocal = {}, onToggleLocal = {},
                        onAddCloud = {}, onEditCloud = { editedCloud = it }, onDeleteCloud = {},
                        onOpenNotices = { feedOpened++ },
                        onOpenCloudTasks = { cloudManageOpened++ },
                        latestNotice = notice,
                        onOpenNotice = { noticesOpened++; openedNotice = it },
                        dataUpdatedAt = "数据截至 2027-01-02 14:26",
                        loading = false,
                        cloudReadError = "网络超时",
                        onRefresh = { refreshed++ }
                    )
                }
            }
        }
        composeRule.onNodeWithText("最新提醒").assertIsDisplayed()
        composeRule.onNodeWithText("数据截至 2027-01-02 14:26", substring = true).assertIsDisplayed()
        composeRule.onNodeWithText("云端读取提示：网络超时").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("查看详情 ›").performScrollTo().performClick()
        assertEquals(1, noticesOpened)
        assertNotNull(openedNotice)
        composeRule.onNodeWithText("↻ 刷新").performClick()
        assertEquals(1, refreshed)
        composeRule.onNodeWithText("执行动态 ›").performClick()
        assertEquals(1, feedOpened)
        composeRule.onNodeWithText("管理 ›").performClick()
        assertEquals(1, cloudManageOpened)
        composeRule.onNodeWithText("云端早报").performClick()
        assertEquals("c1", editedCloud?.id)
    }

    @Test
    fun localTaskDeleteCommitsImmediatelyOnClickWithoutWaitingForDustDelay() {
        var deleted: String? = null
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides true) {
                MaterialTheme(colorScheme = DarkColors) {
                    HxTasksPage(
                        localTasks = listOf(task("t1", "补血糖")),
                        cloudTasks = emptyList(),
                        onAddLocal = {}, onEditLocal = {}, onDeleteLocal = { deleted = it.id }, onToggleLocal = {},
                        onAddCloud = {}, onEditCloud = {}, onDeleteCloud = {},
                        dataUpdatedAt = "数据截至 2027-01-02 14:26", loading = false
                    )
                }
            }
        }
        composeRule.mainClock.autoAdvance = false
        composeRule.onNodeWithText("删除").performClick()
        assertEquals("t1", deleted)
    }
}
