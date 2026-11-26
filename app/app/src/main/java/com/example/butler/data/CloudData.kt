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
    val created_at: String
)

/** 云端拉取结果：失败时不返回空数据覆盖本地缓存。 */
sealed class CloudResult<out T> {
    data class Success<T>(val data: T) : CloudResult<T>()
    data class Failure(val error: Exception) : CloudResult<Nothing>()
}

/** 结果页轻量缓存快照：任务列表 + 执行动态（报告单独按文件缓存）。 */
data class CloudSnapshot(val tasks: List<CloudTask>, val notices: List<NoticeRow>)

/** 云端只读数据加载：执行动态、天气窗口计划、报告。全部在 IO 线程。 */
object CloudData {
    private val gson = Gson()
    private val noticeType = object : TypeToken<List<NoticeRow>>() {}.type
    private val snapshotType = object : TypeToken<CloudSnapshot>() {}.type
    private const val SNAPSHOT_FILE = "cloud_snapshot.json"
    // 天气计划一次冷启动只拉一次，避免 onCreate 与结果页并发抢带宽。
    @Volatile private var planCache: Map<String, Double>? = null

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

    /** 临时文件写成功后 rename，避免读者看到写了一半的文件。 */
    private fun atomicWrite(target: File, content: String) {
        val tmp = File(target.parentFile, target.name + ".tmp")
        try {
            tmp.writeText(content, Charsets.UTF_8)
            if (target.exists()) target.delete()
            tmp.renameTo(target)
        } catch (_: Exception) {
            try { tmp.delete() } catch (_: Exception) {}
        }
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

    /** 拉取通知：失败返回 Failure，调用方据此保留本地缓存而非写空。 */
    fun loadNotices(ctx: Context): CloudResult<List<NoticeRow>> {
        return try {
            val raw = readRaw(ctx, "backend/data/notifications/notices.json")
                ?: return CloudResult.Failure(Exception("仓库或 token 未配置"))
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

    private fun reportCacheFile(ctx: Context, name: String) =
        File(ctx.filesDir, "report_${name}.html")

    /** 报告统一用 file:// 加载：WebView 直接读本地文件，避免把几百 KB HTML 编码成
     *  data URI 再跨进程传递/解析（这是切标签卡顿的主因）。无缓存返回空串。
     *  URI 带 lastModified 版本号，文件被云端更新覆写后 WebView 才会重新加载。 */
    private fun reportFileUri(ctx: Context, name: String): String {
        val f = reportCacheFile(ctx, name)
        if (!f.exists() || f.length() == 0L) return ""
        return Uri.fromFile(f).buildUpon()
            .appendQueryParameter("v", f.lastModified().toString()).build().toString()
    }

    /** 本地缓存报告 URI（不联网），用于秒开。 */
    fun cachedReportUri(ctx: Context, name: String): String = reportFileUri(ctx, name)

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
     *  优先级：云端 > 本地缓存 > APK 内置 assets（三级兜底，任何情况下都有报告可显示）。 */
    fun loadReportHtml(ctx: Context, name: String = "weather"): String {
        // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
        val candidates = if (name == "weather") {
            listOf("backend/data/reports/weather.html", "backend/data/report_mail.html")
        } else {
            listOf("backend/data/reports/$name.html")
        }
        var fetched: String? = null
        for (path in candidates) {
            val html = readRawSafe(ctx, path)
            if (!html.isNullOrBlank()) { fetched = html; break }
        }
        // 只在内容变化时写文件，避免每次刷新都更新 mtime 导致 WebView 重载。
        if (!fetched.isNullOrBlank()) {
            val f = reportCacheFile(ctx, name)
            if (!f.exists() || f.readText(Charsets.UTF_8) != fetched) {
                atomicWrite(f, fetched)
            }
        } else {
            // 云端拉取失败：本地已有缓存则保留（不覆盖，可能是更新的版本）；
            // 连缓存都没有（首次离线安装）才用 APK 内置版本，杜绝空白页。
            val f = reportCacheFile(ctx, name)
            if (!f.exists() || f.length() == 0L) {
                readBundledReport(ctx, name)?.let { atomicWrite(f, it) }
            }
        }
        return reportFileUri(ctx, name)
    }
}
