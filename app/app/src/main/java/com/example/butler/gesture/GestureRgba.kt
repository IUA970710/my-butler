package com.example.butler.gesture

import java.nio.ByteBuffer

/** RGBA_8888 → ARGB_8888 纯函数；禁止 asIntBuffer 直读（小端序会红蓝互换）。 */
object GestureRgba {
    fun rgbaToArgb(
        width: Int,
        height: Int,
        buffer: ByteBuffer,
        rowStride: Int
    ): IntArray {
        val pixels = IntArray(width * height)
        val rowBytes = width * 4
        val row = ByteArray(rowBytes)
        for (y in 0 until height) {
            val start = y * rowStride
            if (start + rowBytes > buffer.limit()) break
            for (i in 0 until rowBytes) row[i] = buffer.get(start + i)
            for (x in 0 until width) {
                val o = x * 4
                val r = row[o].toInt() and 0xFF
                val g = row[o + 1].toInt() and 0xFF
                val b = row[o + 2].toInt() and 0xFF
                val a = row[o + 3].toInt() and 0xFF
                pixels[y * width + x] = (a shl 24) or (r shl 16) or (g shl 8) or b
            }
        }
        return pixels
    }
}
