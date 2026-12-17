# 昊动 APP · 性能问题只读评审包

> 生成时间：2026-11-25
> 用途：请资深移动端开发工程师对已完成的卡顿优化做**独立只读评审**。
> **重要：你是评审者，不要修改任何代码、不要生成补丁文件。只输出问题清单与建议。**

---

## 0. 你的评审任务（请严格遵守）

- **只读**：不要修改仓库里的任何文件，不要写回代码。只给出文字评审意见。
- **聚焦点**：卡顿 / 界面延迟 / 加载慢 / 内存占用 / 启动速度 / 切页流畅度。
- **输出格式**：按严重度分组，每条给出 `严重度 | 文件:行号 | 问题描述 | 具体建议`，最后给一个总体判断：当前方案是否是最优解，若否，给出你认为更好的方案。
- **欢迎挑刺**：我需要的是真实的问题，不是客套的认可。如果你认为我的方案有硬伤，请直接指出。

---

## 1. 项目一句话定位

把用户电脑上的 6 个定时任务迁到手机：`GitHub Actions` 云端定时执行 → 写私有仓库 JSON → Android APP 轮询通知 + 展示报告。**0 费用**（无服务器、无付费推送）。

项目根目录：`C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler`
（若你有文件系统访问权，可按需查看完整源码；本包已内联全部关键文件。）

## 2. 用户核心场景（这是体验验收标准）

每天早晨手机弹通知 → 用户点通知进 APP → 立即看到三份报告：ETF 份额/净申赎/融资余额、骑行开窗晾晒建议与天气数据、机票监控结果。窗口临近约 1 小时再核准一次天气变化。机票无目标价时静默。

用户实测反馈（原话）：**"更新最新版 APP 简单试用，还是卡顿严重，点开东西显示延迟明显，加载也慢。"**

## 3. 架构与约束

- **薄客户端**：APP 不做业务判断，只轮询通知 + 展示结果；调度/执行/重试/幂等全在 Python 后端（`backend/src/butler/`）。
- **任务注册表**：`backend/config/tasks.json`，加任务只改 JSON 不改代码。现有 6 个任务：weather_daily(8:35)、etf_daily(8:30)、flight_1400/2330/0100、watchdog(20:00)。
- **数据通道**：私有仓库 `IUA970710/my-butler`，APP 用内置 token 直读 GitHub Contents API，读 `backend/data/notifications/notices.json` 和 `backend/data/reports/{weather,etf,flight}.html`。
- **通知去重**：本地水位 `lastNoticeId`；水位指向记录被 500 条上限挤掉时有兜底。
- **技术栈**：Kotlin + Jetpack Compose + Material3 + WorkManager + AlarmManager + WebView；Gradle Kotlin DSL；本机无 Android SDK，APK 由 GitHub Actions 云端构建。
- **硬约束**：0 费用、首次不用手动填 token、不要紫色、浅色豆绿柔光/深色夜读深灰/跟随系统、无指令输入框、任务可增删改、后续扩展饮食/运动/身体数据。

## 4. 性能问题的定位过程（实测，非推测）

1. 检查报告文件体量：`etf.html` **473KB** 且内嵌整份 Chart.js（`chart.umd.js`）；weather/flight 较小。
2. 原实现把 HTML 用 `Base64.encodeToString` 编码成约 **630KB 的 `data:text/html;base64,...` URI**，App 内每次切到"数据报告"标签，外层 `when(tab)` 会把 WebView **移出组合并销毁**；返回时重新编码、跨进程传递 630KB 字符串、重新解析执行整份 JS。这是"点开延迟明显"的直接来源。
3. 第一轮优化（commit `0145e52`）加了本地缓存快照，但**仍走 data URI**，只解决了重复下载，没解决渲染链路。
4. 第二轮优化（commit `72ccf89`）改成 `file://` 本地文件直读 + WebView/主标签常驻组合 + 启动减负。

## 5. 已做的两轮改动（完整 diff 见第 8 节）

**第一轮 `0145e52`**：Retrofit 改单例复用 OkHttp 连接池；结果页加两级缓存（任务/通知快照 + 报告 HTML）；修通知水位被截断导致的历史刷屏；修 weather 报告 404 回退失效；`triggerNow` 改唯一工作避免累积；删死代码 `ApiClient.kt` / `API_BASE_URL` / `TaskRow` 等。后端 11/11 pytest 通过。

**第二轮 `72ccf89`**：报告从 data URI 改 `file://`；三个报告 WebView 与三个主标签页常驻组合（`TabPage` + `ReportPanel`，用 alpha/zIndex 切可见性）；`onCreate` 闹钟重排/轮询注册移到 IO 线程。后端 11/11 通过，云端构建 `45640693501` success，新 APK 已交付。

## 6. 验证状态

- `python -m pytest tests/ -q`：**11 passed**。
- GitHub Actions 构建：run `45640693501` **success**（Kotlin 编译通过）。
- APK：`apk/haodong/昊动.apk`，约 11MB，SHA-256 前缀 `ed48cdd2`。

## 7. 请重点评审的问题清单

1. `file://` 直读本地 HTML 是否真的优于 data URI？是否有更好方案（AssetManager / 本地 HTTP 服务 / WebView preload / 预渲染）？
2. 三个 WebView + 三个主标签页**常驻组合**，内存与 CPU 代价是否过大？低端机 OOM 风险？用 `alpha(0f)` + `zIndex` 隐藏是否存在触摸穿透、无障碍问题、或隐藏页仍持续渲染浪费？
3. `loadCloudData` 并行 6 个网络请求 + 写文件缓存，首次冷启动仍要等 GitHub API（境外访问慢）。有无更优策略（ETag/条件请求、增量更新、后台预取、先显示骨架屏）？
4. Compose 重组范围是否过大？`incomingNotice` / `loading` / `reports` 状态变化会不会触发整棵树不必要重组？
5. `NoticeRepository` 水位逻辑、404 回退、单例 Retrofit 的线程安全是否正确？
6. `PollWorker` 15 分钟周期轮询 + `triggerNow` 唯一工作，是否省电？会不会漏通知或重复通知？
7. 是否有我遗漏的卡顿源：启动首帧、通知列表滚动、通知点击跳转、Chart.js 渲染、SharedPreferences 读取、WebView 生命周期与内存泄漏？
8. 有没有违反 Android 最佳实践的地方（网络在主线程、WebView 泄露、未清理的监听/协程）？

---

## 8. 完整 diff（两轮性能改动）

```diff
commit 72ccf8959fe81c57089234bd2a10987d129801b6
perf: 根治报告页卡顿 - file://直读 + WebView常驻 + 主线程减负


diff --git a/app/app/src/main/java/com/example/butler/MainActivity.kt b/app/app/src/main/java/com/example/butler/MainActivity.kt
index 47614a2..865cdb6 100644
--- a/app/app/src/main/java/com/example/butler/MainActivity.kt
+++ b/app/app/src/main/java/com/example/butler/MainActivity.kt
@@ -116,15 +116,16 @@ class MainActivity : ComponentActivity() {
                 requestNotif.launch(Manifest.permission.POST_NOTIFICATIONS)
             }
         }
-        // 初始化精确闹钟权限 + 重排本地任务 + 云端轮询
+        // 权限请求必须主线程；闹钟重排/轮询注册移到后台，避免阻塞首帧渲染。
         ensureExactAlarm()
-        LocalReminder.rescheduleAll(this)
-        PollWorker.schedule(this)
-        PollWorker.triggerNow(this)
-        // 启动时后台排窗口核准闹钟（读仓库里的天气窗口计划）。
         lifecycleScope.launch {
-            val plan = withContext(Dispatchers.IO) { CloudData.loadWeatherPlan(this@MainActivity) }
-            WeatherRecheckScheduler.schedule(this@MainActivity, plan)
+            withContext(Dispatchers.IO) {
+                LocalReminder.rescheduleAll(this@MainActivity)
+                PollWorker.schedule(this@MainActivity)
+                PollWorker.triggerNow(this@MainActivity)
+                val plan = CloudData.loadWeatherPlan(this@MainActivity)
+                WeatherRecheckScheduler.schedule(this@MainActivity, plan)
+            }
         }
 
         setContent {
diff --git a/app/app/src/main/java/com/example/butler/data/CloudData.kt b/app/app/src/main/java/com/example/butler/data/CloudData.kt
index bcbdcf1..9a60e84 100644
--- a/app/app/src/main/java/com/example/butler/data/CloudData.kt
+++ b/app/app/src/main/java/com/example/butler/data/CloudData.kt
@@ -93,27 +93,23 @@ object CloudData {
     private fun reportCacheFile(ctx: Context, name: String) =
         File(ctx.filesDir, "report_${name}.html")
 
-    private fun toDataUri(html: String): String {
-        if (html.isBlank()) return ""
-        val b64 = Base64.encodeToString(html.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
-        return "data:text/html;base64,$b64"
-    }
-
-    /** 读取本地缓存的报告，转成 WebView 可直接加载的 data URI（不联网），用于秒开。 */
-    fun cachedReportUri(ctx: Context, name: String): String = try {
+    /** 报告统一用 file:// 加载：WebView 直接读本地文件，避免把几百 KB HTML 编码成
+     *  data URI 再跨进程传递/解析（这是切标签卡顿的主因）。无缓存返回空串。 */
+    private fun reportFileUri(ctx: Context, name: String): String {
         val f = reportCacheFile(ctx, name)
-        toDataUri(if (f.exists()) f.readText(Charsets.UTF_8) else "")
-    } catch (e: Exception) {
-        ""
+        return if (f.exists() && f.length() > 0) "file://${f.absolutePath}" else ""
     }
 
-    /** 读取统一报告目录里的 HTML，转成 WebView 可直接加载的 data URI，并写入本地缓存。 */
+    /** 本地缓存报告 URI（不联网），用于秒开。 */
+    fun cachedReportUri(ctx: Context, name: String): String = reportFileUri(ctx, name)
+
     private fun readRawSafe(ctx: Context, path: String): String? = try {
         readRaw(ctx, path)
     } catch (e: Exception) {
         null
     }
 
+    /** 拉取最新报告写入本地文件，返回 file:// URI；失败时回退到已有缓存文件。 */
     fun loadReportHtml(ctx: Context, name: String = "weather"): String {
         // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
         val candidates = if (name == "weather") {
@@ -121,16 +117,13 @@ object CloudData {
         } else {
             listOf("backend/data/reports/$name.html")
         }
-        var html: String? = null
         for (path in candidates) {
-            html = readRawSafe(ctx, path)
-            if (!html.isNullOrBlank()) break
-        }
-        if (!html.isNullOrBlank()) {
-            try { reportCacheFile(ctx, name).writeText(html, Charsets.UTF_8) } catch (_: Exception) {}
+            val html = readRawSafe(ctx, path)
+            if (!html.isNullOrBlank()) {
+                try { reportCacheFile(ctx, name).writeText(html, Charsets.UTF_8) } catch (_: Exception) {}
+                break
+            }
         }
-        return toDataUri(if (html.isNullOrBlank()) {
-            try { reportCacheFile(ctx, name).readText(Charsets.UTF_8) } catch (_: Exception) { "" }
-        } else html)
+        return reportFileUri(ctx, name)
     }
 }
diff --git a/app/app/src/main/java/com/example/butler/ui/Screens.kt b/app/app/src/main/java/com/example/butler/ui/Screens.kt
index 172ca95..9a3563f 100644
--- a/app/app/src/main/java/com/example/butler/ui/Screens.kt
+++ b/app/app/src/main/java/com/example/butler/ui/Screens.kt
@@ -11,8 +11,10 @@ import androidx.compose.material3.*
 import androidx.compose.runtime.*
 import androidx.compose.ui.Alignment
 import androidx.compose.ui.Modifier
+import androidx.compose.ui.draw.alpha
 import androidx.compose.ui.draw.clip
 import androidx.compose.ui.graphics.Color
+import androidx.compose.ui.zIndex
 import androidx.compose.ui.text.font.FontWeight
 import androidx.compose.ui.unit.dp
 import androidx.compose.ui.viewinterop.AndroidView
@@ -326,19 +328,13 @@ fun ResultsScreen(
         }
         if (loading) {
             Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
-        } else when (tab) {
-            0 -> NoticeList(notices) { selectedNotice = it }
-            1 -> Column(Modifier.fillMaxSize()) {
-                TabRow(selectedTabIndex = reportTab) {
-                    Tab(selected = reportTab == 0, onClick = { reportTab = 0 }, text = { Text("天气") })
-                    Tab(selected = reportTab == 1, onClick = { reportTab = 1 }, text = { Text("ETF") })
-                    Tab(selected = reportTab == 2, onClick = { reportTab = 2 }, text = { Text("机票") })
-                }
-                val key = arrayOf("weather", "etf", "flight")[reportTab]
-                val label = arrayOf("天气日报", "ETF 看板", "机票监控")[reportTab]
-                ReportView(reports[key].orEmpty(), label)
+        } else {
+            // 三个页面常驻组合：切标签只改可见性，报告 WebView 不再销毁重建。
+            Box(Modifier.fillMaxSize()) {
+                TabPage(active = tab == 0) { NoticeList(notices) { selectedNotice = it } }
+                TabPage(active = tab == 1) { ReportPanel(reports, reportTab) { reportTab = it } }
+                TabPage(active = tab == 2) { CloudTaskList(tasks, onEditCloud, { pendingDelete = it }, onAddCloud) }
             }
-            2 -> CloudTaskList(tasks, onEditCloud, { pendingDelete = it }, onAddCloud)
         }
     }
     pendingDelete?.let { task ->
@@ -413,18 +409,69 @@ private fun NoticeList(notices: List<NoticeRow>, onOpen: (NoticeRow) -> Unit) {
     }
 }
 
+/** 常驻页面容器：非活动页透明且置于底层，保留内部 WebView/DOM，切换瞬时。 */
+@Composable
+private fun TabPage(active: Boolean, content: @Composable () -> Unit) {
+    Box(
+        Modifier
+            .fillMaxSize()
+            .zIndex(if (active) 1f else 0f)
+            .alpha(if (active) 1f else 0f)
+    ) { content() }
+}
+
+private val REPORT_KEYS = arrayOf("weather", "etf", "flight")
+private val REPORT_LABELS = arrayOf("天气日报", "ETF 看板", "机票监控")
+
+/**
+ * 报告面板：三个 WebView 常驻组合，切标签只改可见性，不销毁重建。
+ * 首次加载后 Chart.js 与 DOM 都留在内存里，再切回来是瞬时的。
+ */
 @Composable
-private fun ReportView(reportHtml: String, label: String = "报告") {
-    if (reportHtml.isBlank()) {
+private fun ReportPanel(reports: Map<String, String>, current: Int, onSelect: (Int) -> Unit) {
+    Column(Modifier.fillMaxSize()) {
+        TabRow(selectedTabIndex = current) {
+            REPORT_LABELS.forEachIndexed { idx, label ->
+                Tab(selected = current == idx, onClick = { onSelect(idx) }, text = { Text(label) })
+            }
+        }
+        Box(Modifier.fillMaxSize()) {
+            REPORT_KEYS.forEachIndexed { idx, key ->
+                val uri = reports[key].orEmpty()
+                val active = idx == current
+                Box(
+                    Modifier
+                        .fillMaxSize()
+                        .zIndex(if (active) 1f else 0f)
+                        .then(if (active) Modifier else Modifier.alpha(0f))
+                ) {
+                    ReportView(uri, REPORT_LABELS[idx])
+                }
+            }
+        }
+    }
+}
+
+/** 单个报告视图：file:// 本地文件直读；仅在 URI 变化时 loadUrl。 */
+@Composable
+private fun ReportView(reportUri: String, label: String = "报告") {
+    if (reportUri.isBlank()) {
         Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
             Text("$label 报告尚未生成，等待云端任务执行后自动出现", color = MaterialTheme.colorScheme.onSurfaceVariant)
         }
     } else {
         AndroidView(
-            // ETF 看板内嵌 Chart.js，需开启 JS 才能渲染图表。
-            factory = { ctx -> WebView(ctx).apply { settings.javaScriptEnabled = true; loadUrl(reportHtml) } },
+            // file:// 比 data URI 快很多：无需编码/跨进程传大字符串。ETF 内嵌 Chart.js 需开 JS。
+            factory = { ctx ->
+                WebView(ctx).apply {
+                    settings.javaScriptEnabled = true
+                    settings.allowFileAccess = true
+                    settings.domStorageEnabled = true
+                    loadUrl(reportUri)
+                }
+            },
             modifier = Modifier.fillMaxSize(),
-            update = { web -> if (web.url != reportHtml) web.loadUrl(reportHtml) }
+            update = { web -> if (web.url != reportUri) web.loadUrl(reportUri) }
         )
     }
 }

```

