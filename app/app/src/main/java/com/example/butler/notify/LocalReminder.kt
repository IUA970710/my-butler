package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import com.example.butler.data.LocalTask
import com.example.butler.data.LocalTaskStore
import java.util.Calendar

/**
 * 本地任务提醒：为每个启用的任务注册一个精确闹钟（AlarmManager），到点由
 * [LocalAlarmReceiver] 弹通知并排下一次。不依赖网络、不依赖电脑、不受 Doze 大幅延迟。
 * 任务增删改后调用 [rescheduleAll] 重排。
 */
object LocalReminder {
    private const val REQ_PREFIX = 0x5A00

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pendingIntent(ctx: Context, task: LocalTask): PendingIntent {
        val intent = Intent(ctx, LocalAlarmReceiver::class.java).apply {
            action = LocalAlarmReceiver.ACTION_FIRE
            putExtra(LocalAlarmReceiver.EXTRA_ID, task.id)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, REQ_PREFIX + task.id.hashCode(), intent, flags)
    }

    /** 计算下一次触发时间（毫秒）。若今天时刻已过，则顺延到下个匹配日。 */
    fun nextTrigger(task: LocalTask, now: Calendar = Calendar.getInstance()): Long {
        val parts = task.time.split(":")
        val hour = parts.getOrNull(0)?.toIntOrNull() ?: 8
        val minute = parts.getOrNull(1)?.toIntOrNull() ?: 0
        for (offset in 0..7) {
            val cal = (now.clone() as Calendar).apply {
                add(Calendar.DAY_OF_YEAR, offset)
                set(Calendar.HOUR_OF_DAY, hour)
                set(Calendar.MINUTE, minute)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
            }
            if (cal.timeInMillis <= now.timeInMillis) continue
            val dow = cal.get(Calendar.DAY_OF_WEEK) - 1 // 0=周日
            if (task.repeatDays.isEmpty() || dow in task.repeatDays) return cal.timeInMillis
        }
        // 兜底：一天后
        return (now.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 1) }.timeInMillis
    }

    /** 排单个任务的下一次闹钟。 */
    fun schedule(ctx: Context, task: LocalTask) {
        if (!task.enabled) return
        val triggerAt = nextTrigger(task)
        val pi = pendingIntent(ctx, task)
        val am = alarmManager(ctx)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            } else {
                am.setExact(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        } catch (e: SecurityException) {
            // 用户未授予精确闹钟权限时降级为近似闹钟，仍会提醒（可能有几分钟延迟）
            am.setInexactRepeating(AlarmManager.RTC_WAKEUP, triggerAt, AlarmManager.INTERVAL_DAY, pi)
        }
    }

    /** 取消单个任务的闹钟。 */
    fun cancel(ctx: Context, task: LocalTask) {
        alarmManager(ctx).cancel(pendingIntent(ctx, task))
    }

    /** 重排全部本地任务：先全取消，再逐个排。任务变更后调用。 */
    fun rescheduleAll(ctx: Context) {
        val tasks = LocalTaskStore.load(ctx)
        tasks.forEach { cancel(ctx, it) }
        tasks.filter { it.enabled }.forEach { schedule(ctx, it) }
    }
}
