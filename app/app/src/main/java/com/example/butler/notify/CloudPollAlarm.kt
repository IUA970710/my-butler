package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.Preferences
import java.util.Calendar

/**
 * A106（2026-12-02 P0）：云端通知的 Doze 穿透精确闹钟兜底。
 *
 * 为什么需要它（14:00 机票提醒 14:08 才弹的根因）：
 * A76 的两条 5 分钟轮询都不可靠——WorkManager 周期任务最短 15 分钟且被
 * 国产 ROM 冻结，前台服务被系统杀掉后协程也随之停止。用户 14:08 手动打开
 * APP（onResume triggerNow）才拉到 14:02:13 已落库的通知。
 *
 * 修法：复用 A61 本地提醒已验证的 setAlarmClock（系统最高优先级精确闹钟，
 * 穿透 Doze/待机、不受精确闹钟授权限制），为每个通知档位设一个闹钟，
 * 到点由 CloudPollReceiver 直接触发 PollWorker.triggerNow 拉云端通知。
 * 与前台服务/WorkManager 互为冗余，任一条存活即可投递，不再单点依赖。
 *
 * 触发时刻 = 档位目标时刻 + [GRACE_MIN] 分钟：给云端任务落库留缓冲
 * （14:00 任务实测 14:02:13 才写通知，提前设会拉空）。
 */
object CloudPollAlarm {
    private const val REQ_BASE = 0x6E00
    private const val GRACE_MIN = 3   // 目标时刻后 3 分钟拉，覆盖云端执行+落库延迟
    private const val ACTION = "com.example.butler.CLOUD_POLL_FIRE"

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pendingIntent(ctx: Context, slot: String): PendingIntent {
        val intent = Intent(ctx, CloudPollReceiver::class.java).apply {
            action = ACTION
            putExtra(CloudPollReceiver.EXTRA_SLOT, slot)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        // 每个档位独立 requestCode，避免 FLAG_UPDATE_CURRENT 互相覆盖。
        val idx = CloudTaskStore.TIME_SLOTS.indexOfFirst { it.first == slot }.coerceAtLeast(0)
        return PendingIntent.getBroadcast(ctx, REQ_BASE + idx, intent, flags)
    }

    /** 档位标签（HH:mm）→ 目标时刻 + GRACE_MIN 的当日毫秒；已过则取次日。 */
    fun nextTrigger(slot: String, now: Calendar = Calendar.getInstance()): Long {
        val parts = slot.split(":")
        val hour = parts.getOrNull(0)?.toIntOrNull() ?: 0
        val minute = parts.getOrNull(1)?.toIntOrNull() ?: 0
        val at = (now.clone() as Calendar).apply {
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute + GRACE_MIN)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }
        // 目标已过 → 排次日，绝不设到过去（A61 教训）。
        if (at.timeInMillis <= now.timeInMillis) at.add(Calendar.DAY_OF_YEAR, 1)
        return at.timeInMillis
    }

    private fun scheduleAt(ctx: Context, slot: String, triggerAt: Long) {
        val pi = pendingIntent(ctx, slot)
        val am = alarmManager(ctx)
        // A61 三级 fallback：setAlarmClock → setExactAndAllowWhileIdle → set。
        // 精确通道都不可用时宁可晚几分钟也不排到过去（A61 本地提醒同款语义）。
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
                am.set(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        }
    }

    /** 重排全部档位闹钟：开机 / APP 启动 / 任务变更后调用。
     *  A226：除原 6 档（保住 A93 契约与守卫）外，追加用户自定义的任意时间槽。 */
    fun rescheduleAll(ctx: Context) {
        val now = Calendar.getInstance()
        CloudTaskStore.TIME_SLOTS.forEach { (slot, _) ->
            scheduleAt(ctx, slot, nextTrigger(slot, now))
        }
        // 自定义时间的 requestCode 从 100 起，与原 6 档互不覆盖。
        val custom = Preferences.getCloudCustomSlots(ctx).split(",")
            .map { it.trim() }.filter { CloudTaskStore.parseSlot(it) != null }
        custom.forEachIndexed { i, slot ->
            val idx = 100 + i
            val intent = Intent(ctx, CloudPollReceiver::class.java).apply {
                action = ACTION
                putExtra(CloudPollReceiver.EXTRA_SLOT, slot)
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or
                (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
            val pi = PendingIntent.getBroadcast(ctx, REQ_BASE + idx, intent, flags)
            try {
                am(ctx).setAlarmClock(AlarmManager.AlarmClockInfo(nextTrigger(slot, now), pi), pi)
            } catch (e: Exception) {
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M)
                        am(ctx).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, nextTrigger(slot, now), pi)
                    else am(ctx).setExact(AlarmManager.RTC_WAKEUP, nextTrigger(slot, now), pi)
                } catch (e2: SecurityException) {
                    am(ctx).set(AlarmManager.RTC_WAKEUP, nextTrigger(slot, now), pi)
                }
            }
        }
    }

    private fun am(ctx: Context) = alarmManager(ctx)
}
