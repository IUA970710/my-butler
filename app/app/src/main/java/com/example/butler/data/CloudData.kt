package com.example.butler.data

import android.content.Context
import android.net.Uri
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
    val created_at: String,
    // A279：云端 notices.json 本来就有 task_id，旧代码丢弃导致首页通知卡只能靠标题猜 target
    // → A274 行宽降级删掉「机票」二字后点「查看详情」不跳。可空以兼容旧本地缓存/旧云端条目。
    val task_id: String? = null,
    // 云端已消费通知不再进首页/执行动态；Gson 默认值兼容旧缓存与旧云端条目。
    val consumed: Boolean = false
)

/** 云端拉取结果：失败时不返回空数据覆盖本地缓存。 */
sealed class CloudResult<out T> {
    data class Success<T>(val data: T) : CloudResult<T>()
    data class Failure(val error: Exception) : CloudResult<Nothing>()
}

/** 结果页轻量缓存快照：任务列表 + 执行动态（报告单独按文件缓存）。 */
data class CloudSnapshot(val tasks: List<CloudTask>, val notices: List<NoticeRow>)

/** A47 报告来源可观测：用户必须能看出看到的是云端最新、本地缓存还是 APK 内置版。
 *  2026-11-29 P0 事故：23:30 任务已跑、云端报告已更新到 23:09，但 APP 拉取失败
 *  静默降级到内置版 15:48，用户无从判断，误以为任务没跑、时间戳坏了。 */
data class ReportMeta(val source: String, val stamp: String)

/** 云端只读数据加载：执行动态、天气窗口计划、报告。全部在 IO 线程。 */
object CloudData {
    private val gson = Gson()
    private val noticeType = object : TypeToken<List<NoticeRow>>() {}.type
    private val snapshotType = object : TypeToken<CloudSnapshot>() {}.type
    private const val SNAPSHOT_FILE = "cloud_snapshot.json"
    // 天气计划一次冷启动只拉一次，避免 onCreate 与结果页并发抢带宽。
    @Volatile private var planCache: Map<String, Double>? = null
    // A47：每份报告的实际来源/戳，UI 层读取后显示，静默降级不再不可见。
    private val reportMetas = java.util.concurrent.ConcurrentHashMap<String, ReportMeta>()
    // A47 补漏（2026-11-30）：reports Map 里的 file:// URI 相同就不会触发重组，
    // 单靠 reports/refreshing 作为 key 会让降级横幅永远停在旧值。用递增 epoch
    // 保证每次来源/戳变化都通知 UI 重读。
    private val metaEpochCounter = java.util.concurrent.atomic.AtomicInteger(0)
    fun metaEpoch(): Int = metaEpochCounter.get()
    private fun setMeta(name: String, source: String, stamp: String) {
        reportMetas[name] = ReportMeta(source, stamp)
        metaEpochCounter.incrementAndGet()
    }
    fun reportMeta(name: String): ReportMeta =
        reportMetas[name] ?: ReportMeta("未加载", "")

    /** A271：报告 HTML 内是否含「渠道降级提醒」横幅（机票页强制重抓按钮的显示信号）。
     *  与 report_html.py 的 channel_health_html 同标记；只读本地缓存文件，不联网。
     *  用缓存文件而非云端原始响应，保证判定与用户当前看到的内容一致。 */
    fun channelDegraded(ctx: Context, name: String): Boolean = try {
        val f = reportCacheFile(ctx, name)
        f.exists() && f.length() > 0L && f.readText(Charsets.UTF_8).contains("渠道降级提醒")
    } catch (_: Exception) {
        false
    }

    /** 读取上次成功的任务+通知快照，无缓存返回 null。 */
    fun cachedSnapshot(ctx: Context): CloudSnapshot? = try {
        val f = File(ctx.filesDir, SNAPSHOT_FILE)
        if (f.exists()) gson.fromJson<CloudSnapshot>(f.readText(Charsets.UTF_8), snapshotType) else null
    } catch (e: Exception) {
        null
    }

