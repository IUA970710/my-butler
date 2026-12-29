package com.example.butler.autobook

import android.graphics.Bitmap
import android.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookOcrImageEnhanceAndroidTest {
    private fun bitmapOf(bg: Int, ink: Int): Bitmap {
        val px = IntArray(1000) { if (it < 100) ink else bg }
        return Bitmap.createBitmap(px, 100, 10, Bitmap.Config.ARGB_8888)
    }

    @Test
    fun androidBitmapAdapterReturnsRealInvertedGrayscaleAndKeepsNormalLightOnOriginal() {
        val light = bitmapOf(Color.rgb(250, 250, 250), Color.rgb(20, 20, 20))
        assertNull("正常浅底继续直接用原彩色位图", AutoBookOcrImageEnhance.prepareForOcr(light))
        light.recycle()

        val dark = bitmapOf(Color.rgb(20, 20, 20), Color.rgb(240, 240, 240))
        val out = AutoBookOcrImageEnhance.prepareForOcr(dark)
        assertNotNull(out)
        assertNotSame(dark, out)
        assertEquals(100, out!!.width)
        assertEquals(10, out.height)
        val text = out.getPixel(0, 0)
        val bg = out.getPixel(50, 5)
        val r = Color.red(text)
        val g = Color.green(text)
        val b = Color.blue(text)
        assertEquals("反色后的原白字应为深灰阶", 0, r)
        assertEquals(r, g)
        assertEquals(r, b)
        assertEquals("反色后的原深底应为浅灰阶", 255, Color.red(bg))
        assertEquals(Color.red(bg), Color.green(bg))
        assertEquals(Color.red(bg), Color.blue(bg))
        out.recycle()
        dark.recycle()
    }
}
