package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.reflect.TypeToken
import retrofit2.HttpException

/**
 * 云端同步：把勾选了「同步到云端」的本地任务备份到私有仓库的 user_tasks.json。
 * 用途是换机/重装后恢复任务配置；提醒本身由 APP 本地执行，不依赖云端调度。
 */
object CloudSync {
    private const val PATH = "backend/config/user_tasks.json"
    private const val ACCEPT = "application/vnd.github+json"
    private const val VERSION = "2022-11-28"
    private val gson = Gson()
    private val listType = object : TypeToken<List<LocalTask>>() {}.type

    /** 上传勾选同步的任务。返回是否成功。 */
    suspend fun push(ctx: Context, tasks: List<LocalTask>): Boolean {
        val token = Preferences.getToken(ctx)
        val repo = Preferences.getRepo(ctx)
        val parts = repo.split("/")
        if (token.isBlank() || parts.size != 2) return false
        val api = GitHubApi.create()
        val auth = "Bearer $token"

        // 更新已有文件需要 sha；文件不存在时新建。
        var sha: String? = null
        try {
            val existing = api.getContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH)
            sha = existing.sha
        } catch (e: HttpException) {
            if (e.code() != 404) return false
        } catch (e: Exception) {
            return false
        }

        val payload = tasks.filter { it.syncToCloud }
        val json = gson.toJson(payload)
        // A39：@Body 必须是 JsonObject（无泛型通配符），Map<String,Any> 会让
        // Retrofit 2.11 在构造请求时抛 IllegalArgumentException，请求根本发不出去。
        val body = JsonObject().apply {
            addProperty("message", "chore: sync user tasks from haodong app")
            addProperty("content", Base64.encodeToString(json.toByteArray(Charsets.UTF_8), Base64.NO_WRAP))
            addProperty("branch", "master")
            if (sha != null) addProperty("sha", sha)
        }

        return try {
            val resp = api.putContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH, body)
            resp.isSuccessful
        } catch (e: Exception) {
            false
        }
    }

    /** 从云端恢复任务配置（与本地按 id 合并，云端为准）。失败返回空列表。 */
    suspend fun pull(ctx: Context): List<LocalTask> {
        val token = Preferences.getToken(ctx)
        val repo = Preferences.getRepo(ctx)
        if (token.isBlank()) return emptyList()
        return try {
            val content = GitHubApi.readContent(token, repo, PATH)
            val raw = String(Base64.decode(content.content.replace("\n", ""), Base64.DEFAULT))
            gson.fromJson<List<LocalTask>>(raw, listType) ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }
}
