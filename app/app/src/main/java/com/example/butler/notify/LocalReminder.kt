package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import com.example.butler.data.LocalTask
import com.example.butler.data.LocalTaskStore
import com.example.butler.data.ReminderSchedule
import java.util.Calendar

/**
 * 本地任务提醒：为每个启用的任务注册精确闹钟（AlarmManager），到点由
 * [LocalAlarmReceiver] 弹通知并排下一次。不依赖网络、不依赖电脑、不受 Doze 大幅延迟。
 *
 * P0 方案A（2026-11-27）：支持提前 N 天 + 当日双提醒。
 * - 当日闹钟 kind=due，提前闹钟 kind=advance，用不同 requestCode 区分、互不覆盖。
 * - 重复规则计算统一走 [ReminderSchedule]，本地/提前/当日三处口径一致。
 * - 任务增删改后调用 [rescheduleAll] 重排全部。
 */
object LocalReminder {
    private const val REQ_PREFIX = 0x5A00
    const val KIND_DUE = "due"
    const val KIND_ADVANCE = "advance"
    const val KIND_SELL = "sell"       // 股市资金准备：卖出股票
    const val KIND_TRANSFER = "transfer" // 股市资金准备：银证转账转出

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pendingIntent(ctx: Context, task: LocalTask, kind: String): PendingIntent {
        val intent = Intent(ctx, LocalAlarmReceiver::class.java).apply {
            action = LocalAlarmReceiver.ACTION_FIRE
            putExtra(LocalAlarmReceiver.EXTRA_ID, task.id)
            putExtra(LocalAlarmReceiver.EXTRA_KIND, kind)
        }
        // 四个提醒槽用不同 requestCode，避免 FLAG_UPDATE_CURRENT 互相覆盖。
        val slot = when (kind) {
            KIND_ADVANCE -> 0x2000
            KIND_SELL -> 0x4000
            KIND_TRANSFER -> 0x6000
            else -> 0
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, REQ_PREFIX + slot + task.id.hashCode(), intent, flags)
    }

    /** 把日期 Calendar 套上任务的时刻（HH:mm），返回毫秒。 */
    private fun withTime(day: Calendar, time: String): Long {
        val parts = time.split(":")
        val hour = parts.getOrNull(0)?.toIntOrNull() ?: 8
        val minute = parts.getOrNull(1)?.toIntOrNull() ?: 0
        return (day.clone() as Calendar).apply {
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis
    }

    /**
     * 计算当日提醒的下一次触发时间（毫秒）。
     * 2026-11-27 P0 事故修复：先按"含今天"算；若今天的目标时刻已过（用户当天
     * 新建当天到点的任务时常见），再按"排除今天"取下一周期，绝不能把闹钟设到
     * 过去——否则到点不响。
     */
    fun nextTrigger(task: LocalTask, now: Calendar = Calendar.getInstance()): Long {
        val day = ReminderSchedule.nextOccurrence(task, now, includeToday = true)
            ?: return (now.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 1) }.timeInMillis
        val trigger = withTime(day, task.time)
        if (trigger > now.timeInMillis) return trigger
        // 今天时刻已过 → 取下一周期
        val next = ReminderSchedule.nextOccurrence(task, now, includeToday = false)
            ?: return trigger + 24L * 3600 * 1000
        return withTime(next, task.time)
    }

    /** 计算提前提醒的下一次触发时间；无提前量返回 null。同样处理"今天时刻已过"。 */
    fun nextAdvanceTrigger(task: LocalTask, now: Calendar = Calendar.getInstance()): Long? {
        if (task.advance <= 0) return null
        ReminderSchedule.advanceOccurrence(task, now, includeToday = true)?.let { day ->
            val trigger = withTime(day, task.time)
            if (trigger > now.timeInMillis) return trigger
        }
        // 提前日时刻已过 → 取下一周期的提前日
        val next = ReminderSchedule.advanceOccurrence(task, now, includeToday = false)
            ?: return null
        return withTime(next, task.time).takeIf { it > now.timeInMillis }
    }

    private data class TriggerSpec(
        val kind: String, val time: String,
        val pick: (com.example.butler.data.FundPlan) -> Calendar?
    )