```diff
commit 0145e527919ded1d4563afc5a3c986fe1ccfcc16
perf: 优化APP加载性能与精简死代码


diff --git a/app/app/build.gradle.kts b/app/app/build.gradle.kts
index 47b69f3..bb971ab 100644
--- a/app/app/build.gradle.kts
+++ b/app/app/build.gradle.kts
@@ -13,8 +13,6 @@ android {
         targetSdk = 35
         versionCode = 1
         versionName = "0.1.0"
-        // 云端 API 地址，构建时可通过 -PapiBaseUrl 覆盖
-        buildConfigField("String", "API_BASE_URL", "\"${project.findProperty("apiBaseUrl") ?: "http://10.0.2.2:8000"}\"")
         // GitHub 只读 token 与仓库，构建时由 CI 从 Secret 注入；默认空，APP 内可手动配置
         buildConfigField("String", "GITHUB_TOKEN", "\"${project.findProperty("githubToken") ?: ""}\"")
         buildConfigField("String", "GITHUB_REPO", "\"${project.findProperty("githubRepo") ?: "IUA970710/my-butler"}\"")
diff --git a/app/app/src/main/java/com/example/butler/MainActivity.kt b/app/app/src/main/java/com/example/butler/MainActivity.kt
index e7f3d6b..47614a2 100644
--- a/app/app/src/main/java/com/example/butler/MainActivity.kt
+++ b/app/app/src/main/java/com/example/butler/MainActivity.kt
@@ -211,6 +211,7 @@ class MainActivity : ComponentActivity() {
                 loaded = true
                 loadCloudData(
                     onStart = { loading = true },
+                    onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                     onDone = { t, n, r ->
                         cloudTasks = t; notices = n; reports = r; loading = false
                     }
@@ -233,7 +234,7 @@ class MainActivity : ComponentActivity() {
                             if (ok) "云端任务已保存，下次触发生效" else "保存失败，请检查网络后重试",
                             Toast.LENGTH_SHORT
                         ).show()
-                        if (ok) loadCloudData(onStart = {}, onDone = { t, n, r ->
+                        if (ok) loadCloudData(onStart = {}, onCache = { _, _, _ -> }, onDone = { t, n, r ->
                             cloudTasks = t; notices = n; reports = r
                         })
                     }
@@ -268,6 +269,7 @@ class MainActivity : ComponentActivity() {
                 onReload = {
                     loadCloudData(
                         onStart = { loading = true },
+                        onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                         onDone = { t, n, r ->
                             cloudTasks = t; notices = n; reports = r; loading = false
                         }
@@ -338,13 +340,27 @@ class MainActivity : ComponentActivity() {
         }
     }
 
+    /** 缓存里的报告 URI（不联网），供结果页秒开。 */
+    private fun cachedReports(): Map<String, String> = mapOf(
+        "weather" to CloudData.cachedReportUri(this, "weather"),
+        "etf" to CloudData.cachedReportUri(this, "etf"),
+        "flight" to CloudData.cachedReportUri(this, "flight")
+    )
+
     /** 并行拉取云端数据与三份报告，全部在 IO 线程，避免点击卡顿。 */
     private fun loadCloudData(
         onStart: () -> Unit,
+        onCache: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit,
         onDone: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit
     ) {
         onStart()
         lifecycleScope.launch {
+            // 第一阶段：本地缓存立即上屏，避免等待网络时的空白/转圈。
+            val snap = withContext(Dispatchers.IO) { CloudData.cachedSnapshot(this@MainActivity) }
+            if (snap != null && (snap.tasks.isNotEmpty() || snap.notices.isNotEmpty())) {
+                onCache(snap.tasks, snap.notices, cachedReports())
+            }
+            // 第二阶段：后台并行拉取最新数据并刷新缓存。
             val result = coroutineScope {
                 val t = async(Dispatchers.IO) { CloudTaskStore.load(this@MainActivity) }
                 val n = async(Dispatchers.IO) { CloudData.loadNotices(this@MainActivity) }
@@ -352,10 +368,12 @@ class MainActivity : ComponentActivity() {
                 val e = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "etf") }
                 val f = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "flight") }
                 val plan = async(Dispatchers.IO) { CloudData.loadWeatherPlan(this@MainActivity) }
+                val tasks = t.await(); val notices = n.await()
                 val reports = mapOf("weather" to w.await(), "etf" to e.await(), "flight" to f.await())
+                withContext(Dispatchers.IO) { CloudData.saveSnapshot(this@MainActivity, tasks, notices) }
                 // 用早晨窗口计划排"窗口前 1 小时"本地核准闹钟（完全不依赖电脑）。
                 WeatherRecheckScheduler.schedule(this@MainActivity, plan.await())
-                Triple(t.await(), n.await(), reports)
+                Triple(tasks, notices, reports)
             }
             onDone(result.first, result.second, result.third)
         }
diff --git a/app/app/src/main/java/com/example/butler/data/ApiClient.kt b/app/app/src/main/java/com/example/butler/data/ApiClient.kt
deleted file mode 100644
index dd3764c..0000000
--- a/app/app/src/main/java/com/example/butler/data/ApiClient.kt
+++ /dev/null
@@ -1,53 +0,0 @@
-package com.example.butler.data
-
-import com.example.butler.BuildConfig
-import retrofit2.Retrofit
-import retrofit2.converter.gson.GsonConverterFactory
-import retrofit2.http.GET
-import retrofit2.http.POST
-import retrofit2.http.Query
-import retrofit2.http.Body
-
-data class Notice(
-    val id: String,
-    val decision_id: String,
-    val task_id: String,
-    val title: String,
-    val body: String,
-    val level: String,
-    val created_at: String,
-    val consumed: Boolean = false
-)
-
-data class UpdateResponse(
-    val notices: List<Notice>,
-    val server_time: String
-)
-
-data class TaskInfo(
-    val id: String,
-    val name: String,
-    val enabled: Boolean,
-    val cron: String,
-    val next_run: String,
-    val tags: List<String>
-)
-
-interface ButlerApi {
-    @GET("/api/updates")
-    suspend fun updates(@Query("since") since: String? = null): UpdateResponse
-
-    @POST("/api/updates/consume")
-    suspend fun consume(@Body ids: List<String>): Map<String, Any>
-
-    @GET("/api/tasks")
-    suspend fun tasks(): List<TaskInfo>
-
-    companion object {
-        fun create(): ButlerApi = Retrofit.Builder()
-            .baseUrl(BuildConfig.API_BASE_URL + "/")
-            .addConverterFactory(GsonConverterFactory.create())
-            .build()
-            .create(ButlerApi::class.java)
-    }
-}
diff --git a/app/app/src/main/java/com/example/butler/data/CloudData.kt b/app/app/src/main/java/com/example/butler/data/CloudData.kt
index ee835a3..bcbdcf1 100644
--- a/app/app/src/main/java/com/example/butler/data/CloudData.kt
+++ b/app/app/src/main/java/com/example/butler/data/CloudData.kt
@@ -4,9 +4,9 @@ import android.content.Context
 import android.util.Base64
 import com.google.gson.Gson
 import com.google.gson.reflect.TypeToken
+import java.io.File
 
 /** 云端只读数据模型（供结果页展示）。 */
-data class TaskRow(val id: String, val name: String, val enabled: Boolean, val cron: String)
 data class NoticeRow(
     val id: String,
     val title: String,
@@ -15,10 +15,32 @@ data class NoticeRow(
     val created_at: String
 )
 
-/** 云端只读数据加载：任务列表、执行动态、天气报告。全部在 IO 线程。 */
+/** 结果页轻量缓存快照：任务列表 + 执行动态（报告单独按文件缓存）。 */
+data class CloudSnapshot(val tasks: List<CloudTask>, val notices: List<NoticeRow>)
+
+/** 云端只读数据加载：执行动态、天气窗口计划、报告。全部在 IO 线程。 */
 object CloudData {
     private val gson = Gson()
     private val noticeType = object : TypeToken<List<NoticeRow>>() {}.type
+    private val snapshotType = object : TypeToken<CloudSnapshot>() {}.type
+    private const val SNAPSHOT_FILE = "cloud_snapshot.json"
+
+    /** 读取上次成功的任务+通知快照，无缓存返回 null。 */
+    fun cachedSnapshot(ctx: Context): CloudSnapshot? = try {
+        val f = File(ctx.filesDir, SNAPSHOT_FILE)
+        if (f.exists()) gson.fromJson<CloudSnapshot>(f.readText(Charsets.UTF_8), snapshotType) else null
+    } catch (e: Exception) {
+        null
+    }
+
+    /** 保存最新任务+通知快照，供下次秒开。 */
+    fun saveSnapshot(ctx: Context, tasks: List<CloudTask>, notices: List<NoticeRow>) {
+        try {
+            File(ctx.filesDir, SNAPSHOT_FILE).writeText(
+                gson.toJson(CloudSnapshot(tasks, notices)), Charsets.UTF_8
+            )
+        } catch (_: Exception) {}
+    }
 
     private fun repoParts(ctx: Context): Pair<String, String>? {
         val parts = Preferences.getRepo(ctx).split("/")
@@ -33,25 +55,6 @@ object CloudData {
         return String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
     }
 
-    fun loadTasks(ctx: Context): List<TaskRow> {
-        return try {
-            val raw = readRaw(ctx, "backend/config/tasks.json") ?: return emptyList()
-            val map = gson.fromJson(raw, Map::class.java)
-            @Suppress("UNCHECKED_CAST")
-            val arr = (map?.get("tasks") as? List<Map<String, Any>>) ?: emptyList()
-            arr.map {
-                TaskRow(
-                    id = it["id"]?.toString().orEmpty(),
-                    name = it["name"]?.toString().orEmpty(),
-                    enabled = it["enabled"] == true,
-                    cron = it["cron"]?.toString().orEmpty()
-                )
-            }
-        } catch (e: Exception) {
-            emptyList()
-        }
-    }
-
     fun loadNotices(ctx: Context): List<NoticeRow> {
         return try {
             val raw = readRaw(ctx, "backend/data/notifications/notices.json") ?: return emptyList()
@@ -87,20 +90,47 @@ object CloudData {
         }
     }
 
-    /** 读取统一报告目录里的 HTML，转成 WebView 可直接加载的 data URI。 */
+    private fun reportCacheFile(ctx: Context, name: String) =
+        File(ctx.filesDir, "report_${name}.html")
+
+    private fun toDataUri(html: String): String {
+        if (html.isBlank()) return ""
+        val b64 = Base64.encodeToString(html.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
+        return "data:text/html;base64,$b64"
+    }
+
+    /** 读取本地缓存的报告，转成 WebView 可直接加载的 data URI（不联网），用于秒开。 */
+    fun cachedReportUri(ctx: Context, name: String): String = try {
+        val f = reportCacheFile(ctx, name)
+        toDataUri(if (f.exists()) f.readText(Charsets.UTF_8) else "")
+    } catch (e: Exception) {
+        ""
+    }
+
+    /** 读取统一报告目录里的 HTML，转成 WebView 可直接加载的 data URI，并写入本地缓存。 */
+    private fun readRawSafe(ctx: Context, path: String): String? = try {
+        readRaw(ctx, path)
+    } catch (e: Exception) {
+        null
+    }
+
     fun loadReportHtml(ctx: Context, name: String = "weather"): String {
-        return try {
-            val path = if (name == "weather") {
-                // 兼容旧路径：优先新目录，回退到历史文件。
-                readRaw(ctx, "backend/data/reports/weather.html")
-                    ?: readRaw(ctx, "backend/data/report_mail.html")
-            } else {
-                readRaw(ctx, "backend/data/reports/$name.html")
-            } ?: return ""
-            val b64 = Base64.encodeToString(path.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
-            "data:text/html;base64,$b64"
-        } catch (e: Exception) {
-            ""
+        // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
+        val candidates = if (name == "weather") {
+            listOf("backend/data/reports/weather.html", "backend/data/report_mail.html")
+        } else {
+            listOf("backend/data/reports/$name.html")
+        }
+        var html: String? = null
+        for (path in candidates) {
+            html = readRawSafe(ctx, path)
+            if (!html.isNullOrBlank()) break
+        }
+        if (!html.isNullOrBlank()) {
+            try { reportCacheFile(ctx, name).writeText(html, Charsets.UTF_8) } catch (_: Exception) {}
         }
+        return toDataUri(if (html.isNullOrBlank()) {
+            try { reportCacheFile(ctx, name).readText(Charsets.UTF_8) } catch (_: Exception) { "" }
+        } else html)
     }
 }
diff --git a/app/app/src/main/java/com/example/butler/data/GitHubApi.kt b/app/app/src/main/java/com/example/butler/data/GitHubApi.kt
index 16a1fb7..3fc1c28 100644
--- a/app/app/src/main/java/com/example/butler/data/GitHubApi.kt
+++ b/app/app/src/main/java/com/example/butler/data/GitHubApi.kt
@@ -49,11 +49,16 @@ interface GitHubApi {
         private const val ACCEPT = "application/vnd.github+json"
         private const val VERSION = "2022-11-28"
 
-        fun create(): GitHubApi = Retrofit.Builder()
-            .baseUrl("https://api.github.com/")
-            .addConverterFactory(GsonConverterFactory.create())
-            .build()
-            .create(GitHubApi::class.java)
+        /** 全局单例：复用 OkHttp 连接池与线程池，避免每次请求重建 Retrofit 带来的握手开销。 */
+        private val instance: GitHubApi by lazy {
+            Retrofit.Builder()
+                .baseUrl("https://api.github.com/")
+                .addConverterFactory(GsonConverterFactory.create())
+                .build()
+                .create(GitHubApi::class.java)
+        }
+
+        fun create(): GitHubApi = instance
 
         suspend fun readContent(token: String, repo: String, path: String): GithubContent {
             val parts = repo.split("/")
diff --git a/app/app/src/main/java/com/example/butler/data/NoticeRepository.kt b/app/app/src/main/java/com/example/butler/data/NoticeRepository.kt
index 9ab9c96..aa182b9 100644
--- a/app/app/src/main/java/com/example/butler/data/NoticeRepository.kt
+++ b/app/app/src/main/java/com/example/butler/data/NoticeRepository.kt
@@ -4,72 +4,71 @@ import android.content.Context
 import android.util.Base64
 import com.google.gson.Gson
 import com.google.gson.reflect.TypeToken
+import java.text.SimpleDateFormat
+import java.util.Locale
+
+/** 云端通知条目，与 notices.json 字段一一对应。 */
+data class Notice(
+    val id: String,
+    val decision_id: String,
+    val task_id: String,
+    val title: String,
+    val body: String,
+    val level: String,
+    val created_at: String,
+    val consumed: Boolean = false
+)
 
 /** 从私有 GitHub 仓库读取通知，用本地水位去重，不写回仓库。 */
 class NoticeRepository(private val ctx: Context) {
-    private val api = GitHubApi.create()
-    private val gson = Gson()
-    private val noticeListType = object : TypeToken<List<Notice>>() {}.type
+    companion object {
+        private val API = GitHubApi.create()
+        private val GSON = Gson()
+        private val NOTICE_LIST_TYPE = object : TypeToken<List<Notice>>() {}.type
+        private const val ACCEPT = "application/vnd.github+json"
+        private const val VERSION = "2022-11-28"
+        private const val PATH = "backend/data/notifications/notices.json"
 
-    /** 拉取所有通知，按 created_at 升序，只返回水位之后的新通知。 */
-    suspend fun fetchNew(): List<Notice> {
+        /** minSdk 24 无 java.time，SimpleDateFormat 非线程安全，这里只在调用处同步使用。 */
+        private fun parseCreatedAt(value: String): Long = try {
+            SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US).parse(value)?.time ?: 0L
+        } catch (e: Exception) {
+            0L
+        }
+    }
+
+    private suspend fun readAll(): List<Notice> {
         val token = Preferences.getToken(ctx)
         require(token.isNotBlank()) { "未配置 GitHub token" }
-        val repo = Preferences.getRepo(ctx)
-        val parts = repo.split("/")
+        val parts = Preferences.getRepo(ctx).split("/")
         require(parts.size == 2) { "仓库格式应为 owner/repo" }
-
-        val content = api.getContent(
-            auth = "Bearer $token",
-            accept = "application/vnd.github+json",
-            version = "2022-11-28",
-            owner = parts[0],
-            repo = parts[1],
-            path = "backend/data/notifications/notices.json"
-        )
+        val content = API.getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], PATH)
         val raw = String(Base64.decode(content.content.replace("\n", ""), Base64.DEFAULT))
-        val all: List<Notice> = gson.fromJson(raw, noticeListType) ?: emptyList()
-        val sorted = all.sortedBy { it.created_at }
+        return GSON.fromJson<List<Notice>>(raw, NOTICE_LIST_TYPE) ?: emptyList()
+    }
 
+    /** 拉取所有通知，按 created_at 升序，只返回水位之后的新通知。 */
+    suspend fun fetchNew(): List<Notice> {
+        val sorted = readAll().sortedBy { it.created_at }
         val lastId = Preferences.getLastNoticeId(ctx)
-        val fresh = if (lastId.isBlank()) {
-            // 首次配置：只推送近 30 分钟内的通知，避免刚安装就被历史消息刷屏。
-            val cutoff = System.currentTimeMillis() - 30 * 60 * 1000L
+        val cutoff = System.currentTimeMillis() - 30 * 60 * 1000L
+        // 首次配置、或水位已被截断移出数组时，只推送近 30 分钟内的通知，避免历史消息刷屏。
+        val fresh = if (lastId.isBlank() || sorted.none { it.id == lastId }) {
             val recent = sorted.filter { parseCreatedAt(it.created_at) >= cutoff }
             sorted.lastOrNull()?.let { Preferences.setLastNoticeId(ctx, it.id) }
             recent
         } else {
             val lastIndex = sorted.indexOfFirst { it.id == lastId }
-            if (lastIndex >= 0) sorted.drop(lastIndex + 1) else sorted
+            sorted.drop(lastIndex + 1)
         }
         return fresh
     }
 
-    /** 解析 ISO8601 时间，失败时返回 0（视为历史通知）。兼容 minSdk 24。 */
-    private fun parseCreatedAt(value: String): Long = try {
-        java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", java.util.Locale.US)
-            .parse(value)?.time ?: 0L
-    } catch (e: Exception) {
-        0L
-    }
-
     /** 测试用：读取最新一条通知，不改动水位。 */
-    suspend fun latest(): Notice? {
-        val token = Preferences.getToken(ctx)
-        val parts = Preferences.getRepo(ctx).split("/")
-        if (token.isBlank() || parts.size != 2) return null
-        return try {
-            val content = api.getContent(
-                auth = "Bearer $token", accept = "application/vnd.github+json",
-                version = "2022-11-28", owner = parts[0], repo = parts[1],
-                path = "backend/data/notifications/notices.json"
-            )
-            val raw = String(Base64.decode(content.content.replace("\n", ""), Base64.DEFAULT))
-            val all: List<Notice> = gson.fromJson(raw, noticeListType) ?: emptyList()
-            all.maxByOrNull { parseCreatedAt(it.created_at) }
-        } catch (e: Exception) {
-            null
-        }
+    suspend fun latest(): Notice? = try {
+        readAll().maxByOrNull { parseCreatedAt(it.created_at) }
+    } catch (e: Exception) {
+        null
     }
 
     /** 标记已处理：把水位推进到最新一条。 */
diff --git a/app/app/src/main/java/com/example/butler/notify/PollWorker.kt b/app/app/src/main/java/com/example/butler/notify/PollWorker.kt
index e6f56a3..74ab5e1 100644
--- a/app/app/src/main/java/com/example/butler/notify/PollWorker.kt
+++ b/app/app/src/main/java/com/example/butler/notify/PollWorker.kt
@@ -2,6 +2,7 @@ package com.example.butler.notify
 
 import android.content.Context
 import androidx.work.ExistingPeriodicWorkPolicy
+import androidx.work.ExistingWorkPolicy
 import androidx.work.OneTimeWorkRequestBuilder
 import androidx.work.PeriodicWorkRequestBuilder
 import androidx.work.WorkManager
@@ -37,6 +38,7 @@ class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appCont
 
     companion object {
         private const val WORK_NAME = "butler_poll"
+        private const val WORK_NOW = "butler_poll_now"
 
         fun schedule(context: Context) {
             // 不设网络约束：本地提醒在无网时也要照常触发；云端拉取失败会自行 retry。
@@ -46,10 +48,13 @@ class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appCont
             )
         }
 
-        /** 立即执行一次轮询（APP 启动时调用，避免等 15 分钟）。 */
+        /** 立即执行一次轮询（APP 启动时调用，避免等 15 分钟）。
+         *  用唯一工作 + REPLACE：多次冷启动只保留最新一次，避免请求排队累积。 */
         fun triggerNow(context: Context) {
-            WorkManager.getInstance(context)
-                .enqueue(OneTimeWorkRequestBuilder<PollWorker>().build())
+            WorkManager.getInstance(context).enqueueUniqueWork(
+                WORK_NOW, ExistingWorkPolicy.REPLACE,
+                OneTimeWorkRequestBuilder<PollWorker>().build()
+            )
         }
     }
 }
diff --git a/app/app/src/main/java/com/example/butler/ui/Screens.kt b/app/app/src/main/java/com/example/butler/ui/Screens.kt
index 11b2c9e..172ca95 100644
--- a/app/app/src/main/java/com/example/butler/ui/Screens.kt
+++ b/app/app/src/main/java/com/example/butler/ui/Screens.kt
@@ -21,9 +21,6 @@ import com.example.butler.data.CloudTask
 import com.example.butler.data.CloudTaskStore
 import com.example.butler.data.LocalTask
 import com.example.butler.data.NoticeRow
-import com.example.butler.data.TaskRow
-import java.text.SimpleDateFormat
-import java.util.Calendar
 import java.util.Locale
 
 /** 薄客户端 GUI：只做数据呈现 + 本地任务管理，不做表单式云端输入。 */
diff --git a/backend/src/butler/runner.py b/backend/src/butler/runner.py
index fbfea05..88a8ace 100644
--- a/backend/src/butler/runner.py
+++ b/backend/src/butler/runner.py
@@ -4,7 +4,7 @@ from __future__ import annotations
 from datetime import datetime, timedelta
 
 from .executor import execute
-from .models import RunResult, TaskSpec, new_decision_id, now_cst
+from .models import RunResult, TaskSpec, now_cst
 from .observability import info, warn
 from .registry import Registry
 from .scheduler import due_tasks_with_slot, is_missed

```

