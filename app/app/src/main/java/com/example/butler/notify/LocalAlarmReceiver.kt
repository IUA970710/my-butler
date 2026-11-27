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
        const val EXTRA_KIND = "remind_kind"
    }

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ACTION_FIRE -> {
                val id = intent.getStringExtra(EXTRA_ID).orEmpty()
                val kind = intent.getStringExtra(EXTRA_KIND) ?: LocalReminder.KIND_DUE
                LocalTaskStore.load(context).firstOrNull { it.id == id }?.let { task ->
                    if (task.enabled) {
                        val label = if (kind == LocalReminder.KIND_ADVANCE && task.advance > 0)
                            "提前 ${task.advance} 天：${task.note.ifBlank { task.name }}" else
                            task.note.ifBlank { "该执行了" }
                        Notifier.show(context, task.id.hashCode() + if (kind == LocalReminder.KIND_ADVANCE) 1 else 0,
                            task.name, label, target = Notifier.targetForTitle(task.name))
                        LocalReminder.schedule(context, task) // 重排当日+提前下一次
                    }
                }
            }
            Intent.ACTION_BOOT_COMPLETED -> LocalReminder.rescheduleAll(context)
        }
    }
}
