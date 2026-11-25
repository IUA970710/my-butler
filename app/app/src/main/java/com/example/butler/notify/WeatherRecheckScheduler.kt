package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import java.util.Calendar

/**
 * 天气窗口核准闹钟：读早晨生成的窗口计划，为每个窗口起点前 1 小时设一次性闹钟。
 * 到点由 [WeatherRecheckReceiver] dispatch 云端复核 workflow，结论写回通知文件，
 * APP 轮询后弹「窗口核准」通知。完全摆脱电脑。
 */
object WeatherRecheckScheduler {
    private const val REQ_PREFIX = 0x7C00
    const val ACTION_RECHECK = "com.example.butler.WEATHER_RECHECK"
    const val EXTRA_KIND = "recheck_kind"

    private fun am(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

    private fun pi(ctx: Context, kind: String): PendingIntent {
        val intent = Intent(ctx, WeatherRecheckReceiver::class.java).apply {
            action = ACTION_RECHECK
            putExtra(EXTRA_KIND, kind)
        }
        val flags = PendingIntent.FLAG_UPDATE_CURRENT or
            (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0)
        return PendingIntent.getBroadcast(ctx, REQ_PREFIX + kind.hashCode(), intent, flags)
    }

    /**
     * 为三类窗口排闹钟。startHour 是当天窗口起点的小时浮点（如 13.5）。
     * 触发时刻 = 当天 startHour - 1 小时；若已过则跳过（明天早报会重排）。
     */
    fun schedule(ctx: Context, plan: Map<String, Double>) {
        // 先取消旧的三个
        listOf("ride", "vent", "dry").forEach { am(ctx).cancel(pi(ctx, it)) }
        val now = Calendar.getInstance()
        for ((kind, startHour) in plan) {
            if (kind !in listOf("ride", "vent", "dry")) continue
            val trigger = (now.clone() as Calendar).apply {
                set(Calendar.HOUR_OF_DAY, 0)
                set(Calendar.MINUTE, 0)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
                add(Calendar.HOUR_OF_DAY, (startHour - 1).toInt())
                add(Calendar.MINUTE, ((startHour - 1 - (startHour - 1).toInt()) * 60).toInt())
            }
            if (trigger.timeInMillis <= now.timeInMillis) continue // 已过，跳过
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                    am(ctx).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
                } else {
                    am(ctx).setExact(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
                }
            } catch (e: SecurityException) {
                am(ctx).set(AlarmManager.RTC_WAKEUP, trigger.timeInMillis, pi(ctx, kind))
            }
        }
    }
}
