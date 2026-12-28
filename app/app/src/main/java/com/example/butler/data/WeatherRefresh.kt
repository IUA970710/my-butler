package com.example.butler.data

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope

/**
 * A361（2026-12-28 12:30 档）：天气下拉的实况与云端报告双刷新。
 *
 * 事故：raw 的 max-age=300 缓存了 08:35 报告，通知/首页已是 12:31；旧下拉只抓 gdt21 实况
 * 并弹「实况无变化」，正文和蓝框更新时间全没重读。实况秒更与整页报告是两份独立数据，
 * 不能拿前者未变化冒充后者已是最新；也不能为刷新正文去触发云端重算。
 * 本对象只读取已有云端报告和实时实况，不发信、不触发 Actions、不改戳。
 */
object WeatherRefresh {
    data class Result(val live: LiveWeather.Now?, val reportUri: String, val toast: String)

    suspend fun pull(
        ctx: Context,
        previous: LiveWeather.Now?,
        beforeReport: String,
        fetchLive: suspend () -> LiveWeather.Now?
    ): Result = coroutineScope {
        // 两路并行：实况 1–3s 直抓；报告优先本机凭据的新鲜源，旧缓存/旧 CDN 响应
        // 最终由 CloudData 的 A95 戳比较守住，旧版本绝不覆盖本地较新正文。
        val reportDeferred = async(Dispatchers.IO) {
            try {
                CloudData.loadReportHtml(ctx, "weather", preferFresh = true)
            } catch (e: Exception) {
                Log.w("ButlerRefresh", "weather report refresh failed: ${e.message}")
                ""
            }
        }
        val now = fetchLive()
        val before = beforeReport
        val html = reportDeferred.await()
        val liveMsg = if (now == null) {
            "实况获取失败，数据源暂时不可用"
        } else {
            val same = previous?.signature() == now.signature()
            if (same) "实况无变化（${now.stamp} 已核对）" else "实况已更新 ${now.stamp}"
        }
        val meta = CloudData.reportMeta("weather")
        val stamp = if (meta.stamp.isNotBlank()) "（${meta.stamp}）" else ""
        val reportMsg = when {
            meta.source.contains("较旧") -> "报告云端响应较旧，已保留本地新数据$stamp"
            meta.source.contains("失败") -> "报告云端拉取失败，显示本地缓存$stamp"
            html.isBlank() -> "报告刷新失败，请稍后重试"
            html != before -> "报告已更新到最新$stamp"
            else -> "报告已是最新$stamp"
        }
        Result(now, html, "$liveMsg · $reportMsg")
    }
}
