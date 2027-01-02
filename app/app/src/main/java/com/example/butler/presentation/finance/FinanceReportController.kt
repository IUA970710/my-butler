package com.example.butler.presentation.finance

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.data.CloudData
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** 财务报告缓存与刷新编排；WebView 池与手势仍在界面，业务读取与 5s 降级兜底在 presentation。 */
internal class FinanceReportController(
    private val context: Context,
    private val scope: CoroutineScope,
    private val onUri: (String) -> Unit
) {
    // A126：本地缓存同步可得，不等云端 loadUrl。
    var reportUri by mutableStateOf(CloudData.cachedReportUri(context, "finance")); private set
    var refreshing by mutableStateOf(false); private set
    // A127：来源含"失败"才显示；metaEpoch 即时重组合。
    var reportMetaState by mutableStateOf(CloudData.reportMeta("finance")); private set
    // A261 本机真数据：是否已有用户从本机导入的真报告（只存本机，永不上传公开仓库）。
    var localImported by mutableStateOf(CloudData.hasLocalReport(context, "finance")); private set
    val metaEpoch: Int get() = CloudData.metaEpoch()

    fun syncMeta() {
        reportMetaState = CloudData.reportMeta("finance")
        localImported = CloudData.hasLocalReport(context, "finance")
    }

    fun loadInitial() {
        scope.launch {
            val uri = withContext(Dispatchers.IO) { CloudData.loadReportHtml(context, "finance") }
            if (uri.isNotBlank() && uri != reportUri) { reportUri = uri; onUri(uri) }
        }
    }

    fun refresh() {
        if (refreshing) return
        refreshing = true
        scope.launch {
            val uri = withContext(Dispatchers.IO) {
                // 5s 兜底回缓存；degraded=true 标记来源，metaEpoch 即时重组合。
                withTimeoutOrNull(5_000L) { CloudData.loadReportHtml(context, "finance") }
                    ?: CloudData.cachedReportUri(context, "finance", degraded = true)
            }
            reportUri = uri; onUri(uri); refreshing = false
        }
    }
}
