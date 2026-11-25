package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

/** 云端只读数据模型（供结果页展示）。 */
data class TaskRow(val id: String, val name: String, val enabled: Boolean, val cron: String)
data class NoticeRow(
    val id: String,
    val title: String,
    val body: String,
    val level: String,
    val created_at: String
)

/** 云端只读数据加载：任务列表、执行动态、天气报告。全部在 IO 线程。 */
object CloudData {
    private val gson = Gson()
    private val noticeType = object : TypeToken<List<NoticeRow>>() {}.type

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

    fun loadTasks(ctx: Context): List<TaskRow> {
        return try {
            val raw = readRaw(ctx, "backend/config/tasks.json") ?: return emptyList()
            val map = gson.fromJson(raw, Map::class.java)
            @Suppress("UNCHECKED_CAST")
            val arr = (map?.get("tasks") as? List<Map<String, Any>>) ?: emptyList()
            arr.map {
                TaskRow(
                    id = it["id"]?.toString().orEmpty(),
                    name = it["name"]?.toString().orEmpty(),
                    enabled = it["enabled"] == true,
                    cron = it["cron"]?.toString().orEmpty()
                )
            }
        } catch (e: Exception) {
            emptyList()
        }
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

    /** 读取统一报告目录里的 HTML，转成 WebView 可直接加载的 data URI。 */
    fun loadReportHtml(ctx: Context, name: String = "weather"): String {
        return try {
            val path = if (name == "weather") {
                // 兼容旧路径：优先新目录，回退到历史文件。
                readRaw(ctx, "backend/data/reports/weather.html")
                    ?: readRaw(ctx, "backend/data/report_mail.html")
            } else {
                readRaw(ctx, "backend/data/reports/$name.html")
            } ?: return ""
            val b64 = Base64.encodeToString(path.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
            "data:text/html;base64,$b64"
        } catch (e: Exception) {
            ""
        }
    }
}