    /** 保存最新任务+通知快照，供下次秒开。原子写避免读到半截 JSON。 */
    fun saveSnapshot(ctx: Context, tasks: List<CloudTask>, notices: List<NoticeRow>) {
        atomicWrite(File(ctx.filesDir, SNAPSHOT_FILE), gson.toJson(CloudSnapshot(tasks, notices)))
    }

    /** 临时文件写成功后 rename，避免读者看到写了一半的文件。
     *
     *  2026-11-28 P0 事故：绝不在 rename 前 delete 目标。删除与重建之间的空窗里
     *  文件根本不存在，WebView 若此刻 loadUrl 旧 URI 就 net::ERR_FILE_NOT_FOUND
     *  （用户 00:06 截图实证，v=旧 mtime）。Linux/Android 的 rename 覆盖是原子的，
     *  直接 renameTo 即可；仅当平台不支持覆盖时才退化到 delete+rename。 */
    private fun atomicWrite(target: File, content: String) {
        val tmp = File(target.parentFile, target.name + ".tmp")
        try {
            tmp.writeText(content, Charsets.UTF_8)
            if (!tmp.renameTo(target)) {
                if (target.exists()) target.delete()
                tmp.renameTo(target)
            }
        } catch (_: Exception) {
            try { tmp.delete() } catch (_: Exception) {}
        }
    }

    private fun repoParts(ctx: Context): Pair<String, String>? {
        val parts = Preferences.getRepo(ctx).split("/")
        return if (parts.size == 2) parts[0] to parts[1] else null
    }

    private fun readRaw(ctx: Context, path: String, preferFresh: Boolean = false): String? {
        // A343：公开仓库只读数据匿名获取，不需要也不携带任何 token。
        val p = repoParts(ctx) ?: return null
        val repo = "${p.first}/${p.second}"
        // A356/A361：云端已落库、通知已到的报告不能被 raw 的 max-age=300 旧响应挡住。
        // preferFresh 时优先用本机 PAT 走认证新鲜源（5000/h，A357 已接通）；无凭据/失败
        // 才试匿名新鲜源（60/h），两者都失败才保留原来的 raw 兜底。旧调用零变化。
        if (preferFresh) {
            val token = Preferences.getToken(ctx)
            if (token.isNotBlank()) {
                try {
                    return GitHubApi.readFreshAuthenticatedTextBlocking(repo, path, token)
                } catch (e: Exception) {
                    android.util.Log.w("ButlerReport", "fresh authenticated source unavailable, try anonymous: ${e.message}")
                }
            }
            try {
                return GitHubApi.readFreshPublicTextBlocking(repo, path)
            } catch (e: Exception) {
                android.util.Log.w("ButlerReport", "fresh report source unavailable, fallback raw: ${e.message}")
            }
        }
        return GitHubApi.readPublicTextBlocking(repo, path)
    }

    /** 拉取通知：失败返回 Failure，调用方据此保留本地缓存而非写空。 */
    fun loadNotices(ctx: Context): CloudResult<List<NoticeRow>> {
        return try {
            val raw = readRaw(ctx, "backend/data/notifications/notices.json")
                ?: return CloudResult.Failure(Exception("仓库未配置"))
            val list: List<NoticeRow> = gson.fromJson(raw, noticeType) ?: emptyList()
            CloudResult.Success(list.sortedByDescending { it.created_at }.take(30))
        } catch (e: Exception) {
            CloudResult.Failure(e)
        }
    }

    /** 读取天气窗口计划（三类窗口起点，小时浮点），用于本地核准闹钟。
     *  进程内缓存：冷启动时的 onCreate 与结果页共用，避免重复网络请求。 */
    fun loadWeatherPlan(ctx: Context): Map<String, Double> {
        planCache?.let { return it }
        val result = try {
            parseWeatherPlan(ctx)
        } catch (e: Exception) {
            emptyMap()
        }
        if (result.isNotEmpty()) planCache = result
        return result
    }

