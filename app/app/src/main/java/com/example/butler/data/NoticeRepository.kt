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

    /** 一个通知源的解析结果；newest=最新条目时间，用于多源仲裁而不是盲信先返回者。 */
    private data class NoticeSource(val name: String, val notices: List<Notice>, val newest: Long)

    private fun parseSource(name: String, body: String): NoticeSource? = try {
        val list = GSON.fromJson<List<Notice>>(body, NOTICE_LIST_TYPE) ?: emptyList()
        NoticeSource(name, list, list.maxOfOrNull { parseCreatedAt(it.created_at) } ?: 0L)
    } catch (e: Exception) {
        android.util.Log.w("NoticeRepository", "parse failed source=$name: ${e.javaClass.simpleName}")
        null
    }

    private suspend fun readAll(preferFresh: Boolean = false): List<Notice> {
        val repo = Preferences.getRepo(ctx)
        if (!preferFresh) {
            return GSON.fromJson<List<Notice>>(GitHubApi.readPublicTextBlocking(repo, PATH), NOTICE_LIST_TYPE) ?: emptyList()
        }
        // A357（2026-12-28 实机回归）：旧实现把匿名API第一个200当作最新并直接返回；夜间匿名额度耗尽/边缘旧响应时
        // 即使raw已有新内容也不会看，10次探针全拉空，直到解锁后周期raw才一次补弹两档。现改为：
        //   ① 有本机PAT用认证新鲜源（5000/h，仍8s上限）；无PAT才用旧匿名新鲜源。
        //   ② 同时取raw独立源；两路分别解析验真，按最新 created_at、再按条目数选新，不让旧200遮住新raw。
        //   ③ 新鲜源异常仍回退raw；两路都不可用才抛异常让外层有界续探，既有台账去重与Mutex不变。
        val sources = ArrayList<NoticeSource>()
        val token = Preferences.getToken(ctx)
        try {
            val freshBody = if (token.isNotBlank()) {
                GitHubApi.readFreshAuthenticatedTextBlocking(repo, PATH, token)
            } else {
                GitHubApi.readFreshPublicTextBlocking(repo, PATH)
            }
            parseSource(if (token.isNotBlank()) "auth" else "anon", freshBody)?.let { sources.add(it) }
        } catch (e: Exception) {
            android.util.Log.w("NoticeRepository", "fresh source unavailable, fallback raw: ${e.message}")
        }
        try {
            val rawBody = GitHubApi.readPublicTextBlocking(repo, PATH)
            parseSource("raw", rawBody)?.let { sources.add(it) }
        } catch (e: Exception) {
            android.util.Log.w("NoticeRepository", "raw source unavailable: ${e.message}")
        }
        if (sources.isEmpty()) throw IllegalStateException("通知新鲜源与raw均不可用，保留台账待下次探针")
        val chosen = sources.maxWithOrNull(compareBy<NoticeSource> { it.newest }.thenBy { it.notices.size })!!
        val summary = sources.joinToString(",") { "${it.name}:n=${it.notices.size},max=${it.newest}" }
        if (sources.size > 1 && sources.any { it.name != chosen.name && chosen.newest > it.newest }) {
            android.util.Log.i("NoticeRepository", "newest source wins chosen=${chosen.name} [$summary]")
        }
        android.util.Log.i("NoticeRepository", "read preferFresh=true chosen=${chosen.name} [$summary]")
        return chosen.notices
    }

    /**
     * 拉取未投递通知（2026-11-27 漏弹事故后的收敛版）。
     *
     * 旧实现两个致命点：① fetchNew 内部就把水位推到最新（轮询被 REPLACE 取消时
     * 通知永久丢失）；② 30 分钟过期窗口把延迟到达的机票命中直接丢弃。
     * 现在改为「逐条投递台账」：只有 Notifier.show 成功后才 markProcessed 记账，
     * 未投递的下次轮询还会重试；窗口放宽到 24h，不再因延迟漏掉真实低价票（A12）。
     */
    suspend fun fetchNew(preferFresh: Boolean = false): List<Notice> {
        val sorted = readAll(preferFresh).sortedBy { it.created_at }
        val shownBefore = Preferences.getShownNoticeIds(ctx)
        val lastId = Preferences.getLastNoticeId(ctx)
        val cutoff = System.currentTimeMillis() - 24 * 60 * 60 * 1000L

        if (shownBefore.isEmpty()) {
            // 升级迁移：旧水位之前的通知视为已投递，避免一次安装把历史全弹一遍。
            val seed = if (lastId.isBlank()) sorted else sorted.takeWhile { it.id != lastId } +
                listOfNotNull(sorted.firstOrNull { it.id == lastId })
            Preferences.markNoticeShown(ctx, seed.map { it.id })
        }
        val already = Preferences.getShownNoticeIds(ctx)
        val fresh = sorted.filter {
            it.id !in already && parseCreatedAt(it.created_at) >= cutoff
        }
        // 一次性补救：升级前台账为空、旧水位已指向最新机票命中（事故现场），
        // 说明这条命中从未真正弹过 → 补投一次；记入台账后不会再重复。
        val latest = sorted.lastOrNull()
        if (fresh.isEmpty() && shownBefore.isEmpty() && lastId == latest?.id &&
            latest.task_id == "flight_hit" &&
            parseCreatedAt(latest.created_at) >= cutoff) {
            return listOf(latest)
        }
        return fresh
    }

    /** 测试用：读取最新一条通知，不改动水位。 */
    suspend fun latest(): Notice? = try {
        readAll().maxByOrNull { parseCreatedAt(it.created_at) }
    } catch (e: Exception) {
        null
    }

    /** 仅在系统通知真正投递成功后调用：逐条记账 + 推进旧水位（兼容旧版本）。 */
    fun markProcessed(notices: List<Notice>) {
        if (notices.isEmpty()) return
        Preferences.markNoticeShown(ctx, notices.map { it.id })
        notices.maxByOrNull { parseCreatedAt(it.created_at) }?.let {
            Preferences.setLastNoticeId(ctx, it.id)
        }
    }
}
