package com.example.butler.data

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.TimeZone

/**
 * 本地任务执行记录（A34·2026-11-28 用户反馈）。
 *
 * 背景：本地提醒（医保/房租等）到点只弹通知栏，不写云端 notices.json，
 * 导致「执行动态」页（只读云端）永远空——用户 20:00 收到医保通知，
 * 20:09 打开执行动态却是「暂无执行记录」，非常割裂。
 *
 * 设计：
 * - 与云端 NoticeRow 同结构，直接合并进执行动态列表，UI 无需改动；
 * - SharedPreferences + Gson 持久化（与 LocalTaskStore 同范式），只保留最近 N 条；
 * - id 用 "local-<taskId>-<kind>-<毫秒>"，保证唯一且不与其他通知冲突；
 * - created_at 用 ISO-8601 带 +08:00，与云端字典序时间口径一致；
 * - 全部读写包 try-catch，坏数据只退化为空列表，绝不崩主线程（P0 铁律）。
 */
object LocalNoticeStore {
    private const val PREF = "butler_local_notices"
    private const val KEY = "items"
    private const val MAX = 50
    private val gson = Gson()
    private val type = object : TypeToken<MutableList<NoticeRow>>() {}.type

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    /**
     * 追加一条本地执行记录。写失败静默忽略，绝不影响通知弹出。
     * createdAt 非空时用它（云端通知弹窗→用云端原始时间，与通知详情/云端条目同源）；
     * 留空则取当前时间（本地闹钟提醒沿用旧行为）。
     */
    fun add(ctx: Context, id: String, title: String, body: String,
            level: String = "info", createdAt: String = "", taskId: String = "") {
        try {
            val items = all(ctx).toMutableList()
            val created = if (createdAt.isNotBlank()) createdAt else isoNow()
            items.add(NoticeRow(id = id, title = title, body = body,
                level = level, created_at = created, task_id = taskId))
            // 去重上限：只保留最近 MAX 条，按时间倒序取前 MAX。
            val trimmed = items.sortedByDescending { it.created_at }.take(MAX)
            prefs(ctx).edit().putString(KEY, gson.toJson(trimmed)).apply()
        } catch (_: Exception) {
            // 本地记录失败不影响主流程（通知已经弹过了）
        }
    }

    /** 读取全部本地执行记录（时间倒序）；逐条容错，单条坏数据不连累其余。 */
    fun all(ctx: Context): List<NoticeRow> = try {
        val raw = prefs(ctx).getString(KEY, "") ?: ""
        if (raw.isBlank()) emptyList()
        else {
            val list: MutableList<NoticeRow> = gson.fromJson(raw, type) ?: mutableListOf()
            // NoticeRow 五字段非空；Gson 对坏数据填 null，直接排序会 NPE
            // 导致整批丢失。用 runCatching 逐条过滤，坏一条只丢一条。
            list.filter { row ->
                runCatching { row.created_at.length > 0 && row.id.length > 0 }.getOrDefault(false)
            }.sortedByDescending { it.created_at }
        }
    } catch (_: Exception) {
        emptyList()
    }

    /** 删除指定 id（执行动态左滑删除时同步清本地记录）。 */
    fun remove(ctx: Context, ids: Collection<String>) {
        if (ids.isEmpty()) return
        try {
            val left = all(ctx).filterNot { it.id in ids }
            prefs(ctx).edit().putString(KEY, gson.toJson(left)).apply()
        } catch (_: Exception) {}
    }

    /** 清空全部（设置页「清除执行动态」时用）。 */
    fun clear(ctx: Context) {
        try { prefs(ctx).edit().putString(KEY, "").apply() } catch (_: Exception) {}
    }

    private fun isoNow(): String {
        // Locale.ROOT：避免佛教历地区产出佛历年份，与云端 ISO Gregorian 口径一致。
        val fmt = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.ROOT)
        fmt.timeZone = TimeZone.getTimeZone("Asia/Shanghai")
        return fmt.format(java.util.Date())
    }
}