    private fun parseWeatherPlan(ctx: Context): Map<String, Double> {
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

    /** A323：从同一份 weather_plan.json 读未来 3 天三项可行性，供执行提醒判断窗口余量。
     *  仅解析云端权威快照，APP 不本地重算天气。 */
    fun loadWeatherOutlook(ctx: Context): List<HabitTracker.OutlookDay> {
        return try {
            val raw = readRaw(ctx, "backend/data/reports/weather_plan.json") ?: return emptyList()
            val obj = gson.fromJson(raw, Map::class.java) ?: return emptyList()
            @Suppress("UNCHECKED_CAST")
            val rows = obj["outlook"] as? List<Map<String, Any>> ?: return emptyList()
            rows.mapNotNull { r ->
                val date = r["date"] as? String ?: return@mapNotNull null
                HabitTracker.OutlookDay(
                    date = date,
                    rideOk = r["ride_ok"] as? Boolean ?: false,
                    ventOk = r["vent_ok"] as? Boolean ?: false,
                    dryOk = r["dry_ok"] as? Boolean ?: false
                )
            }
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun reportCacheFile(ctx: Context, name: String) =
        File(ctx.filesDir, "report_${name}.html")

    /** A261 本机真数据报告：用户从本机导入的财务 HTML（含真实资产），只存本机，
     *  永不上传公开仓库。存在即对 finance 报告优先于云端脱敏版。 */
    private fun localReportFile(ctx: Context, name: String) =
        File(ctx.filesDir, "report_${name}_local.html")

    fun hasLocalReport(ctx: Context, name: String): Boolean {
        val f = localReportFile(ctx, name)
        return f.exists() && f.length() > 0L
    }

    /** 导入本机真实报告内容；写入私有缓存并标记来源。返回是否成功。 */
    fun importLocalReport(ctx: Context, name: String, content: String): Boolean {
        if (content.isBlank()) return false
        return try {
            atomicWrite(localReportFile(ctx, name), content)
            setMeta(name, "本机真数据（已导入，不上云）", stampOf(content))
            true
        } catch (e: Exception) {
            android.util.Log.w("ButlerReport", "import local report failed: ${e.message}")
            false
        }
    }

    /** 移除已导入的本机报告，恢复云端版。 */
    fun clearLocalReport(ctx: Context, name: String): Boolean {
        val f = localReportFile(ctx, name)
        return if (f.exists()) { f.delete() } else true
    }

    /** 报告统一用 file:// 加载：WebView 直接读本地文件，避免把几百 KB HTML 编码成
     *  data URI 再跨进程传递/解析（这是切标签卡顿的主因）。无缓存返回空串。
     *  URI 带 lastModified 版本号，文件被云端更新覆写后 WebView 才会重新加载。 */
    private fun reportFileUri(ctx: Context, name: String, extra: String = ""): String {
        val f = reportCacheFile(ctx, name)
        if (!f.exists() || f.length() == 0L) return ""
        return Uri.fromFile(f).buildUpon()
            .appendQueryParameter("v", f.lastModified().toString() + extra).build().toString()
    }

    /** 版本升级守卫（A95）：缓存对应的 versionCode 落后于当前 APK 时推进版本号，
     *  **仅在缓存缺失/为空时才写内置版**；缓存已有内容一律保留。
     *
     *  A95 真根因（2026-12-01 v43 用户报「升级后 ETF 不是最新、下拉没更新」）：
     *  旧逻辑每次升级都无条件用 APK 内置版覆盖缓存，而内置版是打包时的旧快照
     *  （v43 内置 ETF=11-29 12:26、云端已 12-01 09:20），用户升级后首屏反而倒退两天。
     *  缓存里的云端数据几乎总比内置快照新，覆盖=降级。故改为：缓存可用就不动它，
     *  只有首次安装/缓存文件损坏（不存在或 0 字节）才用内置版兜底。
     *
     *  保留 2026-11-27 P0 事故的防护：写入走原子 rename、全程不删文件，
     *  杜绝 WebView 正 loadUrl 时文件消失的 ERR_FILE_NOT_FOUND；版本键仍按 name 隔离，
     *  且必须在生成 URI / 读取缓存之前调用。 */
    private fun ensureFreshCache(ctx: Context, name: String) {
        // 加同步锁：cachedReportUri（启动第一阶段）与 loadReportHtml（后台 IO）可能
        // 在升级当次同时进入，check-then-act 必须原子，否则 tmp 文件并发写会损坏缓存。
        synchronized(this) {
            val code = try {
                @Suppress("DEPRECATION")
                ctx.packageManager.getPackageInfo(ctx.packageName, 0).versionCode
            } catch (_: Exception) { -1 }
            if (code > 0 && Preferences.getReportCacheVersion(ctx, name) != code) {
                val f = reportCacheFile(ctx, name)
                // A95：缓存非空即视为有效（loadReportHtml 写入前必是完整 HTML，且
                // atomicWrite 保证原子落盘，不会出现半截文件），绝不覆盖为旧的内置快照。
                val cacheUsable = f.exists() && f.length() > 0L
                if (!cacheUsable) {
                    val bundled = readBundledReport(ctx, name)
                    if (!bundled.isNullOrBlank()) atomicWrite(f, bundled)
                }
                Preferences.setReportCacheVersion(ctx, name, code)
            }
        }
    }

    private fun stampOf(html: String): String = try {
        Regex("更新时间[:：]\\s*(\\d{4}-\\d{2}-\\d{2}\\s+\\d{2}:\\d{2})")
            .find(html)?.groupValues?.get(1) ?: ""
    } catch (_: Exception) { "" }

    /** 本地缓存报告 URI（不联网），用于秒开。升级时先刷新为内置版，绝不返回被否的旧版。
     *  degraded=true 用于云端拉取超时/失败后的兜底——必须把来源标成失败，让横幅显示。 */
    fun cachedReportUri(ctx: Context, name: String, degraded: Boolean = false): String {
        if (name == "finance" && hasLocalReport(ctx, name)) {
            val lf = localReportFile(ctx, name)
            setMeta(name, "本机真数据（已导入，不上云）", stampOf(lf.readText(Charsets.UTF_8)))
            return Uri.fromFile(lf).buildUpon()
                .appendQueryParameter("v", lf.lastModified().toString()).build().toString()
        }
        ensureFreshCache(ctx, name)
        if (degraded) {
            val f = reportCacheFile(ctx, name)
            setMeta(name, "本地缓存（云端拉取失败）",
                stampOf(if (f.exists()) f.readText(Charsets.UTF_8) else ""))
            // A332：降级只更新来源 meta（metaEpoch 递增已驱动 ReportPage/ScreensFinance
            // 的 LaunchedEffect 重读红横幅），URI 必须与缓存文件保持一致。
            // 原实现给 URI 加 -d${metaEpoch()} 后缀，导致每次云端超时降级都对同一份
            // 数百 KB HTML 重新 loadUrl，与冷启动首次渲染竞争，首屏白屏卡约 25s。
            return reportFileUri(ctx, name)
        }
        return reportFileUri(ctx, name)
    }

    private fun readRawSafe(ctx: Context, path: String): String? = try {
        readRaw(ctx, path)
    } catch (e: Exception) {
        null
    }

    /** 读 APK 内置报告（assets/reports 目录下的 html）：云端拉取失败时的兜底源，
     *  保证断网/token 异常/仓库 404 时报告页仍有可用内容，而不是空白。 */
    private fun readBundledReport(ctx: Context, name: String): String? = try {
        ctx.assets.open("reports/$name.html").bufferedReader(Charsets.UTF_8).use { it.readText() }
    } catch (_: Exception) {
        null
    }

    /** 拉取最新报告写入本地文件，返回 file:// URI；
     *  优先级：云端 > 本地缓存 > APK 内置 assets（三级兜底，任何情况下都有报告可显示）。
     *
     *  2026-11-28 P0 事故（用户 00:06 截图 net::ERR_FILE_NOT_FOUND + 旧三列闪现）：
     *  旧逻辑升级时先 f.delete() 再重建，而第一阶段 cachedReportUri 已把旧 URI 上屏，
     *  WebView 正在 loadUrl 时文件被删 → 找不到文件；且旧缓存会先闪一帧再被覆盖。
     *  修法：①升级刷新改为「原子覆盖写内置版」（ensureFreshCache），全程不删文件；
     *  ②URI 改用内容摘要做版本号（稳定、不随 mtime 抖动）。这样文件从创建到更新始终
     *  存在，旧版也不会越权停留。 */
    fun loadReportHtml(ctx: Context, name: String = "weather", preferFresh: Boolean = false): String {
        // A261：本机导入的真报告优先，绝不拉云端脱敏版覆盖。
        if (name == "finance" && hasLocalReport(ctx, name)) {
            val lf = localReportFile(ctx, name)
            setMeta(name, "本机真数据（已导入，不上云）", stampOf(lf.readText(Charsets.UTF_8)))
            return Uri.fromFile(lf).buildUpon()
                .appendQueryParameter("v", lf.lastModified().toString()).build().toString()
        }
        val f = reportCacheFile(ctx, name)
        // 升级刷新必须先于任何读取：原子写入当前版本内置版，不删文件、不留空窗。
        ensureFreshCache(ctx, name)
        // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
        val candidates = if (name == "weather") {
            listOf("backend/data/reports/weather.html", "backend/data/report_mail.html")
        } else {
            listOf("backend/data/reports/$name.html")
        }
        var fetched: String? = null
        var lastError: String? = null
        for (path in candidates) {
            try {
                val html = readRaw(ctx, path, preferFresh)
                if (!html.isNullOrBlank()) { fetched = html; break }
            } catch (e: Exception) {
                // A47：不再静默吞——记下真实错误，UI 显示"云端拉取失败"来源。
                lastError = "${e.javaClass.simpleName}: ${e.message}"
                android.util.Log.w("ButlerReport", "fetch $name from $path failed: $lastError")
            }
        }
        // 只在内容变化时写文件，避免每次刷新都更新 mtime 导致 WebView 重载。
        // A95：GitHub Contents API 边缘缓存约 60s（见 GitHubApi.kt A44 注释），
        // 下拉时可能拿到"写入前"的旧响应。若拉到的 HTML 数据戳比本地缓存更旧，
        // 拒绝覆盖——否则新数据被 CDN 陈旧响应刷回旧的，用户看到「下拉没更新、
        // 过一分钟边缘缓存过期才自动变新」。戳相等但内容不同仍覆盖（同刻重算场景）。
        val source: String
        if (!fetched.isNullOrBlank()) {
            val cachedText = if (f.exists() && f.length() > 0L) f.readText(Charsets.UTF_8) else null
            val fetchedStamp = stampOf(fetched)
            val cachedStamp = if (cachedText != null) stampOf(cachedText) else ""
            val isStale = cachedStamp.isNotBlank() && fetchedStamp.isNotBlank() && fetchedStamp < cachedStamp
            if (isStale) {
                android.util.Log.i("ButlerReport",
                    "$name: skip stale cloud stamp=$fetchedStamp < cache=$cachedStamp, keep cache")
                source = "本地缓存（云端响应较旧，已保留新数据）"
            } else {
                if (cachedText == null || cachedText != fetched) atomicWrite(f, fetched)
                source = "云端最新"
            }
        } else {
            // 云端拉取失败：ensureFreshCache 已保证升级当次是内置修复版；
            // 这里只处理"文件确实为空/不存在"的极端情况，同样用原子写覆盖。
            val hadCache = f.exists() && f.length() > 0L
            if (!hadCache) readBundledReport(ctx, name)?.let { atomicWrite(f, it) }
            source = if (hadCache) "本地缓存（云端拉取失败）" else "APK 内置版（云端拉取失败）"
            android.util.Log.w("ButlerReport", "report $name degraded to $source; error=$lastError")
        }
        // 从实际展示的 HTML 里解析「更新时间：YYYY-MM-DD HH:MM」，作为真实数据新鲜度。
        val stamp = stampOf(if (f.exists()) f.readText(Charsets.UTF_8) else "")
        setMeta(name, source, stamp)
        return reportFileUri(ctx, name)
    }

    /** A356：重抓前快照本地缓存内容指纹；完成后用它确认屏幕上真的换成了新报告。 */
    fun cachedReportDigest(ctx: Context, name: String): String = try {
        val f = reportCacheFile(ctx, name)
        if (!f.exists() || f.length() == 0L) "" else
            java.security.MessageDigest.getInstance("SHA-256").digest(f.readBytes())
                .joinToString("") { "%02x".format(it) }
    } catch (_: Exception) { "" }
}
