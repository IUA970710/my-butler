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
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.example.butler.data.CloudData
import com.example.butler.data.CloudResult
import com.example.butler.data.CloudSync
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
import com.example.butler.notify.LocalReminder
import com.example.butler.notify.Notifier
import com.example.butler.notify.PollWorker
import com.example.butler.notify.WeatherRecheckScheduler
import com.example.butler.ui.CloudTaskEditScreen
import com.example.butler.ui.HomeScreen
import com.example.butler.ui.PushGuideDialog
import com.example.butler.ui.ResultsScreen
import com.example.butler.ui.TaskEditScreen
import com.example.butler.ui.UpdateScreen
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** 护眼配色：浅色=豆绿柔光，深色=夜读深灰，跟随系统。 */
private val LightColors = lightColorScheme(
    primary = Color(0xFF4A6B57),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFDCE9DD),
    onPrimaryContainer = Color(0xFF2C3630),
    background = Color(0xFFF7FAF5),
    onBackground = Color(0xFF2C3630),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF2C3630),
    surfaceVariant = Color(0xFFEDF2EA),
    onSurfaceVariant = Color(0xFF5A665E),
    error = Color(0xFFC0554A)
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF7FB89A),
    onPrimary = Color(0xFF1B2024),
    primaryContainer = Color(0xFF2E3B33),
    onPrimaryContainer = Color(0xFFE2DDD2),
    background = Color(0xFF1B2024),
    onBackground = Color(0xFFE2DDD2),
    surface = Color(0xFF252B30),
    onSurface = Color(0xFFE2DDD2),
    surfaceVariant = Color(0xFF2E353B),
    onSurfaceVariant = Color(0xFFB6B0A3),
    error = Color(0xFFD98A7A)
)

/** 从通知栏点进来的那条推送内容，用于打开 APP 后直接弹详情。 */
private data class IncomingNotice(val title: String, val body: String, val createdAt: String, val target: String = "")

