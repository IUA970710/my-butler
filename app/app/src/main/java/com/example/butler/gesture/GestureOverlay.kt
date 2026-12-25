package com.example.butler.gesture

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.roundToInt

/** 手势模块独立可见悬浮窗：兼作「手势监听中」状态显示与停止开关。 */
class GestureOverlay(private val context: Context, private val onStop: () -> Unit) {
    private val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val dp = context.resources.displayMetrics.density
    private fun px(v: Int) = (v * dp).roundToInt()
    private var root: View? = null
    private var statusView: TextView? = null

    @SuppressLint("InflateParams")
    fun show(status: String = "握拳截图 · 张手投送"): Boolean {
        if (root != null) {
            setStatus(status)
            return true
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(context)) return false
        val pad = px(10)
        val container = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#E822272C"))
                setStroke(px(1), Color.parseColor("#FF4E5A62"))
                cornerRadius = px(12).toFloat()
            }
            setPadding(pad, px(6), pad, px(6))
        }
        statusView = TextView(context).apply {
            text = "✋ 手势监听中 · $status"
            textSize = 11f
            setTextColor(Color.parseColor("#FFE8EEF2"))
            setPadding(0, 0, px(10), 0)
        }
        val stop = TextView(context).apply {
            text = "停止"
            textSize = 11f
            setTextColor(Color.parseColor("#FF63D69B"))
            setPadding(px(8), px(3), px(8), px(3))
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#FF2A3A35"))
                cornerRadius = px(7).toFloat()
            }
            setOnClickListener { onStop() }
        }
        container.addView(statusView)
        container.addView(stop)
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = px(8)
            y = px(56)
        }
        return try {
            wm.addView(container, lp)
            root = container
            true
        } catch (e: Exception) {
            android.util.Log.w("GestureOverlay", "addView failed: ${e.message}")
            false
        }
    }

    fun setStatus(status: String) {
        statusView?.post { statusView?.text = "✋ 手势监听中 · $status" }
    }

    fun dismiss() {
        root?.let { runCatching { wm.removeView(it) } }
        root = null
        statusView = null
    }
}
