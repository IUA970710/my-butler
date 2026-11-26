package com.example.butler.notify

import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.IBinder
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * 前台保活服务：常驻通知 + 每 15 分钟主动触发一次云端轮询。
 *
 * 为什么需要它：国产 ROM 会冻结 WorkManager 的周期任务（15 分钟被节流成几小时），
 * 导致早上醒来没有通知。前台服务带常驻通知，系统判定为"用户可感知"，不再冻结；
 * 服务内部用自己的协程定时触发 PollWorker，与 WorkManager 互为冗余：
 * 即便其中一条被系统限制，另一条仍能投递通知。
 *
 * 耗电权衡：定时器只做一次网络拉取（约几 KB JSON），15 分钟一次可接受。
 */
class ForegroundPollService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var running = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!running) {
            running = true
            startForeground(Notifier.FOREGROUND_ID, Notifier.foregroundNotification(this))
            scope.launch {
                // 启动即拉一次，随后每 15 分钟轮询。
                PollWorker.triggerNow(this@ForegroundPollService)
                while (true) {
                    delay(15 * 60 * 1000L)
                    try {
                        PollWorker.triggerNow(this@ForegroundPollService)
                    } catch (e: Exception) {
                        Log.w("ForegroundPoll", "poll trigger failed: ${e.message}")
                    }
                }
            }
        }
        // 被系统杀掉后自动重建，保住推送链路。
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        running = false
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        fun start(context: Context) {
            val intent = Intent(context, ForegroundPollService::class.java)
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }
    }
}
