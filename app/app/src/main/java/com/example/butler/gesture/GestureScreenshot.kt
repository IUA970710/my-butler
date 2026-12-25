package com.example.butler.gesture

import android.accessibilityservice.AccessibilityService
import android.content.Context
import android.graphics.Bitmap
import android.graphics.ColorSpace
import android.hardware.HardwareBuffer
import android.view.Display
import android.os.Build
import android.util.Log
import androidx.core.content.ContextCompat
import com.example.butler.autobook.AutoBookService
import java.io.ByteArrayOutputStream
import java.io.File

/** 无障碍 takeScreenshot() 桥接：只调用截图能力，不触碰 AutoBookService 事件流。 */
object GestureScreenshot {
    private const val TAG = "GestureShot"
    @Volatile private var cachedPng: ByteArray? = null

    fun latest(context: Context): ByteArray? {
        cachedPng?.let { return it }
        val file = cacheFile(context)
        return if (file.exists()) file.readBytes().also { cachedPng = it } else null
    }

    fun cache(context: Context, png: ByteArray) {
        cachedPng = png.copyOf()
        runCatching {
            val file = cacheFile(context)
            file.parentFile?.mkdirs()
            file.writeBytes(png)
        }
    }

    fun clear(context: Context) {
        cachedPng = null
        cacheFile(context).delete()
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

    fun capture(context: Context, onDone: (Boolean) -> Unit) {
        val service = AutoBookService.activeScreenshotService
        if (service == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            Log.w(TAG, "a11y screenshot unavailable service=${service != null} sdk=${Build.VERSION.SDK_INT}")
            onDone(false)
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
                        onDone(false)
                        return
                    }
                    val out = ByteArrayOutputStream()
                    copy.compress(Bitmap.CompressFormat.PNG, 100, out)
                    val png = out.toByteArray()
                    copy.recycle()
                    cache(context, png)
                    Log.i(TAG, "captured png=${png.size}")
                    onDone(true)
                } catch (e: Exception) {
                    Log.w(TAG, "capture failed: ${e.message}")
                    onDone(false)
                } finally {
                    buffer.close()
                }
            }

            override fun onFailure(errorCode: Int) {
                Log.w(TAG, "takeScreenshot failed code=$errorCode")
                onDone(false)
            }
        })
    }

    private fun cacheFile(context: Context) = File(context.filesDir, "gesture/latest.png")
}
