package com.example.butler.gesture

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.example.butler.AppThemeMode
import com.example.butler.DarkColors
import com.example.butler.LightColors
import com.example.butler.LocalAppDark
import com.example.butler.SyncSystemBars
import com.example.butler.autobook.AutoBookService
import com.example.butler.data.Preferences

/** 手势投送独立配置页：仅承载本模块开关与权限引导，不改其他功能入口。 */
class GestureSettingsActivity : ComponentActivity() {
    private var refreshTick by mutableStateOf(0)
    private val cameraPerm = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        refreshTick++
    }

    override fun onResume() {
        super.onResume()
        refreshTick++
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val sysDefault = isSystemInDarkTheme()
            val saved = remember { Preferences.getAppTheme(this@GestureSettingsActivity) }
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
                    GestureSettingsScreen(
                        onBack = { finish() },
                        onRequestCamera = { cameraPerm.launch(Manifest.permission.CAMERA) },
                        onOverlaySettings = { openSettings(this, Settings.ACTION_MANAGE_OVERLAY_PERMISSION) },
                        onA11ySettings = { openSettings(this, Settings.ACTION_ACCESSIBILITY_SETTINGS) },
                        tick = refreshTick
                    )
                }
            }
        }
    }

    private fun openSettings(context: Context, action: String) {
        runCatching {
            val intent = Intent(action)
            if (action == Settings.ACTION_MANAGE_OVERLAY_PERMISSION) {
                intent.data = Uri.parse("package:$packageName")
            }
            context.startActivity(intent)
        }
    }
}

@Composable
private fun GestureSettingsScreen(
    onBack: () -> Unit,
    onRequestCamera: () -> Unit,
    onOverlaySettings: () -> Unit,
    onA11ySettings: () -> Unit,
    tick: Int
) {
    val context = LocalContext.current
    @Suppress("UNUSED_VARIABLE") val t = tick
    val cameraOk = ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
    val overlayOk = Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(context)
    val a11yOk = AutoBookService.isEnabled(context)
    val running = GestureCaptureService.isActuallyRunning(context)
    val cs = MaterialTheme.colorScheme

    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        horizontalAlignment = Alignment.Start
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            TextButton(onClick = onBack) { Text("← 返回") }
        }
        Spacer(Modifier.height(8.dp))
        Text("手势投送 · 前置摄像头", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
        Spacer(Modifier.height(6.dp))
        Text("独立模块 · 亮屏生效 · 锁屏自动停相机", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(20.dp))

        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("手势监听中", style = MaterialTheme.typography.titleMedium, color = cs.onSurface)
                Text("悬浮窗可一键停止", style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            }
            Switch(
                checked = running,
                onCheckedChange = { on ->
                    if (on) GestureCaptureService.start(context) else GestureCaptureService.stop(context)
                }
            )
        }
        HorizontalDivider(Modifier.padding(vertical = 14.dp))

        PermissionRow("相机权限", cameraOk, "前置摄像头识别手势", onRequestCamera)
        PermissionRow("悬浮窗权限", overlayOk, "可见监听窗 + 后台相机豁免", onOverlaySettings)
        PermissionRow("无障碍截图", a11yOk, "AutoBookService.takeScreenshot()", onA11ySettings)
        Spacer(Modifier.height(18.dp))

        Text("操作方式", style = MaterialTheme.typography.titleMedium, color = cs.onSurface)
        Spacer(Modifier.height(6.dp))
        Text("握拳保持 400ms → 无障碍截图并发布 GrabDrop offer", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        Text("张手保持 400ms → 广播 SCREENSHOT_RELEASE，PC 取图落盘", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        Text("触发后冷却 1.5s，松手才可再次触发", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(14.dp))
        Text("PC 协议：239.255.77.88:9877 / 255.255.255.255:9877，3s 心跳，TCP GET → 4 字节大端长度 + PNG",
            style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(18.dp))
        if (!cameraOk || !overlayOk || !a11yOk) {
            Button(onClick = {
                if (!cameraOk) onRequestCamera()
                else if (!overlayOk) onOverlaySettings()
                else onA11ySettings()
            }, modifier = Modifier.fillMaxWidth()) { Text("依次授权缺失权限") }
        }
    }
}

@Composable
private fun PermissionRow(title: String, ok: Boolean, desc: String, action: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("$title · ${if (ok) "已授权" else "未授权"}",
                style = MaterialTheme.typography.bodyLarge,
                color = if (ok) cs.primary else cs.error)
            Text(desc, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
        }
        if (!ok) TextButton(onClick = action) { Text("去授权") }
    }
}
