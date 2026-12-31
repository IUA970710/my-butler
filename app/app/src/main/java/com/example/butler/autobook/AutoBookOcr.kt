package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Display
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.TextRecognizer
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * 自绘页面（Taro 等把文字画在 View/Canvas 上，无障碍树读不到文本）的离线读屏兜底。
 *
 * 两条系统/本机能力：AccessibilityService.takeScreenshot（API 30+，无录屏授权弹窗，
 * Android 14+ 优先按窗口截图避开自身悬浮胶囊）+ 本机 ML Kit 中文捆绑模型 OCR。
 * 红线：截图与识别结果只在内存中流转，不落盘、不联网、不模拟点击；只在白名单包触发。
 */
object AutoBookOcr {
    const val JD_PKG = "com.jingdong.app.mall"
    /**
     * 自绘支付/外卖页白名单（按包名，不绑定单个商家/菜品/订单）：页面正常暴露文字时不触发，
     * 仅当无障碍树读不到文本（<3 行）才走截图 OCR，因此对所有订单通用。
     * 微信支付结果页（小程序/自绘容器）不向无障碍暴露文本，同样纳入通用兜底。
     */
    private val SUPPORTED = setOf(
        JD_PKG, "com.jd.jdtakeout",
        "com.sankuai.meituan.takeoutnew", "com.meituan.waimai", "com.sankuai.meituan",
        "me.ele", "com.ele.me",
        "com.tencent.mm", "com.xunmeng.pinduoduo", "com.larus.nova"
    )

    // 普通页面保持原已验证 2000ms 节拍；仅支付加速态把树<3行 OCR 兜底压到 300ms，
    // 连续失败有界退避，且仍受 active 忙 / 前台一致性 / 同帧静默跳过 / TIMEOUT_MS 保护。
    private const val MIN_GAP_MS = 2000L
    private const val FAST_MIN_GAP_MS = 300L
    private const val MAX_BACKOFF_MS = 1_000L
    private const val TIMEOUT_MS = 2600L
    private const val RETRY_GAP_MS = 500L

