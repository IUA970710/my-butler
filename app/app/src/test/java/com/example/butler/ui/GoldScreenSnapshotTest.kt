package com.example.butler.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.LocalAppDark
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A211 真预览：直接渲染生产 GoldScreen（走本地种子 K 线，无网络依赖），
 * 锁死「操作提示 / 来源免责 / 自检诊断」三段无效信息不再前端展示，
 * 图表 weight(1f) 自动占满腾出的空间。深浅两套与真机同源。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class GoldScreenSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val shots = "../../docs/design/screenshots/"
    private val deliver = "../../../../../../../2026-12-01-23-31-34/真预览_代码渲染/审稿_黄金无效信息清理_20261211/"

    private fun render(dark: Boolean, file: String) {
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides dark) {
                MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                    GoldScreen(onBack = {})
                }
            }
        }
        composeRule.onRoot().captureRoboImage(shots + file)
    }

    @Test
    fun goldScreenDark_renderedFromRealCode() = render(true, "GoldScreen_dark.png")

    @Test
    fun goldScreenLight_renderedFromRealCode() = render(false, "GoldScreen_light.png")
}
