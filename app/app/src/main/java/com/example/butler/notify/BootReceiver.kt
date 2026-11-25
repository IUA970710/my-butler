package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** 开机后重新注册轮询任务，保证手机重启后仍能收到提醒。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            PollWorker.schedule(context)
        }
    }
}
