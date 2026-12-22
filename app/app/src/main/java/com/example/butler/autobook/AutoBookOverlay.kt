package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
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
 * 无障碍专属悬浮回执 / 确认记账窗。
 *
 * 使用 [WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY]：窗口由已激活的无障碍服务身份放行，
 * 不额外申请「显示在其他应用上层」权限；保留触摸交互，因此按钮可点击。
 * 仅显示本机解析结果，不含任何网络能力。
 */
class AutoBookOverlay(private val service: AccessibilityService) {

    private val wm = service.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val main = Handler(Looper.getMainLooper())
    private var current: View? = null
    private var dismissTask: Runnable? = null

    private val dp: Float = service.resources.displayMetrics.density
    private fun px(v: Int) = (v * dp).roundToInt()

    private fun cardBg(): GradientDrawable = GradientDrawable().apply {
        setColor(Color.parseColor("#F0181C1F"))
        setStroke(px(1), Color.parseColor("#FF5A646B"))
        cornerRadius = px(12).toFloat()
    }

    private fun pillBg(accent: Boolean): GradientDrawable = GradientDrawable().apply {
        setColor(Color.parseColor(if (accent) "#FF243630" else "#FF233038"))
        cornerRadius = px(8).toFloat()
    }

    private fun text(s: String, size: Int, color: String, bold: Boolean = false): TextView =
        TextView(service).apply {
            this.text = s
            textSize = size.toFloat()
            setTextColor(Color.parseColor(color))
            if (bold) typeface = android.graphics.Typeface.DEFAULT_BOLD
        }

    private fun action(s: String, accent: Boolean, onClick: () -> Unit): TextView =
        text(s, 12, if (accent) "#FF30A46C" else "#FFCFD5D9", true).apply {
            background = pillBg(accent)
            gravity = Gravity.CENTER
            setPadding(px(12), px(6), px(12), px(6))
            isClickable = true
            setOnClickListener { dismiss(); onClick() }
        }

    @SuppressLint("InflateParams")
    private fun show(build: (LinearLayout) -> Unit, autoDismissMs: Long) {
        main.post {
            try { current?.let { wm.removeView(it) } } catch (_: Exception) { }
            current = null
            try {
                val root = LinearLayout(service).apply {
                    orientation = LinearLayout.VERTICAL
                    background = cardBg()
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                        setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
                    }
                    setPadding(px(14), px(12), px(14), px(12))
                }
                build(root)
                val lp = WindowManager.LayoutParams(
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                        WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
                    PixelFormat.TRANSLUCENT
                ).apply {
                    gravity = Gravity.TOP or Gravity.END
                    x = px(12)
                    y = statusBarTop() + px(12)
                }
                wm.addView(root, lp)
                current = root
                dismissTask?.let { main.removeCallbacks(it) }
                dismissTask = Runnable { dismiss() }.also { main.postDelayed(it, autoDismissMs) }
            } catch (_: Exception) {
                // 系统保护页或窗口已销毁时静默降级，绝不影响记账主链路。
                current = null
            }
        }
    }

    private fun statusBarTop(): Int {
        val id = service.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) service.resources.getDimensionPixelSize(id) else px(24)
    }

    /** 采集开始轻量提示，结果出来后由回执替换。 */
    fun showHint(label: String) = show({ root ->
        root.addView(text("衡序正在抓取：$label", 13, "#FFE4E8EA", true))
    }, 1_800L)

    /** 已落账回执：4.5 秒自动消失，可当场撤销。 */
    fun showReceipt(title: String, detail: String, txnId: String?) = show({ root ->
        root.addView(text(title, 14, "#FFE4E8EA", true))
        root.addView(text(detail, 11, "#FF969FA5").apply {
            setPadding(0, px(3), 0, px(8))
            maxWidth = px(280)
        })
        val row = LinearLayout(service).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.END
        }
        if (txnId != null) {
            row.addView(action("撤销", false) { AutoBookStore.revoke(service, txnId) })
            row.addView(View(service).apply { layoutParams = LinearLayout.LayoutParams(px(8), 1) })
        }
        row.addView(action("知道了", true) { })
        root.addView(row)
    }, 4_500L)

    /** 先确认再落账：10 秒无操作自动忽略。 */
    fun showConfirm(title: String, detail: String, evidence: String, txn: AutoTxn) = show({ root ->
        root.addView(text(title, 14, "#FFE4E8EA", true))
        root.addView(text(detail, 11, "#FF969FA5").apply {
            setPadding(0, px(3), 0, px(4))
            maxWidth = px(280)
        })
        if (evidence.isNotBlank()) {
            root.addView(text(evidence.take(90), 10, "#FF969FA5").apply {
                setPadding(0, 0, 0, px(8))
                maxWidth = px(280)
            })
        }
        val row = LinearLayout(service).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.END
        }
        row.addView(action("忽略", false) { })
        row.addView(View(service).apply { layoutParams = LinearLayout.LayoutParams(px(8), 1) })
        row.addView(action("记一笔", true) {
            val res = AutoBookStore.commit(service, txn)
            if (res.committed) {
                val d = txn.deltas.joinToString("，") { d ->
                    "${d.account} ${if (d.delta >= 0) "+" else ""}${String.format(java.util.Locale.CHINA, "%.2f", kotlin.math.abs(d.delta))}"
                }
                showReceipt("✓ 衡序已记账 ${String.format(java.util.Locale.CHINA, "%.2f", txn.amount)}", d, txn.id)
            } else {
                showDiagnosis(txn.appName, res.reason)
            }
        })
        root.addView(row)
    }, 10_000L)

    /** 已读屏但未落账：一次性提示原因，完整证据在设置页诊断。 */
    fun showDiagnosis(label: String, reason: String) = show({ root ->
        root.addView(text("衡序已读屏 · 未落账", 13, "#FFE5A93B", true))
        root.addView(text("$label：$reason", 11, "#FF969FA5").apply {
            setPadding(0, px(3), 0, 0)
            maxWidth = px(280)
        })
    }, 2_600L)

    fun dismiss() {
        main.post {
            dismissTask?.let { main.removeCallbacks(it) }
            dismissTask = null
            try { current?.let { wm.removeView(it) } } catch (_: Exception) { }
            current = null
        }
    }
}
