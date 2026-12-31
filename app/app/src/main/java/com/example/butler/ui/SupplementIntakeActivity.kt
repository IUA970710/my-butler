package com.example.butler.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import com.example.butler.AppThemeMode
import com.example.butler.DarkColors
import com.example.butler.data.Preferences
import com.example.butler.LightColors
import com.example.butler.LocalAppDark

/** 补剂提醒通知的直接落点；仅展示本机打卡页，无额外权限、无网络、无财务入口。 */
class SupplementIntakeActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val dark = try { Preferences.getAppTheme(this) == AppThemeMode.MODE_DARK } catch (_: Exception) { false }
            CompositionLocalProvider(LocalAppDark provides dark) {
                MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                    SupplementIntakeScreen(onBack = { finish() })
                }
            }
        }
    }
}
