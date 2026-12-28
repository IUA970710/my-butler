package com.example.butler.notify

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.PowerManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/**
 * A106 精确闹钟接收器：到点主动拉一次云端通知，并排下一次闹钟。
 *
 * A346 根治（2026-12-26 三订阅全 delay 1.5~3.5h）：旧实现把网络拉取交给
 * PollWorker.triggerNow（WorkManager OneTimeWorkRequest），而 HyperOS/Greeze
 * 在 App 后台冻结 WorkManager 作业，直到用户 10:02 打开 App 才一次性放行：
 * 06:33/08:33/08:38 三次 setAlarmClock 都准点响，通知却 10:02 才全部弹出。
 * 修法：用 goAsync() + PARTIAL_WAKE_LOCK 在闹钟唤醒窗口内直接执行
 * PollWorker.deliverOnce（无 WorkManager 依赖），仅异常时退回 triggerNow 保底。
 * 排下一次放在最后：即使本次拉取失败，闹钟链也不会断（次日仍会触发）。
 */
class CloudPollReceiver : BroadcastReceiver() {
    companion object {
        const val EXTRA_SLOT = "cloud_poll_slot"
        // A275：主闹钟拉空后的确认闹钟带此标记；A354 起同一条确认链还带有限次重试编号。
        const val EXTRA_CONFIRM = "cloud_poll_confirm"
        const val EXTRA_RETRY_ATTEMPT = "cloud_poll_retry_attempt"
    }

    override fun onReceive(context: Context, intent: Intent) {
        val slot = intent.getStringExtra(EXTRA_SLOT).orEmpty()
        val confirm = intent.getBooleanExtra(EXTRA_CONFIRM, false)
        // 升级前已排上的旧确认闹钟没有编号，按第 1 次重试处理，升级时不断链。
        val retryAttempt = intent.getIntExtra(EXTRA_RETRY_ATTEMPT, if (confirm) 1 else 0)
        // A358：retryAttempt=-1 表示主链之前的纯增量早探针；它失败不能排第二条链。
        val earlyProbe = retryAttempt < 0
        val pending = goAsync()
        val wakeLock = runCatching {
            (context.getSystemService(Context.POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "butler:cloud-poll")
                .apply { acquire(30_000L) }
        }.getOrNull()
        // 启动期任何异常都吞掉：闹钟是兜底通道，绝不能因它抛异常影响系统。
        try {
            CoroutineScope(Dispatchers.IO).launch {
                try {
                    PollWorker.deliverOnce(context.applicationContext, slot, confirm, retryAttempt)
                } catch (e: Exception) {
                    android.util.Log.w("CloudPoll", "direct poll failed for $slot: ${e.message}")
                    // 直接投递异常才退回 WorkManager 保底，避免单点丢通知。
                    // A358 早探针失败不另起 WorkManager 链；原 +3min 主闹钟/重试链仍在。
                    if (!earlyProbe) runCatching { PollWorker.triggerNow(context.applicationContext, slot, confirm, retryAttempt) }
                } finally {
                    runCatching { wakeLock?.release() }
                    pending.finish()
                }
            }
        } catch (e: Exception) {
            runCatching { wakeLock?.release() }
            pending.finish()
            android.util.Log.w("CloudPoll", "trigger poll failed for $slot: ${e.message}")
        }
        // 闹钟是一次性的，触发后必须重排下一次（对齐 A61 LocalAlarmReceiver 的模式）。
        // A358 早探针不在这里重排：成功由 finishEarlyDelivery 原子换到下一周期，
        // 失败则让原主链完整保留。主闹钟/确认回调仍按原逻辑重排，确保一次性闹钟不断链。
        if (!earlyProbe) try {
            CloudPollAlarm.rescheduleAll(context.applicationContext)
        } catch (e: Exception) {
            android.util.Log.w("CloudPoll", "reschedule failed: ${e.message}")
        }
    }
}