    /**
     * 股市资金准备三段闹钟：卖出 09:15 / 转出 09:00 / 缴租用任务原时刻。
     *
     * 【2026-11-28 周六卖出悖论修复】旧实现拿 fundPlan(includeToday=false) 当"下一周期"，
     * 但 fundPlan 从缴租日倒推，同一缴租周期内 includeToday 不改变 sell/transfer/rent，
     * 时刻已过时的兜底 `while (n <= now) n += 一天` 只加自然日 → 卖出落到周六（无法交易）。
     * 新实现按"缴租周期"逐月往后找，每段都用 TradingCalendar.fundPlan 重算真实交易日，
     * 保证 sell/transfer 必在交易日、rent 走规则日，且触发时刻严格晚于 now。
     */
    fun fundTriggers(task: LocalTask, now: Calendar = Calendar.getInstance()): Map<String, Long> {
        val specs = listOf(
            TriggerSpec(KIND_SELL, "09:15") { it.sell },
            TriggerSpec(KIND_TRANSFER, "09:00") { it.transfer },
            TriggerSpec(KIND_DUE, task.time) { it.rent }
        )
        val result = mutableMapOf<String, Long>()
        // 从 now 起逐月找缴租日；每个候选缴租日走 fundPlan 重算三段真实交易日。
        // 最多 14 个月，足以覆盖任何月度/年度规则的下一次有效触发。
        var cursor = now.clone() as Calendar
        for (attempt in 0 until 14) {
            if (result.size == specs.size) break
            val rent = ReminderSchedule.nextOccurrence(task, cursor, includeToday = (attempt == 0))
                ?: continue
            val plan = com.example.butler.data.TradingCalendar.fundPlan(
                rent, transferOnRentDay = !task.isFundEarly
            ) ?: continue
            specs.forEach { spec ->
                if (result.containsKey(spec.kind)) return@forEach
                val day = spec.pick(plan) ?: return@forEach
                val t = withTime(day, spec.time)
                if (t > now.timeInMillis) result[spec.kind] = t
            }
            // 本月三节点都已过 → 从缴租日次日继续找下个月
            cursor = (rent.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 1) }
        }
        return result
    }

    private fun scheduleAt(ctx: Context, task: LocalTask, kind: String, triggerAt: Long) {
        val pi = pendingIntent(ctx, task, kind)
        val am = alarmManager(ctx)
        // A61（2026-11-30 12:35 用户拍板「本地提醒要准点」）：
        // setAlarmClock 是系统最高优先级的精确闹钟，穿透 Doze/待机且**不受精确闹钟授权限制**，
        // 到点误差通常在 1 分钟内，并会在状态栏显示下一次提醒时间（用户可见）。
        // 本地任务提醒是用户明确设定的时刻，不该像云端轮询那样有 0–15 分钟浮动，故优先用它。
        // 保留 setExactAndAllowWhileIdle 作为 API 层面的 fallback；
        // 绝不退回 setInexactRepeating——它是"几分钟批量延迟"的根因（9:00 设的 9:04 才弹）。
        try {
            am.setAlarmClock(AlarmManager.AlarmClockInfo(triggerAt, pi), pi)
        } catch (e: Exception) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                    am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
                } else {
                    am.setExact(AlarmManager.RTC_WAKEUP, triggerAt, pi)
                }
            } catch (e2: SecurityException) {
                // 两个精确通道都不可用时才用近似闹钟兜底，宁可晚几分钟也不能不响。
                am.set(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        }
    }

    /** 排单个任务的闹钟：股市资金准备走三段，其余走当日 + 提前。 */
    fun schedule(ctx: Context, task: LocalTask) {
        if (!task.enabled) return
        if (task.isFundMode && ReminderSchedule.fundPlan(task, Calendar.getInstance()) != null) {
            fundTriggers(task).forEach { (kind, at) -> scheduleAt(ctx, task, kind, at) }
            return
        }
        scheduleAt(ctx, task, KIND_DUE, nextTrigger(task))
        nextAdvanceTrigger(task)?.let { scheduleAt(ctx, task, KIND_ADVANCE, it) }
    }

    /** 取消单个任务的全部闹钟（当日 + 提前 + 卖出 + 转出）。 */
    fun cancel(ctx: Context, task: LocalTask) {
        val am = alarmManager(ctx)
        listOf(KIND_DUE, KIND_ADVANCE, KIND_SELL, KIND_TRANSFER).forEach { kind ->
            am.cancel(pendingIntent(ctx, task, kind))
        }
    }

    /** 重排全部：先全取消，再逐个排。开机/任务变更后调用。 */
    fun rescheduleAll(ctx: Context) {
        val tasks = LocalTaskStore.load(ctx)
        tasks.forEach { cancel(ctx, it) }
        tasks.filter { it.enabled }.forEach { schedule(ctx, it) }
    }
}