class MainActivity : ComponentActivity() {
    // 首启引导链是否走完（系统权限 + 精确闹钟）。Compose 层弹窗必须等它为 true，
    // 否则权限弹窗/设置页会和 Compose Dialog 叠加，用户一次看到好几个框。
    private val startupFlowDone = mutableStateOf(false)
    // 权限对话框关闭后才继续精确闹钟引导——两级系统 UI 串行，不并发跳转。
    private val requestNotif = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        try { ensureExactAlarm() } catch (e: Exception) {
            android.util.Log.w("ButlerStartup", "exact alarm guide: ${e.message}")
        }
        startupFlowDone.value = true
    }
    private val incomingNotice = mutableStateOf<IncomingNotice?>(null)

    private fun noticeFrom(intent: Intent?): IncomingNotice? {
        if (intent?.getBooleanExtra(Notifier.EXTRA_FROM_NOTIFICATION, false) != true) return null
        val title = intent.getStringExtra(Notifier.EXTRA_TITLE).orEmpty()
        if (title.isBlank() && intent.getStringExtra(Notifier.EXTRA_BODY).orEmpty().isBlank()) return null
        return IncomingNotice(
            title = title,
            body = intent.getStringExtra(Notifier.EXTRA_BODY).orEmpty(),
            createdAt = intent.getStringExtra(Notifier.EXTRA_CREATED_AT).orEmpty(),
            target = intent.getStringExtra(Notifier.EXTRA_TARGET).orEmpty()
        )
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        incomingNotice.value = noticeFrom(intent)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Preferences.seedFromBuildConfig(this, BuildConfig.GITHUB_TOKEN, BuildConfig.GITHUB_REPO)
        Notifier.ensureChannel(this)
        incomingNotice.value = noticeFrom(intent)
        // 权限请求延后到首帧渲染后，避免冷启动第一眼是系统弹窗/设置页（观感卡顿）。
        setContent {
            val dark = isSystemInDarkTheme()
            MaterialTheme(colorScheme = if (dark) DarkColors else LightColors) {
                AppRoot()
                incomingNotice.value?.let { detail ->
                    AlertDialog(
                        onDismissRequest = { incomingNotice.value = null },
                        title = { Text(detail.title, fontWeight = FontWeight.SemiBold) },
                        text = {
                            Column {
                                if (detail.createdAt.isNotBlank()) {
                                    Text(
                                        detail.createdAt,
                                        style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                }
                                Text(
                                    detail.body,
                                    modifier = Modifier.padding(top = 8.dp),
                                    color = MaterialTheme.colorScheme.onSurface
                                )
                            }
                        },
                        confirmButton = {
                            TextButton(onClick = { incomingNotice.value = null }) {
                                Text(if (detail.target.isNotBlank()) "查看报告" else "知道了")
                            }
                        }
                    )
                }
            }
        }
        // 首帧完成后再请求权限与排后台任务，避免阻塞首屏。
        // 引导串行：需要通知权限时先弹权限框，其回调里再跳精确闹钟设置页，
        // 两者都走完才置 startupFlowDone，Compose 弹窗据此延后，杜绝多框叠加。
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
            try { ForegroundPollService.start(this@MainActivity) } catch (_: Exception) { }
        }
        lifecycleScope.launch {
            // 启动期的排程失败只影响"到点提醒"，绝不能让冷启动闪退。
            try {
                withContext(Dispatchers.IO) {
                    LocalReminder.rescheduleAll(this@MainActivity)
                    PollWorker.schedule(this@MainActivity)
                    PollWorker.triggerNow(this@MainActivity)
                    val plan = CloudData.loadWeatherPlan(this@MainActivity)
                    WeatherRecheckScheduler.schedule(this@MainActivity, plan)
                }
            } catch (e: Exception) {
                android.util.Log.w("ButlerStartup", "schedule init failed: ${e.message}")
            }
        }
    }

    override fun onResume() {
        super.onResume()
        // 回到前台立刻补拉一次：国产 ROM 节流 WorkManager 时，用户点开 APP
        // 仍能拿到刚发布的机票命中（台账去重，不会重复弹）。
        try { PollWorker.triggerNow(this) } catch (_: Exception) { }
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
            Toast.makeText(this, "请在设置中允许「昊动」使用精确闹钟，以保证到点提醒", Toast.LENGTH_LONG).show()
        }
    }

    @Composable
    private fun AppRoot() {
        val scope = rememberCoroutineScope()
        var localTasks by remember { mutableStateOf(LocalTaskStore.load(this@MainActivity)) }
        var editing by remember { mutableStateOf<LocalTask?>(null) }
        var showEdit by remember { mutableStateOf(false) }
        var showResults by remember { mutableStateOf(false) }

        var cloudTasks by remember { mutableStateOf<List<CloudTask>>(emptyList()) }
        var notices by remember { mutableStateOf<List<NoticeRow>>(emptyList()) }
        var reports by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
        var loading by remember { mutableStateOf(false) }
        var loaded by remember { mutableStateOf(false) }
        var cloudEditing by remember { mutableStateOf<CloudTask?>(null) }
        var showCloudEdit by remember { mutableStateOf(false) }
        var jumpReport by remember { mutableStateOf(-1) }  // 通知点击跳转的报告 tab：-1=不跳
        var jumpTab by remember { mutableStateOf(-1) }     // 首页卡片跳转的顶层 tab：-1=不跳，2=云端任务
        var updateInfo by remember { mutableStateOf<UpdateInfo?>(null) }
        var showUpdate by remember { mutableStateOf(false) }
        var showPushGuide by remember { mutableStateOf(false) }
        var startupDialogShown by remember { mutableStateOf(false) }
        var lastDeleted by remember { mutableStateOf<com.example.butler.data.LocalTask?>(null) }

        // 从通知栏/测试弹窗/通知卡点进来：target 非空 → 直接跳对应报告页，不弹中间详情窗。
        // target 为空（未知类型）→ 保留 incomingNotice 弹"知道了"兜底。
        LaunchedEffect(incomingNotice.value) {
            incomingNotice.value?.let { d ->
                if (d.target.isNotBlank()) {
                    jumpReport = when (d.target) {
                        "etf" -> 1; "flight" -> 2; else -> 0  // weather 或未知 → 天气
                    }
                    jumpTab = -1                  // 通知跳转走报告 tab，不覆盖首页卡片跳来的云端任务 tab
                    showResults = true
                    incomingNotice.value = null   // 直接跳转，不再显示中间 AlertDialog
                }
            }
        }

        // 启动即加载（不再等进结果页）：首页统计/未读卡/数据截至从冷启动就有值，
        // 本地缓存先秒开、后台再刷新，杜绝"卡 0"错觉。
        LaunchedEffect(Unit) {
            loadCloudData(
                onStart = { loading = true },
                onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                onDone = { t, n, r ->
                    cloudTasks = t; notices = n; reports = r; loading = false
                }
            )
            // 保活引导不再一上来就弹：等系统引导链走完、且没有通知详情 occupied 时，
            // 由下面的串行 LaunchedEffect 决定，避免"权限框 + 设置页 + 引导框"叠加。
        }

        // 启动时静默检查新版本；异常在 UpdateRepository 内吞掉，绝不影响首帧（P0 铁律）。
        LaunchedEffect(Unit) {
            val info = withContext(Dispatchers.IO) { UpdateRepository.check(this@MainActivity) }
            updateInfo = info
        }

        // 冷启动拿到未读通知后，弹一次应用内提醒（通知栏被清/被杀时也能看到）。
        // 前置：系统引导链走完 + 无更高优先级的通知点击详情。
        // 不设 target：纯提醒，关闭即可；要看详情点首页未读卡或通知栏直达。
        LaunchedEffect(notices, startupFlowDone.value) {
            if (startupFlowDone.value && !startupDialogShown && notices.isNotEmpty() &&
                !showResults && incomingNotice.value == null) {
                startupDialogShown = true
                incomingNotice.value = IncomingNotice(
                    title = notices.first().title,
                    body = notices.first().body,
                    createdAt = notices.first().created_at
                )
            }
        }

        // 保活/通知引导弹窗：等系统引导走完 + 通知详情弹窗已关闭后才弹（一次一个）。
        LaunchedEffect(startupFlowDone.value, incomingNotice.value, notices.size) {
            if (startupFlowDone.value && incomingNotice.value == null &&
                !Preferences.isPushGuideShown(this@MainActivity)) {
                showPushGuide = true
            }
        }

        // 派生值缓存：只在 notices 变化时重算，避免每次重组遍历整个列表。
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
            showUpdate && updateInfo != null -> UpdateScreen(
                info = updateInfo!!,
                onClose = { showUpdate = false; updateInfo = null }
            )
            showCloudEdit -> CloudTaskEditScreen(
                editing = cloudEditing,
                onSave = { task ->
                    val next = if (cloudEditing == null) cloudTasks + task
                    else cloudTasks.map { if (it.id == cloudEditing?.id) task else it }
                    showCloudEdit = false
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        val reason = Preferences.getLastCloudSaveError(this@MainActivity)
                        Toast.makeText(
                            this@MainActivity,
                            if (ok) "云端任务已保存，下次触发生效" else "保存失败：$reason",
                            Toast.LENGTH_LONG
                        ).show()
                        if (ok) loadCloudData(onStart = {}, onCache = { _, _, _ -> }, onDone = { t, n, r ->
                            cloudTasks = t; notices = n; reports = r
                        })
                    }
                },
                onCancel = { showCloudEdit = false }
            )
            showEdit -> TaskEditScreen(
                editing = editing,
                onSave = { task ->
                    LocalTaskStore.upsert(this@MainActivity, task)
                    LocalReminder.rescheduleAll(this@MainActivity)
                    localTasks = LocalTaskStore.load(this@MainActivity)
                    showEdit = false
                    if (task.syncToCloud) {
                        scope.launch {
                            val ok = withContext(Dispatchers.IO) {
                                CloudSync.push(this@MainActivity, LocalTaskStore.load(this@MainActivity))
                            }
                            Toast.makeText(this@MainActivity, if (ok) "已同步到云端" else "云端同步失败，提醒仍在本机生效", Toast.LENGTH_SHORT).show()
                        }
                    }
                },
                onCancel = { showEdit = false }
            )
            showResults -> ResultsScreen(
                tasks = cloudTasks,
                notices = notices,
                reports = reports,
                loading = loading,
                initialReportTab = jumpReport,
                initialTab = jumpTab,
                onBack = { showResults = false; jumpReport = -1; jumpTab = -1 },
                onReload = {
                    loadCloudData(
                        onStart = { loading = true },
                        onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                        onDone = { t, n, r ->
                            cloudTasks = t; notices = n; reports = r; loading = false
                        }
                    )
                },
                onDismissNotice = { row ->
                    notices = notices.filterNot { it.id == row.id }
                    Preferences.addHiddenNoticeIds(this@MainActivity, listOf(row.id))
                },
                onClearNotices = {
                    Preferences.addHiddenNoticeIds(this@MainActivity, notices.map { it.id })
                    notices = emptyList()
                    Toast.makeText(this@MainActivity, "已清空当前动态，云端记录保留", Toast.LENGTH_SHORT).show()
                },
                onEditCloud = { cloudEditing = it; showCloudEdit = true },
                onAddCloud = { cloudEditing = null; showCloudEdit = true },
                onDeleteCloud = { task ->
                    val next = cloudTasks.filterNot { it.id == task.id }
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        val reason = Preferences.getLastCloudSaveError(this@MainActivity)
                        Toast.makeText(
                            this@MainActivity,
                            if (ok) "云端任务已删除" else "删除失败：$reason",
                            Toast.LENGTH_LONG
                        ).show()
                        if (!ok) cloudTasks = cloudTasks + task
                    }
                },
                onTestNotice = {
                    scope.launch {
                        val n = withContext(Dispatchers.IO) { NoticeRepository(this@MainActivity).latest() }
                        if (n == null) {
                            Toast.makeText(this@MainActivity, "读取通知失败，请检查网络", Toast.LENGTH_SHORT).show()
                        } else {
                            Notifier.show(this@MainActivity, n.id.hashCode() + 9999, n.title, n.body,
                                createdAt = n.created_at, target = Notifier.targetForTitle(n.title))
                            Toast.makeText(this@MainActivity, "已推送一条测试通知", Toast.LENGTH_SHORT).show()
                        }
                    }
                },
                onCheckUpdate = {
                    scope.launch {
                        val info = withContext(Dispatchers.IO) { UpdateRepository.check(this@MainActivity) }
                        if (info == null) {
                            Toast.makeText(this@MainActivity, "已是最新版本", Toast.LENGTH_SHORT).show()
                        } else {
                            updateInfo = info
                            showUpdate = true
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
                    incomingNotice.value = IncomingNotice(n.title, n.body, n.created_at,
                        target = Notifier.targetForTitle(n.title))
                },
                onRefresh = {
                    loadCloudData(
                        onStart = { loading = true },
                        onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                        onDone = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false }
                    )
                },
                onOpenResults = { showResults = true; jumpTab = -1 },
                onOpenCloudTasks = { showResults = true; jumpTab = 2; jumpReport = -1 },
                onAdd = { editing = null; showEdit = true },
                onEdit = { editing = it; showEdit = true },
                onDelete = { task ->
                    LocalTaskStore.delete(this@MainActivity, task.id)
                    LocalReminder.cancel(this@MainActivity, task)
                    localTasks = LocalTaskStore.load(this@MainActivity)
                    lastDeleted = task   // 撤销条出现；点撤销则恢复并重排闹钟
                    scope.launch {
                        withContext(Dispatchers.IO) {
                            CloudSync.push(this@MainActivity, LocalTaskStore.load(this@MainActivity))
                        }
                    }
                },
                onToggle = { task ->
                    val updated = task.copy(enabled = !task.enabled)
                    LocalTaskStore.upsert(this@MainActivity, updated)
                    LocalReminder.rescheduleAll(this@MainActivity)
                    localTasks = LocalTaskStore.load(this@MainActivity)
                },
                onSync = { task ->
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) {
                            val all = LocalTaskStore.load(this@MainActivity)
                            val updated = all.map { if (it.id == task.id) it.copy(syncToCloud = !it.syncToCloud) else it }
                            LocalTaskStore.save(this@MainActivity, updated)
                            CloudSync.push(this@MainActivity, updated)
                        }
                        localTasks = LocalTaskStore.load(this@MainActivity)
                        Toast.makeText(this@MainActivity, if (ok) "云端备份已更新" else "同步失败，请检查网络", Toast.LENGTH_SHORT).show()
                    }
                },
                updateInfo = updateInfo,
                onOpenUpdate = { showUpdate = true }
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
                        Toast.makeText(this@MainActivity, "请在系统设置中允许昊动自启动与通知", Toast.LENGTH_LONG).show()
                    }
                    Preferences.markPushGuideShown(this@MainActivity)
                },
                onDismiss = { Preferences.markPushGuideShown(this@MainActivity); showPushGuide = false }
            )
        }
        } // Box
    }

    /** 缓存里的报告 URI（不联网），供结果页秒开。 */
    private fun cachedReports(): Map<String, String> = mapOf(
        "weather" to CloudData.cachedReportUri(this, "weather"),
        "etf" to CloudData.cachedReportUri(this, "etf"),
        "flight" to CloudData.cachedReportUri(this, "flight")
    )

    /**
     * 过滤执行动态：本地隐藏的卡片 + 首次安装基线之前的历史通知都不显示。
     * 新装/首次运行时把当时云端最新通知时间记为水位，之后的"新动态"才进列表；
     * 这样新安装打开执行动态是空的，后续有动态再正常显示。云端数据完全不动。
     */
    private fun visibleNotices(all: List<NoticeRow>): List<NoticeRow> {
        if (all.isEmpty()) return emptyList()
        val hidden = Preferences.getHiddenNoticeIds(this)
        var baseline = Preferences.getNoticeBaseline(this)
        if (baseline.isBlank()) {
            // 首次安装/升级：当前全部通知视为历史，只记水位，不显示。
            baseline = all.maxOf { it.created_at }
            Preferences.setNoticeBaseline(this, baseline)
            return emptyList()
        }
        // created_at 为 ISO-8601（2026-11-25T22:17:38+08:00），字典序即时间序。
        return all.filter { it.created_at > baseline && it.id !in hidden }
    }

    /** 并行拉取云端数据与三份报告，全部在 IO 线程，避免点击卡顿。 */
    private fun loadCloudData(
        onStart: () -> Unit,
        onCache: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit,
        onDone: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit
    ) {
        onStart()
        lifecycleScope.launch {
            // 缓存快照提到 try 外，异常兜底时也能取到，避免清零 UI（"云端任务 0"老问题）。
            var snap: com.example.butler.data.CloudSnapshot? = null
            // 全程兜底：缓存损坏/网络异常只允许退化为"上次缓存"，绝不能崩到首屏之外。
            try {
                // 第一阶段：本地缓存立即上屏，避免等待网络时的空白/转圈。
                snap = withContext(Dispatchers.IO) { CloudData.cachedSnapshot(this@MainActivity) }
                if (snap != null && (snap.tasks.isNotEmpty() || snap.notices.isNotEmpty())) {
                    onCache(snap.tasks, visibleNotices(snap.notices), cachedReports())
                }
                // 第二阶段：后台并行拉取最新数据并刷新缓存。
                val result = coroutineScope {
                    val t = async(Dispatchers.IO) { CloudTaskStore.load(this@MainActivity) }
                    val n = async(Dispatchers.IO) { CloudData.loadNotices(this@MainActivity) }
                    val w = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "weather") }
                    val e = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "etf") }
                    val f = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "flight") }
                    val plan = async(Dispatchers.IO) { CloudData.loadWeatherPlan(this@MainActivity) }
                    val tasks = t.await()
                    // 拉取失败时保留上次成功的通知缓存，绝不写空快照覆盖本地数据。
                    val notices = when (val nr = n.await()) {
                        is CloudResult.Success -> nr.data
                        is CloudResult.Failure -> snap?.notices ?: emptyList()
                    }
                    val reports = mapOf("weather" to w.await(), "etf" to e.await(), "flight" to f.await())
                    withContext(Dispatchers.IO) { CloudData.saveSnapshot(this@MainActivity, tasks, notices) }
                    // 用早晨窗口计划排"窗口前 1 小时"本地核准闹钟（完全不依赖电脑）。
                    WeatherRecheckScheduler.schedule(this@MainActivity, plan.await())
                    Triple(tasks, visibleNotices(notices), reports)
                }
                onDone(result.first, result.second, result.third)
            } catch (e: Exception) {
                android.util.Log.w("ButlerCloud", "load failed, keep cached UI: ${e.message}")
                // 异常兜底保留上次缓存，不清空——否则首页又显示"云端任务 0"（老问题变种）。
                val s = snap
                onDone(
                    s?.tasks ?: emptyList(),
                    s?.notices?.let { visibleNotices(it) } ?: emptyList(),
                    cachedReports()
                )
            }
        }
    }
}