---

## 9. 关键源码全文

### `app/app/src/main/java/com/example/butler/MainActivity.kt`

```kotlin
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
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Column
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
import com.example.butler.data.CloudSync
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LocalTaskStore
import com.example.butler.data.NoticeRepository
import com.example.butler.data.NoticeRow
import com.example.butler.data.Preferences
import com.example.butler.notify.LocalReminder
import com.example.butler.notify.Notifier
import com.example.butler.notify.PollWorker
import com.example.butler.notify.WeatherRecheckScheduler
import com.example.butler.ui.CloudTaskEditScreen
import com.example.butler.ui.HomeScreen
import com.example.butler.ui.ResultsScreen
import com.example.butler.ui.TaskEditScreen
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
    private val requestNotif = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }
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
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
                requestNotif.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        // 权限请求必须主线程；闹钟重排/轮询注册移到后台，避免阻塞首帧渲染。
        ensureExactAlarm()
        lifecycleScope.launch {
            withContext(Dispatchers.IO) {
                LocalReminder.rescheduleAll(this@MainActivity)
                PollWorker.schedule(this@MainActivity)
                PollWorker.triggerNow(this@MainActivity)
                val plan = CloudData.loadWeatherPlan(this@MainActivity)
                WeatherRecheckScheduler.schedule(this@MainActivity, plan)
            }
        }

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
    }

    /** Android 12+ 精确闹钟需用户授权，跳系统设置页一次即可。 */
    private fun ensureExactAlarm() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val am = getSystemService(ALARM_SERVICE) as AlarmManager
            if (!am.canScheduleExactAlarms()) {
                try {
                    startActivity(android.content.Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM))
                } catch (e: Exception) {
                    Toast.makeText(this, "请在设置中允许「昊动」使用精确闹钟，以保证到点提醒", Toast.LENGTH_LONG).show()
                }
            }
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
        var jumpReport by remember { mutableStateOf(-1) }  // 通知点击跳转目标：-1=不跳

        // 从通知栏点进来：直接打开结果页并跳到对应报告标签。
        LaunchedEffect(incomingNotice.value) {
            incomingNotice.value?.let { d ->
                if (d.target.isNotBlank()) {
                    jumpReport = when (d.target) {
                        "etf" -> 1; "flight" -> 2; else -> 0  // weather 或未知 → 天气
                    }
                    showResults = true
                }
            }
        }

        // 首次进入结果页并行加载三份数据，之后缓存复用。
        LaunchedEffect(showResults, loaded) {
            if (showResults && !loaded) {
                loaded = true
                loadCloudData(
                    onStart = { loading = true },
                    onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                    onDone = { t, n, r ->
                        cloudTasks = t; notices = n; reports = r; loading = false
                    }
                )
            }
        }

        when {
            showCloudEdit -> CloudTaskEditScreen(
                editing = cloudEditing,
                onSave = { task ->
                    val next = if (cloudEditing == null) cloudTasks + task
                    else cloudTasks.map { if (it.id == cloudEditing?.id) task else it }
                    showCloudEdit = false
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        Toast.makeText(
                            this@MainActivity,
                            if (ok) "云端任务已保存，下次触发生效" else "保存失败，请检查网络后重试",
                            Toast.LENGTH_SHORT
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
                onBack = { showResults = false; jumpReport = -1 },
                onReload = {
                    loadCloudData(
                        onStart = { loading = true },
                        onCache = { t, n, r -> cloudTasks = t; notices = n; reports = r; loading = false },
                        onDone = { t, n, r ->
                            cloudTasks = t; notices = n; reports = r; loading = false
                        }
                    )
                },
                onEditCloud = { cloudEditing = it; showCloudEdit = true },
                onAddCloud = { cloudEditing = null; showCloudEdit = true },
                onDeleteCloud = { task ->
                    val next = cloudTasks.filterNot { it.id == task.id }
                    cloudTasks = next
                    scope.launch {
                        val ok = withContext(Dispatchers.IO) { CloudTaskStore.save(this@MainActivity, next) }
                        Toast.makeText(
                            this@MainActivity,
                            if (ok) "云端任务已删除" else "删除失败，请检查网络后重试",
                            Toast.LENGTH_SHORT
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
                            Notifier.show(this@MainActivity, n.id.hashCode() + 9999, n.title, n.body, createdAt = n.created_at)
                            Toast.makeText(this@MainActivity, "已推送一条测试通知", Toast.LENGTH_SHORT).show()
                        }
                    }
                }
            )
            else -> HomeScreen(
                localTasks = localTasks,
                cloudTaskCount = cloudTasks.size,
                onOpenResults = { showResults = true },
                onAdd = { editing = null; showEdit = true },
                onEdit = { editing = it; showEdit = true },
                onDelete = { task ->
                    LocalTaskStore.delete(this@MainActivity, task.id)
                    LocalReminder.cancel(this@MainActivity, task)
                    localTasks = LocalTaskStore.load(this@MainActivity)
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
                }
            )
        }
    }

    /** 缓存里的报告 URI（不联网），供结果页秒开。 */
    private fun cachedReports(): Map<String, String> = mapOf(
        "weather" to CloudData.cachedReportUri(this, "weather"),
        "etf" to CloudData.cachedReportUri(this, "etf"),
        "flight" to CloudData.cachedReportUri(this, "flight")
    )

    /** 并行拉取云端数据与三份报告，全部在 IO 线程，避免点击卡顿。 */
    private fun loadCloudData(
        onStart: () -> Unit,
        onCache: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit,
        onDone: (List<CloudTask>, List<NoticeRow>, Map<String, String>) -> Unit
    ) {
        onStart()
        lifecycleScope.launch {
            // 第一阶段：本地缓存立即上屏，避免等待网络时的空白/转圈。
            val snap = withContext(Dispatchers.IO) { CloudData.cachedSnapshot(this@MainActivity) }
            if (snap != null && (snap.tasks.isNotEmpty() || snap.notices.isNotEmpty())) {
                onCache(snap.tasks, snap.notices, cachedReports())
            }
            // 第二阶段：后台并行拉取最新数据并刷新缓存。
            val result = coroutineScope {
                val t = async(Dispatchers.IO) { CloudTaskStore.load(this@MainActivity) }
                val n = async(Dispatchers.IO) { CloudData.loadNotices(this@MainActivity) }
                val w = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "weather") }
                val e = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "etf") }
                val f = async(Dispatchers.IO) { CloudData.loadReportHtml(this@MainActivity, "flight") }
                val plan = async(Dispatchers.IO) { CloudData.loadWeatherPlan(this@MainActivity) }
                val tasks = t.await(); val notices = n.await()
                val reports = mapOf("weather" to w.await(), "etf" to e.await(), "flight" to f.await())
                withContext(Dispatchers.IO) { CloudData.saveSnapshot(this@MainActivity, tasks, notices) }
                // 用早晨窗口计划排"窗口前 1 小时"本地核准闹钟（完全不依赖电脑）。
                WeatherRecheckScheduler.schedule(this@MainActivity, plan.await())
                Triple(tasks, notices, reports)
            }
            onDone(result.first, result.second, result.third)
        }
    }
}

```

