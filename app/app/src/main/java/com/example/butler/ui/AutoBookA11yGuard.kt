package com.example.butler.ui

import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import com.example.butler.autobook.AutoBookService
import com.example.butler.autobook.AutoBookStore

/** 一键跳转系统无障碍设置页（第三方 App 无法自行写回激活列表）。 */
fun accessibilitySettingsIntent(): Intent = Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)

/**
 * 无障碍服务被系统剥离时的前台醒目提示（A200）。
 * 读 Settings.Secure 真实状态，不依赖设置页 UI；仅当 App 内自动记账开关开启时提醒。
 */
@Composable
fun AutoBookA11yGuard(ctx: Context, ready: Boolean, tick: Int, onOpenSettings: () -> Unit) {
    if (!ready || !AutoBookStore.isEnabled(ctx)) return
    @Suppress("UNUSED_VARIABLE") val resumeTick = tick // onResume 后强制重读真实状态
    if (AutoBookService.isEnabled(ctx)) return
    AlertDialog(
        onDismissRequest = { /* 保持提示，避免误忽略后静默失效 */ },
        title = { Text("自动记账已停用") },
        text = { Text("系统已关闭衡序的读屏服务，自动记账暂时无法工作。请在系统无障碍设置中重新开启衡序。") },
        confirmButton = { TextButton(onClick = onOpenSettings) { Text("去开启无障碍") } }
    )
}
