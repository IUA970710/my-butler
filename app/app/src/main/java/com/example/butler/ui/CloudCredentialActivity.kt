package com.example.butler.ui

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.example.butler.AppThemeMode
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.LocalAppDark
import com.example.butler.SyncSystemBars
import com.example.butler.data.Preferences

/**
 * A343 本机云端写入凭据：只接收用户自建的最小权限 GitHub fine-grained PAT。
 * 凭据只存本机 SharedPreferences，绝不来自构建期注入、绝不进日志/仓库/APK 静态资源。
 * 只影响云端任务保存、本机任务上传、报告/机票下拉重算；所有只读与更新已匿名化。
 */
class CloudCredentialActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val sysDefault = isSystemInDarkTheme()
            val saved = remember { Preferences.getAppTheme(this@CloudCredentialActivity) }
            val dark = remember {
                when (saved) {
                    AppThemeMode.MODE_DARK -> true
                    AppThemeMode.MODE_LIGHT -> false
                    else -> sysDefault
                }
            }
            SyncSystemBars(dark)
            CompositionLocalProvider(LocalAppDark provides dark) {
                MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                    CloudCredentialScreen(onBack = { finish() })
                }
            }
        }
    }
}

@Composable
private fun CloudCredentialScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    var configured by remember { mutableStateOf(Preferences.getToken(ctx).isNotBlank()) }
    var input by remember { mutableStateOf("") }
    var message by remember { mutableStateOf("") }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp)) {
        AppBackButton(onBack = onBack)
        Spacer(Modifier.height(16.dp))
        Text("云端写入凭据", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = cs.onSurface)
        Spacer(Modifier.height(10.dp))
        Text("状态：${if (configured) "已在本机配置" else "未配置（只读功能与更新不受影响）"}",
            style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
        Spacer(Modifier.height(10.dp))
        Text(
            "仅保存/删除云端任务、上传本机同步任务、下拉重算报告需要本机录入一次 GitHub Fine-grained PAT。" +
                "请在 GitHub 只授权本仓库，权限只给 Contents 读写、Actions 读写、Metadata 只读。" +
                "凭据只存这台手机，不进安装包、不上传、不写日志。",
            style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant
        )
        Spacer(Modifier.height(16.dp))
        OutlinedTextField(
            value = input,
            onValueChange = { input = it.trim(); message = "" },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("GitHub Fine-grained PAT") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation()
        )
        Spacer(Modifier.height(12.dp))
        Button(onClick = {
            val v = input.trim()
            if (v.isBlank()) {
                message = "请输入新 PAT"
            } else {
                Preferences.setToken(ctx, v)
                configured = Preferences.getToken(ctx).isNotBlank()
                input = ""
                message = "已保存到本机"
            }
        }, modifier = Modifier.fillMaxWidth()) { Text("保存到本机") }
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = {
            Preferences.setToken(ctx, "")
            configured = false
            input = ""
            message = "已清除本机凭据"
        }, modifier = Modifier.fillMaxWidth()) { Text("清除本机凭据") }
        if (message.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(message, style = MaterialTheme.typography.bodyMedium, color = cs.primary)
        }
        Spacer(Modifier.height(40.dp))
    }
}
