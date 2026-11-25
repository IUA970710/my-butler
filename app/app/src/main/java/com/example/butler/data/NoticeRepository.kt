package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

/** 从私有 GitHub 仓库读取通知，用本地水位去重，不写回仓库。 */
class NoticeRepository(private val ctx: Context) {
    private val api = GitHubApi.create()
    private val gson = Gson()
    private val noticeListType = object : TypeToken<List<Notice>>() {}.type

    /** 拉取所有通知，按 created_at 升序，只返回水位之后的新通知。 */
    suspend fun fetchNew(): List<Notice> {
        val token = Preferences.getToken(ctx)
        require(token.isNotBlank()) { "未配置 GitHub token" }
        val repo = Preferences.getRepo(ctx)
        val parts = repo.split("/")
        require(parts.size == 2) { "仓库格式应为 owner/repo" }

        val content = api.getContent(
            auth = "Bearer $token",
            accept = "application/vnd.github+json",
            version = "2022-11-28",
            owner = parts[0],
            repo = parts[1],
            path = "backend/data/notifications/notices.json"
        )
        val raw = String(Base64.decode(content.content.replace("\n", ""), Base64.DEFAULT))
        val all: List<Notice> = gson.fromJson(raw, noticeListType) ?: emptyList()
        val sorted = all.sortedBy { it.created_at }

        val lastId = Preferences.getLastNoticeId(ctx)
        val fresh = if (lastId.isBlank()) {
            // 首次配置：不推送历史通知，直接把水位设到最新一条
            sorted.lastOrNull()?.let { Preferences.setLastNoticeId(ctx, it.id) }
            emptyList()
        } else {
            val lastIndex = sorted.indexOfFirst { it.id == lastId }
            if (lastIndex >= 0) sorted.drop(lastIndex + 1) else sorted
        }
        return fresh
    }

    /** 标记已处理：把水位推进到最新一条。 */
    fun markProcessed(notices: List<Notice>) {
        notices.lastOrNull()?.let { Preferences.setLastNoticeId(ctx, it.id) }
    }
}
