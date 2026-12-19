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
    // A275：确认闹钟独立 requestCode 段，rescheduleAll 只重排主闹钟，
    // 不会把刚排上的短间隔确认一起取消。
    private const val REQ_CONFIRM_BASE = 0x6F00
    private const val GRACE_MIN = 3   // 目标时刻后 3 分钟拉，覆盖云端执行+落库延迟
    const val CONFIRM_DELAY_MIN = 2   // A275：拉空后 2 分钟再确认一次，覆盖机票慢抓数
    private const val ACTION = "com.example.butler.CLOUD_POLL_FIRE"

    private fun alarmManager(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    /** 档位 → requestCode 序号。固定 6 档用 0..5；自定义槽用 100+i，与原 6 档隔离。 */
    private fun slotIndex(ctx: Context, slot: String): Int {
        val fixed = CloudTaskStore.TIME_SLOTS.indexOfFirst { it.first == slot }
        if (fixed >= 0) return fixed
        val custom = Preferences.getCloudCustomSlots(ctx).split(",")
            .map { it.trim() }.filter { CloudTaskStore.parseSlot(it) != null }
        return 100 + custom.indexOf(slot).coerceAtLeast(0)
    }

    private fun flags(): Int = PendingIntent.FLAG_UPDATE_CURRENT or
        (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)

    private fun pendingIntent(ctx: Context, slot: String): PendingIntent {
        val intent = Intent(ctx, CloudPollReceiver::class.java).apply {
            action = ACTION
            putExtra(CloudPollReceiver.EXTRA_SLOT, slot)
        }
        // 每个档位独立 requestCode，避免 FLAG_UPDATE_CURRENT 互相覆盖。
        return PendingIntent.getBroadcast(ctx, REQ_BASE + slotIndex(ctx, slot), intent, flags())
    }

    /** A275：拉空后的确认闹钟。带 EXTRA_CONFIRM，worker 不会再排第三轮。 */
    private fun confirmPendingIntent(ctx: Context, slot: String): PendingIntent {
        val intent = Intent(ctx, CloudPollReceiver::class.java).apply {
            action = ACTION
            putExtra(CloudPollReceiver.EXTRA_SLOT, slot)
            putExtra(CloudPollReceiver.EXTRA_CONFIRM, true)
        }
        return PendingIntent.getBroadcast(
            ctx, REQ_CONFIRM_BASE + slotIndex(ctx, slot), intent, flags())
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
        scheduleIntentAt(ctx, pendingIntent(ctx, slot), triggerAt)
    }

    /** A275：主闹钟拉空后由 worker 调用；只确认一次，确认阶段不再排。 */
    fun scheduleConfirmPoll(ctx: Context, slot: String) {
        if (slot.isBlank()) return
        val triggerAt = Calendar.getInstance().apply {
            add(Calendar.MINUTE, CONFIRM_DELAY_MIN)
        }.timeInMillis
        scheduleIntentAt(ctx.applicationContext, confirmPendingIntent(ctx.applicationContext, slot), triggerAt)
    }

    /** A275：任何路径已投递成功则撤掉可能残留的确认闹钟，避免无意义二次拉取。 */
    fun cancelConfirmPoll(ctx: Context, slot: String) {
        if (slot.isBlank()) return
        alarmManager(ctx.applicationContext).cancel(confirmPendingIntent(ctx.applicationContext, slot))
    }

    private fun scheduleIntentAt(ctx: Context, pi: PendingIntent, triggerAt: Long) {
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
        // 自定义时间走同一 scheduleAt：requestCode 从 100 起，与原 6 档互不覆盖。
        val custom = Preferences.getCloudCustomSlots(ctx).split(",")
            .map { it.trim() }.filter { CloudTaskStore.parseSlot(it) != null }
        custom.forEach { slot -> scheduleAt(ctx, slot, nextTrigger(slot, now)) }
    }
}
