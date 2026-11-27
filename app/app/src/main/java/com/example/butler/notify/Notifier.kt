package com.example.butler.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.example.butler.MainActivity

object Notifier {
    private const val CHANNEL_ID = "butler_updates"
    // 前台服务常驻通知用低频渠道，不弹横幅、不发声，只在通知栏占一条以保活。
    private const val CHANNEL_KEEP = "butler_keep"
    const val FOREGROUND_ID = 1001

    // 通知点击后由 MainActivity 解析，直接弹出详情，不需要再手动去执行动态页找。
    const val EXTRA_FROM_NOTIFICATION = "from_notification"
    const val EXTRA_TITLE = "notice_title"
    const val EXTRA_BODY = "notice_body"
    const val EXTRA_CREATED_AT = "notice_created_at"
    const val EXTRA_TARGET = "notice_target"   // 目标报告标签：weather/etf/flight

    /**
     * 标题 → 报告标签的唯一映射（单一真源）。
     * PollWorker 真实通知、测试弹窗、首页通知卡三处共用，避免映射散落导致入口漏传 target。
     * 未知标题返回空串 → APP 只弹"知道了"，不跳报告（兜底）。
     */
    fun targetForTitle(title: String): String = when {
        title.contains("ETF") -> "etf"
        title.contains("机票") -> "flight"
        title.contains("天气") || title.contains("窗口复核") || title.contains("窗口核准") -> "weather"
        else -> ""
    }

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            // 已存在的高优先级渠道不要重建（重建会重置用户设置），仅首次或低优先级时提升。
            val existing = manager.getNotificationChannel(CHANNEL_ID)
            if (existing == null || existing.importance < NotificationManager.IMPORTANCE_HIGH) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "任务提醒",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "定时任务执行结果与告警（横幅直达）"
                    enableVibration(true)
                }
                manager.createNotificationChannel(channel)
            }
            // 前台服务常驻渠道：静默、低重要性，不打扰但可感知。
            if (manager.getNotificationChannel(CHANNEL_KEEP) == null) {
                val keep = NotificationChannel(
                    CHANNEL_KEEP,
                    "后台守护",
                    NotificationManager.IMPORTANCE_LOW
                ).apply { description = "昊动正在后台守护定时任务，勿划走" }
                manager.createNotificationChannel(keep)
            }
        }
    }

    /** 前台服务常驻通知：点进 APP，不发声不横幅。 */
    fun foregroundNotification(context: Context): android.app.Notification {
        ensureChannel(context)
        val openApp = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        val piFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        val pi = PendingIntent.getActivity(context, 7, openApp, piFlags)
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationCompat.Builder(context, CHANNEL_KEEP)
        } else {
            @Suppress("DEPRECATION")
            NotificationCompat.Builder(context)
        }
        return builder
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("昊动 · 正在后台守护")
            .setContentText("任务轮询中，请勿划走此通知")
            .setOngoing(true)
            .setContentIntent(pi)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    fun show(
        context: Context,
        id: Int,
        title: String,
        body: String,
        createdAt: String = "",
        target: String = ""
    ) {
        ensureChannel(context)

        // CLEAR_TOP + SINGLE_TOP：APP 已在后台时走 onNewIntent，不重复创建页面。
        val openApp = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP or
                Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(EXTRA_FROM_NOTIFICATION, true)
            putExtra(EXTRA_TITLE, title)
            putExtra(EXTRA_BODY, body)
            putExtra(EXTRA_CREATED_AT, createdAt)
            putExtra(EXTRA_TARGET, target)
        }
        val piFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        val contentIntent = PendingIntent.getActivity(context, id, openApp, piFlags)

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationCompat.Builder(context, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            NotificationCompat.Builder(context)
        }
        val notification = builder
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(contentIntent)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .build()
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).notify(id, notification)
    }
}
