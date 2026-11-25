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

    // 通知点击后由 MainActivity 解析，直接弹出详情，不需要再手动去执行动态页找。
    const val EXTRA_FROM_NOTIFICATION = "from_notification"
    const val EXTRA_TITLE = "notice_title"
    const val EXTRA_BODY = "notice_body"
    const val EXTRA_CREATED_AT = "notice_created_at"
    const val EXTRA_TARGET = "notice_target"   // 目标报告标签：weather/etf/flight

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            val existing = manager.getNotificationChannel(CHANNEL_ID)
            if (existing == null) {
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    "任务提醒",
                    NotificationManager.IMPORTANCE_DEFAULT
                ).apply { description = "定时任务执行结果与告警" }
                manager.createNotificationChannel(channel)
            }
        }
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
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .build()
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager).notify(id, notification)
    }
}
