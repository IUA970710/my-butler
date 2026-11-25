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

    fun loadReportHtml(ctx: Context): String {
        return try {
            val raw = readRaw(ctx, "backend/data/report_mail.html") ?: return ""
            val b64 = Base64.encodeToString(raw.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
            "data:text/html;base64,$b64"
        } catch (e: Exception) {
            ""
        }
    }
}
