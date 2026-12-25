package com.example.butler.notify

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.core.app.ServiceCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * 前台保活服务：常驻通知 + 每 5 分钟主动触发一次云端轮询（A76 2026-12-01 用户拍板，原 15 分钟）。
 *
 * 为什么需要它：国产 ROM 会冻结 WorkManager 的周期任务（15 分钟被节流成几小时），
 * 导致早上醒来没有通知。前台服务带常驻通知，系统判定为"用户可感知"，不再冻结；
 * 服务内部用自己的协程定时触发 PollWorker，与 WorkManager 互为冗余：
 * 即便其中一条被系统限制，另一条仍能投递通知。
 *
 * 耗电权衡：单次拉取约 20KB JSON；5 分钟一次比 15 分钟每天多约 160mAh（5000mAh 电池约 3%，WiFi 下 <0.5%）。
 */
class ForegroundPollService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var running = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!running) {
            running = true
            // 兜底：前台服务在任何 ROM 上都必须"起不来也不闪退"。
            // Android 14+ 缺类型权限会抛 MissingForegroundServiceTypeException；
            // 国产 ROM 拒绝后台前台服务会抛 ForegroundServiceStartNotAllowedException。
            // 两种都降级为普通轮询（WorkManager/闹钟仍在），绝不把异常抛出去杀进程。
            val foregroundOk = try {
                val notification = Notifier.foregroundNotification(this)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    ServiceCompat.startForeground(
                        this, Notifier.FOREGROUND_ID, notification,
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
                    )
                } else {
                    @Suppress("DEPRECATION")
                    startForeground(Notifier.FOREGROUND_ID, notification)
                }
                true
            } catch (e: Exception) {
                Log.w("ForegroundPoll", "startForeground unavailable, degrade to normal polling: ${e.message}")
                false
            }
            scope.launch {
                // 启动即拉一次，随后每 5 分钟轮询（A76，与 PollWorker 周期一致）。
                try { PollWorker.triggerNow(this@ForegroundPollService) }
                catch (e: Exception) { Log.w("ForegroundPoll", "initial poll failed: ${e.message}") }
                while (true) {
                    delay(5 * 60 * 1000L)
                    try {
                        PollWorker.triggerNow(this@ForegroundPollService)
                    } catch (e: Exception) {
                        Log.w("ForegroundPoll", "poll trigger failed: ${e.message}")
                    }
                }
            }
            // 前台未起来时不要假装 STICKY 保活（系统会反复重建仍失败），退回普通服务即可。
            return if (foregroundOk) START_STICKY else START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    /**
     * Android 15（targetSdk 35）对 dataSync 前台服务限制 24 小时内累计 6 小时；
     * 到时系统回调本方法，几秒内不 stopSelf 会抛致命异常。这里主动收尾，
     * 周期轮询仍由 WorkManager 与精确闹钟兜底，不会因此失去通知链路。
     */
    override fun onTimeout(startId: Int, fgsType: Int) {
        Log.w("ForegroundPoll", "dataSync foreground timeout, stop service; WorkManager/alarm remains")
        running = false
        scope.cancel()
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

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
