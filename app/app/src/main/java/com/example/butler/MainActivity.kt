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
import com.example.butler.presentation.app.AppRootController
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
import com.example.butler.ui.HxHomeShell
import com.example.butler.ui.HxSplashOverlay
import com.example.butler.ui.PushGuideDialog
import com.example.butler.ui.ResultsScreen
import com.example.butler.ui.UndoBarHost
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
        // A366：升级前通用通知PendingIntent没有target，点开也直达现有本地任务，不再吞掉。
        return IncomingNotice(title, body, intent.getStringExtra(Notifier.EXTRA_CREATED_AT).orEmpty(),
            intent.getStringExtra(Notifier.EXTRA_TARGET).orEmpty().ifBlank { Notifier.TARGET_LOCAL_TASKS })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        incomingNotice.value = noticeFrom(intent)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState); StartupRecovery.onCreated(this)
        Preferences.seedFromBuildConfig(this, BuildConfig.GITHUB_REPO)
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
        // A380 修复：旧首页退路由；新外壳的选中 Tab 与任务页滚动位置提升到 AppRoot，
        // 编辑页/二级页与外壳是 when 互斥分支，返回后仍停在原 Tab 与原滑动位置（不再跳回第一屏）。
        val hxPagerState = rememberPagerState(initialPage = 0, pageCount = { 6 })
        val hxTasksScroll = remember { ScrollState(0) }
        // A380 开屏：状态提升到 AppRoot，冷启动播放一次；进出二级页/编辑页不重播。
        var splashDone by remember { mutableStateOf(false) }
        // A168/A186：提升态跨编辑保持；初值必须 1（天气）。
        val resultsPagerState = rememberPagerState(initialPage = 1, pageCount = { 5 })
        val cloudListState = rememberLazyListState()
        val c = remember {
            AppRootController(this@MainActivity, scope, incomingNotice, resumeSignal, startupFlowDone, { page -> resultsPagerState.requestScrollToPage(page) })
        }
        // A253：报告 WebView 池提升到 Activity 级（ReportWebHost.kt）。
        val reportWebHost = rememberReportWebHost(c.reports)
        LaunchedEffect(incomingNotice.value) { c.handleIncomingNotice() }
        LaunchedEffect(Unit) { c.loadOnLaunch() }
        LaunchedEffect(resumeSignal.value) { c.onResumeSignal() }
        LaunchedEffect(Unit) { c.collectNoticeEvents() }
        LaunchedEffect(Unit) { c.checkUpdateQuietly() }
        // 保活/通知引导弹窗：等系统引导走完 + 通知跳转处理完才弹（一次一个）。
        LaunchedEffect(startupFlowDone.value, incomingNotice.value, c.notices.size) { c.maybeShowPushGuide() }
        Box(Modifier.fillMaxSize()) {
            when {
                c.showGold -> GoldScreen(onBack = { c.closeGold() })
                c.showLocalConfig -> com.example.butler.ui.LocalConfigScreen({ c.closeLocalConfig() })
                c.showFinance -> FinanceScreen(onBack = { c.closeFinance() }, hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.financeFirstFrame)
                // A331：覆盖层排在 categoryRoute 前，关闭后回原分类页。
                c.showUpdate && c.updateInfo != null -> UpdateScreen(info = c.updateInfo!!, onClose = { c.closeUpdate() })
                c.showCloudEdit -> CloudTaskEditScreen(
                    editing = c.cloudEditing, allTasks = c.cloudTasks,
                    onSave = { task -> c.saveCloudTask(task) },
                    onCancel = { c.closeCloudEdit() }
                )
                c.showEdit -> TaskEditScreen(editing = c.editing, onSave = { task -> c.saveLocalTask(task) }, onCancel = { c.closeLocalEdit() })
                c.categoryRoute != null -> CategoryRouteScreen(
                    route = c.categoryRoute!!, localTasks = c.localTasks, updateInfo = c.updateInfo,
                    onBack = { c.categoryRoute = null },
                    onOpenResults = { c.openCategoryResults(1) },
                    onOpenPage = { p -> c.openCategoryResults(p) },
                    onOpenFinance = { c.openFinance() }, onOpenGold = { c.openGold() },
                    onOpenAutoBook = { c.openAutoBookSettings() },
                    onOpenLocalConfig = { c.openLocalConfig() },
                    onOpenCloudTasks = { c.openCategoryCloudTasks() },
                    onCheckUpdate = { c.checkUpdateNow() }, onOpenUpdate = { c.openUpdate() },
                    onAddLocal = { c.openAddLocal() }, onEditLocal = { c.openEditLocal(it) },
                    onDeleteLocal = { task -> c.deleteLocal(task) },
                    onToggleLocal = { task -> c.toggleLocal(task) }
                )
                c.showResults -> ResultsScreen(
                    tasks = c.cloudTasks, cloudReadError = c.cloudReadError, notices = c.notices, reports = c.reports, loading = c.loading,
                    refreshingKeys = c.refreshingKeys, liveWeather = c.liveWeather, liveWeatherTick = c.liveWeatherTick,
                    liveWeatherConsumedTick = c.liveWeatherConsumedTick, onLiveWeatherConsumed = { c.liveWeatherConsumedTick = it },
                    initialReportTab = c.jumpReport, initialTab = c.jumpTab, jumpToken = c.jumpToken,
                    hoistedPagerState = resultsPagerState, hoistedCloudListState = cloudListState,
                    hoistedWebPool = reportWebHost.pool, hoistedFirstFrame = reportWebHost.reportFirstFrame,
                    onBack = { c.backResults() },
                    onReportRefresh = { key -> c.refreshReport(key) },
                    onForceRefresh = { key -> c.forceRefreshFlight(key) },
                    onDismissNotice = { row -> c.dismissNotice(row) },
                    onClearNotices = { c.clearNotices() },
                    onEditCloud = { c.openEditCloud(it) },
                    onAddCloud = { c.openAddCloud() },
                    onDeleteCloud = { task -> c.deleteCloudTask(task) },
                    checkingUpdate = c.checkingUpdate,
                    onTestNotice = { c.sendTestNotice() }
                )
                else -> HxHomeShell(
                    localTasks = c.localTasks,
                    cloudTasks = c.cloudTasks,
                    reportPool = reportWebHost.pool,
                    financeFirstFrame = reportWebHost.financeFirstFrame,
                    onAddLocal = { c.openAddLocal() },
                    onEditLocal = { c.openEditLocal(it) },
                    onDeleteLocal = { task -> c.deleteLocal(task) },
                    onToggleLocal = { task -> c.toggleLocal(task) },
                    onAddCloud = { c.openAddCloud() },
                    onEditCloud = { c.openEditCloud(it) },
                    onDeleteCloud = { task -> c.deleteCloudTask(task) },
                    onOpenResults = { c.openResults() },
                    onOpenSettings = { c.openLocalConfig() },
                    onToggleTheme = onToggleTheme,
                    latestNotice = c.latestNotice,
                    dataUpdatedAt = c.dataUpdatedAt,
                    loading = c.loading,
                    cloudReadError = c.cloudReadError,
                    hoistedPagerState = hxPagerState,
                    tasksScrollState = hxTasksScroll,
                    onOpenNotice = { n -> c.openNoticeCard(n) },
                    onRefresh = { c.onHomeRefresh() },
                    onOpenNotices = { c.openNoticeFeed() },
                    onOpenCloudTasks = { c.openCloudTasks() },
                    onOpenCategory = { route -> c.openCategory(route) },
                    onOpenGold = { c.openGold() },
                    onOpenAutoBook = { c.openAutoBookSettings() },
                    onCheckUpdate = c::checkUpdateNow,
                    onOpenCredentials = { c.openCloudCredentials() },
                    onOpenGesture = { c.openGestureSettings() }
                )
            }
            // A380 开屏动画：衡序艺术字淡入放大→停留→整层淡出；盖住任意冷启动根页（外壳/通知直达页），
            // 一次 Activity 生命周期只播一次，位于撤销条/保活引导之下。
            if (!splashDone) HxSplashOverlay { splashDone = true }
            // 删除后撤销条（UI 重构第一批：磨砂胶囊 + 倒计时环，等价替换原 AlertDialog；
            // 撤销/关闭仍走 controller 原链路 undoDeleteLocal / dismissUndoLocal，语义不变）。
            c.lastDeleted?.let { deleted ->
                UndoBarHost(
                    deleted = deleted,
                    onUndo = { c.undoDeleteLocal() },
                    onDismiss = { c.dismissUndoLocal() },
                    undoLabel = "撤销"
                )
            }
            // 首次启动的保活引导：叠加在任意页面上，点"去设置"跳系统应用详情。
            if (c.showPushGuide) {
                PushGuideDialog(onGoSettings = { c.goPushGuideSettings() }, onDismiss = { c.dismissPushGuide() })
            }
            // A200：系统剥离无障碍后前台醒目提示，一键跳系统无障碍设置（不静默失效）。
            AutoBookA11yGuard(this@MainActivity, startupFlowDone.value && !c.showPushGuide, resumeSignal.value) {
                try { startActivity(accessibilitySettingsIntent()) }
                catch (_: Exception) { Toast.makeText(this@MainActivity, "请前往系统设置 > 无障碍 > 衡序开启", Toast.LENGTH_LONG).show() }
            }
        } // Box
    }
}
