package com.example.butler.data

import java.util.Calendar

/**
 * 执行记录与智能提醒（2026-12-21）。
 *
 * 纯逻辑层：不依赖 Android Context / 网络 / 时钟——所有函数显式接收 [days] 与 [today]，
 * 便于 JVM 单测覆盖全部场景（含故障注入）。存储层在 Preferences，注入层在 HabitInject。
 *
 * 铁律（用户 12-21 拍板）：
 *  1) 提醒必须先问"天气给没给机会"（W=本周适宜窗口天数）；W 不足时不催次数，
 *     从根上杜绝"天气天天不宜却怪用户没做"的误提醒。三项共用同一套 W/E 规则。
 *  2) 统计数字照常客观显示（E=打钩天数），只有"提醒"受 W 约束。
 *  3) 评分层 window_score.py 一行不改；本逻辑只作用于提醒文案/紧急度。
 *  4) A323（2026-12-23 用户纠正）：提醒由「周进度」升级为「未来天气窗口驱动」——
 *     未来好天气窗口还够补，就不在周初催；只有窗口快用完/后面转坏时才提醒抓紧。
 */
object HabitTracker {

    const val KEY_RIDE = "ride"
    const val KEY_VENT = "vent"
    const val KEY_DRY = "dry"
    val ACTIVITIES = listOf(KEY_RIDE, KEY_VENT, KEY_DRY)

    const val LEVEL_HIGH = "high"
    const val LEVEL_MID = "mid"
    const val LEVEL_LOW = "low"

    /** 权威阈值（只用于提醒，不进评分）。开窗达标线 3 天/周（用户 2026-12-21 拍板）。 */
    object Rules {
        const val RIDE_MIN = 3          // WHO：每周 3–5 次
        const val RIDE_MAX = 5
        const val VENT_MIN = 3          // 用户拍板：每周 ≥3 天
        const val DRY_MIN = 1           // 央视/人民日报：每周 1 次
        const val DRY_STALE = 9         // 超 9 天未晒（>每周1次）升级提醒
        const val KEEP_DAYS = 90        // 本地历史滚动保留 90 天
        const val NOT_OK_STREAK = 3     // 连续不宜 ≥3 天触发"转好抓紧"
        const val SKIP_STREAK = 3       // 连续适宜却没做 ≥3 天升级为高优先级
        const val DONE_STREAK = 3       // 连续执行 ≥3 天提示休息

        /** 判定"天气给了机会"的最低窗口天数：达不到就不催该项次数。 */
        fun windowMin(key: String): Int = when (key) {
            KEY_RIDE -> 3
            KEY_VENT -> 3
            KEY_DRY -> 1
            else -> 1
        }

        /** 每周次数下限：低于此值才催（在 W 达标前提下）。 */
        fun weekMin(key: String): Int = when (key) {
            KEY_RIDE -> RIDE_MIN
            KEY_VENT -> VENT_MIN
            KEY_DRY -> DRY_MIN
            else -> 1
        }

        fun label(key: String): String = when (key) {
            KEY_RIDE -> "骑行"
            KEY_VENT -> "开窗通风"
            KEY_DRY -> "晾晒被褥"
            else -> key
        }
    }

    /** 单日快照：3 位"天气是否适宜"+3 位"是否打钩"。 */
    data class HabitDay(
        val date: String,                 // yyyy-MM-dd
        val rideOk: Boolean, val ventOk: Boolean, val dryOk: Boolean,
        val rideDone: Boolean, val ventDone: Boolean, val dryDone: Boolean
    ) {
        fun ok(key: String): Boolean = when (key) {
            KEY_RIDE -> rideOk; KEY_VENT -> ventOk; KEY_DRY -> dryOk; else -> false
        }
        fun done(key: String): Boolean = when (key) {
            KEY_RIDE -> rideDone; KEY_VENT -> ventDone; KEY_DRY -> dryDone; else -> false
        }

        /** 单行紧凑存储：date|rOk,vOk,dOk|rDone,vDone,dDone（1/0）。 */
        fun encode(): String = listOf(
            date,
            listOf(rideOk, ventOk, dryOk).joinToString("") { if (it) "1" else "0" },
            listOf(rideDone, ventDone, dryDone).joinToString("") { if (it) "1" else "0" }
        ).joinToString("|")

        companion object {
            fun parse(line: String): HabitDay? = try {
                val p = line.split("|")
                if (p.size != 3 || p[1].length != 3 || p[2].length != 3) null
                else HabitDay(
                    date = p[0],
                    rideOk = p[1][0] == '1', ventOk = p[1][1] == '1', dryOk = p[1][2] == '1',
                    rideDone = p[2][0] == '1', ventDone = p[2][1] == '1', dryDone = p[2][2] == '1'
                )
            } catch (_: Exception) {
                null
            }
        }
    }

