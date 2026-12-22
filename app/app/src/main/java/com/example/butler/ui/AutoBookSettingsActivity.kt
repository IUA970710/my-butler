package com.example.butler.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import com.example.butler.AppThemeMode
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.LocalAppDark
import com.example.butler.SyncSystemBars
import com.example.butler.data.Preferences

/** 自动记账独立配置页：由财务统计入口或系统无障碍设置页进入。 */
class AutoBookSettingsActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val sysDefault = isSystemInDarkTheme()
            val saved = remember { Preferences.getAppTheme(this@AutoBookSettingsActivity) }
            var dark by remember {
                mutableStateOf(when (saved) {
                    AppThemeMode.MODE_DARK -> true
                    AppThemeMode.MODE_LIGHT -> false
                    else -> sysDefault
                })
            }
            SyncSystemBars(dark)
            CompositionLocalProvider(LocalAppDark provides dark) {
                MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                    AutoBookSettingsScreen(onBack = { finish() })
                }
            }
        }
    }
}
