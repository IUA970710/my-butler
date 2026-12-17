package com.example.butler.data

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken

/**
 * 本地任务模型。本地任务由 APP 自己管理并到点提醒，不依赖电脑/云端。
 *
 * 重复规则（P0 事项提醒，2026-11-27 用户拍板方案A「时间流清单」）：
 * - repeatRule: weekly / monthly_day / monthly_last / yearly
 * - weekly    → 用 repeatDays（0=周日 ... 6=周六；空列表表示每天）
 * - monthly_day → monthDay 每月固定日（房租 1 号）
 * - monthly_last → 每月最后一天（医保，自动适配大小月/闰年 2 月）
 * - yearly    → monthDay + yearMonth 每年生日（公历优先）
 * - advanceDays: 提前 N 天再提醒一次（0=仅当日）；当日提醒始终存在
 * - category: 居住/健康/人情/其他；pinned: 置顶
 *
 * 新增字段全部带默认值 + Gson 反序列化 null 兜底，保证旧数据（只有 repeatDays）不崩。
 */
data class LocalTask(
    val id: String,
    val name: String,
    val time: String,              // "HH:mm"
    val repeatDays: List<Int> = emptyList(),
    val note: String = "",
    val enabled: Boolean = true,
    val syncToCloud: Boolean = false,
    val createdAt: Long = System.currentTimeMillis(),
    val repeatRule: String? = null,
    val monthDay: Int? = null,
    val yearMonth: Int? = null,
    val advanceDays: Int? = null,
    val category: String? = null,
    val pinned: Boolean? = null,
    // 股市资金准备（房租取钱）：按交易日倒推卖出/转出/缴租三段提醒。
    // 全部可空 + 默认值，旧数据 Gson 反序列化后走访问器兜底，不崩。
    val fundMode: Boolean? = null,
    val fundAmount: String? = null,
    val fundEarly: Boolean? = null,
    // 农历生日：calendarType="lunar" 时 monthDay/yearMonth 按农历解释，
    // 由 LunarCalendar 换算成公历再排闹钟。旧数据 null → 阳历，行为不变。
    val calendarType: String? = null
) {
    val rule: String get() = repeatRule ?: "weekly"
    val advance: Int get() = (advanceDays ?: 0).coerceAtLeast(0)
    val cat: String get() = category ?: "其他"
    val isPinned: Boolean get() = pinned == true
    val day: Int get() = (monthDay ?: 1).coerceIn(1, 31)
    val isFundMode: Boolean get() = fundMode == true
    val fundAmountText: String get() = fundAmount ?: ""
    val isFundEarly: Boolean get() = fundEarly == true
    val isLunar: Boolean get() = calendarType == "lunar"
    // 农历复用 yearMonth（月）/ monthDay（日）两个字段，避免新增存储字段。
    val lunarMonth: Int get() = (yearMonth ?: 1).coerceIn(1, 12)
    val lunarDay: Int get() = (monthDay ?: 1).coerceIn(1, 30)
}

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
            // Gson 不跑构造函数：旧数据缺字段时 repeatRule 等为 null，访问器已兜底。
            // 这里再过滤掉可能反序列化的 null 元素，杜绝后续遍历 NPE。
            (gson.fromJson<List<LocalTask>>(raw, listType) ?: emptyList()).filterNotNull()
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
