package com.example.butler.gesture

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.graphics.Bitmap
import android.graphics.ColorSpace
import android.hardware.HardwareBuffer
import android.os.Build
import android.util.Log
import android.view.Display
import androidx.core.content.ContextCompat
import com.example.butler.autobook.AutoBookService
import java.io.ByteArrayOutputStream
import java.io.File

/** 无障碍 takeScreenshot() 桥接：只调用截图能力，不触碰 AutoBookService 事件流。 */
object GestureScreenshot {
    private const val TAG = "GestureShot"
    private val JPEG_MAGIC = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte())
    @Volatile private var cached: ByteArray? = null

    fun formatOf(bytes: ByteArray): String =
        if (bytes.size >= 3 && bytes[0] == JPEG_MAGIC[0] && bytes[1] == JPEG_MAGIC[1] && bytes[2] == JPEG_MAGIC[2]) "jpeg" else "png"

    fun latest(context: Context): ByteArray? {
        cached?.let { return it }
        for (ext in listOf("jpg", "png")) {
            val file = cacheFile(context, ext)
            if (file.exists()) return file.readBytes().also { cached = it }
        }
        return null
    }

    fun cache(context: Context, bytes: ByteArray) {
        cached = bytes.copyOf()
        val ext = if (formatOf(bytes) == "jpeg") "jpg" else "png"
        runCatching {
            val file = cacheFile(context, ext)
            file.parentFile?.mkdirs()
            file.writeBytes(bytes)
            cacheFile(context, if (ext == "jpg") "png" else "jpg").delete()
        }
    }

    /** 投送后 / 停止监听后清除截图缓存，避免敏感画面长期滞留磁盘。 */
    fun clear(context: Context) {
        cached = null
        runCatching {
            cacheFile(context, "png").delete()
            cacheFile(context, "jpg").delete()
        }
    }

    /** 触发系统原生截屏动效（API 31+）；系统自行落盘，无额外权限弹窗。 */
    fun requestNativeScreenshot(onResult: (Boolean) -> Unit) {
        val service = AutoBookService.activeScreenshotService
        if (service == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.S) {
            Log.w(TAG, "native screenshot unavailable service=${service != null} sdk=${Build.VERSION.SDK_INT}")
            onResult(false)
            return
        }
        val ok = runCatching {
            service.performGlobalAction(AccessibilityService.GLOBAL_ACTION_TAKE_SCREENSHOT)
        }.onFailure { Log.w(TAG, "performGlobalAction failed: ${it.message}") }.getOrDefault(false)
        Log.i(TAG, "native screenshot action=$ok")
        onResult(ok)
    }

    /** JPEG 92 编码：3.6MB PNG → ~300KB，缩短截图链路延迟；直接回传字节供 offer 复用。 */
    fun capture(context: Context, onDone: (ByteArray?) -> Unit) {
        val service = AutoBookService.activeScreenshotService
        if (service == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            Log.w(TAG, "a11y screenshot unavailable service=${service != null} sdk=${Build.VERSION.SDK_INT}")
            onDone(null)
            return
        }
        service.takeScreenshot(Display.DEFAULT_DISPLAY, ContextCompat.getMainExecutor(service), object : AccessibilityService.TakeScreenshotCallback {
            override fun onSuccess(result: AccessibilityService.ScreenshotResult) {
                val buffer: HardwareBuffer = result.hardwareBuffer
                try {
                    val wrapped = Bitmap.wrapHardwareBuffer(buffer, ColorSpace.get(ColorSpace.Named.SRGB))
                    val copy = wrapped?.copy(Bitmap.Config.ARGB_8888, false)
                    if (copy == null) {
                        Log.w(TAG, "wrapHardwareBuffer returned null")
                        onDone(null)
                        return
                    }
                    val out = ByteArrayOutputStream()
                    copy.compress(Bitmap.CompressFormat.JPEG, 92, out)
                    val bytes = out.toByteArray()
                    copy.recycle()
                    cache(context, bytes)
                    Log.i(TAG, "captured jpeg=${bytes.size}")
                    onDone(bytes)
                } catch (e: Exception) {
                    Log.w(TAG, "capture failed: ${e.message}")
                    onDone(null)
                } finally {
                    buffer.close()
                }
            }

            override fun onFailure(errorCode: Int) {
                Log.w(TAG, "takeScreenshot failed code=$errorCode")
                onDone(null)
            }
        })
    }

    private fun cacheFile(context: Context, ext: String) = File(context.filesDir, "gesture/latest.$ext")
}
