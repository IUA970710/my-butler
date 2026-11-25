package com.example.butler.notify

import android.content.Context
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.example.butler.data.NoticeRepository
import kotlinx.coroutines.runBlocking
import java.util.concurrent.TimeUnit

/** 每 15 分钟轮询：① 云端执行结果通知 ② 本地任务到点提醒。两条链路独立，互不影响。 */
class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result = runBlocking {
        // 云端执行结果通知（本地任务提醒由 AlarmManager 独立负责）
        try {
            val repo = NoticeRepository(applicationContext)
            val fresh = repo.fetchNew()
            for (n in fresh) {
                val target = when {
                    n.title.contains("ETF") -> "etf"
                    n.title.contains("机票") -> "flight"
                    n.title.contains("天气") || n.title.contains("窗口复核") || n.title.contains("窗口核准") -> "weather"
                    else -> ""
                }
                Notifier.show(applicationContext, n.id.hashCode(), n.title, n.body,
                    createdAt = n.created_at, target = target)
            }
            repo.markProcessed(fresh)
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    companion object {
        private const val WORK_NAME = "butler_poll"
        private const val WORK_NOW = "butler_poll_now"

        fun schedule(context: Context) {
            // 不设网络约束：本地提醒在无网时也要照常触发；云端拉取失败会自行 retry。
            val request = PeriodicWorkRequestBuilder<PollWorker>(15, TimeUnit.MINUTES).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, request
            )
        }

        /** 立即执行一次轮询（APP 启动时调用，避免等 15 分钟）。
         *  用唯一工作 + REPLACE：多次冷启动只保留最新一次，避免请求排队累积。 */
        fun triggerNow(context: Context) {
            WorkManager.getInstance(context).enqueueUniqueWork(
                WORK_NOW, ExistingWorkPolicy.REPLACE,
                OneTimeWorkRequestBuilder<PollWorker>().build()
            )
        }
    }
}
