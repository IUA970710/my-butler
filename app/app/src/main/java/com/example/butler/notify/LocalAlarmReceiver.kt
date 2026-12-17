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
                        // A34：资金准备是通用设置，不绑定具体用途。用户昨天设的是医保，
                        // 之前写死"房租"导致通知标题医保、正文交房租，割裂。一律用任务名动态生成。
                        val purpose = task.name.ifBlank { "该事项" }
                        val amount = task.fundAmountText.ifBlank { "${purpose}资金" }
                        val label = when {
                            task.isFundMode && kind == LocalReminder.KIND_SELL ->
                                "今天卖出 $amount。卖出当天不可转出，下一交易日才能转到银行卡。"
                            task.isFundMode && kind == LocalReminder.KIND_TRANSFER ->
                                "今天 9:00-16:00 把 $amount 从券商转到银行卡，别等到缴款当天。"
                            task.isFundMode && kind == LocalReminder.KIND_DUE ->
                                "今天缴 $purpose ${amount}。"
                            kind == LocalReminder.KIND_ADVANCE && task.advance > 0 ->
                                "提前 ${task.advance} 天：${task.note.ifBlank { task.name }}"
                            else -> task.note.ifBlank { "该执行了" }
                        }
                        val idOffset = when (kind) {
                            LocalReminder.KIND_SELL -> 1
                            LocalReminder.KIND_TRANSFER -> 2
                            LocalReminder.KIND_ADVANCE -> 3
                            else -> 0
                        }
                        Notifier.show(context, task.id.hashCode() + idOffset,
                            task.name, label, target = Notifier.targetForTitle(task.name))
                        // A34：本地提醒也要进「执行动态」——否则通知栏弹了、执行动态却空。
                        // id 带 kind + 毫秒，保证同一任务多段提醒不互相覆盖。
                        com.example.butler.data.LocalNoticeStore.add(
                            context,
                            "local-${task.id}-$kind-${System.currentTimeMillis()}",
                            task.name, label
                        )
                        LocalReminder.schedule(context, task) // 重排当日+提前下一次
                    }
                }
            }
            Intent.ACTION_BOOT_COMPLETED -> LocalReminder.rescheduleAll(context)
        }
    }
}
