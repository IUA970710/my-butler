package com.example.butler.gesture

import org.junit.Assert.assertEquals
import org.junit.Test
import java.nio.ByteBuffer

/** RGBA_8888 → ARGB_8888 纯函数行为测试：禁止 asIntBuffer 直读造成红蓝通道互换。 */
class GestureRgbaTest {
    @Test
    fun rgbaToArgbReordersRedAndBlue() {
        val buf = ByteBuffer.wrap(byteArrayOf(200.toByte(), 100, 50, -1))
        val pixels = GestureRgba.rgbaToArgb(1, 1, buf, 4)
        assertEquals(0xFFC86432.toInt(), pixels[0])
    }

    @Test
    fun rgbaToArgbRespectsRowStridePadding() {
        val rowStride = 12 // 2 像素 * 4 + 4 字节 padding
        val buf = ByteBuffer.wrap(ByteArray(rowStride * 2).also {
            it[0] = 200.toByte(); it[1] = 100; it[2] = 50; it[3] = -1
            it[4] = 10; it[5] = 20; it[6] = 30; it[7] = -1
            it[8] = 9; it[9] = 9; it[10] = 9; it[11] = 9
            it[12] = 1; it[13] = 2; it[14] = 3; it[15] = -1
            it[16] = 4; it[17] = 5; it[18] = 6; it[19] = -1
        })
        val pixels = GestureRgba.rgbaToArgb(2, 2, buf, rowStride)
        assertEquals(0xFFC86432.toInt(), pixels[0])
        assertEquals(0xFF0A141E.toInt(), pixels[1])
        assertEquals(0xFF010203.toInt(), pixels[2])
        assertEquals(0xFF040506.toInt(), pixels[3])
    }
}
