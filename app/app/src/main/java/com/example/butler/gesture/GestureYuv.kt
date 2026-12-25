package com.example.butler.gesture

import java.nio.ByteBuffer

/** YUV_420_888 → NV21 纯函数；严格按 rowStride / pixelStride 取样，兼容 MTK/HyperOS 非紧凑平面。 */
object GestureYuv {
    fun yuv420ToNv21(
        width: Int,
        height: Int,
        y: ByteBuffer,
        yRowStride: Int,
        yPixelStride: Int,
        u: ByteBuffer,
        uRowStride: Int,
        uPixelStride: Int,
        v: ByteBuffer,
        vRowStride: Int,
        vPixelStride: Int
    ): ByteArray {
        val ySize = width * height
        val out = ByteArray(ySize + ySize / 2)
        for (row in 0 until height) {
            val rowStart = row * yRowStride
            for (col in 0 until width) {
                val idx = rowStart + col * yPixelStride
                if (idx < y.limit()) out[row * width + col] = y.get(idx)
            }
        }
        var o = ySize
        for (row in 0 until height / 2) {
            for (col in 0 until width / 2) {
                val vi = row * vRowStride + col * vPixelStride
                val ui = row * uRowStride + col * uPixelStride
                if (vi < v.limit()) out[o++] = v.get(vi)
                if (ui < u.limit()) out[o++] = u.get(ui)
            }
        }
        return out
    }
}
