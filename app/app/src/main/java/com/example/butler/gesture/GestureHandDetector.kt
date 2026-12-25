package com.example.butler.gesture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.YuvImage
import androidx.camera.core.ImageProxy
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker.HandLandmarkerOptions
import java.io.ByteArrayOutputStream

/** MediaPipe HandLandmarker + 规则法手势判定；不依赖 Activity，由前台服务持有。 */
class GestureHandDetector(context: Context) {
    private val landmarker: HandLandmarker = HandLandmarker.createFromOptions(
        context,
        HandLandmarkerOptions.builder()
            .setBaseOptions(
                BaseOptions.builder()
                    .setModelAssetPath("gesture/hand_landmarker.task")
                    .build()
            )
            .setRunningMode(RunningMode.VIDEO)
            .setNumHands(1)
            .setMinHandDetectionConfidence(0.55f)
            .setMinHandPresenceConfidence(0.55f)
            .setMinTrackingConfidence(0.50f)
            .build()
    )

    fun detect(image: ImageProxy, timestampMs: Long): Gesture {
        val bmp = imageToBitmap(image)
        val rotated = image.imageInfo.rotationDegrees.let { deg ->
            if (deg == 0) bmp else {
                val m = Matrix().apply { postRotate(deg.toFloat()) }
                Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, m, true).also {
                    if (it != bmp) bmp.recycle()
                }
            }
        }
        val mpImage = BitmapImageBuilder(rotated).build()
        val result = landmarker.detectForVideo(mpImage, timestampMs)
        val hand = result.landmarks().firstOrNull() ?: return Gesture.NONE
        return GestureRule.classify(hand.map { it.x() to it.y() })
    }

    fun close() = landmarker.close()

    private fun imageToBitmap(image: ImageProxy): Bitmap {
        if (image.planes.size == 1 && image.planes[0].pixelStride == 4) {
            val pixels = IntArray(image.width * image.height)
            image.planes[0].buffer.asIntBuffer().get(pixels)
            return Bitmap.createBitmap(pixels, image.width, image.height, Bitmap.Config.ARGB_8888)
        }
        val y = image.planes[0]
        val u = image.planes[1]
        val v = image.planes[2]
        val ySize = y.buffer.remaining()
        val uSize = u.buffer.remaining()
        val vSize = v.buffer.remaining()
        val nv21 = ByteArray(ySize + uSize + vSize)
        y.buffer.get(nv21, 0, ySize)
        val uv = ByteArray(uSize + vSize)
        u.buffer.get(uv, 0, uSize)
        v.buffer.get(uv, uSize, vSize)
        // NV21 交错 V/U；CameraX 的 U/V 平面可能带 pixelStride，简化按连续平面交错。
        var o = ySize
        var i = 0
        while (i + 1 < uv.size) {
            nv21[o++] = uv[i + 1]
            nv21[o++] = uv[i]
            i += 2
        }
        val jpeg = ByteArrayOutputStream()
        YuvImage(nv21, ImageFormat.NV21, image.width, image.height, null)
            .compressToJpeg(Rect(0, 0, image.width, image.height), 90, jpeg)
        val bytes = jpeg.toByteArray()
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
    }
}
