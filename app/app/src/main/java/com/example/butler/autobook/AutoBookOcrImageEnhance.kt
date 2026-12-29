package com.example.butler.autobook

import android.graphics.Bitmap

/**
 * 离线 OCR 的确定性图像预处理（纯像素逻辑可单测）。
 *
 * 借鉴 PickText/PP-OCR 的轻量增强思路：只做灰度化、暗底反色、弱对比拉伸，不做二值化/锐化，
 * 保留抗锯齿灰阶。ML Kit 以深字浅底见长，暗色京东页白字深底直接送入会把细笔米/来、肉/内混淆；
 * 反色后仍是原截图信息，不改布局、不生成内容、不落盘、不联网。
 *
 * 保守门控：浅底正常对比明确 no-op（返回 null，继续喂原始彩色位图）；仅明确暗底或浅底弱对比才处理。
 * 实测收益与阈值需真机 Golden Set 复核；这里不引用外部准确率当本机结果。
 */
internal object AutoBookOcrImageEnhance {
    data class Plan(val invert: Boolean, val stretch: Boolean, val low: Int, val high: Int) {
        val active: Boolean get() = invert || stretch
        fun apply(luma: Int): Int {
            var v = if (invert) 255 - luma else luma
            if (stretch && high > low) v = ((v - low) * 255 / (high - low)).coerceIn(0, 255)
            return v
        }
    }

    val NO_OP = Plan(invert = false, stretch = false, low = 0, high = 255)

    /** Rec.601 整数近似，保持白字/灰底相对亮度，不保留色相（OCR 只需要字形）。 */
    fun luma(pixel: Int): Int {
        val r = (pixel shr 16) and 0xFF
        val g = (pixel shr 8) and 0xFF
        val b = pixel and 0xFF
        return (r * 77 + g * 150 + b * 29) shr 8
    }

    fun histogram(pixels: IntArray): IntArray {
        val h = IntArray(256)
        for (p in pixels) h[luma(p)]++
        return h
    }

    fun plan(pixels: IntArray): Plan = planHistogram(histogram(pixels))

    private fun planHistogram(hist: IntArray): Plan {
        val total = hist.sum().toLong()
        if (total <= 0L) return NO_OP
        // 整屏必须 ≥85% 是明确暗像素才反色；大幅亮图/图文混排（如63%暗图+37%浅色面板）不押注整屏极性。
        val darkCount = hist.take(96).sum().toLong()
        val dark = darkCount * 100L >= total * 85L
        if (dark) {
            val eff = IntArray(256) { hist[255 - it] }
            // 暗底内用稳健2%–98%分位，忽略极少数彩色图标/抗锯齿溢出像素；保留灰阶、不硬阈值二值化。
            val low = percentile(eff, total, 2)
            val high = percentile(eff, total, 98)
            return Plan(invert = true, stretch = high > low, low = low, high = high)
        }
        // 浅底弱对比必须同时满足：亮背景占绝对多数、且全图最暗像素仍>150（淡灰字，没有正常深色字/图标）。
        // 这样稀疏黑字(2%–5%)不会因高/低分位落错而把正常页面误拉伸；宁少处理，不破坏正常页。
        val brightCount = hist.drop(180).sum().toLong()
        val darkest = hist.indexOfFirst { it > 0 }
        val weakLight = brightCount * 100L >= total * 80L && darkest > 150
        if (!weakLight) return NO_OP
        // 弱对比用真实最暗像素作下界（稀疏淡字也能召回），上界取98%分位忽略极少数亮斑。
        val high = percentile(hist, total, 98)
        return Plan(invert = false, stretch = high > darkest, low = darkest, high = high)
    }

    /** 返回 null 表示原图已适合，直接喂彩色 Bitmap，避免无意义转换/延迟。 */
    data class Prepared(val pixels: IntArray, val width: Int, val height: Int, val plan: Plan)

    fun prepare(pixels: IntArray, width: Int, height: Int): Prepared? {
        if (width <= 0 || height <= 0 || pixels.size != width * height) return null
        // 生产截图是不透明ARGB；纯函数遇到透明/半透明输入无法从RGB判断实际底色，直接拒绝改写回退原图。
        if (pixels.any { ((it ushr 24) and 0xFF) != 255 }) return null
        val p = plan(pixels)
        if (!p.active) return null
        val out = IntArray(pixels.size)
        for (i in pixels.indices) {
            val y = p.apply(luma(pixels[i]))
            out[i] = (0xFF shl 24) or (y shl 16) or (y shl 8) or y
        }
        return Prepared(out, width, height, p)
    }

    /** Android 适配：异常/内存不足直接返回 null，调用方自动用原图，绝不阻断 OCR。 */
    fun prepareForOcr(src: Bitmap): Bitmap? {
        var out: Bitmap? = null
        return try {
            val w = src.width
            val h = src.height
            if (w <= 0 || h <= 0) return null
            val n = w.toLong() * h.toLong()
            // 整屏手机截图约 0.25–0.6 千万像素；留足高分辨率/折叠屏余量，同时避免异常超大图复制三份导致内存峰值。
            if (n <= 0L || n > 8_000_000L) return null
            val argb = IntArray(n.toInt())
            src.getPixels(argb, 0, w, 0, 0, w, h)
            val prep = prepare(argb, w, h) ?: return null
            out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            out.setPixels(prep.pixels, 0, w, 0, 0, w, h)
            out
        } catch (_: Throwable) {
            out?.recycle()
            null
        }
    }

    private fun percentile(hist: IntArray, total: Long, percent: Int): Int {
        val target = total * percent / 100L
        var acc = 0L
        for (v in 0..255) {
            acc += hist[v]
            if (acc > target) return v
        }
        return 255
    }
}
