package com.example.butler.notify

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.example.butler.data.NoticeRepository
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import retrofit2.HttpException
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
                // 2026-11-27 漏弹事故：REPLACE 会取消正在跑的 worker，
                // 若取消发生在 fetchNew 之后、notify 之前，旧实现会把水位提前推走 → 永久漏弹。
                // 这里用 NonCancellable 把「弹窗 + 记账」做成一个不可打断的原子动作；
                // 记账只发生在真正 notify 成功之后，失败的下次轮询还会重试。
                try {
                    withContext(NonCancellable) {
                        Notifier.show(applicationContext, n.id.hashCode(), n.title, n.body,
                            createdAt = n.created_at, target = target)
                        repo.markProcessed(listOf(n))
                    }
                } catch (e: Exception) {
                    android.util.Log.w("PollWorker", "notify failed for ${n.id}: ${e.message}")
                }
            }
            Result.success()
        } catch (e: Exception) {
            // 401/403/404 是永久失败（token 失效/仓库错），重试只会空耗电。
            if (e is HttpException && e.code() in setOf(401, 403, 404)) Result.failure() else Result.retry()
        }
    }

    companion object {
        private const val WORK_NAME = "butler_poll"
        private const val WORK_NOW = "butler_poll_now"

        fun schedule(context: Context) {
            // 本 worker 只做云端拉取（本地提醒由 AlarmManager 独立负责），加网络约束避免无网空转。
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED).build()
            val request = PeriodicWorkRequestBuilder<PollWorker>(15, TimeUnit.MINUTES)
                .setConstraints(constraints).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, request
            )
        }

        /** 立即执行一次轮询（APP 启动/前台服务每 15 分钟调用）。
         *  2026-11-27 起改为 APPEND_OR_REPLACE：REPLACE 会掐掉正在投递通知的 worker，
         *  造成"执行动态有、通知栏没有"。追加不打断在跑的那次，重复触发由投递台账去重。 */
        fun triggerNow(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED).build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                WORK_NOW, ExistingWorkPolicy.APPEND_OR_REPLACE,
                OneTimeWorkRequestBuilder<PollWorker>().setConstraints(constraints).build()
            )
        }
    }
}
