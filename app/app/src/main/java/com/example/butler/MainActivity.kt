@file:OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)

package com.example.butler

import android.Manifest
import android.app.AlarmManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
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
import com.example.butler.notify.ForegroundPollService
import com.example.butler.notify.NoticeFilter
import com.example.butler.notify.LocalReminder
import com.example.butler.notify.Notifier
import com.example.butler.notify.PollWorker
import com.example.butler.notify.WeatherRecheckScheduler
import com.example.butler.ui.AutoBookA11yGuard
import com.example.butler.ui.CategoryRouteScreen
import com.example.butler.ui.accessibilitySettingsIntent
import com.example.butler.ui.CloudTaskEditScreen
import com.example.butler.ui.FinanceScreen
import com.example.butler.ui.GoldScreen
import com.example.butler.ui.HomeScreen
import com.example.butler.ui.PushGuideDialog
import com.example.butler.ui.ResultsScreen
import com.example.butler.ui.TaskEditScreen
import com.example.butler.ui.UpdateScreen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    // 首启引导链（权限+精确闹钟）走完标记；Compose 弹窗等它，避免多框叠加。
    private val startupFlowDone = mutableStateOf(false)
    // A34：回到前台递增，驱动执行动态页重算本地记录（前台到点时通知弹了但列表不刷新的割裂）。
    private val resumeSignal = mutableStateOf(0)
    // 权限对话框关闭后才继续精确闹钟引导——两级系统 UI 串行，不并发跳转。
    private val requestNotif = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        try { ensureExactAlarm() } catch (e: Exception) {
            android.util.Log.w("ButlerStartup", "exact alarm guide: ${e.message}")
        }
        startupFlowDone.value = true
    }
    private val incomingNotice = mutableStateOf<IncomingNotice?>(null)
    // A141：云同步逻辑拆到 CloudSync，Activity 只持实例；gen 只读比对、写走 bump()。
    private val sync = CloudSync(this, lifecycleScope)
    private fun noticeFrom(intent: Intent?): IncomingNotice? {
        if (intent?.getBooleanExtra(Notifier.EXTRA_FROM_NOTIFICATION, false) != true) return null
        val title = intent.getStringExtra(Notifier.EXTRA_TITLE).orEmpty()
        val body = intent.getStringExtra(Notifier.EXTRA_BODY).orEmpty()
        // A316：历史残留通知栏的噪音（回执/窗口复核/巡检/测试串）点进来不弹详情框
        if ((title.isBlank() && body.isBlank()) || NoticeFilter.shouldHide(title, body)) return null
        return IncomingNotice(title, body, intent.getStringExtra(Notifier.EXTRA_CREATED_AT).orEmpty(),
            intent.getStringExtra(Notifier.EXTRA_TARGET).orEmpty())
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        incomingNotice.value = noticeFrom(intent)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState); StartupRecovery.onCreated(this)
        Preferences.seedFromBuildConfig(this, BuildConfig.GITHUB_TOKEN, BuildConfig.GITHUB_REPO)
        Notifier.ensureChannel(this)
        incomingNotice.value = noticeFrom(intent)
        // 权限请求延后到首帧渲染后，避免冷启动第一眼是系统弹窗/设置页（观感卡顿）。
        setContent {
            // A183：主题由 APP 内偏好决定（首次按系统定默认），点衡序艺术字切换并写回。
            val sysDefault = isSystemInDarkTheme()
            val savedTheme = remember { Preferences.getAppTheme(this@MainActivity) }
            var dark by remember {
                mutableStateOf(when (savedTheme) {
                    AppThemeMode.MODE_DARK -> true
                    AppThemeMode.MODE_LIGHT -> false
                    else -> sysDefault
                })
            }
            val toggleTheme = {
                dark = !dark
                Preferences.setAppTheme(this@MainActivity,
                    if (dark) AppThemeMode.MODE_DARK else AppThemeMode.MODE_LIGHT)
            }
            SyncSystemBars(dark) // A184：系统栏随 APP 主题，不跟随系统。
            CompositionLocalProvider(LocalAppDark provides dark) {
            MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
            Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) { // A184 根底随主题。
                AppRoot(onToggleTheme = toggleTheme)
            }
            }
            } // CompositionLocalProvider(LocalAppDark)
        }
        // 首帧后再串行走权限→精确闹钟引导（避免多框叠加），走完才置 startupFlowDone。
        window.decorView.post {
            val needNotif = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
                PackageManager.PERMISSION_GRANTED
            if (needNotif) {
                requestNotif.launch(Manifest.permission.POST_NOTIFICATIONS)
            } else {
                try { ensureExactAlarm() } catch (e: Exception) {
                    android.util.Log.w("ButlerStartup", "exact alarm guide: ${e.message}")
                }
                startupFlowDone.value = true
            }
            // 前台服务常驻：国产 ROM 不再冻结轮询，保证早上准时收到通知。
            try { ForegroundPollService.start(this@MainActivity); com.example.butler.gesture.GestureCaptureService.restoreIfEnabled(this@MainActivity) } catch (_: Exception) { }
        }
        lifecycleScope.launch {
            // 启动期的排程失败只影响"到点提醒"，绝不能让冷启动闪退。
            try {
                withContext(Dispatchers.IO) {
                    LocalReminder.rescheduleAll(this@MainActivity)
                    PollWorker.schedule(this@MainActivity)
                    // A106：6 档位精确闹钟兜底，穿透 Doze/ROM 冻结，绕开不可靠的周期轮询。
                    com.example.butler.notify.CloudPollAlarm.rescheduleAll(this@MainActivity)
                    PollWorker.triggerNow(this@MainActivity)
                    // A21：不再读天气窗口计划排复核闹钟，只清掉历史版本遗留的闹钟。
                    WeatherRecheckScheduler.cancelAll(this@MainActivity)
                    // 预热版本检查连接：首次点「检查更新」不再等 10-20 秒冷握手。
                    UpdateRepository.warmUp(this@MainActivity)
                }
            } catch (e: Exception) {
                android.util.Log.w("ButlerStartup", "schedule init failed: ${e.message}")
            }
        }
    }

    override fun onResume() {
        super.onResume()
        resumeSignal.value += 1  // 触发执行动态页重算本地提醒记录（A34）
        // 回前台立刻补拉：国产 ROM 节流 WorkManager 时仍能拿到刚发布的命中（台账去重）。
        try { PollWorker.triggerNow(this) } catch (_: Exception) { }; StartupRecovery.onResume(this)
    }

    /** Android 12+ 精确闹钟需用户授权，跳系统设置页一次即可。 */
    private fun ensureExactAlarm() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        val am = getSystemService(ALARM_SERVICE) as AlarmManager
        if (am.canScheduleExactAlarms()) return
        // 只主动引导一次；用户拒绝后不再每次冷启动都跳设置页打扰。
        if (Preferences.isExactAlarmAsked(this)) return
        Preferences.markExactAlarmAsked(this)
        try {
            startActivity(android.content.Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM))
        } catch (e: Exception) {
            Toast.makeText(this, "请在设置中允许「衡序」使用精确闹钟，以保证到点提醒", Toast.LENGTH_LONG).show()
        }
    }

    @Composable
    private fun AppRoot(onToggleTheme: () -> Unit) {
        val scope = rememberCoroutineScope()
        var localTasks by remember { mutableStateOf(LocalTaskStore.load(this@MainActivity)) }
        var editing by remember { mutableStateOf<LocalTask?>(null) }
        var showEdit by remember { mutableStateOf(false) }
        // 首页滚动位置提升：编辑页与首页是 when 互斥分支，ScrollState 在此持有跨编辑保持。
        val homeScroll = remember { ScrollState(0) }
        // A168/A186：提升态跨编辑保持；执行动态页(0)已删，初值必须 1（天气），否则看板首帧落空页。
        val resultsPagerState = rememberPagerState(initialPage = 1, pageCount = { 5 })
        val cloudListState = rememberLazyListState()
        var showResults by remember { mutableStateOf(false) }
        // P1 财务统计 / 黄金行情：独立入口，不复用 showResults 的 5 页 Pager（零回归面）。
        var showFinance by remember { mutableStateOf(false) }
        var showGold by remember { mutableStateOf(false) }; var showLocalConfig by remember { mutableStateOf(false) } // A266
        // 2026-12-23 首页 4 大类重构：null=未进大类；"财务/健康/情报/设置/本地任务/身体数据"。
        var categoryRoute by remember { mutableStateOf<String?>(null) }
        var cloudTasks by remember { mutableStateOf<List<CloudTask>>(emptyList()) }
        // A90：云端任务读取失败的真实原因（compose state，保证错误变化触发重组）
        var cloudReadError by remember { mutableStateOf("") }
        var notices by remember { mutableStateOf<List<NoticeRow>>(emptyList()) }
        var reports by remember { mutableStateOf<Map<String, String>>(sync.cachedReports()) }
        var loading by remember { mutableStateOf(false) }
        // A253：报告 WebView 池提升到 Activity 级（ReportWebHost.kt）。
        val reportWebHost = rememberReportWebHost(reports)
        // A44：写入代次递增乐观更新；在途回调发现代次已变则不许用陈旧云端列表覆盖。
        fun applyCloud(t: List<CloudTask>, n: List<NoticeRow>, r: Map<String, String>, gen: Int) {
            if (sync.gen == gen) cloudTasks = t
            // A90：真实读取错误随每次拉取刷新到 UI，空列表时不再一律「请检查网络」
            cloudReadError = Preferences.getLastCloudReadError(this@MainActivity)
            notices = n; reports = r; loading = false
        }
        // A301：刷新态与去重按 key 隔离——旧单 Boolean/单 CAS 被机票 60s 重抓独占，
        // 期间切天气/ETF 下拉 CAS 直接 return + !currentRefreshing 恒 false → 无反应。
        var refreshingKeys by remember { mutableStateOf(setOf<String>()) }
        // 天气实况秒更：下拉抓到的快照 + A312 tick（每次抓取++）/消费位（防跳转重放）。
        // Now 是 data class，内容未变 equals 相同，故必须用递增 tick 而非内容做注入 key。
        var liveWeather by remember { mutableStateOf<com.example.butler.data.LiveWeather.Now?>(null) }
        var liveWeatherTick by remember { mutableIntStateOf(0) }
        var liveWeatherConsumedTick by remember { mutableIntStateOf(0) }
        // 原子去重按 key 独立：同页连续下拉仍去重，不同页互不阻塞。
        val refreshGuards = remember { java.util.concurrent.ConcurrentHashMap<String, java.util.concurrent.atomic.AtomicBoolean>() }
        var loaded by remember { mutableStateOf(false) }
        var cloudEditing by remember { mutableStateOf<CloudTask?>(null) }
        var showCloudEdit by remember { mutableStateOf(false) }
        var jumpReport by remember { mutableStateOf(-1) }  // 通知点击跳转的报告 tab：-1=不跳
        var jumpTab by remember { mutableStateOf(-1) }     // 首页卡片跳转的顶层 tab：-1=不跳，2=云端任务
        // 跳转令牌：initialPage 仅首次生效，每次跳转 +1 驱动 effect 强制切页（修通知不跳）。
        var jumpToken by remember { mutableStateOf(0) }
        var updateInfo by remember { mutableStateOf<UpdateInfo?>(null) }
        var showUpdate by remember { mutableStateOf(false) }
        var checkingUpdate by remember { mutableStateOf(false) }  // 检查更新即时反馈
        var showPushGuide by remember { mutableStateOf(false) }
        var lastDeleted by remember { mutableStateOf<com.example.butler.data.LocalTask?>(null) }
        // A324：通知点进仅 target 非空直跳报告页；无 target 一律消费清空，不弹任何详情窗。
        LaunchedEffect(incomingNotice.value) {
            incomingNotice.value?.let { d ->
                if (d.target.isNotBlank()) {
                    // A79：返程通知跳到「机票监控」同一页（index 2），不再有独立第 4 页。
                    // 该页按任务启用状态自动显示去程/返程报告。
                    // reportKey 用于下面强制重拉：返程通知必须重拉 flight_return.html，
                    // 与跳转页解耦（跳机票页 index 2，但数据是返程那份）。
                    val reportKey = when (d.target) {
                        "etf" -> "etf"; "flight" -> "flight"
                        "flight_return" -> "flight_return"
                        else -> "weather"
                    }
                    jumpReport = when (d.target) {
                        "etf" -> 1; "flight" -> 2; "flight_return" -> 2
                        else -> 0  // weather 或未知 → 天气
                    }
                    jumpTab = -1                  // 通知跳转走报告 tab，不覆盖首页卡片跳来的云端任务 tab
                    showGold = false; showLocalConfig = false; showFinance = false; showUpdate = false; showCloudEdit = false; showEdit = false; categoryRoute = null // A321：关闭排在 showResults 前的顶层互斥页
                    // A180 首帧不闪旧页 + A182 卡死修复：不能用 suspend scrollToPage——Pager 未
                    // attach 时会挂起，showResults 不执行（点了不跳）。requestScrollToPage 非阻塞，
                    // Pager attach 时首帧直接落目标页，天气/ETF/机票三条 target 共用此路径。
                    // A332：Pager 未 attach 时预置跨页滚动会与 userScrollEnabled 竞态致首次白屏；首次走 startPage+jumpToken，已打开才显式切页（A180）
                    if (showResults) resultsPagerState.requestScrollToPage(1 + jumpReport.coerceIn(0, 2))
                    showResults = true
                    jumpToken++                   // 结果页已打开时仍需令牌强制切页
                    incomingNotice.value = null   // 直接跳转，不再显示中间 AlertDialog
                    // A66 旧戳根治：通知直达时强制重拉该报告（APP 长开 reports 是启动缓存）。
                    // 用 lifecycleScope 独立协程：effect key 是 incomingNotice，已被置 null，
                    // 在 effect 内重拉会被重启取消，故另起协程。
                    lifecycleScope.launch {
                        val fresh = withContext(Dispatchers.IO) {
                            CloudData.loadReportHtml(this@MainActivity, reportKey)
                        }
                        if (fresh.isNotBlank()) reports = reports + (reportKey to fresh)
                    }
                } else {
                    incomingNotice.value = null   // A324：无 target 一律消费，不弹详情窗
                }
            }
        }

        // 启动即加载（不等进结果页）：本地缓存秒开、后台刷新，首页统计从冷启动就有值，杜绝"卡 0"。
        LaunchedEffect(Unit) {
            val gen = sync.gen
            sync.loadCloudData(
                onStart = { loading = true },
                onCache = { t, n, r -> applyCloud(t, n, r, gen) },
                onDone = { t, n, r -> applyCloud(t, n, r, gen) }
            )
            // 保活引导不再一上来就弹：等系统引导链走完、且没有通知详情 occupied 时，
            // 由下面的串行 LaunchedEffect 决定，避免"权限框 + 设置页 + 引导框"叠加。
        }

        // A34：回前台重算本地部分（剔旧 local-* 再并最新，云端内存态不动），修通知弹了列表不刷新。
        LaunchedEffect(resumeSignal.value) {
            if (resumeSignal.value == 0) return@LaunchedEffect
            val cloudOnly = notices.filterNot { it.id.startsWith("local-") }
            val local = com.example.butler.data.LocalNoticeStore.all(this@MainActivity)
                .filterNot { it.id in Preferences.getHiddenNoticeIds(this@MainActivity) ||
                    NoticeFilter.shouldHide(it.title, it.body) }  // A316：滤历史噪音
            // A105：云端通知的本地镜像用云端 id（非 local- 前缀），会与内存态云端条目同 id，
            // 必须按 id 去重，否则回前台后一条通知显示两遍。
            notices = (cloudOnly + local).distinctBy { it.id }.sortedByDescending { it.created_at }
        }

        LaunchedEffect(Unit) {
            com.example.butler.notify.NoticeEventBus.events.collect { ev ->
                resumeSignal.value += 1  // 触发上面 LaunchedEffect 重算合并本地镜像
                if (ev.target.isNotBlank()) {
                    val fresh = withContext(Dispatchers.IO) {
                        CloudData.loadReportHtml(this@MainActivity, ev.target)
                    }
                    if (fresh.isNotBlank()) reports = reports + (ev.target to fresh)
                }
            }
        }
        // 启动时静默检查新版本；异常在 UpdateRepository 内吞掉，绝不影响首帧（P0 铁律）。
        LaunchedEffect(Unit) {
            val info = withContext(Dispatchers.IO) { UpdateRepository.check(this@MainActivity) }
            updateInfo = info
        }

        // A324：冷启动不再弹未读通知详情窗；未读内容照常显示在首页通知卡与执行动态页。

        // 保活/通知引导弹窗：等系统引导走完 + 通知跳转处理完才弹（一次一个）。
        LaunchedEffect(startupFlowDone.value, incomingNotice.value, notices.size) {
            if (startupFlowDone.value && incomingNotice.value == null &&
                !Preferences.isPushGuideShown(this@MainActivity)) {
                showPushGuide = true
            }
        }
        // 检查更新回调抽成局部函数：首页与执行动态页共用，两处入口行为一致。
        fun checkUpdateNow() {
            if (checkingUpdate) return
            checkingUpdate = true
            scope.launch {
                val result = withContext(Dispatchers.IO) { UpdateRepository.checkDetailed(this@MainActivity) }
                checkingUpdate = false
                if (result.error.isNotBlank()) {
                    Toast.makeText(this@MainActivity, result.error, Toast.LENGTH_LONG).show()
                } else if (result.info != null) {
                    updateInfo = result.info
                    showUpdate = true
                } else {
                    Toast.makeText(this@MainActivity, "已是最新版本", Toast.LENGTH_SHORT).show()
                }
            }
        }
        // 派生值缓存：只在 notices 变化时重算，避免每次重组遍历列表。
        val latestNotice = remember(notices) { notices.maxByOrNull { it.created_at } }
        // 数据截至时间：取最新一条通知的时间，超过 24h 标"很久"。
        val dataUpdatedAt = remember(notices) {
            val newest = notices.maxByOrNull { it.created_at }?.created_at.orEmpty()
            if (newest.isBlank()) {
                ""
            } else {
                val t = newest.replace('T', ' ').take(16)
                val stale = try {
                    val fmt = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.getDefault())
                    val ms = fmt.parse(t)?.time ?: 0L
                    System.currentTimeMillis() - ms > 24 * 3600 * 1000L
                } catch (_: Exception) { false }
                if (stale) "很久未更新（$t）" else "数据截至 $t"
            }
        }
        Box(Modifier.fillMaxSize()) {
        when {
            showGold -> GoldScreen(onBack = { showGold = false }); showLocalConfig -> com.example.butler.ui.LocalConfigScreen({ showLocalConfig = false })
            showFinance -> FinanceScreen(onBack = { showFinance = false }, hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.financeFirstFrame)
            // A331：覆盖层排在 categoryRoute 前，否则大类页点新建/编辑/更新「没反应」；关闭后回原分类页。
            showUpdate && updateInfo != null -> UpdateScreen(
                info = updateInfo!!,
                onClose = { showUpdate = false; updateInfo = null }
            )
            showCloudEdit -> CloudTaskEditScreen(
                editing = cloudEditing,
                allTasks = cloudTasks,
                onSave = { task ->
                    val before = cloudTasks; val next = if (cloudEditing == null) cloudTasks + task
                    else cloudTasks.map { if (it.id == cloudEditing?.id) task else it }
                    showCloudEdit = false
                    sync.bump()                 // A44：乐观更新，在途拉取不得覆盖
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        val reason = Preferences.getLastCloudSaveError(this@MainActivity)
                        Toast.makeText(
                            this@MainActivity,
                            if (ok) "云端任务已保存，下次触发生效" else "保存失败：$reason",
                            Toast.LENGTH_LONG
                        ).show()
                        if (ok) {
                            // A44：写本地快照（保留刚保存的列表），但不再 loadCloudData 覆盖 UI。
                            // 旧逻辑用 GitHub PUT 后立即 GET 的旧列表回写，导致卡片先出现又消失。
                            // 取当前最新列表（期间若有多次操作，后写覆盖先写）。
                            val latest = cloudTasks
                            withContext(Dispatchers.IO) {
                                com.example.butler.data.CloudData.saveSnapshot(
                                    this@MainActivity, latest, notices
                                )
                            }
                        } else if (cloudTasks == next) cloudTasks = before
                    }
                },
                onCancel = { showCloudEdit = false }
            )
            showEdit -> TaskEditScreen(editing = editing, onSave = { task ->
                LocalTaskStore.upsert(this@MainActivity, task); LocalReminder.rescheduleAll(this@MainActivity)
                localTasks = LocalTaskStore.load(this@MainActivity); showEdit = false
            }, onCancel = { showEdit = false })
            categoryRoute != null -> CategoryRouteScreen(
                route = categoryRoute!!, localTasks = localTasks, updateInfo = updateInfo,
                onBack = { categoryRoute = null },
                onOpenResults = { categoryRoute = null; jumpTab = -1; jumpReport = -1; resultsPagerState.requestScrollToPage(1); showResults = true; jumpToken++ },
                onOpenPage = { p -> categoryRoute = null; jumpTab = -1; jumpReport = -1; resultsPagerState.requestScrollToPage(p); showResults = true; jumpToken++ },
                onOpenFinance = { showFinance = true }, onOpenGold = { showGold = true },
                onOpenAutoBook = { val ctx = this@MainActivity; ctx.startActivity(Intent(ctx, com.example.butler.ui.AutoBookSettingsActivity::class.java)) },
                onOpenLocalConfig = { showLocalConfig = true },
                onOpenCloudTasks = { categoryRoute = null; showResults = true; jumpTab = 2; jumpReport = -1; jumpToken++ },
                onCheckUpdate = { checkUpdateNow() }, onOpenUpdate = { showUpdate = true },
                onAddLocal = { editing = null; showEdit = true }, onEditLocal = { editing = it; showEdit = true },
                onDeleteLocal = { task -> LocalTaskStore.delete(this@MainActivity, task.id); LocalReminder.cancel(this@MainActivity, task); localTasks = LocalTaskStore.load(this@MainActivity); lastDeleted = task },
                onToggleLocal = { task -> val u = task.copy(enabled = !task.enabled); LocalTaskStore.upsert(this@MainActivity, u); LocalReminder.rescheduleAll(this@MainActivity); localTasks = LocalTaskStore.load(this@MainActivity) }
            )
            showResults -> ResultsScreen(
                tasks = cloudTasks, cloudReadError = cloudReadError, notices = notices, reports = reports, loading = loading,
                refreshingKeys = refreshingKeys, liveWeather = liveWeather, liveWeatherTick = liveWeatherTick,
                liveWeatherConsumedTick = liveWeatherConsumedTick, onLiveWeatherConsumed = { liveWeatherConsumedTick = it },
                initialReportTab = jumpReport, initialTab = jumpTab, jumpToken = jumpToken,
                hoistedPagerState = resultsPagerState, hoistedCloudListState = cloudListState,
                hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.reportFirstFrame,
                onBack = { showResults = false; jumpReport = -1; jumpTab = -1 },
                // 下拉刷新：天气秒级直抓；ETF/机票只重拉云端已生成报告（不发信、不重抓）。
                onReportRefresh = { key ->
                    val guard = refreshGuards.computeIfAbsent(key) { java.util.concurrent.atomic.AtomicBoolean(false) }
                    if (!guard.compareAndSet(false, true)) return@ResultsScreen
                    refreshingKeys = refreshingKeys + key
                    lifecycleScope.launch {
                        try {
                            if (key == "weather") {
                                val now = com.example.butler.data.LiveWeather.fetch(this@MainActivity)
                                if (now == null) Toast.makeText(this@MainActivity, "实况获取失败，数据源暂时不可用", Toast.LENGTH_SHORT).show()
                                else { val same = liveWeather?.signature() == now.signature(); liveWeather = now; liveWeatherTick++ ; Toast.makeText(this@MainActivity, if (same) "实况无变化（${now.stamp} 已核对）" else "实况已更新 ${now.stamp}", Toast.LENGTH_SHORT).show() }
                            } else {
                                // A296：机票下拉无论 ok 与否都显示真实 reason，绝不再 fall-through 误报"已是最新"。
                                if (key.startsWith("flight")) {
                                    val p = withContext(Dispatchers.IO) { com.example.butler.data.ReportRefresh.pullFlight(this@MainActivity, key) }
                                    if (p.result.ok) reports = reports + p.reports
                                    else { val h = withContext(Dispatchers.IO) { com.example.butler.data.CloudData.loadReportHtml(this@MainActivity, key) }; if (h.isNotBlank()) reports = reports + (key to h) }
                                    Toast.makeText(this@MainActivity, p.result.reason, if (p.result.ok) Toast.LENGTH_SHORT else Toast.LENGTH_LONG).show()
                                    return@launch
                                }
                                // A88 P0：loadReportHtml 内含阻塞网络 IO 最长 20s，必须切 IO 线程，否则 ANR。
                                val before = reports[key]
                                val html = withContext(Dispatchers.IO) { com.example.butler.data.CloudData.loadReportHtml(this@MainActivity, key) }
                                if (html.isNotBlank()) reports = reports + (key to html)
                                // A95：toast 如实区分 已是最新 / 已更新 / 云端较旧（防误导诊断）。
                                val meta = com.example.butler.data.CloudData.reportMeta(key)
                                val stamp = if (meta.stamp.isNotBlank()) "（${meta.stamp}）" else ""
                                val msg = when {
                                    meta.source.contains("较旧") -> "云端响应较旧，已保留本地新数据$stamp"
                                    meta.source.contains("失败") -> "云端拉取失败，显示本地缓存$stamp"
                                    html.isBlank() -> "刷新失败，请稍后重试"
                                    html != before -> "已更新到最新$stamp"
                                    else -> "已是最新$stamp"
                                }
                                Toast.makeText(this@MainActivity, msg, Toast.LENGTH_SHORT).show()
                            }
                        } catch (e: Exception) {
                            android.util.Log.w("ButlerRefresh", "refresh failed: ${e.message}")
                        } finally { guard.set(false); refreshingKeys = refreshingKeys - key }
                    }
                },
                // A271/A272：机票降级强制重抓——避让在 ReportRefresh；一次重抓两程都拉回上屏。
                onForceRefresh = { key ->
                    val guard = refreshGuards.computeIfAbsent(key) { java.util.concurrent.atomic.AtomicBoolean(false) }
                    if (!guard.compareAndSet(false, true)) return@ResultsScreen
                    refreshingKeys = refreshingKeys + key
                    lifecycleScope.launch {
                        try {
                            val r = withContext(Dispatchers.IO) { com.example.butler.data.ReportRefresh.forceRefreshFlight(this@MainActivity, key) }
                            Toast.makeText(this@MainActivity, r.reason, Toast.LENGTH_LONG).show()
                            if (r.ok) { val f = withContext(Dispatchers.IO) { com.example.butler.data.CloudData.loadReportHtml(this@MainActivity, "flight") }; val b = withContext(Dispatchers.IO) { com.example.butler.data.CloudData.loadReportHtml(this@MainActivity, "flight_return") }; if (f.isNotBlank()) reports = reports + ("flight" to f); if (b.isNotBlank()) reports = reports + ("flight_return" to b) }
                        } catch (e: Exception) {
                            android.util.Log.w("ButlerForceRefresh", "force failed: ${e.message}")
                        } finally { guard.set(false); refreshingKeys = refreshingKeys - key }
                    }
                },
                onDismissNotice = { row ->
                    notices = notices.filterNot { it.id == row.id }
                    Preferences.addHiddenNoticeIds(this@MainActivity, listOf(row.id))
                    // A34/A105：本地记录真正删掉，避免 hidden 集合淘汰后"复活"。
                    // 云端通知的本地镜像用的是云端 id（非 local- 前缀），故无条件删除，
                    // 不能只用 local- 前缀判断，否则镜像会在 hidden 淘汰后复活。
                    com.example.butler.data.LocalNoticeStore.remove(this@MainActivity, listOf(row.id))
                },
                onClearNotices = {
                    Preferences.addHiddenNoticeIds(this@MainActivity, notices.map { it.id })
                    // A34：本地记录清空，同样防 hidden 淘汰后复活。
                    com.example.butler.data.LocalNoticeStore.clear(this@MainActivity)
                    notices = emptyList()
                    Toast.makeText(this@MainActivity, "已清空当前动态，云端记录保留", Toast.LENGTH_SHORT).show()
                },
                onEditCloud = { cloudEditing = it; showCloudEdit = true },
                onAddCloud = { cloudEditing = null; showCloudEdit = true },
                onDeleteCloud = { task ->
                    val before = cloudTasks; val next = cloudTasks.filterNot { it.id == task.id }
                    sync.bump()                 // A44：乐观删除，在途拉取不得覆盖
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        val reason = Preferences.getLastCloudSaveError(this@MainActivity)
                        Toast.makeText(this@MainActivity, if (ok) "云端任务已删除" else "删除失败：$reason", Toast.LENGTH_LONG).show()
                        if (ok) {
                            // A44：删成功写本地快照，冷启动秒显正确列表；不重新拉云端覆盖。
                            val latest = cloudTasks
                            withContext(Dispatchers.IO) {
                                com.example.butler.data.CloudData.saveSnapshot(
                                    this@MainActivity, latest, notices
                                )
                            }
                        } else if (cloudTasks == next) cloudTasks = before
                    }
                },
                checkingUpdate = checkingUpdate,
                onTestNotice = {
                    scope.launch {
                        val n = withContext(Dispatchers.IO) { NoticeRepository(this@MainActivity).latest() }
                        if (n == null) {
                            Toast.makeText(this@MainActivity, "读取通知失败，请检查网络", Toast.LENGTH_SHORT).show()
                        } else {
                            Notifier.show(this@MainActivity, n.id.hashCode() + 9999, n.title, n.body,
                                createdAt = n.created_at, target = Notifier.targetForNotice(n.task_id, n.title))
                            // 同时往「执行动态」列表注入一条可见测试卡，方便真机验证左滑删除手势。
                            // 仅内存态、不写云端快照：下次刷新会被真实数据覆盖，不污染单一数据源。
                            // id 用 test- 前缀 + 时间戳保证唯一，避免与真实通知 id 冲突导致去重误伤。
                            val testCard = NoticeRow(
                                id = "test-${System.currentTimeMillis()}",
                                title = n.title,
                                body = n.body,
                                level = n.level,
                                created_at = n.created_at, task_id = n.task_id)
                            notices = listOf(testCard) + notices.filterNot { it.id.startsWith("test-") }
                            showResults = true
                            jumpTab = -1      // 测试卡落在执行动态页（页0），不跳云端任务
                            jumpReport = -1
                            jumpToken++
                    Toast.makeText(this@MainActivity, "已推送测试通知，执行动态页可见测试卡", Toast.LENGTH_SHORT).show()
                }
            }
        }
    )
    else -> HomeScreen(
                localTasks = localTasks,
                cloudTaskCount = cloudTasks.size,
                dataUpdatedAt = dataUpdatedAt,
                loading = loading,
                latestNotice = latestNotice,
                onOpenNotice = { n ->
                    val target = Notifier.targetForNotice(n.task_id, n.title)
                    if (target.isNotBlank()) {
                        incomingNotice.value = IncomingNotice(n.title, n.body, n.created_at, target = target)
                    }
                },
                onRefresh = {
                    val gen = sync.gen
                    sync.loadCloudData(
                        onStart = { loading = true },
                        onCache = { t, n, r -> applyCloud(t, n, r, gen) },
                        onDone = { t, n, r -> applyCloud(t, n, r, gen) }
                    )
                },
                // A186：提升态跨进出保留，入口必须显式回天气页；只置 jumpTab 不会切页（jumpToken=0 不滚动）。
                onOpenResults = { jumpTab = -1; jumpReport = -1; resultsPagerState.requestScrollToPage(1); showResults = true; jumpToken++ },
                onOpenFinance = { showFinance = true },
                onOpenGold = { showGold = true }, onOpenLocalConfig = { showLocalConfig = true },
                onOpenCloudTasks = { showResults = true; jumpTab = 2; jumpReport = -1; jumpToken++ },
                onAdd = { editing = null; showEdit = true },
                onEdit = { editing = it; showEdit = true },
                onDelete = { task ->
                    LocalTaskStore.delete(this@MainActivity, task.id)
                    LocalReminder.cancel(this@MainActivity, task)
                    localTasks = LocalTaskStore.load(this@MainActivity)
                    lastDeleted = task   // 撤销条出现；点撤销则恢复并重排闹钟
                },
                onToggle = { task ->
                    val updated = task.copy(enabled = !task.enabled)
                    LocalTaskStore.upsert(this@MainActivity, updated)
                    LocalReminder.rescheduleAll(this@MainActivity)
                    localTasks = LocalTaskStore.load(this@MainActivity)
                },
                updateInfo = updateInfo,
                onOpenUpdate = { showUpdate = true },
                onOpenCategory = { categoryRoute = it; showResults = false; showFinance = false; showGold = false; showLocalConfig = false },
                onAddLocal = { editing = null; showEdit = true },
                onAddCloud = { cloudEditing = null; showCloudEdit = true },
                onToggleTheme = onToggleTheme,
                scrollState = homeScroll
            )
        }
        // 删除后撤销条（方案A 左滑删除+撤销）：用 AlertDialog，不依赖 BoxScope。
        lastDeleted?.let { deleted ->
            androidx.compose.material3.AlertDialog(
                onDismissRequest = { lastDeleted = null },
                title = { androidx.compose.material3.Text("已删除") },
                text = { androidx.compose.material3.Text("「${deleted.name}」已删除，是否撤销？") },
                confirmButton = {
                    androidx.compose.material3.TextButton(onClick = {
                        LocalTaskStore.upsert(this@MainActivity, deleted)
                        LocalReminder.rescheduleAll(this@MainActivity)
                        localTasks = LocalTaskStore.load(this@MainActivity)
                        lastDeleted = null
                    }) { androidx.compose.material3.Text("撤销") }
                },
                dismissButton = {
                    androidx.compose.material3.TextButton(onClick = { lastDeleted = null }) {
                        androidx.compose.material3.Text("确定")
                    }
                }
            )
        }
        // 首次启动的保活引导：叠加在任意页面上，点"去设置"跳系统应用详情。
        if (showPushGuide) {
            PushGuideDialog(
                onGoSettings = {
                    try {
                        val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
                            data = android.net.Uri.parse("package:" + packageName)
                        }
                        startActivity(intent)
                    } catch (_: Exception) {
                        Toast.makeText(this@MainActivity, "请在系统设置中允许衡序自启动与通知", Toast.LENGTH_LONG).show()
                    }
                    Preferences.markPushGuideShown(this@MainActivity)
                },
                onDismiss = { Preferences.markPushGuideShown(this@MainActivity); showPushGuide = false }
            )
        }
        // A200：系统剥离无障碍后前台醒目提示，一键跳系统无障碍设置（不静默失效）。
        AutoBookA11yGuard(this@MainActivity, startupFlowDone.value && !showPushGuide, resumeSignal.value) {
            try {
                startActivity(accessibilitySettingsIntent())
            } catch (_: Exception) {
                Toast.makeText(this@MainActivity, "请前往系统设置 > 无障碍 > 衡序开启", Toast.LENGTH_LONG).show()
            }
        }
        } // Box
    }
}
