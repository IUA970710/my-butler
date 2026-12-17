package com.example.butler

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

/**
 * A183（2026-12-10 用户拍板「按 C 出包」）：全 APP 换为「冷银精密」灰阶主题。
 * 设计语言与桌面图标/衡序艺术字统一——主体深灰/浅灰，红宝石只做点缀。
 * 日间=浅色（F2F4F5 底），夜间=深色（101215 底），APP 内点击衡序艺术字切换，不跟随系统。
 *
 * ColorScheme 槽位语义（关键：让所有 cs.primary/surface 自然随主题切换，逐组件零硬编码）：
 *   primary       = 按钮/CTA 银灰填充（深 AFB7BD / 浅 2E363B）
 *   secondary     = 强调文字/图标（深 CFD5D9 / 浅 2E363B）
 *   background    = 页面底（深 101215 / 浅 F2F4F5）
 *   surface       = 卡片（深 181C1F / 浅 FFFFFF）
 *   surfaceVariant= 次级块（深 202529 / 浅 E7EBED）
 *   onSurface     = 主文字（深 E4E8EA / 浅 171D21）
 *   onSurfaceVariant = 次文字（深 969FA5 / 浅 616A70）
 */
internal val LightColors = lightColorScheme(
    primary = Color(0xFF2E363B),
    onPrimary = Color(0xFFFFFFFF),
    secondary = Color(0xFF2E363B),
    primaryContainer = Color(0xFFE3E8EA),
    onPrimaryContainer = Color(0xFF171D21),
    background = Color(0xFFF2F4F5),
    onBackground = Color(0xFF171D21),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF171D21),
    surfaceVariant = Color(0xFFE7EBED),
    onSurfaceVariant = Color(0xFF616A70),
    error = Color(0xFFC0554A)
)

internal val DarkColors = darkColorScheme(
    primary = Color(0xFFAFB7BD),
    onPrimary = Color(0xFF121619),
    secondary = Color(0xFFCFD5D9),
    primaryContainer = Color(0xFF272D32),
    onPrimaryContainer = Color(0xFFD9DEE1),
    background = Color(0xFF101215),
    onBackground = Color(0xFFE4E8EA),
    surface = Color(0xFF181C1F),
    onSurface = Color(0xFFE4E8EA),
    surfaceVariant = Color(0xFF202529),
    onSurfaceVariant = Color(0xFF969FA5),
    error = Color(0xFFE07A6A)
)

/** A183：主题模式持久化（APP 内切换，不跟随系统）。空=首次按系统定一次默认值。 */
internal object AppThemeMode {
    const val MODE_DARK = "dark"
    const val MODE_LIGHT = "light"
}

/**
 * A183：APP 内当前深浅状态。MainActivity 从 Preferences 读初值后提供，
 * 点衡序艺术字切换时写回 Preferences。二级页（财务/报告）用CompositionLocal
 * 读它，不再各自 isSystemInDarkTheme()——保证全 APP 一套主题。
 */
// 默认=true：与 DarkColors 快照基线一致；生产环境恒由 MainActivity 按偏好覆盖。
internal val LocalAppDark = compositionLocalOf { true }

/**
 * A184：系统栏底色/图标明暗跟随 APP 内主题，不再跟随系统。
 * 否则切到日间浅色后状态栏仍是系统深色，页面底与状态栏割裂（用户实测反馈）。
 */
@Composable
internal fun SyncSystemBars(dark: Boolean) {
    val activity = LocalContext.current as? android.app.Activity
    LaunchedEffect(dark) {
        val w = activity?.window ?: return@LaunchedEffect
        val argb = (if (dark) 0xFF101215 else 0xFFF2F4F5).toInt()
        w.statusBarColor = argb
        w.navigationBarColor = argb
        androidx.core.view.WindowCompat.getInsetsController(w, w.decorView)
            .isAppearanceLightStatusBars = !dark
    }
}

/** 从通知栏点进来的那条推送内容，用于打开 APP 后直接弹详情。 */
internal data class IncomingNotice(
    val title: String, val body: String, val createdAt: String, val target: String = ""
)

/** 通知点击/冷启动未读的详情弹层，从 MainActivity 拆出。 */
@Composable
internal fun NoticeDetailDialog(detail: IncomingNotice, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(detail.title, fontWeight = FontWeight.SemiBold) },
        text = {
            Column {
                if (detail.createdAt.isNotBlank()) {
                    Text(detail.createdAt, style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Text(detail.body, modifier = Modifier.padding(top = 8.dp),
                    color = MaterialTheme.colorScheme.onSurface)
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text(if (detail.target.isNotBlank()) "查看报告" else "知道了")
            }
        }
    )
}
