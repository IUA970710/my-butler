@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)

package com.example.butler

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.example.butler.ui.WebViewPool

/**
 * A253（2026-12-16）：报告 WebView 宿主提升到 Activity 级。
 *
 * 用户反馈「首页点数据看板显示天气日报有零点几秒延迟」。根因不是页面转场，
 * 而是 ResultsScreen / FinanceScreen 的 WebViewPool 随页面组合销毁，重进时
 * new WebView + loadUrl + 解析大 HTML 产生空窗。
 *
 * 本 helper 由 AppRoot 在 Activity 存活期间唯一持有池：
 *  - 首帧后按同步缓存 URI 预热天气 WebView（默认落地页），点看板只 attach；
 *  - ETF/机票仍由 ReportPage 首帧回调预热，476KB 不压首页首帧；
 *  - 深浅主题预热前注入，避免浅色先闪；
 *  - Activity 销毁时统一 destroyAll，不泄漏。
 */
internal data class ReportWebHostState(
    val pool: WebViewPool,
    val reportFirstFrame: Boolean,
    val financeFirstFrame: Boolean
)

@Composable
internal fun rememberReportWebHost(reports: Map<String, String>): ReportWebHostState {
    val context = LocalContext.current
    var reportFirstFrame by remember { mutableStateOf(false) }
    var financeFirstFrame by remember { mutableStateOf(false) }
    val pool = remember {
        WebViewPool(context, onFirstFrame = { key ->
            if (key == "finance") financeFirstFrame = true else reportFirstFrame = true
        })
    }
    DisposableEffect(pool) { onDispose { pool.destroyAll() } }
    val appDark = LocalAppDark.current
    LaunchedEffect(appDark) { pool.configureDark(appDark) }
    // 首帧后预热：reports 初始即 sync.cachedReports()（同步可得，不联网）。
    LaunchedEffect(reports) {
        reports["weather"]?.let { pool.get("weather", it) }
    }
    return ReportWebHostState(pool, reportFirstFrame, financeFirstFrame)
}
