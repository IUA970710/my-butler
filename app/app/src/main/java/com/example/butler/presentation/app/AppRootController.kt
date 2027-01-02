package com.example.butler.presentation.app

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import com.example.butler.CloudSync
import com.example.butler.IncomingNotice
import com.example.butler.MainActivity
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LocalTaskStore
import com.example.butler.data.NoticeRepository
import com.example.butler.data.NoticeRow
import com.example.butler.data.Preferences
import com.example.butler.data.UpdateInfo
import com.example.butler.data.UpdateRepository
import com.example.butler.notify.LocalReminder
import com.example.butler.notify.NoticeEventBus
import com.example.butler.notify.NoticeFilter
import com.example.butler.notify.Notifier
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Locale

/** AppRoot 编排：本地任务、云同步、通知直达/合并、报告刷新、云端任务编辑、更新检查、路由状态。界面只渲染和转发动作。 */
internal class AppRootController(
    private val activity: MainActivity,
    private val scope: CoroutineScope,
    private val incomingNotice: MutableState<IncomingNotice?>,
    private val resumeSignal: MutableState<Int>,
    private val startupFlowDone: State<Boolean>,
    private val requestResultsPage: (Int) -> Unit
) {
    private val sync = CloudSync(activity, activity.lifecycleScope)
    var localTasks by mutableStateOf(LocalTaskStore.load(activity)); private set
    var editing by mutableStateOf<LocalTask?>(null)
    var showEdit by mutableStateOf(false)
    var showResults by mutableStateOf(false)
    var showFinance by mutableStateOf(false)
    var showGold by mutableStateOf(false)
    var showLocalConfig by mutableStateOf(false)
    var categoryRoute by mutableStateOf<String?>(null)
    var cloudTasks by mutableStateOf<List<CloudTask>>(emptyList()); private set
    var cloudReadError by mutableStateOf(""); private set
    var notices by mutableStateOf<List<NoticeRow>>(emptyList()); private set
    var reports by mutableStateOf<Map<String, String>>(sync.cachedReports()); private set
    var loading by mutableStateOf(false); private set
    var refreshingKeys by mutableStateOf(setOf<String>()); private set
    var liveWeather by mutableStateOf<com.example.butler.data.LiveWeather.Now?>(null)
    var liveWeatherTick by mutableIntStateOf(0)
    var liveWeatherConsumedTick by mutableIntStateOf(0)
    var loaded by mutableStateOf(false)
    var cloudEditing by mutableStateOf<CloudTask?>(null)
    var showCloudEdit by mutableStateOf(false)
    var jumpReport by mutableStateOf(-1)
    var jumpTab by mutableStateOf(-1)
    var jumpToken by mutableStateOf(0)
    var updateInfo by mutableStateOf<UpdateInfo?>(null); private set
    var showUpdate by mutableStateOf(false)
    var checkingUpdate by mutableStateOf(false); private set
    var showPushGuide by mutableStateOf(false)
    var lastDeleted by mutableStateOf<LocalTask?>(null)
    private val refreshGuards = java.util.concurrent.ConcurrentHashMap<String, java.util.concurrent.atomic.AtomicBoolean>()

    val latestNotice get() = notices.maxByOrNull { it.created_at }
    val dataUpdatedAt: String get() {
        val newest = notices.maxByOrNull { it.created_at }?.created_at.orEmpty()
        if (newest.isBlank()) return ""
        val t = newest.replace('T', ' ').take(16)
        val stale = try {
            val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault())
            val ms = fmt.parse(t)?.time ?: 0L
            System.currentTimeMillis() - ms > 24 * 3600 * 1000L
        } catch (_: Exception) { false }
        return if (stale) "很久未更新（$t）" else "数据截至 $t"
    }

    // A44：写入代次递增乐观更新；在途回调发现代次已变则不许用陈旧云端列表覆盖。
    private fun applyCloud(t: List<CloudTask>, n: List<NoticeRow>, r: Map<String, String>, gen: Int) {
        if (sync.gen == gen) cloudTasks = t
        // A90：真实读取错误随每次拉取刷新到 UI，空列表时不再一律「请检查网络」
        cloudReadError = Preferences.getLastCloudReadError(activity)
        notices = n; reports = r; loading = false
    }

    // 启动即加载（不等进结果页）：本地缓存秒开、后台刷新，首页统计从冷启动就有值。
    fun loadOnLaunch() {
        val gen = sync.gen
        sync.loadCloudData(onStart = { loading = true }, onCache = { t, n, r -> applyCloud(t, n, r, gen) }, onDone = { t, n, r -> applyCloud(t, n, r, gen) })
    }
    fun onHomeRefresh() { loadOnLaunch() }

    // A34：回前台重算本地部分（剔旧 local-* 再并最新，云端内存态不动）。
    fun onResumeSignal() {
        if (resumeSignal.value == 0) return
        val cloudOnly = notices.filterNot { it.id.startsWith("local-") }
        val local = com.example.butler.data.LocalNoticeStore.all(activity)
            .filterNot { it.id in Preferences.getHiddenNoticeIds(activity) || NoticeFilter.shouldHide(it.title, it.body) }
        // A105：云端通知的本地镜像用云端 id，必须按 id 去重，否则回前台显示两遍。
        notices = (cloudOnly + local).distinctBy { it.id }.sortedByDescending { it.created_at }
    }

    suspend fun collectNoticeEvents() {
        NoticeEventBus.events.collect { ev ->
            resumeSignal.value += 1
            if (ev.target.isNotBlank()) {
                val fresh = withContext(Dispatchers.IO) { CloudData.loadReportHtml(activity, ev.target, preferFresh = true) }
                if (fresh.isNotBlank()) reports = reports + (ev.target to fresh)
            }
        }
    }

    // A324：通知点进仅 target 非空直跳报告页；无 target 一律消费清空，不弹详情窗。
    fun handleIncomingNotice() {
        val d = incomingNotice.value ?: return
        if (d.target.isNotBlank() && !Notifier.resolvesToLocalTasks(d.target)) {
            // A79：返程通知跳到「机票监控」同一页（index 2）；reportKey 与跳转页解耦。
            val reportKey = when (d.target) { "etf" -> "etf"; "flight" -> "flight"; "flight_return" -> "flight_return"; else -> "weather" }
            jumpReport = when (d.target) { "etf" -> 1; "flight" -> 2; "flight_return" -> 2; else -> 0 }
            jumpTab = -1
            showGold = false; showLocalConfig = false; showFinance = false; showUpdate = false; showCloudEdit = false; showEdit = false; categoryRoute = null
            // A180/A182/A332：首次走 startPage+jumpToken，已打开才显式切页。
            if (showResults) requestResultsPage(1 + jumpReport.coerceIn(0, 2))
            showResults = true
            jumpToken++
            incomingNotice.value = null
            // A66：通知直达时强制重拉该报告；用 lifecycleScope 独立协程，避免 effect 被置空重启取消。
            activity.lifecycleScope.launch {
                val fresh = withContext(Dispatchers.IO) { CloudData.loadReportHtml(activity, reportKey, preferFresh = true) }
                if (fresh.isNotBlank()) reports = reports + (reportKey to fresh)
            }
        } else if (d.target.isBlank()) {
            incomingNotice.value = null
        } else {
            // A366：通用提醒直达现有本地任务清单，不新造详情页、不弹窗。
            showGold = false; showLocalConfig = false; showFinance = false; showUpdate = false; showCloudEdit = false; showEdit = false; showResults = false
            incomingNotice.value = null; categoryRoute = "本地任务"
        }
    }

    fun maybeShowPushGuide() {
        if (startupFlowDone.value && incomingNotice.value == null && !Preferences.isPushGuideShown(activity)) showPushGuide = true
    }
    fun goPushGuideSettings() {
        try {
            val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply { data = Uri.parse("package:" + activity.packageName) }
            activity.startActivity(intent)
        } catch (_: Exception) { Toast.makeText(activity, "请在系统设置中允许衡序自启动与通知", Toast.LENGTH_LONG).show() }
        Preferences.markPushGuideShown(activity)
    }
    fun dismissPushGuide() { Preferences.markPushGuideShown(activity); showPushGuide = false }

    // 启动时静默检查新版本；异常在 UpdateRepository 内吞掉，绝不影响首帧（P0 铁律）。
    suspend fun checkUpdateQuietly() { updateInfo = withContext(Dispatchers.IO) { UpdateRepository.check(activity) } }
    // 检查更新回调：首页与执行动态页共用，两处入口行为一致。
    fun checkUpdateNow() {
        if (checkingUpdate) return
        checkingUpdate = true
        scope.launch {
            val result = withContext(Dispatchers.IO) { UpdateRepository.checkDetailed(activity) }
            checkingUpdate = false
            if (result.error.isNotBlank()) Toast.makeText(activity, result.error, Toast.LENGTH_LONG).show()
            else if (result.info != null) { updateInfo = result.info; showUpdate = true }
            else Toast.makeText(activity, "已是最新版本", Toast.LENGTH_SHORT).show()
        }
    }
    fun closeUpdate() { showUpdate = false; updateInfo = null }

    // ---- 本地任务 ----
    fun openAddLocal() { editing = null; showEdit = true }
    fun openEditLocal(task: LocalTask) { editing = task; showEdit = true }
    fun closeLocalEdit() { showEdit = false }
    fun saveLocalTask(task: LocalTask) {
        LocalTaskStore.upsert(activity, task); LocalReminder.rescheduleAll(activity)
        localTasks = LocalTaskStore.load(activity); showEdit = false
    }
    fun deleteLocal(task: LocalTask) {
        LocalTaskStore.delete(activity, task.id); LocalReminder.cancel(activity, task)
        localTasks = LocalTaskStore.load(activity); lastDeleted = task
    }
    fun toggleLocal(task: LocalTask) {
        val u = task.copy(enabled = !task.enabled); LocalTaskStore.upsert(activity, u); LocalReminder.rescheduleAll(activity)
        localTasks = LocalTaskStore.load(activity)
    }
    fun undoDeleteLocal() {
        val deleted = lastDeleted ?: return
        LocalTaskStore.upsert(activity, deleted); LocalReminder.rescheduleAll(activity)
        localTasks = LocalTaskStore.load(activity); lastDeleted = null
    }
    fun dismissUndoLocal() { lastDeleted = null }

    // ---- 云端任务编辑 ----
    fun openEditCloud(task: CloudTask) { cloudEditing = task; showCloudEdit = true }
    fun openAddCloud() { cloudEditing = null; showCloudEdit = true }
    fun closeCloudEdit() { showCloudEdit = false }
    fun saveCloudTask(task: CloudTask) {
        val before = cloudTasks; val next = if (cloudEditing == null) cloudTasks + task else cloudTasks.map { if (it.id == cloudEditing?.id) task else it }
        showCloudEdit = false; sync.bump(); cloudTasks = next
        scope.launch {
            val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(activity, next) }
            val reason = Preferences.getLastCloudSaveError(activity)
            Toast.makeText(activity, if (ok) "云端任务已保存，下次触发生效" else "保存失败：$reason", Toast.LENGTH_LONG).show()
            if (ok) {
                // A44：写本地快照（保留刚保存的列表），不再 loadCloudData 覆盖 UI。
                val latest = cloudTasks
                withContext(Dispatchers.IO) { CloudData.saveSnapshot(activity, latest, notices) }
            } else if (cloudTasks == next) cloudTasks = before
        }
    }
    fun deleteCloudTask(task: CloudTask) {
        val before = cloudTasks; val next = cloudTasks.filterNot { it.id == task.id }
        sync.bump(); cloudTasks = next
        scope.launch {
            val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(activity, next) }
            val reason = Preferences.getLastCloudSaveError(activity)
            Toast.makeText(activity, if (ok) "云端任务已删除" else "删除失败：$reason", Toast.LENGTH_LONG).show()
            if (ok) {
                val latest = cloudTasks
                withContext(Dispatchers.IO) { CloudData.saveSnapshot(activity, latest, notices) }
            } else if (cloudTasks == next) cloudTasks = before
        }
    }

    // ---- 导航 ----
    fun openResults() { jumpTab = -1; jumpReport = -1; requestResultsPage(1); showResults = true; jumpToken++ }
    /** A380 修复：执行动态（通知记录）在重构后失去入口；显式请求 5 页 Pager 的第 0 页。 */
    fun openNoticeFeed() { jumpTab = 0; jumpReport = -1; requestResultsPage(0); showResults = true; jumpToken++ }
    fun openCloudTasks() { showResults = true; jumpTab = 2; jumpReport = -1; jumpToken++ }
    fun backResults() { showResults = false; jumpReport = -1; jumpTab = -1 }
    fun openCategory(route: String) { categoryRoute = route; showResults = false; showFinance = false; showGold = false; showLocalConfig = false }
    fun openCategoryResults(page: Int) { categoryRoute = null; jumpTab = -1; jumpReport = -1; requestResultsPage(page); showResults = true; jumpToken++ }
    fun openCategoryCloudTasks() { categoryRoute = null; showResults = true; jumpTab = 2; jumpReport = -1; jumpToken++ }
    fun openAutoBookSettings() { val ctx = activity; ctx.startActivity(Intent(ctx, com.example.butler.ui.AutoBookSettingsActivity::class.java)) }
    /** 更多功能扁平化直连：活动页入口集中在控制器，HxMorePage 不再经大类二级页。 */
    fun openCloudCredentials() { activity.startActivity(Intent(activity, com.example.butler.ui.CloudCredentialActivity::class.java)) }
    fun openGestureSettings() { activity.startActivity(Intent(activity, com.example.butler.gesture.GestureSettingsActivity::class.java)) }
    fun closeGold() { showGold = false }
    fun closeLocalConfig() { showLocalConfig = false }
    fun closeFinance() { showFinance = false }
    fun openFinance() { showFinance = true }
    fun openGold() { showGold = true }
    fun openLocalConfig() { showLocalConfig = true }
    fun openUpdate() { showUpdate = true }
    fun openNoticeCard(n: NoticeRow) {
        val target = Notifier.targetForNotice(n.task_id, n.title).ifBlank { Notifier.TARGET_LOCAL_TASKS }
        if (target.isNotBlank()) incomingNotice.value = IncomingNotice(n.title, n.body, n.created_at, target = target)
    }

    // ---- 报告刷新 ----
    fun refreshReport(key: String) {
        val guard = refreshGuards.computeIfAbsent(key) { java.util.concurrent.atomic.AtomicBoolean(false) }; if (!guard.compareAndSet(false, true)) return
        refreshingKeys = refreshingKeys + key
        activity.lifecycleScope.launch {
            try {
                if (key == "weather") {
                    val r = com.example.butler.data.WeatherRefresh.pull(activity, liveWeather, reports["weather"].orEmpty()) { com.example.butler.data.LiveWeather.fetch(activity) }
                    if (r.reportUri.isNotBlank()) reports = reports + ("weather" to r.reportUri)
                    r.live?.let { now -> liveWeather = now; liveWeatherTick++ }
                    Toast.makeText(activity, r.toast, Toast.LENGTH_LONG).show()
                } else {
                    // A296：机票下拉无论 ok 与否都显示真实 reason。
                    if (key.startsWith("flight")) {
                        val p = withContext(Dispatchers.IO) { com.example.butler.data.ReportRefresh.pullFlight(activity, key) }
                        if (p.result.ok) reports = reports + p.reports
                        else { val h = withContext(Dispatchers.IO) { CloudData.loadReportHtml(activity, key) }; if (h.isNotBlank()) reports = reports + (key to h) }
                        Toast.makeText(activity, p.result.reason, if (p.result.ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG).show()
                        return@launch
                    }
                    // A88 P0：loadReportHtml 内含阻塞网络 IO 最长 20s，必须切 IO 线程，否则 ANR。
                    val before = reports[key]
                    val html = withContext(Dispatchers.IO) { CloudData.loadReportHtml(activity, key, preferFresh = true) }
                    if (html.isNotBlank()) reports = reports + (key to html)
                    val meta = CloudData.reportMeta(key)
                    val stamp = if (meta.stamp.isNotBlank()) "（${meta.stamp}）" else ""
                    val msg = when {
                        meta.source.contains("较旧") -> "云端响应较旧，已保留本地新数据$stamp"
                        meta.source.contains("失败") -> "云端拉取失败，显示本地缓存$stamp"
                        html.isBlank() -> "刷新失败，请稍后重试"
                        html != before -> "已更新到最新$stamp"
                        else -> "已是最新$stamp"
                    }
                    Toast.makeText(activity, msg, Toast.LENGTH_SHORT).show()
                }
            } catch (e: Exception) { android.util.Log.w("ButlerRefresh", "refresh failed: ${e.message}") }
            finally { guard.set(false); refreshingKeys = refreshingKeys - key }
        }
    }

    // A271/A272：机票降级强制重抓——避让在 ReportRefresh；一次重抓两程都拉回上屏。
    fun forceRefreshFlight(key: String) {
        val guard = refreshGuards.computeIfAbsent(key) { java.util.concurrent.atomic.AtomicBoolean(false) }; if (!guard.compareAndSet(false, true)) return
        refreshingKeys = refreshingKeys + key
        activity.lifecycleScope.launch {
            try {
                val r = withContext(Dispatchers.IO) { com.example.butler.data.ReportRefresh.forceRefreshFlight(activity, key) }
                val updated = if (r.ok) withContext(Dispatchers.IO) { com.example.butler.data.ReportRefresh.pullUpdatedReports(activity, listOf(key, mapOf("flight_return" to "flight", "flight" to "flight_return")[key] ?: "flight")) } else emptyMap()
                val f = updated["flight"] ?: ""; val b = updated["flight_return"] ?: ""
                if (f.isNotBlank()) reports = reports + ("flight" to f)
                if (b.isNotBlank()) reports = reports + ("flight_return" to b)
                Toast.makeText(activity, r.reason, Toast.LENGTH_LONG).show()
            } catch (e: Exception) { android.util.Log.w("ButlerForceRefresh", "force failed: ${e.message}") }
            finally { guard.set(false); refreshingKeys = refreshingKeys - key }
        }
    }

    // ---- 通知流 ----
    fun dismissNotice(row: NoticeRow) {
        notices = notices.filterNot { it.id == row.id }
        Preferences.addHiddenNoticeIds(activity, listOf(row.id))
        // A34/A105：本地记录真正删掉，避免 hidden 集合淘汰后复活；云端镜像同样删除。
        com.example.butler.data.LocalNoticeStore.remove(activity, listOf(row.id))
    }
    fun clearNotices() {
        Preferences.addHiddenNoticeIds(activity, notices.map { it.id })
        com.example.butler.data.LocalNoticeStore.clear(activity)
        notices = emptyList()
        Toast.makeText(activity, "已清空当前动态，云端记录保留", Toast.LENGTH_SHORT).show()
    }
    fun sendTestNotice() {
        scope.launch {
            val n = withContext(Dispatchers.IO) { NoticeRepository(activity).latest() }
            if (n == null) Toast.makeText(activity, "读取通知失败，请检查网络", Toast.LENGTH_SHORT).show()
            else {
                Notifier.show(activity, n.id.hashCode() + 9999, n.title, n.body, createdAt = n.created_at, target = Notifier.targetForNotice(n.task_id, n.title))
                // 仅内存态测试卡，不写云端快照；test- 前缀避免与真实通知去重误伤。
                val testCard = NoticeRow(id = "test-${System.currentTimeMillis()}", title = n.title, body = n.body, level = n.level, created_at = n.created_at, task_id = n.task_id)
                notices = listOf(testCard) + notices.filterNot { it.id.startsWith("test-") }
                // A380 修复：测试通知必须落在「执行动态」页（原 -1 默认回落天气页），否则提示与落点不符。
                openNoticeFeed()
                Toast.makeText(activity, "已推送测试通知，执行动态页可见测试卡", Toast.LENGTH_SHORT).show()
            }
        }
    }
}