    private val main = Handler(Looper.getMainLooper())
    private val shotExec: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r, "butler-shot").apply { isDaemon = true; priority = Thread.MIN_PRIORITY }
    }
    private val ocrExec: ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r, "butler-ocr").apply { isDaemon = true; priority = Thread.MIN_PRIORITY }
    }
    private val client: TextRecognizer by lazy {
        TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build())
    }
    private val ocrBusy = AtomicBoolean(false)

    private var active: Request? = null
    private var lastShotAt = 0L
    private var lastKey = ""
    private var lastHash = 0L
    private var failStreak = 0

    fun isSupported(pkg: String): Boolean = pkg in SUPPORTED

    /**
     * API34+ 精确按窗口截图对外卖/京东更干净；微信支付结果可能是透明的 WxaLiteAppTransparentLiteUI，
     * 单窗口只抓透明承载层会漏掉用户真实看到的合成文字。微信改用系统整屏合成截图（不新增权限、不改模型/节流）。
     */
    internal fun windowScopedCaptureAllowed(pkg: String): Boolean = pkg != "com.tencent.mm"

    /** 请求一帧识别；结果回调在 OCR 线程，回调为空列表表示本帧没有可用文本。 */
    private var lastSkipLogAt = 0L

    fun request(
        service: AccessibilityService,
        pkg: String,
        windowId: Int,
        onResult: (List<String>) -> Unit,
        onError: (String) -> Unit = {},
        isForeground: () -> Boolean = { true },
        excludeRects: List<AutoBookOcrPost.Rect> = emptyList(),
        fast: Boolean = false,
        manual: Boolean = false
    ) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R || !isSupported(pkg)) {
            skipLog(service, "OCR跳过", "$pkg 不支持")
            // 未进入请求也必须给明确终态：手动按钮/测试胶囊依赖回调复位，不能永久停在忙碌态。
            onError("当前系统或页面不支持OCR")
            return
        }
        // 全屏截图可能抓到桌面/其他 App：只有前台仍属于目标包时才允许 OCR。
        if (!isForeground()) {
            skipLog(service, "OCR前台不一致", pkg)
            onError("已离开目标页面")
            return
        }
        val req = Request(pkg, windowId, onResult, onError, isForeground, excludeRects, manual)
        var busy = false
        synchronized(this) {
            if (active != null) {
                if (!manual) {
                    skipLog(service, "OCR跳过", "$pkg 忙")
                    return
                }
                busy = true
            } else {
                val now = SystemClock.elapsedRealtime()
                val baseGap = if (fast) FAST_MIN_GAP_MS else MIN_GAP_MS
                val cap = if (fast) MAX_BACKOFF_MS else MAX_BACKOFF_MS * 2L
                val gap = if (failStreak > 0) minOf(cap, baseGap shl minOf(failStreak, 2)) else baseGap
                // 测试按钮仅用户明确点击才走manual：不吃生产2s限频/同帧跳过，但不改变普通轮询的节拍与退避。
                if (!manual && now - lastShotAt < gap) {
                    skipLog(service, "OCR跳过", "$pkg 限频")
                    return
                }
                // 手动测试不写生产节流时间/同帧hash/失败退避，避免调试改变后续自动轮询。
                if (!manual) lastShotAt = now
                active = req
            }
        }
        if (busy) { onError("OCR忙"); return }
        req.timeout = Runnable { finish(req, null) }
        main.postDelayed(req.timeout, TIMEOUT_MS)
        shoot(service, req, useWindow = Build.VERSION.SDK_INT >= 34 && windowId > 0 && windowScopedCaptureAllowed(pkg), retry = 0)
    }

    private fun skipLog(service: AccessibilityService, stage: String, detail: String) {
        val now = System.currentTimeMillis()
        if (now - lastSkipLogAt < 5_000L) return
        lastSkipLogAt = now
        AutoBookStore.recordTrace(service, stage, detail)
    }

    private class Request(
        val pkg: String,
        val windowId: Int,
        val onResult: (List<String>) -> Unit,
        val onError: (String) -> Unit,
        val isForeground: () -> Boolean,
        val excludeRects: List<AutoBookOcrPost.Rect>,
        val manual: Boolean
    ) {
        val done = AtomicBoolean(false)
        lateinit var timeout: Runnable
        var error: String = ""
    }

    private fun finish(req: Request, bmp: Bitmap?) {
        if (!req.done.compareAndSet(false, true)) {
            bmp?.recycle()
            return
        }
        // 先无条件释放请求占位，再做前台判断：此前前台切换时提前 return，
        // active 永远清不掉，之后所有 OCR 都会以“忙”被丢弃。
        main.removeCallbacks(req.timeout)
        synchronized(this) { if (active === req) active = null }
        // 截图/识别期间用户切到桌面：丢弃整帧，绝不让桌面图标进入记账或菜品。
        if (!req.isForeground()) {
            bmp?.recycle()
            // 截图/超时期间离页：释放占位后同样通知调用方终态，避免只处理onResult/onError的手动通路卡在识别中。
            req.onError("识别期间已离开目标页面")
            return
        }
        if (bmp == null) {
            if (!req.manual) failStreak = minOf(failStreak + 1, 3)
            req.onError(req.error.ifEmpty { "截图超时" })
            return
        }
        if (!ocrBusy.compareAndSet(false, true)) {
            bmp.recycle()
            req.onError("OCR忙")
            return
        }
        ocrExec.execute {
            var handedOff = false
            var prepared: Bitmap? = null
            try {
                val hash = frameHash(bmp)
                val key = "${req.pkg}|${req.windowId}"
                if (!req.manual && hash == lastHash && key == lastKey) return@execute
                // 先矫正输入极性/弱对比再送 ML Kit；浅底正常页返回 null，原彩色位图直通。仅内存处理，不保存像素。
                prepared = AutoBookOcrImageEnhance.prepareForOcr(bmp)
                val task = client.process(InputImage.fromBitmap(prepared ?: bmp, 0))
                task.addOnCompleteListener(ocrExec) { t ->
                    try {
                        if (t.isSuccessful) {
                            if (!req.manual) {
                                lastHash = hash
                                lastKey = key
                                failStreak = 0
                            }
                            req.onResult(linesOf(t.result, bmp.height, req.excludeRects))
                        } else {
                            if (!req.manual) failStreak = minOf(failStreak + 1, 3)
                            req.onError("识别失败")
                        }
                    } catch (_: Throwable) {
                        req.onError("识别异常")
                    } finally {
                        prepared?.recycle()
                        bmp.recycle()
                        ocrBusy.set(false)
                    }
                }
                handedOff = true
            } catch (_: Throwable) {
                req.onError("处理异常")
            } finally {
                if (!handedOff) {
                    prepared?.recycle()
                    bmp.recycle()
                    ocrBusy.set(false)
                }
            }
        }
    }

    private fun shoot(service: AccessibilityService, req: Request, useWindow: Boolean, retry: Int) {
        val cb = object : AccessibilityService.TakeScreenshotCallback {
            override fun onSuccess(result: AccessibilityService.ScreenshotResult) {
                finish(req, toBitmap(result))
            }

            override fun onFailure(errorCode: Int) {
                req.error = "截图失败($errorCode)"
                if (errorCode == AccessibilityService.ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT && retry < 1) {
                    main.postDelayed({
                        if (!req.done.get()) shoot(service, req, useWindow, retry + 1)
                    }, RETRY_GAP_MS)
                    return
                }
                val windowGone = errorCode == AccessibilityService.ERROR_TAKE_SCREENSHOT_INVALID_WINDOW ||
                    errorCode == AccessibilityService.ERROR_TAKE_SCREENSHOT_INTERNAL_ERROR
                if (useWindow && windowGone && req.isForeground()) {
                    shoot(service, req, useWindow = false, retry = 0)
                } else {
                    finish(req, null)
                }
            }
        }
        // 窗口已失效时降级整屏前必须确认前台仍是目标包，否则抓到的就是桌面。
        if (!req.isForeground()) {
            finish(req, null)
            return
        }
        try {
            if (useWindow) service.takeScreenshotOfWindow(req.windowId, shotExec, cb)
            else service.takeScreenshot(Display.DEFAULT_DISPLAY, shotExec, cb)
        } catch (_: Throwable) {
            if (useWindow && req.isForeground()) shoot(service, req, useWindow = false, retry = 0)
            else finish(req, null)
        }
    }

    private fun toBitmap(result: AccessibilityService.ScreenshotResult): Bitmap? {
        val hb = try { result.hardwareBuffer } catch (_: Throwable) { null } ?: return null
        return try {
            val hw = Bitmap.wrapHardwareBuffer(hb, result.colorSpace)
            hw?.copy(Bitmap.Config.ARGB_8888, false)
        } catch (_: Throwable) {
            null
        } finally {
            try { hb.close() } catch (_: Throwable) { }
        }
    }

    private fun linesOf(
        text: com.google.mlkit.vision.text.Text,
        height: Int,
        excludeRects: List<AutoBookOcrPost.Rect>
    ): List<String> {
        // ML Kit 的 block 输出不保证屏幕阅读顺序；按边界框 top→left 排序，还原自上而下、同行从左到右。
        val rows = ArrayList<Triple<Int, Int, AutoBookOcrPost.BoxedLine>>(32)
        for (block in text.textBlocks) {
            for (line in block.lines) {
                val s = line.text.trim()
                if (s.isEmpty()) continue
                val box = line.boundingBox
                rows.add(Triple(
                    box?.top ?: Int.MAX_VALUE, box?.left ?: Int.MAX_VALUE,
                    AutoBookOcrPost.BoxedLine(
                        s, box?.top ?: 0, box?.bottom ?: height,
                        box?.left ?: 0, box?.right ?: 0
                    )
                ))
            }
        }
        rows.sortWith(compareBy<Triple<Int, Int, AutoBookOcrPost.BoxedLine>> { it.first }.thenBy { it.second })
        val kept = AutoBookOcrPost.dropInsideImages(rows.map { it.third }, excludeRects)
        return AutoBookOcrPost.fix(AutoBookOcrPost.dropImagePromo(AutoBookOcrPost.dropUiBands(kept, height)))
    }

    /** 画面指纹（16×24 网格采样）：同帧不重复 OCR；仅用于跳过无变化画面，不保存任何像素。 */
    private fun frameHash(bmp: Bitmap): Long {
        val w = bmp.width
        val h = bmp.height
        if (w <= 0 || h <= 0) return 0L
        val stepX = (w / 16).coerceAtLeast(1)
        val stepY = (h / 24).coerceAtLeast(1)
        var hash = 1125899906842597L
        var y = 0
        while (y < h) {
            var x = 0
            while (x < w) {
                hash = hash * 31 + (bmp.getPixel(x, y) and 0x00FFFFFF)
                x += stepX
            }
            y += stepY
        }
        return hash
    }
}
