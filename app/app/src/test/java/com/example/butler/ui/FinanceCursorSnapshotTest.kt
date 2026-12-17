package com.example.butler.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.unit.dp
import com.example.butler.DarkColors
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A158：金额光标预览必须由真实 AmountInputRow 渲染（与实机同一份代码），
 * 不再用 HTML 手绘。Roborazzi 真 Skia，焦点请求后截取真实 BasicTextField 光标。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class FinanceCursorSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun amountCursor_renderedFromRealCode() {
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.padding(16.dp)) {
                    val focus = remember { FocusRequester() }
                    AmountInputRow(
                        field = TextFieldValue("228340.56", TextRange(9)),
                        negative = false,
                        focusRequester = focus,
                        keyboard = null,
                        onValueChange = {}
                    )
                    LaunchedEffect(Unit) { focus.requestFocus() }
                }
            }
        }
        composeRule.waitForIdle()
        composeRule.onRoot().captureRoboImage("../../docs/design/screenshots/FinanceCursor.png")
    }
}
