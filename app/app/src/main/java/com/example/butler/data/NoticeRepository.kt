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
        // 首次配置、或水位已被 500 条上限截断移出数组时，只推送近 30 分钟内的通知。
        // 这是刻意设计：超过 30 分钟的历史积压按"已过期"丢弃并推进水位，换取不刷屏；
        // 完整历史仍可在「执行动态」列表查看，不受推送水位影响。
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
