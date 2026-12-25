package com.example.butler.gesture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.Rect
import android.graphics.YuvImage
import android.os.SystemClock
import android.util.Log
import androidx.camera.core.ImageProxy
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker
import com.google.mediapipe.tasks.vision.handlandmarker.HandLandmarker.HandLandmarkerOptions
import java.io.ByteArrayOutputStream
import java.util.Locale

data class GestureDetection(val gesture: Gesture, val hasHand: Boolean, val ratios: List<Float>)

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
    private var loggedFormat = false
    private var lastDiagMs = 0L

    fun detect(image: ImageProxy, timestampMs: Long): Gesture =
        detectDetailed(image, timestampMs).gesture

    fun detectDetailed(image: ImageProxy, timestampMs: Long): GestureDetection {
        val info = image.imageInfo
        if (!loggedFormat) {
            val planes = image.planes
            Log.i(TAG, "image format=${image.format} rotation=${info.rotationDegrees} " +
                "size=${image.width}x${image.height} planes=${planes.size} " +
                "pixelStride=[${planes.joinToString { it.pixelStride.toString() }}] " +
                "rowStride=[${planes.joinToString { it.rowStride.toString() }}]")
            loggedFormat = true
        }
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
        val hand = result.landmarks().firstOrNull()
        val points = hand?.map { it.x() to it.y() }
        val ratios = points?.let { GestureRule.ratios(it) } ?: emptyList()
        val gesture = points?.let { GestureRule.classify(it) } ?: Gesture.NONE
        val now = SystemClock.elapsedRealtime()
        if (now - lastDiagMs >= 500L) {
            lastDiagMs = now
            val rs = ratios.joinToString(",") { "%.3f".format(Locale.ROOT, it) }
            Log.d(TAG, "detect landmarks=${hand?.size ?: 0} ratios=[$rs] classify=$gesture")
        }
        return GestureDetection(gesture, hand != null, ratios)
    }

    fun close() = landmarker.close()

    private fun imageToBitmap(image: ImageProxy): Bitmap {
        if (image.planes.size == 1 && image.planes[0].pixelStride == 4) {
            val plane = image.planes[0]
            val pixels = IntArray(image.width * image.height)
            val rowBytes = image.width * 4
            val buf = plane.buffer.duplicate()
            for (row in 0 until image.height) {
                val start = row * plane.rowStride
                if (start + rowBytes <= buf.limit()) {
                    buf.position(start)
                    buf.limit(start + rowBytes)
                    buf.asIntBuffer().get(pixels, row * image.width, image.width)
                }
            }
            return Bitmap.createBitmap(pixels, image.width, image.height, Bitmap.Config.ARGB_8888)
        }
        val y = image.planes[0]
        val u = image.planes[1]
        val v = image.planes[2]
        val nv21 = GestureYuv.yuv420ToNv21(
            image.width, image.height,
            y.buffer, y.rowStride, y.pixelStride,
            u.buffer, u.rowStride, u.pixelStride,
            v.buffer, v.rowStride, v.pixelStride
        )
        val jpeg = ByteArrayOutputStream()
        YuvImage(nv21, ImageFormat.NV21, image.width, image.height, null)
            .compressToJpeg(Rect(0, 0, image.width, image.height), 90, jpeg)
        val bytes = jpeg.toByteArray()
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
    }

    companion object {
        private const val TAG = "GestureDetect"
    }
}
