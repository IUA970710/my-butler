package com.example.butler.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.example.butler.BuildConfig
import com.example.butler.data.ApkDownloader
import com.example.butler.data.UpdateInfo
import com.example.butler.data.UpdateRepository
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** APP 内置更新页：下载静默进行，安装必须用户点一次（Android 非系统签名无法静默安装）。 */
@Composable
fun UpdateScreen(info: UpdateInfo, onClose: () -> Unit) {
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    val scope = rememberCoroutineScope()
    var progress by remember { mutableStateOf(0) }
    var status by remember { mutableStateOf("") }
    var downloading by remember { mutableStateOf(false) }
    var apk by remember { mutableStateOf<File?>(null) }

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

        Button(onClick = {
            scope.launch {
                downloading = true
                status = ""
                val source = withContext(Dispatchers.IO) { UpdateRepository.resolveDownload(ctx, info) }
                if (source == null) {
                    status = "解析下载地址失败，请检查网络后重试"
                    downloading = false
                    return@launch
                }
                var usedSource = source.source
                var file = withContext(Dispatchers.IO) {
                    ApkDownloader.download(ctx, source.url, info,
                        onProgress = { p -> scope.launch(Dispatchers.Main) { progress = p } },
                        segmented = source.segmented
                    )
                }
                // 2026-11-28 事故闭环：首选源下载或 SHA256 校验失败时自动换源重试。
                // Gitee 漏补推会挂着旧包，校验失败后必须回退 GitHub，不能只报错让用户卡在旧版本。
                if (file == null && usedSource == "Gitee") {
                    status = "Gitee 源包异常，自动切换 GitHub 源…"
                    progress = 0
                    val fallback = withContext(Dispatchers.IO) {
                        UpdateRepository.resolveDownload(ctx, info, preferGitHub = true)
                    }
                    if (fallback != null) {
                        usedSource = fallback.source
                        file = withContext(Dispatchers.IO) {
                            ApkDownloader.download(ctx, fallback.url, info,
                                onProgress = { p -> scope.launch(Dispatchers.Main) { progress = p } },
                                segmented = fallback.segmented
                            )
                        }
                    }
                }
                downloading = false
                if (file == null) {
                    status = "${source.source} 源下载或 SHA256 校验失败，请重试"
                    if (usedSource != source.source) status += "（已自动回退 $usedSource 仍失败）"
                } else {
                    status = ""   // 回退成功后清掉"自动切换"提示，不留红色误导
                    apk = file
                }
            }
        }, enabled = !downloading && apk == null, modifier = Modifier.fillMaxWidth()) {
            Text(if (apk == null) "下载更新" else "已下载")
        }

        apk?.let { file ->
            Spacer(Modifier.height(12.dp))
            Button(onClick = { install(ctx, file) }, modifier = Modifier.fillMaxWidth()) {
                Text("安装更新")
            }
        }
    }
}

private fun install(ctx: Context, apk: File) {
    val uri: Uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", apk)
    val intent = Intent(Intent.ACTION_VIEW).apply {
        setDataAndType(uri, "application/vnd.android.package-archive")
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    ctx.startActivity(intent)
}
