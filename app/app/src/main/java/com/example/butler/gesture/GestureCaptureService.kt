package com.example.butler.gesture

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.KeyguardManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.ProcessLifecycleOwner
import com.example.butler.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.concurrent.Executors

/** 手势投送独立前台服务（camera 类型）；不依赖 Activity，不触碰既有保活/记账服务。 */
class GestureCaptureService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val analyzerExecutor = Executors.newSingleThreadExecutor()
    private val state = GestureStateMachine()

    @Volatile private var running = false
    private var detector: GestureHandDetector? = null
    private var sender: GestureDropSender? = null
    private var overlay: GestureOverlay? = null
    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    private var cameraAttached = false
    private var lastFrameMs = 0L
    private var handSeenMs = 0L

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_OFF -> main.post {
                    detachCamera()
                    overlay?.setStatus("息屏已暂停")
                }
                Intent.ACTION_SCREEN_ON, Intent.ACTION_USER_PRESENT -> main.post {
                    overlay?.setStatus("握拳截图 · 张手投送")
                    attachCamera()
                }
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        running = true
        isRunning = true
        val foreground = runCatching { startCameraForeground() }
        if (foreground.isFailure) {
            Log.w(TAG, "camera foreground failed: ${foreground.exceptionOrNull()?.message}")
            stopSelf()
            return
        }
        sender = GestureDropSender(this).also { it.start() }
        overlay = GestureOverlay(this) { stopSelf() }.also { it.show() }
        registerReceiver(screenReceiver, IntentFilter(Intent.ACTION_SCREEN_OFF).apply {
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_USER_PRESENT)
        })
        scope.launch {
            val d = runCatching { GestureHandDetector(this@GestureCaptureService) }
                .onFailure { Log.w(TAG, "detector init failed: ${it.message}") }
                .getOrNull()
            detector = d
            if (d != null && running && screenUsable()) main.post { attachCamera() }
            else if (d == null) stopSelf()
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        running = false
        isRunning = false
        runCatching { unregisterReceiver(screenReceiver) }
        detachCamera()
        overlay?.dismiss()
        overlay = null
        sender?.stop()
        sender = null
        val d = detector
        detector = null
        scope.launch { runCatching { d?.close() } }
        scope.cancel()
        analyzerExecutor.shutdownNow()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    private fun startCameraForeground() {
        val channel = NotificationChannel(
            CHANNEL, "手势投送", NotificationManager.IMPORTANCE_LOW
        )
        runCatching { getSystemService(NotificationManager::class.java).createNotificationChannel(channel) }
        val pi = PendingIntent.getActivity(
            this, 12, Intent(this, GestureSettingsActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_hengxu)
            .setContentTitle("衡序 · 手势投送监听中")
            .setContentText("握拳截图 · 张手投送 PC")
            .setOngoing(true)
            .setContentIntent(pi)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            ServiceCompat.startForeground(
                this, NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CAMERA
            )
        } else {
            @Suppress("DEPRECATION")
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun screenUsable(): Boolean {
        val power = getSystemService(Context.POWER_SERVICE) as PowerManager
        val keyguard = getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        return power.isInteractive && !keyguard.isKeyguardLocked
    }

    private fun attachCamera() {
        if (!running || !screenUsable() || cameraAttached || detector == null) return
        ProcessCameraProvider.getInstance(this).addListener({
            try {
                val p = ProcessCameraProvider.getInstance(this).get()
                provider = p
                val a = ImageAnalysis.Builder()
                    .setTargetResolution(android.util.Size(320, 240))
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                a.setAnalyzer(analyzerExecutor) { image -> analyze(image) }
                p.bindToLifecycle(ProcessLifecycleOwner.get(), CameraSelector.DEFAULT_FRONT_CAMERA, a)
                analysis = a
                cameraAttached = true
                Log.i(TAG, "front camera attached")
            } catch (e: Exception) {
                Log.w(TAG, "attachCamera failed: ${e.message}")
                cameraAttached = false
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun detachCamera() {
        cameraAttached = false
        analysis?.let { runCatching { provider?.unbind(it) } }
        analysis = null
        state.reset()
        lastFrameMs = 0L
        handSeenMs = 0L
        Log.d(TAG, "camera detached")
    }

    private fun analyze(image: androidx.camera.core.ImageProxy) {
        try {
            val d = detector ?: return
            val now = SystemClock.elapsedRealtime()
            val interval = if (now - handSeenMs < 1500L) 33L else 100L
            if (now - lastFrameMs < interval) return
            lastFrameMs = now
            val gesture = d.detect(image, SystemClock.uptimeMillis())
            if (gesture != Gesture.NONE) handSeenMs = now
            when (state.onFrame(gesture, SystemClock.elapsedRealtime())) {
                GestureEvent.CAPTURE -> onCapture()
                GestureEvent.SEND -> onSend()
                GestureEvent.NONE -> Unit
            }
        } catch (e: Exception) {
            Log.w(TAG, "analyze failed: ${e.message}")
        } finally {
            image.close()
        }
    }

    private fun onCapture() {
        if (!screenUsable()) return
        overlay?.setStatus("握拳截图中…")
        GestureScreenshot.capture(this) { ok ->
            if (ok) {
                scope.launch {
                    val png = GestureScreenshot.latest(this@GestureCaptureService)
                    if (png != null) {
                        sender?.offer(png)
                        overlay?.setStatus("已截图 · 等待张手投送")
                    }
                }
            } else {
                overlay?.setStatus("截图失败，请重试")
            }
        }
    }

    private fun onSend() {
        val png = GestureScreenshot.latest(this)
        if (png == null) {
            overlay?.setStatus("无缓存截图")
            return
        }
        scope.launch {
            sender?.release()
            overlay?.setStatus("已投送 · ${senderIdShort()}")
        }
    }

    private fun senderIdShort() = sender?.senderId ?: "------"

    companion object {
        private const val TAG = "GestureCapture"
        private const val CHANNEL = "hengxu_gesture_channel"
        private const val NOTIFICATION_ID = 2002
        const val ACTION_STOP = "com.example.butler.gesture.STOP"

        @Volatile var isRunning = false
            private set

        fun start(context: Context) {
            val intent = Intent(context, GestureCaptureService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            runCatching {
                context.startService(Intent(context, GestureCaptureService::class.java).setAction(ACTION_STOP))
            }
        }
    }
}
