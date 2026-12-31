package com.example.butler.health

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.Operation
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** 独立于补剂AlarmManager与云端PollWorker的P5后台检查。系统周期调度是best-effort，不保证准点或立即执行。 */
class HealthReminderWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result {
        return try { HealthReminderDelivery.deliverDue(applicationContext, System.currentTimeMillis(), shouldContinue = { !isStopped }); Result.success() }
        catch (_: Exception) { Result.retry() }
    }
    companion object {
        const val WORK_NAME = "butler_health_rule_checks_v1"
        /** 任何同步/取消失败返回false，调用方必须告知用户安排可能未生效，不能口头称已安排。 */
        fun sync(ctx: Context): Boolean {
            return try {
                val c = HealthStore.healthReminderConfig(ctx)
                val wm = WorkManager.getInstance(ctx)
                if (c.overeatEnabled || c.undereatEnabled || c.inactivityEnabled || c.recoveryEnabled) {
                    val req = PeriodicWorkRequestBuilder<HealthReminderWorker>(15, TimeUnit.MINUTES).addTag(WORK_NAME).build()
                    wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, req).result.get(8, TimeUnit.SECONDS) is Operation.State.SUCCESS
                } else wm.cancelUniqueWork(WORK_NAME).result.get(8, TimeUnit.SECONDS) is Operation.State.SUCCESS
                // 只有WorkManager真实返回SUCCESS才true；仅在调用瞬间未抛异常不代表入队/取消已生效。
            } catch (_: InterruptedException) { Thread.currentThread().interrupt(); false } catch (_: Exception) { false }
        }
    }
}
