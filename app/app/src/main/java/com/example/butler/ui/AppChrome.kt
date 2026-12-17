package com.example.butler.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * 全 APP 二级页顶栏操作统一规格（A125，2026-12-08 用户拍板"整个 APP 一套风格一个操作逻辑"）。
 *
 * 事故根因：返回按钮在三个页面各写各的——
 *  - 财务页：FTxt("返回", 12sp, #2FB89A)，无点击内边距；
 *  - 结果页：Text("返回", 默认 16sp, cs.primary)，无点击内边距；
 *  - 更新页：Text("返回", labelLarge=14sp, cs.primary)，无点击内边距。
 * 真机截图对比字号/颜色全不一致，且三处热区都只有文字本身（远小于规范）。
 *
 * 全网核实的移动端手感规范（2026-12-08）：
 *  - Material Design 3 / Android 无障碍：最小触摸目标 48×48dp（约 9mm）；
 *  - Apple HIG：44×44pt；
 *  - WCAG 2.2 AA：24×24 CSS px，AAA：44×44 CSS px；
 *  - 视觉字可以小于热区（24dp 图标放 48dp 盒里），相邻热区间距 ≥8dp。
 * 故统一为：文字 16sp / Medium，触摸热区高度 48dp，色值按表面明暗走同一函数。
 *
 * A185 色值：冷银精密灰阶——深色表面 #CFD5D9（银灰强调）、浅色表面 #2E363B（墨灰），
 * 与全 APP C 版主题一致，不再残留青绿。财务页固定深色 isDarkSurface=true；
 * 结果页/更新页跟随 APP 内主题（LocalAppDark）。
 */
object AppChrome {
    const val ACTION_TEXT_SP = 18
    const val MIN_HIT_DP = 48

    // A185：冷银精密主题，返回/操作按钮用灰阶强调色（深底银灰 / 浅底墨灰），不再残留青绿。
    val DarkAction = Color(0xFFCFD5D9)
    val LightAction = Color(0xFF2E363B)

    @Composable
    fun actionColor(isDarkSurface: Boolean): Color =
        if (isDarkSurface || com.example.butler.LocalAppDark.current) DarkAction else LightAction
}

/** 全 APP 唯一的二级页返回按钮：字号、字重、颜色、热区全在工程里锁死。 */
@Composable
internal fun AppBackButton(
    onBack: () -> Unit,
    isDarkSurface: Boolean = false,
    modifier: Modifier = Modifier
) {
    Text(
        text = "‹ 返回",
        color = AppChrome.actionColor(isDarkSurface),
        fontSize = AppChrome.ACTION_TEXT_SP.sp,
        fontWeight = FontWeight.Medium,
        modifier = modifier
            .heightIn(min = AppChrome.MIN_HIT_DP.dp)
            .wrapContentSize(Alignment.CenterStart)
            .clickable(onClick = onBack)
            // A127 无障碍：补语义标签与键盘焦点（TalkBack 读「返回」，键盘可聚焦激活）。
            .semantics { contentDescription = "返回" }
            .focusable(true)
            .padding(horizontal = 4.dp)
    )
}

/** 顶栏右侧操作（检查更新 / ⋯ 编辑）与返回按钮同一套规格。 */
@Composable
internal fun AppHeaderAction(
    text: String,
    onClick: () -> Unit,
    isDarkSurface: Boolean = false,
    modifier: Modifier = Modifier
) {
    Text(
        text = text,
        color = AppChrome.actionColor(isDarkSurface),
        fontSize = AppChrome.ACTION_TEXT_SP.sp,
        fontWeight = FontWeight.Medium,
        modifier = modifier
            .heightIn(min = AppChrome.MIN_HIT_DP.dp)
            .wrapContentSize(Alignment.CenterEnd)
            .clickable(onClick = onClick)
            // A127 无障碍：语义标签用按钮自身文案（检查更新 / ⋯ 编辑），并支持键盘聚焦。
            .semantics { contentDescription = text }
            .focusable(true)
            .padding(horizontal = 4.dp)
    )
}
