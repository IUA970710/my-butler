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

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pendingIntent(ctx: Context, task: LocalTask, kind: String): PendingIntent {
        val intent = Intent(ctx, LocalAlarmReceiver::class.java).apply {
            action = LocalAlarmReceiver.ACTION_FIRE
            putExtra(LocalAlarmReceiver.EXTRA_ID, task.id)
            putExtra(LocalAlarmReceiver.EXTRA_KIND, kind)
        }
        // 当日与提前用不同 requestCode，避免 FLAG_UPDATE_CURRENT 互相覆盖。
        val slot = if (kind == KIND_ADVANCE) 0x2000 else 0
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

    private fun scheduleAt(ctx: Context, task: LocalTask, kind: String, triggerAt: Long) {
        val pi = pendingIntent(ctx, task, kind)
        val am = alarmManager(ctx)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            } else {
                am.setExact(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        } catch (e: SecurityException) {
            // 未授予精确闹钟权限时降级为近似闹钟，仍会提醒（可能有几分钟延迟）
            am.setInexactRepeating(AlarmManager.RTC_WAKEUP, triggerAt, AlarmManager.INTERVAL_DAY, pi)
        }
    }

    /** 排单个任务的当日 + 提前闹钟。 */
    fun schedule(ctx: Context, task: LocalTask) {
        if (!task.enabled) return
        scheduleAt(ctx, task, KIND_DUE, nextTrigger(task))
        nextAdvanceTrigger(task)?.let { scheduleAt(ctx, task, KIND_ADVANCE, it) }
    }

    /** 取消单个任务的全部闹钟（当日 + 提前）。 */
    fun cancel(ctx: Context, task: LocalTask) {
        alarmManager(ctx).cancel(pendingIntent(ctx, task, KIND_DUE))
        alarmManager(ctx).cancel(pendingIntent(ctx, task, KIND_ADVANCE))
    }

    /** 重排全部：先全取消，再逐个排。开机/任务变更后调用。 */
    fun rescheduleAll(ctx: Context) {
        val tasks = LocalTaskStore.load(ctx)
        tasks.forEach { cancel(ctx, it) }
        tasks.filter { it.enabled }.forEach { schedule(ctx, it) }
    }
}
