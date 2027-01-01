package com.example.butler.health

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.Operation
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * A378 P2 补剂「实际到手」的周期检查（独立于 P5 四类提醒与 ETA+30 精确闹钟）。
 * 只读本机已落盘的订单送达记录；读到送达终态才按实际到手投递，读不到就不判断。
 * 系统周期调度是 best-effort，不保证准点；同一笔订单由 firedAt 证据保证至多提醒一次。
 */
class SupplementDeliveryWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result {
        return try { SupplementDeliveryConfirm.confirmAndDeliver(applicationContext, System.currentTimeMillis()); Result.success() }
        catch (_: Exception) { Result.retry() }
    }

    companion object {
        const val WORK_NAME = "butler_health_supplement_delivery_checks_v1"
        /** 只有 WorkManager 真实返回 SUCCESS 才 true；仅在调用瞬间未抛异常不代表入队/取消已生效。 */
        fun sync(ctx: Context): Boolean {
            return try {
                val enabled = HealthStore.supplementReminderEnabled(ctx)
                val wm = WorkManager.getInstance(ctx)
                if (enabled) {
                    val req = PeriodicWorkRequestBuilder<SupplementDeliveryWorker>(15, TimeUnit.MINUTES).addTag(WORK_NAME).build()
                    wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, req).result.get(8, TimeUnit.SECONDS) is Operation.State.SUCCESS
                } else wm.cancelUniqueWork(WORK_NAME).result.get(8, TimeUnit.SECONDS) is Operation.State.SUCCESS
            } catch (_: InterruptedException) { Thread.currentThread().interrupt(); false } catch (_: Exception) { false }
        }
    }
}
