package com.example.butler.data

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

/**
 * 本地任务模型。本地任务由 APP 自己管理并到点提醒，不依赖电脑/云端。
 * repeatDays: 0=周日 ... 6=周六；空列表表示每天。
 */
data class LocalTask(
    val id: String,
    val name: String,
    val time: String,              // "HH:mm"
    val repeatDays: List<Int> = emptyList(),
    val note: String = "",
    val enabled: Boolean = true,
    val syncToCloud: Boolean = false,
    val createdAt: Long = System.currentTimeMillis()
)

/** 本地任务持久化：SharedPreferences + Gson，增删改查都在这里。 */
object LocalTaskStore {
    private const val PREF = "butler_local_tasks"
    private const val KEY_TASKS = "tasks"
    private const val KEY_REMIND = "reminded_"
    private val gson = Gson()
    private val listType = object : TypeToken<List<LocalTask>>() {}.type

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    fun load(ctx: Context): List<LocalTask> {
        val raw = prefs(ctx).getString(KEY_TASKS, "[]") ?: "[]"
        return try {
            gson.fromJson<List<LocalTask>>(raw, listType) ?: emptyList()
        } catch (e: Exception) {
            emptyList()
        }
    }

    fun save(ctx: Context, tasks: List<LocalTask>) {
        prefs(ctx).edit().putString(KEY_TASKS, gson.toJson(tasks)).apply()
    }

    fun upsert(ctx: Context, task: LocalTask) {
        val list = load(ctx).toMutableList()
        val idx = list.indexOfFirst { it.id == task.id }
        if (idx >= 0) list[idx] = task else list.add(task)
        save(ctx, list)
    }

    fun delete(ctx: Context, id: String) {
        save(ctx, load(ctx).filterNot { it.id == id })
    }

    /** 同一任务同一天只提醒一次。 */
    fun markReminded(ctx: Context, taskId: String, date: String) {
        prefs(ctx).edit().putBoolean("$KEY_REMIND${taskId}_$date", true).apply()
    }

    fun wasReminded(ctx: Context, taskId: String, date: String): Boolean =
        prefs(ctx).getBoolean("$KEY_REMIND${taskId}_$date", false)
}