### `app/app/src/main/java/com/example/butler/ui/Screens.kt`

```kotlin
package com.example.butler.ui

import android.webkit.WebView
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.zIndex
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.NoticeRow
import java.util.Locale

/** 薄客户端 GUI：只做数据呈现 + 本地任务管理，不做表单式云端输入。 */

private val DAY_LABELS = listOf("日", "一", "二", "三", "四", "五", "六")

/** 主看板：概览 + 本地提醒 + 云端任务。去掉了对话输入框。 */
@Composable
fun HomeScreen(
    localTasks: List<LocalTask>,
    cloudTaskCount: Int,
    onOpenResults: () -> Unit,
    onAdd: () -> Unit,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    onSync: (LocalTask) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize()) {
        // 顶部品牌栏
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("昊动", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.primary)
            Spacer(Modifier.weight(1f))
            Text("私人管家", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        }

        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)
        ) {
            // 概览卡
            Card(
                Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = cs.primaryContainer),
                shape = RoundedCornerShape(16.dp)
            ) {
                Row(Modifier.fillMaxWidth().padding(20.dp)) {
                    StatBlock("本地提醒", localTasks.count { it.enabled }.toString())
                    Spacer(Modifier.weight(1f))
                    StatBlock("已同步云端", localTasks.count { it.enabled && it.syncToCloud }.toString())
                    Spacer(Modifier.weight(1f))
                    StatBlock("云端任务", cloudTaskCount.toString())
                }
            }
            Spacer(Modifier.height(12.dp))
            Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("查看执行动态与报告")
            }
            Spacer(Modifier.height(20.dp))

            // 本地提醒
            SectionTitle("本地提醒（本机到点提醒）")
            if (localTasks.isEmpty()) {
                EmptyHint("还没有本地提醒，点右下角 ＋ 新建")
            } else {
                localTasks.forEach { task ->
                    LocalTaskCard(task, onEdit, onDelete, onToggle, onSync)
                    Spacer(Modifier.height(8.dp))
                }
            }
            Spacer(Modifier.height(16.dp))

            // 云端任务（只读）
            SectionTitle("云端任务（定时执行）")
            EmptyHint("原有的天气/ETF/机票/巡检任务由云端定时执行，可在「执行动态」里查看结果。")
            Spacer(Modifier.height(80.dp))
        }
    }

    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
        FloatingActionButton(
            onClick = onAdd,
            modifier = Modifier.padding(20.dp),
            containerColor = cs.primary,
            contentColor = cs.onPrimary
        ) { Text("＋", style = MaterialTheme.typography.headlineMedium) }
    }
    }
}

@Composable
private fun StatBlock(label: String, value: String) {
    val cs = MaterialTheme.colorScheme
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
        Text(label, style = MaterialTheme.typography.labelSmall, color = cs.onPrimaryContainer)
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(
        text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(bottom = 8.dp)
    )
}

@Composable
private fun EmptyHint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(vertical = 4.dp))
}

@Composable
private fun LocalTaskCard(
    task: LocalTask,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    onSync: (LocalTask) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Card(
        Modifier.fillMaxWidth().clickable { onEdit(task) },
        colors = CardDefaults.cardColors(containerColor = cs.surface),
        shape = RoundedCornerShape(12.dp),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(task.time, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = cs.primary)
                Spacer(Modifier.width(12.dp))
                Text(task.name, style = MaterialTheme.typography.titleMedium,
                    color = if (task.enabled) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Switch(checked = task.enabled, onCheckedChange = { onToggle(task) })
            }
            if (task.note.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(task.note, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(repeatLabel(task.repeatDays), style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                Text(
                    if (task.syncToCloud) "☁ 已同步" else "仅本机",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (task.syncToCloud) cs.primary else cs.onSurfaceVariant,
                    modifier = Modifier.clickable { onSync(task) }.padding(4.dp)
                )
                Spacer(Modifier.width(8.dp))
                Text("删除", style = MaterialTheme.typography.labelSmall, color = cs.error,
                    modifier = Modifier.clickable { onDelete(task) }.padding(4.dp))
            }
        }
    }
}

private fun repeatLabel(days: List<Int>): String = when {
    days.isEmpty() -> "每天"
    days.size == 7 -> "每天"
    days == listOf(1, 2, 3, 4, 5) -> "工作日"
    days == listOf(0, 6) -> "周末"
    else -> "每" + days.sorted().joinToString("、") { DAY_LABELS[it] }
}

/** 任务编辑页：名称、时间、重复、备注、开关、同步云端。 */
@Composable
fun TaskEditScreen(
    editing: LocalTask?,
    onSave: (LocalTask) -> Unit,
    onCancel: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    var name by remember { mutableStateOf(editing?.name ?: "") }
    var hour by remember { mutableStateOf(editing?.time?.split(":")?.getOrNull(0) ?: "08") }
    var minute by remember { mutableStateOf(editing?.time?.split(":")?.getOrNull(1) ?: "00") }
    var repeatDays by remember { mutableStateOf(editing?.repeatDays ?: emptyList()) }
    var note by remember { mutableStateOf(editing?.note ?: "") }
    var enabled by remember { mutableStateOf(editing?.enabled ?: true) }
    var sync by remember { mutableStateOf(editing?.syncToCloud ?: false) }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(if (editing == null) "新建提醒" else "编辑提醒", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurfaceVariant, modifier = Modifier.clickable { onCancel() }.padding(8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            Text("提醒时间", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(value = hour, onValueChange = { hour = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("时") }, modifier = Modifier.width(90.dp), singleLine = true)
                Text(":", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(horizontal = 8.dp))
                OutlinedTextField(value = minute, onValueChange = { minute = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("分") }, modifier = Modifier.width(90.dp), singleLine = true)
            }
            Spacer(Modifier.height(16.dp))
            Text("重复（不勾选=每天）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                DAY_LABELS.forEachIndexed { idx, label ->
                    val selected = idx in repeatDays
                    Box(
                        Modifier.size(38.dp).clip(RoundedCornerShape(19.dp))
                            .background(if (selected) cs.primary else cs.surfaceVariant)
                            .clickable {
                                repeatDays = if (idx in repeatDays) repeatDays - idx else repeatDays + idx
                            },
                        contentAlignment = Alignment.Center
                    ) {
                        Text(label, color = if (selected) cs.onPrimary else cs.onSurfaceVariant,
                            style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("备注（可选）") },
                modifier = Modifier.fillMaxWidth(), minLines = 2, maxLines = 4)
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用提醒", modifier = Modifier.weight(1f))
                Switch(checked = enabled, onCheckedChange = { enabled = it })
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.weight(1f)) {
                    Text("同步到云端备份")
                    Text("换机可恢复；提醒仍由本机执行", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
                Switch(checked = sync, onCheckedChange = { sync = it })
            }
            if (error.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = cs.error, style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(24.dp))
            Button(onClick = {
                val h = hour.toIntOrNull()
                val m = minute.toIntOrNull()
                when {
                    name.isBlank() -> error = "请填写任务名称"
                    h == null || h !in 0..23 -> error = "小时需在 0-23 之间"
                    m == null || m !in 0..59 -> error = "分钟需在 0-59 之间"
                    else -> {
                        error = ""
                        val time = String.format(Locale.getDefault(), "%02d:%02d", h, m)
                        onSave(
                            LocalTask(
                                id = editing?.id ?: "local-${System.currentTimeMillis()}",
                                name = name.trim(),
                                time = time,
                                repeatDays = repeatDays.sorted(),
                                note = note.trim(),
                                enabled = enabled,
                                syncToCloud = sync,
                                createdAt = editing?.createdAt ?: System.currentTimeMillis()
                            )
                        )
                    }
                }
            }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("保存")
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

/** 结果页：执行动态 + 天气报告。 */
@Composable
fun ResultsScreen(
    tasks: List<CloudTask>,
    notices: List<NoticeRow>,
    reports: Map<String, String>,
    loading: Boolean,
    onBack: () -> Unit,
    onReload: () -> Unit,
    onEditCloud: (CloudTask) -> Unit,
    onDeleteCloud: (CloudTask) -> Unit,
    onAddCloud: () -> Unit,
    onTestNotice: () -> Unit,
    initialReportTab: Int = -1
) {
    val cs = MaterialTheme.colorScheme
    var tab by remember { mutableStateOf(if (initialReportTab >= 0) 1 else 0) }
    var reportTab by remember { mutableStateOf(if (initialReportTab >= 0) initialReportTab else 0) }
    var pendingDelete by remember { mutableStateOf<CloudTask?>(null) }
    var selectedNotice by remember { mutableStateOf<NoticeRow?>(null) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("返回", color = cs.primary, modifier = Modifier.clickable { onBack() })
            Spacer(Modifier.weight(1f))
            Text("测试弹窗", color = cs.primary, modifier = Modifier.clickable { onTestNotice() }.padding(8.dp))
            Text("刷新", color = cs.primary, modifier = Modifier.clickable { onReload() }.padding(8.dp))
        }
        TabRow(selectedTabIndex = tab) {
            Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("执行动态") })
            Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("数据报告") })
            Tab(selected = tab == 2, onClick = { tab = 2 }, text = { Text("云端任务") })
        }
        if (loading) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        } else {
            // 三个页面常驻组合：切标签只改可见性，报告 WebView 不再销毁重建。
            Box(Modifier.fillMaxSize()) {
                TabPage(active = tab == 0) { NoticeList(notices) { selectedNotice = it } }
                TabPage(active = tab == 1) { ReportPanel(reports, reportTab) { reportTab = it } }
                TabPage(active = tab == 2) { CloudTaskList(tasks, onEditCloud, { pendingDelete = it }, onAddCloud) }
            }
        }
    }
    pendingDelete?.let { task ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("删除云端任务") },
            text = { Text("确定删除「${task.name}」吗？删除后云端将不再执行该任务。") },
            confirmButton = {
                TextButton(onClick = { onDeleteCloud(task); pendingDelete = null }) {
                    Text("删除", color = cs.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) { Text("取消") }
            }
        )
    }
    selectedNotice?.let { n ->
        AlertDialog(
            onDismissRequest = { selectedNotice = null },
            title = { Text(n.title) },
            text = {
                Column {
                    Text(n.body, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
                    Spacer(Modifier.height(8.dp))
                    Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    val reportTabHint = when {
                        n.title.contains("天气") -> "天气"
                        n.title.contains("ETF") -> "ETF"
                        n.title.contains("机票") -> "机票"
                        else -> ""
                    }
                    if (reportTabHint.isNotBlank()) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "完整数据请到「数据报告 → $reportTabHint」页查看",
                            style = MaterialTheme.typography.bodySmall, color = cs.primary
                        )
                    }
                }
            },
            confirmButton = { TextButton(onClick = { selectedNotice = null }) { Text("关闭") } }
        )
    }
}

@Composable
private fun NoticeList(notices: List<NoticeRow>, onOpen: (NoticeRow) -> Unit) {
    val cs = MaterialTheme.colorScheme
    if (notices.isEmpty()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Text("暂无执行记录", color = cs.onSurfaceVariant)
        }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        notices.forEach { n ->
            Card(Modifier.fillMaxWidth().padding(bottom = 8.dp).clickable { onOpen(n) },
                colors = CardDefaults.cardColors(containerColor = cs.surface), shape = RoundedCornerShape(12.dp)) {
                Column(Modifier.padding(14.dp)) {
                    Row {
                        Text(if (n.level == "error") "⚠ " else "• ", color = if (n.level == "error") cs.error else cs.primary)
                        Text(n.title, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(4.dp))
                    Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
            }
        }
    }
}

/** 常驻页面容器：非活动页透明且置于底层，保留内部 WebView/DOM，切换瞬时。 */
@Composable
private fun TabPage(active: Boolean, content: @Composable () -> Unit) {
    Box(
        Modifier
            .fillMaxSize()
            .zIndex(if (active) 1f else 0f)
            .alpha(if (active) 1f else 0f)
    ) { content() }
}

private val REPORT_KEYS = arrayOf("weather", "etf", "flight")
private val REPORT_LABELS = arrayOf("天气日报", "ETF 看板", "机票监控")

/**
 * 报告面板：三个 WebView 常驻组合，切标签只改可见性，不销毁重建。
 * 首次加载后 Chart.js 与 DOM 都留在内存里，再切回来是瞬时的。
 */
@Composable
private fun ReportPanel(reports: Map<String, String>, current: Int, onSelect: (Int) -> Unit) {
    Column(Modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = current) {
            REPORT_LABELS.forEachIndexed { idx, label ->
                Tab(selected = current == idx, onClick = { onSelect(idx) }, text = { Text(label) })
            }
        }
        Box(Modifier.fillMaxSize()) {
            REPORT_KEYS.forEachIndexed { idx, key ->
                val uri = reports[key].orEmpty()
                val active = idx == current
                Box(
                    Modifier
                        .fillMaxSize()
                        .zIndex(if (active) 1f else 0f)
                        .then(if (active) Modifier else Modifier.alpha(0f))
                ) {
                    ReportView(uri, REPORT_LABELS[idx])
                }
            }
        }
    }
}

/** 单个报告视图：file:// 本地文件直读；仅在 URI 变化时 loadUrl。 */
@Composable
private fun ReportView(reportUri: String, label: String = "报告") {
    if (reportUri.isBlank()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Text("$label 报告尚未生成，等待云端任务执行后自动出现", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    } else {
        AndroidView(
            // file:// 比 data URI 快很多：无需编码/跨进程传大字符串。ETF 内嵌 Chart.js 需开 JS。
            factory = { ctx ->
                WebView(ctx).apply {
                    settings.javaScriptEnabled = true
                    settings.allowFileAccess = true
                    settings.domStorageEnabled = true
                    loadUrl(reportUri)
                }
            },
            modifier = Modifier.fillMaxSize(),
            update = { web -> if (web.url != reportUri) web.loadUrl(reportUri) }
        )
    }
}

@Composable
private fun CloudTaskList(
    tasks: List<CloudTask>,
    onEdit: (CloudTask) -> Unit,
    onDelete: (CloudTask) -> Unit,
    onAdd: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        Button(onClick = onAdd, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
            Text("＋ 新增云端任务")
        }
        Spacer(Modifier.height(12.dp))
        if (tasks.isEmpty()) {
            Text("云端任务读取失败，请检查网络后刷新", color = cs.onSurfaceVariant)
        } else {
            tasks.forEach { t ->
                Card(Modifier.fillMaxWidth().padding(bottom = 8.dp),
                    colors = CardDefaults.cardColors(containerColor = cs.surface), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(if (t.enabled) "●" else "○", color = if (t.enabled) cs.primary else cs.onSurfaceVariant)
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text(t.name, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                                Text(
                                    "每天 ${CloudTaskStore.slotForCron(t.cron)} · ${if (t.enabled) "启用中" else "已停用"}",
                                    style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant
                                )
                            }
                        }
                        Spacer(Modifier.height(8.dp))
                        Row {
                            Text("编辑", color = cs.primary,
                                modifier = Modifier.clickable { onEdit(t) }.padding(4.dp))
                            Spacer(Modifier.width(16.dp))
                            Text("删除", color = cs.error,
                                modifier = Modifier.clickable { onDelete(t) }.padding(4.dp))
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(40.dp))
    }
}

/** 云端任务编辑页：只暴露用户可理解的字段，脚本配置由预设模板固定。 */
@Composable
fun CloudTaskEditScreen(
    editing: CloudTask?,
    onSave: (CloudTask) -> Unit,
    onCancel: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    var name by remember { mutableStateOf(editing?.name ?: "") }
    var notifyTitle by remember { mutableStateOf(editing?.notifyTitle ?: "") }
    var slot by remember {
        mutableStateOf(editing?.let { CloudTaskStore.slotForCron(it.cron) }?.takeIf { it != "自定义" } ?: "08:30")
    }
    var enabled by remember { mutableStateOf(editing?.enabled ?: true) }
    var preset by remember { mutableStateOf("weather") }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                if (editing == null) "新建云端任务" else "编辑云端任务",
                style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurfaceVariant, modifier = Modifier.clickable { onCancel() }.padding(8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            if (editing == null) {
                Text("任务类型（脚本配置由预设决定）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Row(Modifier.fillMaxWidth()) {
                    CloudTaskStore.PRESETS.take(2).forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { preset = key }, Modifier.weight(1f).padding(end = 4.dp))
                    }
                }
                Spacer(Modifier.height(4.dp))
                Row(Modifier.fillMaxWidth()) {
                    CloudTaskStore.PRESETS.drop(2).forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { preset = key }, Modifier.weight(1f).padding(start = 4.dp))
                    }
                }
                Spacer(Modifier.height(16.dp))
            } else {
                Text("任务类型：${presetLabel(editing)}（脚本配置不可修改）",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(16.dp))
            }

            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = notifyTitle, onValueChange = { notifyTitle = it },
                label = { Text("通知标题（留空则用任务名称）") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))

            Text("执行时间（仅支持云端已配置的档位）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            Row(Modifier.fillMaxWidth()) {
                CloudTaskStore.TIME_SLOTS.take(3).forEach { (label, _) ->
                    ChoiceChip(label, slot == label, { slot = label }, Modifier.weight(1f).padding(end = 4.dp))
                }
            }
            Spacer(Modifier.height(4.dp))
            Row(Modifier.fillMaxWidth()) {
                CloudTaskStore.TIME_SLOTS.drop(3).forEach { (label, _) ->
                    ChoiceChip(label, slot == label, { slot = label }, Modifier.weight(1f).padding(start = 4.dp))
                }
            }
            Spacer(Modifier.height(16.dp))

            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用任务", modifier = Modifier.weight(1f))
                Switch(checked = enabled, onCheckedChange = { enabled = it })
            }
            Spacer(Modifier.height(8.dp))
            Text("保存后下次触发即生效；新增任务会复用预设脚本，同类脚本建议只保留一个任务。",
                style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            if (error.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = cs.error, style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(24.dp))
            Button(onClick = {
                if (name.isBlank()) {
                    error = "请填写任务名称"
                } else {
                    error = ""
                    val saved = if (editing == null) {
                        CloudTaskStore.newFromPreset(preset, name.trim(), slot, enabled)
                    } else {
                        editing.copy(
                            name = name.trim(),
                            notifyTitle = notifyTitle.trim(),
                            cron = CloudTaskStore.cronForSlot(slot),
                            enabled = enabled
                        )
                    }
                    onSave(saved)
                }
            }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("保存")
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

@Composable
private fun ChoiceChip(
    text: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    Box(
        modifier.clip(RoundedCornerShape(18.dp))
            .background(if (selected) cs.primary else cs.surfaceVariant)
            .clickable { onClick() }
            .padding(vertical = 10.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(text, color = if (selected) cs.onPrimary else cs.onSurfaceVariant,
            style = MaterialTheme.typography.bodyMedium)
    }
}

private fun presetLabel(task: CloudTask): String = when (task.tags.firstOrNull()) {
    "weather" -> "天气日报"
    "etf" -> "ETF 看板"
    "flight" -> "机票监控"
    "watchdog" -> "任务巡检"
    else -> "自定义任务"
}

```

