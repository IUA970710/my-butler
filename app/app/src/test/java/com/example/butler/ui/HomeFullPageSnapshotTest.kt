package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.dp
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.data.LocalTask
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * 整页审稿预览：调用真实 HomeScreen + 固定数据，渲染出与实机同布局的整页 PNG。
 * 只用于审稿对比，不影响 CI verify 基线（CI 仍锁 HomeCardSnapshotTest）。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class HomeFullPageSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private fun demoTask(id: String, name: String, time: String) = LocalTask(
        id = id, name = name, time = time, enabled = true,
        repeatDays = emptyList(), category = "生活", advanceDays = 0
    )

    @Test
    fun homeFullPage_renderedFromRealCode() {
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
                        cloudTaskCount = 5,
                        dataUpdatedAt = "正在同步云端…",
                        loading = false,
                        latestNotice = null,
                        onOpenNotice = {},
                        onRefresh = {},
                        onOpenResults = {},
                        onOpenFinance = {},
                        onOpenCloudTasks = {},
                        onAdd = {},
                        onEdit = {},
                        onDelete = {},
                        onToggle = {},
                        updateInfo = null,
                        onOpenUpdate = {},
                        onCheckUpdate = {}
                    )
                }
            }
            }
        }
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/HomeFullPage.png")
    }

    /** A184 浅色验证：整页必须浅底 + 浅卡，绝不能出现深底白卡割裂。 */
    @Test
    fun homeFullPage_lightTheme() {
        composeRule.setContent {
            androidx.compose.runtime.CompositionLocalProvider(com.example.butler.LocalAppDark provides false) {
            MaterialTheme(colorScheme = LightColors) {
                Column(Modifier.background(MaterialTheme.colorScheme.background)) {
                    HomeScreen(
                        localTasks = listOf(
                            demoTask("1", "起床了", "07:00"),
                            demoTask("2", "不看电子屏", "22:00")
                        ),
                        cloudTaskCount = 5,
                        dataUpdatedAt = "2026-12-10 14:02",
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
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/HomeFullPage_light.png")
    }
}
