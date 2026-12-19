package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * A106 精确闹钟接收器：到点主动拉一次云端通知，并排下一次闹钟。
 *
 * 不直接在这里做网络 IO（BroadcastReceiver 有 10s 限制且主线程），而是复用
 * PollWorker.triggerNow —— 推送到 WorkManager 由后台线程执行，10s 内返回。
 * A275：主闹钟拉空后由 worker 另排 2 分钟确认闹钟（带 EXTRA_CONFIRM），
 * 确认阶段仍空则终止；主链重排只管次日，不会被确认链带偏。
 * 排下一次放在最后：即使本次拉取失败，闹钟链也不会断（次日仍会触发）。
 */
class CloudPollReceiver : BroadcastReceiver() {
    companion object {
        const val EXTRA_SLOT = "cloud_poll_slot"
        // A275：主闹钟拉空后 2 分钟的确认闹钟带此标记，worker 不会无限续排。
        const val EXTRA_CONFIRM = "cloud_poll_confirm"
    }

    override fun onReceive(context: Context, intent: Intent) {
        val slot = intent.getStringExtra(EXTRA_SLOT).orEmpty()
        val confirm = intent.getBooleanExtra(EXTRA_CONFIRM, false)
        // 启动期任何异常都吞掉：闹钟是兜底通道，绝不能因它抛异常影响系统。
        try {
            PollWorker.triggerNow(context.applicationContext, slot, confirm)
        } catch (e: Exception) {
            android.util.Log.w("CloudPoll", "trigger poll failed for $slot: ${e.message}")
        }
        // 闹钟是一次性的，触发后必须重排下一次（对齐 A61 LocalAlarmReceiver 的模式）。
        try {
            CloudPollAlarm.rescheduleAll(context.applicationContext)
        } catch (e: Exception) {
            android.util.Log.w("CloudPoll", "reschedule failed: ${e.message}")
        }
    }
}
