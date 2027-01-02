package com.example.butler

import android.content.Context
import android.util.Log
import com.example.butler.data.CloudData
import com.example.butler.data.CloudResult
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.NoticeRow
import com.example.butler.data.Preferences
import com.example.butler.notify.WeatherRecheckScheduler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** A141：云同步逻辑从 MainActivity 拆出，Activity 仅持一个实例。行为与拆前逐字一致。 */
internal class CloudSync(private val ctx: Context, private val scope: CoroutineScope) {
    /** A44：写入代次。增删任务立即 ++；在途拉取用起始 gen 比对，不许旧 tasks 覆盖乐观更新。 */
    var gen = 0
        private set
    fun bump() { gen++ }

    // 刷新去重：连点刷新只允许一个 loadCloudData 在飞行，否则 loading 被后一次 onStart 覆盖长期亮。
    private var inFlight = false

    /** 缓存里的报告 URI（不联网），供结果页秒开。 */
    internal fun cachedReports(degraded: Boolean = false): Map<String, String> = mapOf(
        "weather" to CloudData.cachedReportUri(ctx, "weather", degraded),
        "etf" to CloudData.cachedReportUri(ctx, "etf", degraded),
        "flight" to CloudData.cachedReportUri(ctx, "flight", degraded),
        // A380 根治：机票页按当前启用任务在 flight / flight_return 间切换；返程报告必须和去程同批秒开/拉取，
        // 漏掉此键会让返程任务永远落到 ReportPage 的「报告尚未生成」占位（缓存/内置资产均读不到）。
        "flight_return" to CloudData.cachedReportUri(ctx, "flight_return", degraded)
    )

    /**
     * 过滤执行动态：本地隐藏的卡片 + 首次安装基线之前的历史通知都不显示。
     * 新装/首次运行时把当时云端最新通知时间记为水位，之后的"新动态"才进列表；
     * 这样新安装打开执行动态是空的，后续有动态再正常显示。云端数据完全不动。
     */
    private fun visibleNotices(all: List<NoticeRow>): List<NoticeRow> {
        val hidden = Preferences.getHiddenNoticeIds(ctx)
        var baseline = Preferences.getNoticeBaseline(ctx)
        val cloudVisible: List<NoticeRow>
        if (all.isEmpty()) {
            cloudVisible = emptyList()
        } else if (baseline.isBlank()) {
            baseline = all.maxOf { it.created_at }
            Preferences.setNoticeBaseline(ctx, baseline)
            cloudVisible = emptyList()
        } else {
            // A316：用户勾选取消的 5 类噪音不在执行动态/首页卡展示（云端记录保留审计）。
            cloudVisible = all.filter {
                !it.consumed && it.created_at > baseline && it.id !in hidden &&
                    !com.example.butler.notify.NoticeFilter.shouldHide(it.title, it.body)
            }
        }
        // 云端已消费（或后续删除）的通知，其 PollWorker 本地镜像同步隐藏，防「已恢复仍显示异常」。
        val consumedIds = all.filter { it.consumed }.map { it.id }.toSet()
        val local = com.example.butler.data.LocalNoticeStore.all(ctx)
            .filterNot { it.id in hidden || it.id in consumedIds }
            .filterNot { com.example.butler.notify.NoticeFilter.shouldHide(it.title, it.body) }
        return (cloudVisible + local).distinctBy { it.id }.sortedByDescending { it.created_at }
    }

    /** 并行拉取云端数据与四份报告（天气/ETF/去程/返程），全部在 IO 线程，避免点击卡顿。 */
    fun loadCloudData(
        onStart: () -> Unit,
        onCache: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit,
        onDone: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit
    ) {
        if (inFlight) return
        inFlight = true
        val genAtStart = gen
        onStart()
        scope.launch {
            var snap: com.example.butler.data.CloudSnapshot? = null
            try {
                snap = withContext(Dispatchers.IO) { CloudData.cachedSnapshot(ctx) }
                onCache(
                    snap?.tasks ?: emptyList(),
                    snap?.notices?.let { visibleNotices(it) } ?: emptyList(),
                    cachedReports()
                )
                val result = withTimeoutOrNull(25_000L) {
                    coroutineScope {
                        val t = async(Dispatchers.IO) { CloudTaskStore.load(ctx) }
                        val n = async(Dispatchers.IO) { CloudData.loadNotices(ctx) }
                        fun report(name: String) = async(Dispatchers.IO) {
                            // A322：冷启动三报告并行拉取，任一报告瞬时超时会让当天日报停在昨日缓存；
                            // 单次 2s 退避重试，绝不无限重跑（总超时仍受外层 25s 约束）。
                            // A361：冷启动/回前台也走新鲜源；旧 raw 的 5 分钟缓存不得把已落库报告挡在门外。
                            var uri = withTimeoutOrNull(18_000L) { CloudData.loadReportHtml(ctx, name, preferFresh = true) }
                            if (uri == null) {
                                kotlinx.coroutines.delay(2_000L)
                                uri = withTimeoutOrNull(18_000L) { CloudData.loadReportHtml(ctx, name, preferFresh = true) }
                            }
                            uri ?: run {
                                Log.w("ButlerReport", "report $name timeout 18s, keep cache")
                                CloudData.cachedReportUri(ctx, name, degraded = true)
                            }
                        }
                        val w = report("weather")
                        val e = report("etf")
                        val f = report("flight")
                        val fr = report("flight_return")
                        val fetchedTasks = t.await()
                        val cachedTasks = snap?.tasks ?: emptyList()
                        // load() 失败和云端合法空列表都返回 emptyList；只有带错误标记的失败才回退缓存，
                        // 否则另一设备把任务删光后，旧缓存将永远“复活”。
                        val readFailed = Preferences.getLastCloudReadError(ctx).isNotBlank()
                        val tasks = if (fetchedTasks.isEmpty() && cachedTasks.isNotEmpty() && readFailed)
                            cachedTasks else fetchedTasks
                        val notices = when (val nr = n.await()) {
                            is CloudResult.Success -> nr.data
                            is CloudResult.Failure -> snap?.notices ?: emptyList()
                        }
                        val reports = mapOf(
                            "weather" to w.await(), "etf" to e.await(),
                            "flight" to f.await(), "flight_return" to fr.await()
                        )
                        if (gen == genAtStart) {
                            withContext(Dispatchers.IO) { CloudData.saveSnapshot(ctx, tasks, notices) }
                        }
                        WeatherRecheckScheduler.cancelAll(ctx)
                        Triple(tasks, visibleNotices(notices), reports)
                    }
                }
                if (result == null) {
                    Log.w("ButlerCloud", "load timeout 25s, keep cached UI")
                    val s = snap
                    onDone(
                        s?.tasks ?: emptyList(),
                        s?.notices?.let { visibleNotices(it) } ?: emptyList(),
                        cachedReports(degraded = true)
                    )
                    return@launch
                }
                onDone(result.first, result.second, result.third)
            } catch (e: Exception) {
                Log.w("ButlerCloud", "load failed, keep cached UI: ${e.message}")
                val s = snap
                onDone(
                    s?.tasks ?: emptyList(),
                    s?.notices?.let { visibleNotices(it) } ?: emptyList(),
                    cachedReports(degraded = true)
                )
            } finally {
                inFlight = false
            }
        }
    }
}