### `app/app/src/main/java/com/example/butler/data/CloudData.kt`

```kotlin
package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import java.io.File

/** 云端只读数据模型（供结果页展示）。 */
data class NoticeRow(
    val id: String,
    val title: String,
    val body: String,
    val level: String,
    val created_at: String
)

/** 结果页轻量缓存快照：任务列表 + 执行动态（报告单独按文件缓存）。 */
data class CloudSnapshot(val tasks: List<CloudTask>, val notices: List<NoticeRow>)

/** 云端只读数据加载：执行动态、天气窗口计划、报告。全部在 IO 线程。 */
object CloudData {
    private val gson = Gson()
    private val noticeType = object : TypeToken<List<NoticeRow>>() {}.type
    private val snapshotType = object : TypeToken<CloudSnapshot>() {}.type
    private const val SNAPSHOT_FILE = "cloud_snapshot.json"

    /** 读取上次成功的任务+通知快照，无缓存返回 null。 */
    fun cachedSnapshot(ctx: Context): CloudSnapshot? = try {
        val f = File(ctx.filesDir, SNAPSHOT_FILE)
        if (f.exists()) gson.fromJson<CloudSnapshot>(f.readText(Charsets.UTF_8), snapshotType) else null
    } catch (e: Exception) {
        null
    }

    /** 保存最新任务+通知快照，供下次秒开。 */
    fun saveSnapshot(ctx: Context, tasks: List<CloudTask>, notices: List<NoticeRow>) {
        try {
            File(ctx.filesDir, SNAPSHOT_FILE).writeText(
                gson.toJson(CloudSnapshot(tasks, notices)), Charsets.UTF_8
            )
        } catch (_: Exception) {}
    }

    private fun repoParts(ctx: Context): Pair<String, String>? {
        val parts = Preferences.getRepo(ctx).split("/")
        return if (parts.size == 2) parts[0] to parts[1] else null
    }

    private fun readRaw(ctx: Context, path: String): String? {
        val token = Preferences.getToken(ctx)
        val p = repoParts(ctx) ?: return null
        if (token.isBlank()) return null
        val c = GitHubApi.readContentBlocking(token, "${p.first}/${p.second}", path)
        return String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
    }

    fun loadNotices(ctx: Context): List<NoticeRow> {
        return try {
            val raw = readRaw(ctx, "backend/data/notifications/notices.json") ?: return emptyList()
            val list: List<NoticeRow> = gson.fromJson(raw, noticeType) ?: emptyList()
            list.sortedByDescending { it.created_at }.take(30)
        } catch (e: Exception) {
            emptyList()
        }
    }

    /** 读取天气窗口计划（三类窗口起点，小时浮点），用于本地核准闹钟。 */
    fun loadWeatherPlan(ctx: Context): Map<String, Double> {
        return try {
            val raw = readRaw(ctx, "backend/data/reports/weather_plan.json") ?: return emptyMap()
            val obj = gson.fromJson(raw, Map::class.java) ?: return emptyMap()
            val out = mutableMapOf<String, Double>()
            // ride.best.start；vent/dry.windows[0].start
            @Suppress("UNCHECKED_CAST")
            val ride = obj["ride"] as? Map<String, Any>
            @Suppress("UNCHECKED_CAST")
            val best = ride?.get("best") as? Map<String, Any>
            (best?.get("start") as? Double)?.let { out["ride"] = it }
            for (key in listOf("vent", "dry")) {
                @Suppress("UNCHECKED_CAST")
                val sec = obj[key] as? Map<String, Any>
                @Suppress("UNCHECKED_CAST")
                val wins = sec?.get("windows") as? List<Map<String, Any>>
                (wins?.firstOrNull()?.get("start") as? Double)?.let { out[key] = it }
            }
            out
        } catch (e: Exception) {
            emptyMap()
        }
    }

    private fun reportCacheFile(ctx: Context, name: String) =
        File(ctx.filesDir, "report_${name}.html")

    /** 报告统一用 file:// 加载：WebView 直接读本地文件，避免把几百 KB HTML 编码成
     *  data URI 再跨进程传递/解析（这是切标签卡顿的主因）。无缓存返回空串。 */
    private fun reportFileUri(ctx: Context, name: String): String {
        val f = reportCacheFile(ctx, name)
        return if (f.exists() && f.length() > 0) "file://${f.absolutePath}" else ""
    }

    /** 本地缓存报告 URI（不联网），用于秒开。 */
    fun cachedReportUri(ctx: Context, name: String): String = reportFileUri(ctx, name)

    private fun readRawSafe(ctx: Context, path: String): String? = try {
        readRaw(ctx, path)
    } catch (e: Exception) {
        null
    }

    /** 拉取最新报告写入本地文件，返回 file:// URI；失败时回退到已有缓存文件。 */
    fun loadReportHtml(ctx: Context, name: String = "weather"): String {
        // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
        val candidates = if (name == "weather") {
            listOf("backend/data/reports/weather.html", "backend/data/report_mail.html")
        } else {
            listOf("backend/data/reports/$name.html")
        }
        for (path in candidates) {
            val html = readRawSafe(ctx, path)
            if (!html.isNullOrBlank()) {
                try { reportCacheFile(ctx, name).writeText(html, Charsets.UTF_8) } catch (_: Exception) {}
                break
            }
        }
        return reportFileUri(ctx, name)
    }
}

```

