package com.example.butler.ui

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.butler.BuildConfig
import com.example.butler.data.UpdateInfo
import com.example.butler.presentation.update.UpdateController

/** APP 内置更新页：下载静默进行，安装必须用户点一次（Android 非系统签名无法静默安装）。 */
@Composable
fun UpdateScreen(info: UpdateInfo, onClose: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val controller = remember { UpdateController(ctx, scope) }
    val progress = controller.progress
    val status = controller.status
    val downloading = controller.downloading
    val apk = controller.apk
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().padding(20.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            // A125：与财务页/结果页同一返回组件（16sp/Medium/48dp 热区/同色）。
            AppBackButton(onBack = onClose)
        }
        Spacer(Modifier.height(24.dp))
        Text("发现新版本", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = cs.onSurface)
        Spacer(Modifier.height(12.dp))
        Text("${BuildConfig.VERSION_NAME} → ${info.versionName}", style = MaterialTheme.typography.bodyLarge, color = cs.onSurface)
        Spacer(Modifier.height(8.dp))
        if (info.notes.isNotBlank()) {
            Text(info.notes, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
        }
        Text("下载在后台完成，安装时需要你点一次系统确认。", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
        Spacer(Modifier.height(24.dp))

        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodyMedium, color = cs.error)
            Spacer(Modifier.height(12.dp))
        }
        if (downloading) {
            LinearProgressIndicator(progress = progress / 100f, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(6.dp))
            Text("下载中 $progress%", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
            Spacer(Modifier.height(12.dp))
        }

        Button(onClick = { controller.download(info) }, enabled = !downloading && apk == null, modifier = Modifier.fillMaxWidth()) {
            Text(if (apk == null) "下载更新" else "已下载")
        }

        if (apk != null) {
            Spacer(Modifier.height(12.dp))
            Button(onClick = { controller.install() }, modifier = Modifier.fillMaxWidth()) {
                Text("安装更新")
            }
        }
    }
}
