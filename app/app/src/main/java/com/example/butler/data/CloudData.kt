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

    private fun toDataUri(html: String): String {
        if (html.isBlank()) return ""
        val b64 = Base64.encodeToString(html.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
        return "data:text/html;base64,$b64"
    }

    /** 读取本地缓存的报告，转成 WebView 可直接加载的 data URI（不联网），用于秒开。 */
    fun cachedReportUri(ctx: Context, name: String): String = try {
        val f = reportCacheFile(ctx, name)
        toDataUri(if (f.exists()) f.readText(Charsets.UTF_8) else "")
    } catch (e: Exception) {
        ""
    }

    /** 读取统一报告目录里的 HTML，转成 WebView 可直接加载的 data URI，并写入本地缓存。 */
    private fun readRawSafe(ctx: Context, path: String): String? = try {
        readRaw(ctx, path)
    } catch (e: Exception) {
        null
    }

    fun loadReportHtml(ctx: Context, name: String = "weather"): String {
        // 兼容旧路径：新目录读不到（含 404 抛错）时回退到历史文件。
        val candidates = if (name == "weather") {
            listOf("backend/data/reports/weather.html", "backend/data/report_mail.html")
        } else {
            listOf("backend/data/reports/$name.html")
        }
        var html: String? = null
        for (path in candidates) {
            html = readRawSafe(ctx, path)
            if (!html.isNullOrBlank()) break
        }
        if (!html.isNullOrBlank()) {
            try { reportCacheFile(ctx, name).writeText(html, Charsets.UTF_8) } catch (_: Exception) {}
        }
        return toDataUri(if (html.isNullOrBlank()) {
            try { reportCacheFile(ctx, name).readText(Charsets.UTF_8) } catch (_: Exception) { "" }
        } else html)
    }
}
