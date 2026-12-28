package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.roundToInt

/**
 * 内置手动识别测试胶囊（默认关闭，仅用户开启测试开关且位于支持的订单页时显示）。
 * 点击只读取当前屏幕并交给纯 AutoBookMealProbe 解析后展示结果，不写流水、余额、营养或既有明细。
 * 不落盘截图/OCR、不联网；关闭测试开关/离开外卖页/服务销毁立即移除。
 */
class AutoBookMealTestIsland(
    private val service: AccessibilityService,
    private val onCapture: () -> Unit
) {
    private val wm = service.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val main = Handler(Looper.getMainLooper())
    private val dp: Float = service.resources.displayMetrics.density
    private fun px(v: Int) = (v * dp).roundToInt()
    private var root: LinearLayout? = null
    private var button: TextView? = null
    private var result: TextView? = null
    private var shownPkg: String = ""

    private fun roundBg(color: String, r: Int): GradientDrawable = GradientDrawable().apply {
        setColor(Color.parseColor(color))
        cornerRadius = px(r).toFloat()
    }

    private fun statusBarTop(): Int {
        val id = service.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) service.resources.getDimensionPixelSize(id) else px(24)
    }

    private fun brand(pkg: String): String = when (pkg) {
        "com.sankuai.meituan.takeoutnew", "com.meituan.waimai", "me.ele", "com.ele.me" -> "外卖"
        "com.jd.jdtakeout", "com.jingdong.app.mall" -> "京东"
        else -> "订单"
    }

    private fun attach(view: View): Boolean {
        val lp = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            x = 0
            y = statusBarTop() + px(8)
        }
        return try { wm.addView(view, lp); true } catch (_: Exception) { false }
    }

    @SuppressLint("ClickableViewAccessibility", "SetTextI18n")
    fun show(pkg: String) = main.post {
        val changed = pkg != shownPkg
        if (root == null) buildRoot()
        val r = root ?: return@post
        shownPkg = pkg
        button?.text = "识别测试 · ${brand(pkg)}点我"
        if (changed) result?.visibility = View.GONE
    }

    private fun buildRoot() {
        val shell = LinearLayout(service).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
            }
        }
        val b = TextView(service).apply {
            textSize = 13f
            setTextColor(Color.parseColor("#FF101418"))
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.CENTER
            setPadding(px(16), px(11), px(16), px(11))
            background = roundBg("#FFE7C44A", 24)
            isClickable = true
            contentDescription = "识别测试当前外卖订单，不会记账"
            setOnClickListener { onCapture() }
        }
        val res = TextView(service).apply {
            textSize = 11f
            setTextColor(Color.parseColor("#FFF2F5F6"))
            setLineSpacing(px(2).toFloat(), 1f)
            maxWidth = px(312)
            setPadding(px(12), px(9), px(12), px(10))
            background = roundBg("#F2181C1F", 12)
            visibility = View.GONE
        }
        shell.addView(b)
        shell.addView(res, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = px(6) })
        if (!attach(shell)) { return }
        root = shell
        button = b
        result = res
    }

    fun setBusy() = main.post {
        if (root == null) return@post
        button?.text = "识别中…"
        result?.visibility = View.GONE
    }

    fun showMessage(text: String) = main.post {
        if (root == null) return@post
        button?.text = "识别测试 · 点我再测"
        result?.text = text
        result?.visibility = View.VISIBLE
    }

    fun hide() = main.post {
        try { root?.let { wm.removeView(it) } } catch (_: Exception) { }
        root = null
        button = null
        result = null
        shownPkg = ""
    }
}
