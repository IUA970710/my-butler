package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** 开机后重排本地任务闹钟 + 重新注册云端轮询。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            LocalReminder.rescheduleAll(context)
            PollWorker.schedule(context)
            // A106：开机重排云端通知精确闹钟（闹钟随关机失效，必须重排）。
            CloudPollAlarm.rescheduleAll(context)
            try { ForegroundPollService.start(context) } catch (_: Exception) { }
        }
    }
}
