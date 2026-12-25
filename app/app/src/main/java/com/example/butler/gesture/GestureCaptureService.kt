package com.example.butler.gesture

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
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
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import com.example.butler.R
import com.example.butler.autobook.AutoBookService
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.util.concurrent.Executors

/** 手势投送独立前台服务（camera 类型）；自建 LifecycleOwner，退后台不解绑相机。 */
class GestureCaptureService : Service(), LifecycleOwner {
    private val lifecycleRegistry = LifecycleRegistry(this).also {
        it.currentState = Lifecycle.State.RESUMED
    }
    override val lifecycle: Lifecycle get() = lifecycleRegistry

    private val main = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val analyzerExecutor = Executors.newSingleThreadExecutor()
    private val state = GestureStateMachine()

    @Volatile private var running = false
    private var detector: GestureHandDetector? = null
    private var sender: GestureDropSender? = null
    private var provider: ProcessCameraProvider? = null
    private var analysis: ImageAnalysis? = null
    @Volatile private var cameraAttached = false
    @Volatile private var lastFrameMs = 0L
    private var handSeenMs = 0L
    private var tooCloseSinceMs = 0L
    private var lastStateLogMs = 0L

    private val screenReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_OFF -> main.post { detachCamera() }
                Intent.ACTION_SCREEN_ON, Intent.ACTION_USER_PRESENT -> main.post { attachCamera() }
            }
        }
    }

    /** CameraX 被系统相机 EVICT 后不会自行重连；低频自检 + 帧超时触发幂等重绑。 */
    private val selfCheck = object : Runnable {
        override fun run() {
            if (!running) return
            if (screenUsable() && detector != null) {
                val stale = cameraAttached && lastFrameMs > 0L &&
                    SystemClock.elapsedRealtime() - lastFrameMs > FRAME_STALE_MS
                if (!cameraAttached || stale) {
                    Log.w(TAG, "selfCheck reconnect attached=$cameraAttached stale=$stale")
                    detachCamera()
                    attachCamera()
                }
            }
            main.postDelayed(this, SELF_CHECK_INTERVAL_MS)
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
        registerReceiver(screenReceiver, IntentFilter(Intent.ACTION_SCREEN_OFF).apply {
            addAction(Intent.ACTION_SCREEN_ON)
            addAction(Intent.ACTION_USER_PRESENT)
        })
        main.postDelayed(selfCheck, SELF_CHECK_INTERVAL_MS)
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
            setEnabled(applicationContext, false)
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        running = false
        isRunning = false
        main.removeCallbacks(selfCheck)
        runCatching { unregisterReceiver(screenReceiver) }
        detachCamera()
        GestureScreenshot.clear(this)
        sender?.stop()
        sender = null
        val d = detector
        detector = null
        scope.launch { runCatching { d?.close() } }
        scope.cancel()
        analyzerExecutor.shutdownNow()
        lifecycleRegistry.currentState = Lifecycle.State.DESTROYED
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
        val stopPi = PendingIntent.getService(
            this, 13, Intent(this, GestureCaptureService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_hengxu)
            .setContentTitle("衡序 · 手势投送监听中")
            .setContentText("握拳截图 · 张手投送 PC")
            .setOngoing(true)
            .setContentIntent(pi)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, "停止监听", stopPi)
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
        val keyguard = getSystemService(Context.KEYGUARD_SERVICE) as android.app.KeyguardManager
        return power.isInteractive && !keyguard.isKeyguardLocked
    }

    private fun attachCamera() {
        if (!running || !screenUsable() || cameraAttached || detector == null) return
        ProcessCameraProvider.getInstance(this).addListener({
            try {
                val p = ProcessCameraProvider.getInstance(this).get()
                provider = p
                val a = ImageAnalysis.Builder()
                    .setTargetResolution(android.util.Size(640, 480))
                    .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                a.setAnalyzer(analyzerExecutor) { image -> analyze(image) }
                p.bindToLifecycle(this, CameraSelector.DEFAULT_FRONT_CAMERA, a)
                analysis = a
                cameraAttached = true
                Log.i(TAG, "front camera attached (service lifecycle)")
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
        tooCloseSinceMs = 0L
        Log.d(TAG, "camera detached")
    }

    /** 隐私门禁：敏感前台（支付/银行/聊天/密码管理器/系统设置）暂停手势识别与截图。 */
    private fun gestureAllowed(): Boolean {
        val pkg = AutoBookService.foregroundPackage
        if (GesturePrivacy.isSensitivePackage(pkg)) {
            val now = SystemClock.elapsedRealtime()
            if (now - lastStateLogMs >= 500L) {
                lastStateLogMs = now
                Log.d(TAG, "privacy gate blocked pkg=$pkg")
            }
            return false
        }
        return true
    }

    private fun analyze(image: androidx.camera.core.ImageProxy) {
        try {
            val d = detector ?: return
            val now = SystemClock.elapsedRealtime()
            if (!gestureAllowed()) {
                state.reset()
                lastFrameMs = now
                return
            }
            val interval = if (now - handSeenMs < 1500L) 33L else 100L
            if (now - lastFrameMs < interval) return
            lastFrameMs = now
            val detection = d.detectDetailed(image, SystemClock.uptimeMillis())
            val event = if (detection.tooClose) {
                // 近距尺度门控：120ms 容忍窗口内不清空 candidate，超时才按 NONE 重置
                if (tooCloseSinceMs == 0L) tooCloseSinceMs = now
                if (now - tooCloseSinceMs >= TOO_CLOSE_TOLERANCE_MS) state.onFrame(Gesture.NONE, now)
                else GestureEvent.NONE
            } else {
                tooCloseSinceMs = 0L
                if (detection.hasHand) handSeenMs = now
                state.onFrame(detection.gesture, now)
            }
            if (now - lastStateLogMs >= 500L) {
                lastStateLogMs = now
                Log.d(TAG, state.debugState(now))
            }
            when (event) {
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
        Log.i(TAG, "onCapture")
        if (!screenUsable() || !gestureAllowed()) return
        main.post {
            GestureScreenshot.requestNativeScreenshot { ok ->
                if (!ok) Log.w(TAG, "native screenshot rejected")
                GestureScreenshot.capture(this@GestureCaptureService) { bytes ->
                    if (bytes != null) {
                        scope.launch {
                            sender?.offer(bytes, GestureScreenshot.formatOf(bytes))
                            Log.i(TAG, "offer ready size=${bytes.size}")
                        }
                    } else {
                        Log.w(TAG, "capture bytes failed")
                    }
                }
            }
        }
    }

    private fun onSend() {
        Log.i(TAG, "onSend")
        if (!gestureAllowed()) return
        scope.launch {
            val s = sender
            if (s == null || !s.hasValidOffer()) {
                val bytes = GestureScreenshot.latest(this@GestureCaptureService)
                if (bytes != null) s?.offer(bytes, GestureScreenshot.formatOf(bytes))
                else {
                    Log.w(TAG, "no cached screenshot")
                    return@launch
                }
            }
            s?.release()
            GestureScreenshot.clear(this@GestureCaptureService)
        }
    }

    companion object {
        private const val TAG = "GestureCapture"
        private const val CHANNEL = "hengxu_gesture_channel"
        private const val NOTIFICATION_ID = 2002
        private const val SELF_CHECK_INTERVAL_MS = 5_000L
        private const val FRAME_STALE_MS = 3_000L
        private const val TOO_CLOSE_TOLERANCE_MS = 120L
        private const val PREFS = "hengxu_gesture"
        private const val KEY_ENABLED = "listener_enabled"
        const val ACTION_STOP = "com.example.butler.gesture.STOP"

        @Volatile var isRunning = false
            private set

        /** 用户显式开启过且权限齐备时，覆盖安装后随冷启动自动恢复监听。 */
        fun isEnabled(context: Context): Boolean =
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY_ENABLED, false)

        private fun setEnabled(context: Context, enabled: Boolean) {
            runCatching {
                context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                    .putBoolean(KEY_ENABLED, enabled).apply()
            }
        }

        fun restoreIfEnabled(context: Context) {
            if (!isEnabled(context) || isActuallyRunning(context)) return
            if (ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) !=
                PackageManager.PERMISSION_GRANTED) return
            if (!AutoBookService.isEnabled(context)) return
            runCatching { start(context) }
        }

        fun isActuallyRunning(context: Context): Boolean {
            val am = context.getSystemService(Context.ACTIVITY_SERVICE) as? android.app.ActivityManager
                ?: return isRunning
            return runCatching {
                am.getRunningServices(Int.MAX_VALUE)
                    .any { it.service.className == GestureCaptureService::class.java.name }
            }.getOrDefault(isRunning)
        }

        fun start(context: Context) {
            setEnabled(context, true)
            val intent = Intent(context, GestureCaptureService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            setEnabled(context, false)
            runCatching {
                context.startService(Intent(context, GestureCaptureService::class.java).setAction(ACTION_STOP))
            }
        }
    }
}
