package com.example.butler.presentation.update

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.FileProvider
import com.example.butler.data.ApkDownloader
import com.example.butler.data.UpdateInfo
import com.example.butler.data.UpdateRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** 更新页：下载、Gitee→GitHub 自动回退、安装 Intent；界面只读进度与转发动作。 */
internal class UpdateController(private val context: Context, private val scope: CoroutineScope) {
    var progress by mutableIntStateOf(0); private set
    var status by mutableStateOf(""); private set
    var downloading by mutableStateOf(false); private set
    var apk by mutableStateOf<File?>(null); private set

    fun download(info: UpdateInfo) {
        if (downloading || apk != null) return
        scope.launch {
            downloading = true
            status = ""
            val ctx = context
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
            if (file == null && usedSource == "Gitee") {
                status = "Gitee 源包异常，自动切换 GitHub 源…"
                progress = 0
                val fallback = withContext(Dispatchers.IO) { UpdateRepository.resolveDownload(ctx, info, preferGitHub = true) }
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
                status = ""
                apk = file
            }
        }
    }

    fun install() {
        val file = apk ?: return
        val uri: Uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        context.startActivity(intent)
    }
}
