package com.example.butler.notify

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build

/**
 * A21（2026-11-28 用户拍板）：窗口提前 1 小时复核已彻底取消。
 * 本类只保留"取消旧闹钟"的能力——老版本 APK 可能已经排过 ride/vent/dry 闹钟，
 * 升级后首次启动必须把它们全部 cancel，绝不再 setExact。
 * 三大建议改为随天气报告刷新实时重算，不再有"窗口核准/复核"通知。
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

    /** A21：只取消历史版本已注册的三个闹钟，不再提供任何排程入口。 */
    fun cancelAll(ctx: Context) {
        listOf("ride", "vent", "dry").forEach { kind ->
            try {
                am(ctx).cancel(pi(ctx, kind))
            } catch (_: Exception) {
                // A21：清理失败只允许退化，绝不能把异常抛到主线程（P0 铁律）
            }
        }
    }
}