### `app/app/src/main/java/com/example/butler/data/NoticeRepository.kt`

```kotlin
package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import java.text.SimpleDateFormat
import java.util.Locale

/** 云端通知条目，与 notices.json 字段一一对应。 */
data class Notice(
    val id: String,
    val decision_id: String,
    val task_id: String,
    val title: String,
    val body: String,
    val level: String,
    val created_at: String,
    val consumed: Boolean = false
)

/** 从私有 GitHub 仓库读取通知，用本地水位去重，不写回仓库。 */
class NoticeRepository(private val ctx: Context) {
    companion object {
        private val API = GitHubApi.create()
        private val GSON = Gson()
        private val NOTICE_LIST_TYPE = object : TypeToken<List<Notice>>() {}.type
        private const val ACCEPT = "application/vnd.github+json"
        private const val VERSION = "2022-11-28"
        private const val PATH = "backend/data/notifications/notices.json"

        /** minSdk 24 无 java.time，SimpleDateFormat 非线程安全，这里只在调用处同步使用。 */
        private fun parseCreatedAt(value: String): Long = try {
            SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US).parse(value)?.time ?: 0L
        } catch (e: Exception) {
            0L
        }
    }

    private suspend fun readAll(): List<Notice> {
        val token = Preferences.getToken(ctx)
        require(token.isNotBlank()) { "未配置 GitHub token" }
        val parts = Preferences.getRepo(ctx).split("/")
        require(parts.size == 2) { "仓库格式应为 owner/repo" }
        val content = API.getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], PATH)
        val raw = String(Base64.decode(content.content.replace("\n", ""), Base64.DEFAULT))
        return GSON.fromJson<List<Notice>>(raw, NOTICE_LIST_TYPE) ?: emptyList()
    }

    /** 拉取所有通知，按 created_at 升序，只返回水位之后的新通知。 */
    suspend fun fetchNew(): List<Notice> {
        val sorted = readAll().sortedBy { it.created_at }
        val lastId = Preferences.getLastNoticeId(ctx)
        val cutoff = System.currentTimeMillis() - 30 * 60 * 1000L
        // 首次配置、或水位已被截断移出数组时，只推送近 30 分钟内的通知，避免历史消息刷屏。
        val fresh = if (lastId.isBlank() || sorted.none { it.id == lastId }) {
            val recent = sorted.filter { parseCreatedAt(it.created_at) >= cutoff }
            sorted.lastOrNull()?.let { Preferences.setLastNoticeId(ctx, it.id) }
            recent
        } else {
            val lastIndex = sorted.indexOfFirst { it.id == lastId }
            sorted.drop(lastIndex + 1)
        }
        return fresh
    }

    /** 测试用：读取最新一条通知，不改动水位。 */
    suspend fun latest(): Notice? = try {
        readAll().maxByOrNull { parseCreatedAt(it.created_at) }
    } catch (e: Exception) {
        null
    }

    /** 标记已处理：把水位推进到最新一条。 */
    fun markProcessed(notices: List<Notice>) {
        notices.lastOrNull()?.let { Preferences.setLastNoticeId(ctx, it.id) }
    }
}

```

### `app/app/src/main/java/com/example/butler/data/GitHubApi.kt`

