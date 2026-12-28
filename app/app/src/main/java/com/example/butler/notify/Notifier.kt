package com.example.butler.notify

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Build
import androidx.core.app.NotificationCompat
import com.example.butler.R
import com.example.butler.MainActivity

object Notifier {
    private const val CHANNEL_ID = "butler_updates"
    // 2026-11-28 机会分强提醒渠道：高分机票（越近除夕+越便宜）走此渠道，
    // 声音+震动+横幅；与常规渠道分开，用户可单独管理。
    private const val CHANNEL_STRONG = "butler_opportunity_strong"
    // 前台服务常驻通知用低频渠道，不弹横幅、不发声，只在通知栏占一条以保活。
    private const val CHANNEL_KEEP = "butler_keep"
    const val FOREGROUND_ID = 1001

    // 通知点击后由 MainActivity 解析，直接进入对应页面，不弹中间详情。
    const val EXTRA_FROM_NOTIFICATION = "from_notification"
    const val EXTRA_TITLE = "notice_title"
    const val EXTRA_BODY = "notice_body"
    const val EXTRA_CREATED_AT = "notice_created_at"
    const val EXTRA_TARGET = "notice_target"   // 目标报告标签：weather/etf/flight
    // A366：非报告类通用提醒（本地医保/房租等）直接进现有「本地任务」清单，不造第二套详情页。
    const val TARGET_LOCAL_TASKS = "__local_tasks__"
    // v264 已发到通知栏的通用 PendingIntent 仍携带旧哨兵，升级后必须兼容并去同一个本地任务页。
    const val LEGACY_TARGET_NOTICE = "__notice_detail__"

    /** 通用提醒落地判定：新旧通用哨兵都只进本地任务；报告 target 不在此列。 */
    fun resolvesToLocalTasks(target: String): Boolean =
        target == TARGET_LOCAL_TASKS || target == LEGACY_TARGET_NOTICE

    /**
     * 标题 → 报告标签的唯一映射（单一真源）。
     * PollWorker 真实通知、测试弹窗、首页通知卡三处共用，避免映射散落导致入口漏传 target。
     * 未知标题返回空串 = 不是报告提醒；show() 会归一为 TARGET_LOCAL_TASKS 直达本地任务。
     */
    fun targetForTitle(title: String): String = when {
        title.contains("返程机票") -> "flight_return"   // A77：返程票优先匹配，避免被下面"机票"截走
        title.contains("ETF") -> "etf"
        title.contains("机票") -> "flight"
        title.contains("天气") || title.contains("窗口复核") || title.contains("窗口核准") -> "weather"
        // A279：A274 行宽降级会把「机票」二字删掉（「比价无新低」「【复核】」），
        // 旧云端条目/旧本地缓存仍是这类标题，必须能兜底识别，否则点卡片不跳。
        title.contains("比价无新低") || title.contains("比价未取到报价") ||
            (title.contains("比价") && title.contains("未取到报价")) ||
            (title.contains("档复核") && title.contains("¥")) ||
            (title.startsWith("【复核】") && title.contains("比价")) -> "flight"
        else -> ""
    }

    /**
     * A279 唯一跳转映射（优先于 targetForTitle）：后端 notices.json 本来就有 task_id，
     * 显式字段不受行宽降级/文案改写影响。未知 task_id（custom-* / manual）回退标题。
     * 返程机票标题强特征优先，避免 flight_hit 这类 task_id 把返程截成去程。
     */
    fun targetForNotice(taskId: String?, title: String): String {
        if (title.contains("返程机票")) return "flight_return"
        val byTask = when {
            taskId.isNullOrBlank() -> ""
            taskId == "flight_hit" || taskId.startsWith("flight_") -> "flight"
            taskId == "etf" || taskId.startsWith("etf_") -> "etf"
            taskId == "weather" || taskId.startsWith("weather_") -> "weather"
            else -> ""
        }
        return byTask.ifBlank { targetForTitle(title) }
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
            // 机会分强提醒渠道：高分票用，声音+震动，用户可单独关闭。
            if (manager.getNotificationChannel(CHANNEL_STRONG) == null) {
                val strong = NotificationChannel(
                    CHANNEL_STRONG,
                    "低价票强提醒",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "临近除夕且价格更低的优质票，声音+震动提醒"
                    enableVibration(true)
                    enableLights(true)
                }
                manager.createNotificationChannel(strong)
            }
            // 前台服务常驻渠道：静默、低重要性，不打扰但可感知。
            // A110：渠道描述可能残留旧品牌名，即使渠道已存在也要刷新描述（不重置用户设置）。
            val keep = NotificationChannel(
                CHANNEL_KEEP,
                "后台守护",
                NotificationManager.IMPORTANCE_LOW
            ).apply { description = "衡序正在后台守护定时任务，勿划走" }
            manager.createNotificationChannel(keep)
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
        // A110：图标必须是衡序品牌图（单色小图标+彩色大图标），
        // 不再用系统默认图标或旧版黄色笑脸前景图。
        val largeIcon = try {
            BitmapFactory.decodeResource(context.resources, R.drawable.ic_notify_large)
        } catch (e: Exception) { null }
        return builder
            .setSmallIcon(R.drawable.ic_stat_hengxu)
            .apply { if (largeIcon != null) setLargeIcon(largeIcon) }
            .setContentTitle("衡序 · 正在后台守护")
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
        target: String = "",
        strong: Boolean = false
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
            putExtra(EXTRA_TARGET, target.ifBlank { TARGET_LOCAL_TASKS })
        }
        val piFlags = PendingIntent.FLAG_UPDATE_CURRENT or
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) PendingIntent.FLAG_IMMUTABLE else 0
        val contentIntent = PendingIntent.getActivity(context, id, openApp, piFlags)

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationCompat.Builder(context, if (strong) CHANNEL_STRONG else CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            NotificationCompat.Builder(context)
        }
        // 高分票用系统默认提示音（渠道已开启声音/震动）；其余保持原行为。
        if (strong && Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            builder.setSound(android.provider.Settings.System.DEFAULT_NOTIFICATION_URI)
        }
        val notification = builder
            .setSmallIcon(R.drawable.ic_stat_hengxu)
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
