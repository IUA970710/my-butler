package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.example.butler.data.LocalTaskStore

/** 本地任务闹钟到点：弹通知，并给该任务排下一次。开机广播也在此重排全部。 */
class LocalAlarmReceiver : BroadcastReceiver() {
    companion object {
        const val ACTION_FIRE = "com.example.butler.LOCAL_FIRE"
        const val EXTRA_ID = "task_id"
    }

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ACTION_FIRE -> {
                val id = intent.getStringExtra(EXTRA_ID).orEmpty()
                LocalTaskStore.load(context).firstOrNull { it.id == id }?.let { task ->
                    if (task.enabled) {
                        Notifier.show(context, task.id.hashCode(), task.name, task.note.ifBlank { "该执行了" })
                        LocalReminder.schedule(context, task) // 排下一次
                    }
                }
            }
            Intent.ACTION_BOOT_COMPLETED -> LocalReminder.rescheduleAll(context)
        }
    }
}