```kotlin
package com.example.butler.data

import kotlinx.coroutines.runBlocking
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/** GitHub Contents API 返回的文件对象，content 为 base64 编码。 */
data class GithubContent(
    val name: String,
    val path: String,
    val sha: String,
    val size: Int,
    val content: String,
    val encoding: String
)

interface GitHubApi {
    @GET("repos/{owner}/{repo}/contents/{path}")
    suspend fun getContent(
        @Header("Authorization") auth: String,
        @Header("Accept") accept: String,
        @Header("X-GitHub-Api-Version") version: String,
        @Path("owner") owner: String,
        @Path("repo") repo: String,
        @Path(value = "path", encoded = true) path: String,
        @Query("ref") ref: String? = null
    ): GithubContent

    /** 写入/更新文件内容。body 用 Map 以便按需省略 sha（新建文件时无 sha）。 */
    @PUT("repos/{owner}/{repo}/contents/{path}")
    suspend fun putContent(
        @Header("Authorization") auth: String,
        @Header("Accept") accept: String,
        @Header("X-GitHub-Api-Version") version: String,
        @Path("owner") owner: String,
        @Path("repo") repo: String,
        @Path(value = "path", encoded = true) path: String,
        @Body body: Map<String, Any>
    ): Response<GithubContent>

    companion object {
        private const val ACCEPT = "application/vnd.github+json"
        private const val VERSION = "2022-11-28"

        /** 全局单例：复用 OkHttp 连接池与线程池，避免每次请求重建 Retrofit 带来的握手开销。 */
        private val instance: GitHubApi by lazy {
            Retrofit.Builder()
                .baseUrl("https://api.github.com/")
                .addConverterFactory(GsonConverterFactory.create())
                .build()
                .create(GitHubApi::class.java)
        }

        fun create(): GitHubApi = instance

        suspend fun readContent(token: String, repo: String, path: String): GithubContent {
            val parts = repo.split("/")
            require(parts.size == 2) { "仓库格式应为 owner/repo" }
            return create().getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], path)
        }

        /** 阻塞式读取，供已在 IO 线程执行的调用方使用。 */
        fun readContentBlocking(token: String, repo: String, path: String): GithubContent =
            runBlocking { readContent(token, repo, path) }
    }
}

```

### `app/app/src/main/java/com/example/butler/data/CloudTaskStore.kt`

```kotlin
package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName

/**
 * 云端任务定义。字段与 backend/config/tasks.json 一一对应。
 * UI 只暴露名称、启停、通知标题和时间档位；脚本类工程字段由预设模板填充，避免用户误填。
 */
data class CloudTask(
    val id: String,
    val name: String,
    val enabled: Boolean,
    val cron: String,
    val kind: String = "script",
    val command: List<String> = emptyList(),
    val cwd: String = "",
    val expect: List<String> = emptyList(),
    @SerializedName("timeout_sec") val timeoutSec: Int = 600,
    val retry: Int = 1,
    @SerializedName("retry_delay_sec") val retryDelaySec: Int = 20,
    @SerializedName("grace_min") val graceMin: Int = 150,
    val notify: Boolean = true,
    @SerializedName("notify_level") val notifyLevel: String = "all",
    @SerializedName("notify_title") val notifyTitle: String = "",
    val tags: List<String> = emptyList()
)

/** 云端任务的读写与预设。执行时间只能选 GitHub Actions 已配置的 6 个档位。 */
object CloudTaskStore {
    private const val PATH = "backend/config/tasks.json"
    private const val ACCEPT = "application/vnd.github+json"
    private const val VERSION = "2022-11-28"
    private val gson = Gson()

    /** 时间档位：显示文本 -> cron 表达式（Asia/Shanghai）。 */
    val TIME_SLOTS: List<Pair<String, String>> = listOf(
        "01:00" to "0 1 * * *",
        "08:30" to "30 8 * * *",
        "08:35" to "35 8 * * *",
        "14:00" to "0 14 * * *",
        "20:00" to "0 20 * * *",
        "23:30" to "30 23 * * *"
    )

    /** 新增任务可用的脚本预设：key -> 显示名称。 */
    val PRESETS: List<Pair<String, String>> = listOf(
        "weather" to "天气日报",
        "etf" to "ETF 看板",
        "flight" to "机票监控",
        "watchdog" to "任务巡检"
    )

    fun cronForSlot(label: String): String =
        TIME_SLOTS.firstOrNull { it.first == label }?.second ?: TIME_SLOTS[1].second

    fun slotForCron(cron: String): String =
        TIME_SLOTS.firstOrNull { it.second == cron.trim() }?.first ?: "自定义"

    /** 读取完整任务定义（阻塞式，调用方需在 IO 线程）。失败返回空列表。 */
    fun load(ctx: Context): List<CloudTask> {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) return emptyList()
        return try {
            val c = GitHubApi.readContentBlocking(token, "${parts[0]}/${parts[1]}", PATH)
            val raw = String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
            val root = JsonParser.parseString(raw).asJsonObject
            val arr = root.getAsJsonArray("tasks") ?: return emptyList()
            arr.mapNotNull { gson.fromJson(it, CloudTask::class.java) }
        } catch (e: Exception) {
            emptyList()
        }
    }

    /**
     * 写回任务列表。保留 version/defaults/_note 等原有字段，带 sha 更新；
     * 若遇到并发冲突（409），重新拉取 sha 后重试一次。
     */
    suspend fun save(ctx: Context, tasks: List<CloudTask>): Boolean {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) return false
        val api = GitHubApi.create()
        val auth = "Bearer $token"
        return try {
            repeat(2) { attempt ->
                val existing = api.getContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH)
                val raw = String(Base64.decode(existing.content.replace("\n", ""), Base64.DEFAULT))
                val root = JsonParser.parseString(raw).asJsonObject
                root.add("tasks", gson.toJsonTree(tasks))
                val body = mutableMapOf<String, Any>(
                    "message" to "feat: update cloud tasks from haodong app",
                    "content" to Base64.encodeToString(
                        root.toString().toByteArray(Charsets.UTF_8), Base64.NO_WRAP
                    ),
                    "branch" to "master",
                    "sha" to existing.sha
                )
                val resp = api.putContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH, body)
                if (resp.isSuccessful) return true
                if (resp.code() != 409 || attempt == 1) return false
            }
            false
        } catch (e: Exception) {
            false
        }
    }

    /** 从预设创建一条新任务：脚本配置固定，仅由用户决定名称、时间和启停。 */
    fun newFromPreset(preset: String, name: String, slotLabel: String, enabled: Boolean): CloudTask {
        val id = "custom-" + System.currentTimeMillis().toString(36)
        val cron = cronForSlot(slotLabel)
        return when (preset) {
            "weather" -> CloudTask(
                id, name.ifBlank { "天气日报" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${WEATHER_DIR}/build_report.py", "--send", "--out", "\${RUN_DIR}/report_mail.html"),
                cwd = "\${WEATHER_DIR}", expect = listOf("SENT"), timeoutSec = 420,
                tags = listOf("weather", "daily"), notifyTitle = "天气日报已生成"
            )
            "etf" -> CloudTask(
                id, name.ifBlank { "ETF 看板更新" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/daily_update.py"),
                cwd = "\${REBUILD_DIR}", expect = listOf("=== 每日更新完成", "静默结束"), timeoutSec = 480,
                tags = listOf("etf", "daily"), notifyTitle = "ETF看板已更新"
            )
            "flight" -> CloudTask(
                id, name.ifBlank { "机票监控" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/flight/check.py"),
                cwd = "\${REBUILD_DIR}/flight", expect = listOf("FLIGHT_OK", "FLIGHT_NO_SOURCE"), timeoutSec = 300,
                tags = listOf("flight", "daily"), notifyTitle = "机票监控"
            )
            else -> CloudTask(
                id, name.ifBlank { "定时任务巡检" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${SHARED_DIR}/task_watchdog.py"),
                cwd = "\${SHARED_DIR}", expect = listOf("ALL_OK", "ALERT_SENT", "ALERT_SKIP"), timeoutSec = 300,
                tags = listOf("watchdog", "daily"), notifyTitle = "任务巡检"
            )
        }
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/PollWorker.kt`

```kotlin
package com.example.butler.notify

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.example.butler.data.NoticeRepository
import kotlinx.coroutines.runBlocking
import java.util.concurrent.TimeUnit

/** 每 15 分钟轮询：① 云端执行结果通知 ② 本地任务到点提醒。两条链路独立，互不影响。 */
class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result = runBlocking {
        // 云端执行结果通知（本地任务提醒由 AlarmManager 独立负责）
        try {
            val repo = NoticeRepository(applicationContext)
            val fresh = repo.fetchNew()
            for (n in fresh) {
                val target = when {
                    n.title.contains("ETF") -> "etf"
                    n.title.contains("机票") -> "flight"
                    n.title.contains("天气") || n.title.contains("窗口复核") || n.title.contains("窗口核准") -> "weather"
                    else -> ""
                }
                Notifier.show(applicationContext, n.id.hashCode(), n.title, n.body,
                    createdAt = n.created_at, target = target)
            }
            repo.markProcessed(fresh)
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    companion object {
        private const val WORK_NAME = "butler_poll"
        private const val WORK_NOW = "butler_poll_now"

        fun schedule(context: Context) {
            // 不设网络约束：本地提醒在无网时也要照常触发；云端拉取失败会自行 retry。
            val request = PeriodicWorkRequestBuilder<PollWorker>(15, TimeUnit.MINUTES).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, request
            )
        }

        /** 立即执行一次轮询（APP 启动时调用，避免等 15 分钟）。
         *  用唯一工作 + REPLACE：多次冷启动只保留最新一次，避免请求排队累积。 */
        fun triggerNow(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                WORK_NOW, ExistingWorkPolicy.REPLACE,
                OneTimeWorkRequestBuilder<PollWorker>().build()
            )
        }
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/Notifier.kt`

```kotlin
package com.example.butler.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.example.butler.MainActivity

object Notifier {
    private const val CHANNEL_ID = "butler_updates"

    // 通知点击后由 MainActivity 解析，直接弹出详情，不需要再手动去执行动态页找。
    const val EXTRA_FROM_NOTIFICATION = "from_notification"
    const val EXTRA_TITLE = "notice_title"
    const val EXTRA_BODY = "notice_body"
    const val EXTRA_CREATED_AT = "notice_created_at"
    const val EXTRA_TARGET = "notice_target"   // 目标报告标签：weather/etf/flight

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val existing = manager.getNotificationChannel(CHANNEL_ID)
            if (existing == null) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "任务提醒",
                    NotificationManager.IMPORTANCE_DEFAULT
                ).apply { description = "定时任务执行结果与告警" }
                manager.createNotificationChannel(channel)
            }
        }
    }

    fun show(
        context: Context,
        id: Int,
        title: String,
        body: String,
        createdAt: String = "",
        target: String = ""
    ) {
        ensureChannel(context)

        // CLEAR_TOP + SINGLE_TOP：APP 已在后台时走 onNewIntent，不重复创建页面。
        val openApp = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP or
                Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(EXTRA_FROM_NOTIFICATION, true)
            putExtra(EXTRA_TITLE, title)
            putExtra(EXTRA_BODY, body)
            putExtra(EXTRA_CREATED_AT, createdAt)
            putExtra(EXTRA_TARGET, target)
        }
        val piFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        val contentIntent = PendingIntent.getActivity(context, id, openApp, piFlags)

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationCompat.Builder(context, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            NotificationCompat.Builder(context)
        }
        val notification = builder
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(contentIntent)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .build()
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).notify(id, notification)
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/WeatherRecheckScheduler.kt`

```kotlin
package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import java.util.Calendar

/**
 * 天气窗口核准闹钟：读早晨生成的窗口计划，为每个窗口起点前 1 小时设一次性闹钟。
 * 到点由 [WeatherRecheckReceiver] dispatch 云端复核 workflow，结论写回通知文件，
 * APP 轮询后弹「窗口核准」通知。完全摆脱电脑。
 */
object WeatherRecheckScheduler {
    private const val REQ_PREFIX = 0x7C00
    const val ACTION_RECHECK = "com.example.butler.WEATHER_RECHECK"
    const val EXTRA_KIND = "recheck_kind"

    private fun am(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pi(ctx: Context, kind: String): PendingIntent {
        val intent = Intent(ctx, WeatherRecheckReceiver::class.java).apply {
            action = ACTION_RECHECK
            putExtra(EXTRA_KIND, kind)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, REQ_PREFIX + kind.hashCode(), intent, flags)
    }

    /**
     * 为三类窗口排闹钟。startHour 是当天窗口起点的小时浮点（如 13.5）。
     * 触发时刻 = 当天 startHour - 1 小时；若已过则跳过（明天早报会重排）。
     */
    fun schedule(ctx: Context, plan: Map<String, Double>) {
        // 先取消旧的三个
        listOf("ride", "vent", "dry").forEach { am(ctx).cancel(pi(ctx, it)) }
        val now = Calendar.getInstance()
        for ((kind, startHour) in plan) {
            if (kind !in listOf("ride", "vent", "dry")) continue
            val trigger = (now.clone() as Calendar).apply {
                set(Calendar.HOUR_OF_DAY, 0)
                set(Calendar.MINUTE, 0)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
                add(Calendar.HOUR_OF_DAY, (startHour - 1).toInt())
                add(Calendar.MINUTE, ((startHour - 1 - (startHour - 1).toInt()) * 60).toInt())
            }
            if (trigger.timeInMillis <= now.timeInMillis) continue // 已过，跳过
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                    am(ctx).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
                } else {
                    am(ctx).setExact(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
                }
            } catch (e: SecurityException) {
                am(ctx).set(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
            }
        }
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/WeatherRecheckReceiver.kt`

