package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * A21（2026-11-28 用户拍板）：窗口提前 1 小时复核已彻底取消。
 * 接收器只保留空壳用于接收历史遗留 PendingIntent，绝不 dispatch 云端 workflow、
 * 绝不弹「窗口核准/复核」通知、绝不排 PollWorker 延迟拉取。
 */
class WeatherRecheckReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != WeatherRecheckScheduler.ACTION_RECHECK) return
        android.util.Log.d("WeatherRecheck", "A21 disabled: ignored stale recheck alarm")
    }
}
