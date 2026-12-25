package com.example.butler.gesture

import org.junit.Assert.assertArrayEquals
import org.junit.Test
import java.nio.ByteBuffer

/** YUV_420_888 → NV21 纯函数行为测试：pixelStride=2 与 rowStride 带 padding 不得花屏。 */
class GestureYuvTest {
    @Test
    fun yuv420ToNv21RespectsStrides() {
        val w = 4
        val h = 4
        val yStride = 6
        val uvStride = 6
        val y = ByteBuffer.allocate(yStride * h)
        val u = ByteBuffer.allocate(uvStride * (h / 2))
        val v = ByteBuffer.allocate(uvStride * (h / 2))
        for (row in 0 until h) {
            for (col in 0 until w) {
                y.put(row * yStride + col, (row * 16 + col).toByte())
            }
        }
        for (row in 0 until h / 2) {
            for (col in 0 until w / 2) {
                u.put(row * uvStride + col * 2, 0x51) // 'U'
                v.put(row * uvStride + col * 2, 0x56) // 'V'
            }
        }
        val out = GestureYuv.yuv420ToNv21(
            w, h,
            y, yStride, 1,
            u, uvStride, 2,
            v, uvStride, 2
        )
        val expected = ByteArray(w * h + w * h / 2)
        for (row in 0 until h) {
            for (col in 0 until w) expected[row * w + col] = (row * 16 + col).toByte()
        }
        for (i in 0 until (w * h / 2) step 2) {
            expected[w * h + i] = 0x56
            expected[w * h + i + 1] = 0x51
        }
        assertArrayEquals(expected, out)
    }

    @Test
    fun yuv420ToNv21HandlesRgbaStylePixelStrideOnY() {
        val w = 2
        val h = 2
        val y = ByteBuffer.allocate(8)
        val u = ByteBuffer.allocate(4)
        val v = ByteBuffer.allocate(4)
        for (i in 0 until 4) {
            y.put(i * 2, (10 + i).toByte())
        }
        u.put(0, 0x51)
        v.put(0, 0x56)
        val out = GestureYuv.yuv420ToNv21(w, h, y, 4, 2, u, 2, 1, v, 2, 1)
        assertArrayEquals(byteArrayOf(10, 11, 12, 13, 0x56, 0x51), out)
    }
}