```kotlin
package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.example.butler.data.Preferences
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URL

/** 窗口临近闹钟到点：dispatch 云端复核 workflow，结论由 workflow 写入通知文件。 */
class WeatherRecheckReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != WeatherRecheckScheduler.ACTION_RECHECK) return
        val kind = intent.getStringExtra(WeatherRecheckScheduler.EXTRA_KIND).orEmpty()
        val ctx = context.applicationContext
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                dispatch(ctx, kind)
            } finally {
                pending.finish()
            }
        }
    }

    private fun dispatch(context: Context, kind: String) {
        val token = Preferences.getToken(context)
        val repo = Preferences.getRepo(context)
        if (token.isBlank() || repo.split("/").size != 2) return
        val url = URL("https://api.github.com/repos/$repo/actions/workflows/recheck.yml/dispatches")
        val conn = url.openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 15000
        conn.readTimeout = 15000
        conn.setRequestProperty("Authorization", "Bearer $token")
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("Content-Type", "application/json")
        conn.doOutput = true
        val body = "{\"ref\":\"master\",\"inputs\":{\"kind\":\"$kind\"}}"
        val os: OutputStream = conn.outputStream
        os.write(body.toByteArray(Charsets.UTF_8))
        os.flush()
        os.close()
        val code = conn.responseCode
        conn.disconnect()
        Notifier.show(
            context, (kind + "recheck").hashCode(),
            "窗口核准已触发",
            "已请求云端用最新天气复核「${kindName(kind)}」窗口，稍后会推送复核结论。",
            createdAt = ""
        )
        // 云端复核约需 1-3 分钟，用 WorkManager 延迟 90 秒拉一次结果（进程被杀也会执行）。
        if (code in 200..299) {
            val delay = androidx.work.OneTimeWorkRequestBuilder<PollWorker>()
                .setInitialDelay(90, java.util.concurrent.TimeUnit.SECONDS)
                .build()
            androidx.work.WorkManager.getInstance(context).enqueue(delay)
        }
        android.util.Log.d("WeatherRecheck", "dispatch $kind -> HTTP $code")
    }

    private fun kindName(kind: String) = when (kind) {
        "ride" -> "骑行"; "vent" -> "开窗通风"; "dry" -> "晾晒被褥"; else -> "天气窗口"
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/LocalReminder.kt`

```kotlin
package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import com.example.butler.data.LocalTask
import com.example.butler.data.LocalTaskStore
import java.util.Calendar

/**
 * 本地任务提醒：为每个启用的任务注册一个精确闹钟（AlarmManager），到点由
 * [LocalAlarmReceiver] 弹通知并排下一次。不依赖网络、不依赖电脑、不受 Doze 大幅延迟。
 * 任务增删改后调用 [rescheduleAll] 重排。
 */
object LocalReminder {
    private const val REQ_PREFIX = 0x5A00

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pendingIntent(ctx: Context, task: LocalTask): PendingIntent {
        val intent = Intent(ctx, LocalAlarmReceiver::class.java).apply {
            action = LocalAlarmReceiver.ACTION_FIRE
            putExtra(LocalAlarmReceiver.EXTRA_ID, task.id)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, REQ_PREFIX + task.id.hashCode(), intent, flags)
    }

    /** 计算下一次触发时间（毫秒）。若今天时刻已过，则顺延到下个匹配日。 */
    fun nextTrigger(task: LocalTask, now: Calendar = Calendar.getInstance()): Long {
        val parts = task.time.split(":")
        val hour = parts.getOrNull(0)?.toIntOrNull() ?: 8
        val minute = parts.getOrNull(1)?.toIntOrNull() ?: 0
        for (offset in 0..7) {
            val cal = (now.clone() as Calendar).apply {
                add(Calendar.DAY_OF_YEAR, offset)
                set(Calendar.HOUR_OF_DAY, hour)
                set(Calendar.MINUTE, minute)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
            }
            if (cal.timeInMillis <= now.timeInMillis) continue
            val dow = cal.get(Calendar.DAY_OF_WEEK) - 1 // 0=周日
            if (task.repeatDays.isEmpty() || dow in task.repeatDays) return cal.timeInMillis
        }
        // 兜底：一天后
        return (now.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 1) }.timeInMillis
    }

    /** 排单个任务的下一次闹钟。 */
    fun schedule(ctx: Context, task: LocalTask) {
        if (!task.enabled) return
        val triggerAt = nextTrigger(task)
        val pi = pendingIntent(ctx, task)
        val am = alarmManager(ctx)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            } else {
                am.setExact(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        } catch (e: SecurityException) {
            // 用户未授予精确闹钟权限时降级为近似闹钟，仍会提醒（可能有几分钟延迟）
            am.setInexactRepeating(AlarmManager.RTC_WAKEUP, triggerAt, AlarmManager.INTERVAL_DAY, pi)
        }
    }

    /** 取消单个任务的闹钟。 */
    fun cancel(ctx: Context, task: LocalTask) {
        alarmManager(ctx).cancel(pendingIntent(ctx, task))
    }

    /** 重排全部本地任务：先全取消，再逐个排。任务变更后调用。 */
    fun rescheduleAll(ctx: Context) {
        val tasks = LocalTaskStore.load(ctx)
        tasks.forEach { cancel(ctx, it) }
        tasks.filter { it.enabled }.forEach { schedule(ctx, it) }
    }
}

```

### `app/app/src/main/java/com/example/butler/notify/BootReceiver.kt`

```kotlin
package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** 开机后重排本地任务闹钟 + 重新注册云端轮询。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            LocalReminder.rescheduleAll(context)
            PollWorker.schedule(context)
        }
    }
}

```

### `app/app/src/main/java/com/example/butler/data/Preferences.kt`

```kotlin
package com.example.butler.data

import android.content.Context

/** APP 本地状态：GitHub 凭据与已读水位。使用 SharedPreferences 持久化。 */
object Preferences {
    private const val NAME = "butler_prefs"
    private const val KEY_TOKEN = "github_token"
    private const val KEY_REPO = "github_repo"
    private const val KEY_LAST_NOTICE = "last_notice_id"
    private const val DEFAULT_REPO = "IUA970710/my-butler"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    fun getToken(ctx: Context): String = prefs(ctx).getString(KEY_TOKEN, "").orEmpty()
    fun setToken(ctx: Context, token: String) = prefs(ctx).edit().putString(KEY_TOKEN, token.trim()).apply()

    fun getRepo(ctx: Context): String = prefs(ctx).getString(KEY_REPO, DEFAULT_REPO) ?: DEFAULT_REPO
    fun setRepo(ctx: Context, repo: String) = prefs(ctx).edit().putString(KEY_REPO, repo.trim()).apply()

    fun getLastNoticeId(ctx: Context): String = prefs(ctx).getString(KEY_LAST_NOTICE, "").orEmpty()
    fun setLastNoticeId(ctx: Context, id: String) = prefs(ctx).edit().putString(KEY_LAST_NOTICE, id).apply()

    fun isConfigured(ctx: Context): Boolean = getToken(ctx).isNotBlank()

    /** 首次启动时把构建期注入的 token 落到本地，之后以本地配置为准。 */
    fun seedFromBuildConfig(ctx: Context, buildToken: String, buildRepo: String) {
        if (getToken(ctx).isBlank() && buildToken.isNotBlank()) setToken(ctx, buildToken)
        if (buildRepo.isNotBlank()) setRepo(ctx, buildRepo)
    }
}

```

### `app/app/src/main/java/com/example/butler/data/LocalTaskStore.kt`

```kotlin
package com.example.butler.data

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

/**
 * 本地任务模型。本地任务由 APP 自己管理并到点提醒，不依赖电脑/云端。
 * repeatDays: 0=周日 ... 6=周六；空列表表示每天。
 */
data class LocalTask(
    val id: String,
    val name: String,
    val time: String,              // "HH:mm"
    val repeatDays: List<Int> = emptyList(),
    val note: String = "",
    val enabled: Boolean = true,
    val syncToCloud: Boolean = false,
    val createdAt: Long = System.currentTimeMillis()
)

/** 本地任务持久化：SharedPreferences + Gson，增删改查都在这里。 */
object LocalTaskStore {
    private const val PREF = "butler_local_tasks"
    private const val KEY_TASKS = "tasks"
    private const val KEY_REMIND = "reminded_"
    private val gson = Gson()
    private val listType = object : TypeToken<List<LocalTask>>() {}.type

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    fun load(ctx: Context): List<LocalTask> {
        val raw = prefs(ctx).getString(KEY_TASKS, "[]") ?: "[]"
        return try {
            gson.fromJson<List<LocalTask>>(raw, listType) ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun save(ctx: Context, tasks: List<LocalTask>) {
        prefs(ctx).edit().putString(KEY_TASKS, gson.toJson(tasks)).apply()
    }

    fun upsert(ctx: Context, task: LocalTask) {
        val list = load(ctx).toMutableList()
        val idx = list.indexOfFirst { it.id == task.id }
        if (idx >= 0) list[idx] = task else list.add(task)
        save(ctx, list)
    }

    fun delete(ctx: Context, id: String) {
        save(ctx, load(ctx).filterNot { it.id == id })
    }

    /** 同一任务同一天只提醒一次。 */
    fun markReminded(ctx: Context, taskId: String, date: String) {
        prefs(ctx).edit().putBoolean("$KEY_REMIND${taskId}_$date", true).apply()
    }

    fun wasReminded(ctx: Context, taskId: String, date: String): Boolean =
        prefs(ctx).getBoolean("$KEY_REMIND${taskId}_$date", false)
}

```

### `app/app/build.gradle.kts`

```kotlin
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.example.butler"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.example.butler"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "0.1.0"
        // GitHub 只读 token 与仓库，构建时由 CI 从 Secret 注入；默认空，APP 内可手动配置
        buildConfigField("String", "GITHUB_TOKEN", "\"${project.findProperty("githubToken") ?: ""}\"")
        buildConfigField("String", "GITHUB_REPO", "\"${project.findProperty("githubRepo") ?: "IUA970710/my-butler"}\"")
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
    composeOptions {
        kotlinCompilerExtensionVersion = "1.5.15"
    }
    kotlinOptions { jvmTarget = "17" }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.4")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation(platform("androidx.compose:compose-bom:2024.09.02"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.work:work-runtime-ktx:2.9.1")
    implementation("com.squareup.retrofit2:retrofit:2.11.0")
    implementation("com.squareup.retrofit2:converter-gson:2.11.0")
    implementation("androidx.webkit:webkit:1.11.0")
    debugImplementation("androidx.compose.ui:ui-tooling")
}

```

### `app/app/src/main/AndroidManifest.xml`

```xml
<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">

    <uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <uses-permission android:name="android.permission.RECEIVE_BOOT_COMPLETED" />
    <!-- Android 12+ 精确闹钟权限：本地任务到点精准提醒 -->
    <uses-permission android:name="android.permission.SCHEDULE_EXACT_ALARM" />

    <application
        android:allowBackup="true"
        android:icon="@mipmap/ic_launcher"
        android:roundIcon="@mipmap/ic_launcher"
        android:label="昊动"
        android:supportsRtl="true"
        android:theme="@style/Theme.Butler"
        android:usesCleartextTraffic="true">

        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:launchMode="singleTop"
            android:label="昊动"
            android:theme="@style/Theme.Butler">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>

        <receiver
            android:name=".notify.BootReceiver"
            android:enabled="true"
            android:exported="false">
            <intent-filter>
                <action android:name="android.intent.action.BOOT_COMPLETED" />
                <action android:name="android.intent.action.LOCKED_BOOT_COMPLETED" />
            </intent-filter>
        </receiver>

        <receiver
            android:name=".notify.LocalAlarmReceiver"
            android:enabled="true"
            android:exported="false" />

        <receiver
            android:name=".notify.WeatherRecheckReceiver"
            android:enabled="true"
            android:exported="false" />
    </application>
</manifest>

```

---

## 10. 提交评审时请包含

- 你是否认同 `file://` + 常驻 WebView 是正确方向？
- 你认为最大的 1~3 个剩余性能风险是什么？
- 有没有我完全没想到的根因或更优解？
- 如果只能改一处代码，你建议改哪里？

（评审包结束）