    /** 云端天气计划中的未来逐日可行性（A323），APP 不本地重算天气。 */
    data class OutlookDay(
        val date: String,
        val rideOk: Boolean, val ventOk: Boolean, val dryOk: Boolean
    ) {
        fun ok(key: String): Boolean = when (key) {
            KEY_RIDE -> rideOk; KEY_VENT -> ventOk; KEY_DRY -> dryOk; else -> false
        }
    }

    data class Reminder(val key: String, val level: String, val text: String)

    // ---------- 日期工具（Calendar，minSdk24 无 java.time） ----------
    private fun parse(date: String): Calendar = Calendar.getInstance().apply {
        val p = date.split("-").map { it.toInt() }
        set(p[0], p[1] - 1, p[2], 0, 0, 0)
        set(Calendar.MILLISECOND, 0)   // 否则 daysBetween 的毫秒差会让整日差少算 1 天
    }

    private fun fmt(c: Calendar): String = "%04d-%02d-%02d".format(
        c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH)
    )

    private fun minusDays(date: String, n: Int): String = parse(date).apply {
        add(Calendar.DAY_OF_MONTH, -n)
    }.let { fmt(it) }

    /** 本周剩余天数（不含今天；周一=6，周日=0）。 */
    private fun daysLeftInWeek(today: String): Int {
        val dow = parse(today).get(Calendar.DAY_OF_WEEK)
        return if (dow == Calendar.SUNDAY) 0 else 6 - (dow - Calendar.MONDAY)
    }

    /** 自然周周日（周一=本周起点）。 */
    fun weekEnd(today: String): String = minusDays(weekStart(today), -6)

    /** 自然周周一（周一=本周起点）。 */
    fun weekStart(today: String): String {
        val c = parse(today)
        val dow = c.get(Calendar.DAY_OF_WEEK)
        val sinceMon = if (dow == Calendar.SUNDAY) 6 else dow - Calendar.MONDAY
        return minusDays(today, sinceMon)
    }

    fun monthStart(today: String): String = "${today.substring(0, 7)}-01"

    /** 本周（周一至今）的快照，按日期升序。 */
    fun weekDays(days: List<HabitDay>, today: String): List<HabitDay> {
        val ws = weekStart(today)
        return days.filter { it.date >= ws && it.date <= today }.sortedBy { it.date }
    }

    /** 本月（1号至今）的快照。 */
    fun monthDays(days: List<HabitDay>, today: String): List<HabitDay> {
        val ms = monthStart(today)
        return days.filter { it.date >= ms && it.date <= today }.sortedBy { it.date }
    }

    /** 本周打钩天数 E。 */
    fun weekDone(days: List<HabitDay>, today: String, key: String): Int =
        weekDays(days, today).count { it.done(key) }

    /** 本月打钩天数。 */
    fun monthDone(days: List<HabitDay>, today: String, key: String): Int =
        monthDays(days, today).count { it.done(key) }

    /** 本周适宜窗口天数 W（天气是否建议）。 */
    fun weekWindow(days: List<HabitDay>, today: String, key: String): Int =
        weekDays(days, today).count { it.ok(key) }

    /** 从今天往前数，连续满足 [pred] 的天数（含今天；今天不满足返回 0）。 */
    private fun streakFromToday(
        byDate: Map<String, HabitDay>, today: String,
        pred: (HabitDay) -> Boolean
    ): Int {
        var n = 0
        var d = today
        while (true) {
            val day = byDate[d] ?: break
            if (!pred(day)) break
            n++
            d = minusDays(d, 1)
        }
        return n
    }

    /** 从昨天往前数，昨天满足 [pred] 的连续天数（用于"连续不宜后今天转好"）。 */
    private fun streakBeforeToday(
        byDate: Map<String, HabitDay>, today: String,
        pred: (HabitDay) -> Boolean
    ): Int {
        var n = 0
        var d = minusDays(today, 1)
        while (true) {
            val day = byDate[d] ?: break
            if (!pred(day)) break
            n++
            d = minusDays(d, 1)
        }
        return n
    }

    /**
     * 生成提醒列表（紧急度 high>mid>low；调用方按 high 优先展示）。
     * 核心：W < windowMin(key) 时不催次数；A323 起周次数不足也由未来窗口余量决定，
     * 不在周初机械催办。outlook 为空时退化为「本周剩余天数」保守判定。
     */
    fun reminders(
        days: List<HabitDay>, today: String,
        outlook: List<OutlookDay> = emptyList()
    ): List<Reminder> {
        val byDate = days.associateBy { it.date }
        val out = mutableListOf<Reminder>()

        for (key in ACTIVITIES) {
            val w = weekWindow(days, today, key)
            val e = weekDone(days, today, key)
            val labelText = Rules.label(key)
            val min = Rules.windowMin(key)
            val todayOk = byDate[today]?.ok(key) ?: false
            val priorNotOk = streakBeforeToday(byDate, today) { !it.ok(key) }

            // 连续不宜后"今天刚转好"——必须放在 W 门槛之前判定：
            // 转好当天 W 往往仍 < 下限（只有今天一天适宜），若先走 W<min 分支会被
            // 当成"天气没给机会"而吞掉这条最该出现的"抓紧窗口"提示。
            if (todayOk && priorNotOk >= Rules.NOT_OK_STREAK) {
                out += Reminder(
                    key, LEVEL_LOW,
                    "连续 ${priorNotOk} 天不宜${labelText}，今天转好，抓紧安排。"
                )
                continue
            }

            if (w < min) {
                // 天气没给机会 → 不催次数；连续不宜才给一条"转好抓紧"的提示。
                val notOkStreak = streakFromToday(byDate, today) { !it.ok(key) }
                if (notOkStreak >= Rules.NOT_OK_STREAK) {
                    out += Reminder(
                        key, LEVEL_LOW,
                        "已连续 ${notOkStreak} 天不宜${labelText}，天气转好抓紧安排。"
                    )
                }
                continue
            }

            // 天气给了机会（W 达标）。

            // 过量提醒：仅骑行有"休息"语义（运动恢复）；连续执行也提示。
            if (key == KEY_RIDE) {
                val doneStreak = streakFromToday(byDate, today) { it.done(key) }
                if (e > Rules.RIDE_MAX || doneStreak >= Rules.DONE_STREAK) {
                    out += Reminder(
                        key, LEVEL_HIGH,
                        "本周已骑 ${e} 次 / 连续 ${doneStreak} 天骑行，建议安排 1–2 天休息恢复。"
                    )
                    continue
                }
            }

            // 晾晒超期：距上次打钩超过 DRY_STALE 天。
            if (key == KEY_DRY && e == 0) {
                val since = days.filter { it.done(key) }.maxOfOrNull { it.date }
                if (since != null) {
                    val gap = daysBetween(since, today)
                    if (gap >= Rules.DRY_STALE) {
                        out += Reminder(
                            key, LEVEL_HIGH,
                            "已 ${gap} 天没晒被褥，螨虫易滋生，今天有日照抓紧晒。"
                        )
                        continue
                    }
                }
            }

            // 次数不足（W 达标前提下），A323：由「未来好天气窗口余量」决定是否催。
            if (e < Rules.weekMin(key)) {
                val need = Rules.weekMin(key) - e
                val we = weekEnd(today)
                val futureGood = outlook.filter { it.date > today && it.date <= we }.count { it.ok(key) }
                // 有云端 outlook 时按天气窗口算；无 outlook 时退化为本周剩余天数，均不周初催。
                val remaining = if (outlook.isNotEmpty()) futureGood else daysLeftInWeek(today)
                if (remaining >= need) continue
                // 今天与未来都没有窗口 → 天气没给机会，不怪用户。
                if (remaining == 0 && !todayOk) continue
                val skips = streakFromToday(byDate, today) { it.ok(key) && !it.done(key) }
                val level = if (skips >= Rules.SKIP_STREAK ||
                    (outlook.isNotEmpty() && remaining == 0 && todayOk)) LEVEL_HIGH else LEVEL_MID
                val tail = if (remaining == 0) "后面天气转差，抓紧今天的好天气窗口。"
                           else "好天气窗口仅剩 $remaining 天，抓紧安排。"
                out += Reminder(
                    key, level,
                    "本周${labelText} ${e} 次，建议 ≥${Rules.weekMin(key)} 次/周。${tail}"
                )
            }
        }

        if (out.isEmpty()) {
            out += Reminder("all", LEVEL_LOW, "本周各项节奏健康，保持。")
        }
        return out
    }

    private fun daysBetween(from: String, to: String): Int {
        val a = parse(from); val b = parse(to)
        return ((b.timeInMillis - a.timeInMillis) / (24L * 3600 * 1000)).toInt()
    }

    /** 滚动淘汰：只保留最近 [keep] 天（含今天）。 */
    fun prune(days: List<HabitDay>, today: String, keep: Int = Rules.KEEP_DAYS): List<HabitDay> {
        val cutoff = minusDays(today, keep - 1)
        return days.filter { it.date >= cutoff && it.date <= today }.sortedBy { it.date }
    }
}
