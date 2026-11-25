package com.example.butler.notify

import android.content.Context
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.example.butler.data.ButlerApi
import kotlinx.coroutines.runBlocking
import java.util.concurrent.TimeUnit

/** 每 15 分钟轮询一次后端通知，有新结果就发本地通知。 */
class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result = runBlocking {
        try {
            val api = ButlerApi.create()
            val prefs = applicationContext.getSharedPreferences("butler", Context.MODE_PRIVATE)
            val since = prefs.getString("last_poll", null)
            val resp = api.updates(since)
            var maxTime = since ?: ""
            for (n in resp.notices) {
                if (n.created_at > maxTime) maxTime = n.created_at
                if (!n.consumed) {
                    Notifier.show(applicationContext, n.id.hashCode(), n.title, n.body)
                }
            }
            prefs.edit().putString("last_poll", maxTime).apply()
            if (resp.notices.isNotEmpty()) {
                runCatching { api.consume(resp.notices.map { it.id }) }
            }
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    companion object {
        private const val WORK_NAME = "butler_poll"

        fun schedule(context: Context) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED)
                .build()
            val request = PeriodicWorkRequestBuilder<PollWorker>(15, TimeUnit.MINUTES)
                .setConstraints(constraints)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request
            )
        }
    }
}
