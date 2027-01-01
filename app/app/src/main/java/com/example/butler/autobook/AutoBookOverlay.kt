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
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import kotlin.math.roundToInt

/**
 * 自动记账悬浮回执 / 确认记账窗（双通道 + Toast 兜底）。
 *
 * 通道优先级：
 * 1) TYPE_ACCESSIBILITY_OVERLAY：由已连接的无障碍服务身份放行，无需额外权限；
 * 2) TYPE_APPLICATION_OVERLAY：用户授予「显示在其他应用上层」(SYSTEM_ALERT_WINDOW) 后回退；
 * 3) 两条通道均被系统支付保护 / 目标 App 的 HIDE_OVERLAY_WINDOWS 隐藏时，降级 Toast。
 *
 * 主流自动记账 App 官方文档一致：支付保护会阻止第三方在支付场景显示悬浮窗，
 * 需要在系统设置搜索「支付保护 / 支付保险箱 / 支付安全检测」关闭对应 App 开关。
 * 仅显示本机解析结果，不含任何网络能力。
 */
class AutoBookOverlay(private val service: AccessibilityService) {

    private val wm = service.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val main = Handler(Looper.getMainLooper())
    private var current: View? = null
    private var dismissTask: Runnable? = null
    @Volatile private var lastHintLabel: String = ""
    @Volatile private var lastHintMs: Long = 0L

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

    private fun toastFallback(msg: String) {
        if (msg.isBlank() || !AutoBookStore.toastEnabled(service)) return
        toastHandler.post { Toast.makeText(service.applicationContext, msg, Toast.LENGTH_SHORT).show() }
    }

    private val toastHandler = Handler(Looper.getMainLooper())

    /** 双通道尝试：无障碍专属层优先，失败且已授权 SAW 时回退应用层；全失败则 Toast 兜底。 */
    private fun attach(root: View): Boolean {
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
            y = statusBarTop() + px(56)
        }
        try {
            wm.addView(root, lp)
            return true
        } catch (_: Exception) {
            // 无障碍通道不可用 → 已授权 SAW 时回退 TYPE_APPLICATION_OVERLAY
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(service)) {
            return false
        }
        lp.type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE
        }
        return try {
            wm.addView(root, lp)
            true
        } catch (_: Exception) {
            false
        }
    }

    @SuppressLint("InflateParams")
    private fun show(
        build: (LinearLayout) -> Unit,
        autoDismissMs: Long,
        fallback: String = "",
        toastAlways: Boolean = false
    ) {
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
                val attached = attach(root)
                // 银行 H5 / 支付保护可能在 WindowManager 层隐藏 TYPE_ACCESSIBILITY_OVERLAY，
                // 此时 View.windowVisibility 仍是 VISIBLE，220ms 检测抓不到；回执同步发一条 Toast 兜底。
                if (toastAlways && fallback.isNotBlank()) toastFallback(fallback)
                if (!attached) {
                    toastFallback(fallback)
                    return@post
                }
                current = root
                dismissTask?.let { main.removeCallbacks(it) }
                dismissTask = Runnable { dismiss() }.also { main.postDelayed(it, autoDismissMs) }
                // 支付保护 / HIDE_OVERLAY_WINDOWS 可能在添窗后隐藏窗口：检测到不可见则 Toast 兜底。
                if (fallback.isNotBlank()) {
                    main.postDelayed({
                        if (current === root && root.windowVisibility != View.VISIBLE) {
                            dismiss()
                            toastFallback(fallback)
                        }
                    }, 220L)
                }
            } catch (_: Exception) {
                current = null
                toastFallback(fallback)
            }
        }
    }

    private fun statusBarTop(): Int {
        val id = service.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) service.resources.getDimensionPixelSize(id) else px(24)
    }

    /** 仅有效抓屏时显示一次轻量提示，同一 App 8 秒内不重复；结果出来后由回执替换。 */
    fun showHint(label: String) {
        val now = System.currentTimeMillis()
        if (label == lastHintLabel && now - lastHintMs < 8_000L) return
        lastHintLabel = label
        lastHintMs = now
        show(
            { root -> root.addView(text("衡序正在抓取：$label", 13, "#FFE4E8EA", true)) },
            1_800L
        )
    }

    /** 已落账回执：3 秒自动消失，可当场撤销（也可在设置页流水列表撤销）；同步 Toast 兜底防止银行页面隐藏悬浮层。 */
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
    }, 3_000L, "$title · $detail", toastAlways = true)

    /** 先确认再落账：10 秒无操作自动忽略。 */
    fun showConfirm(title: String, detail: String, evidence: String, txn: AutoTxn, onSettled: ((committed: Boolean) -> Unit)? = null) = show({ root ->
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
                onSettled?.invoke(true)
                val d = txn.deltas.joinToString("，") { d ->
                    "${d.account} ${if (d.delta >= 0) "+" else ""}${String.format(java.util.Locale.CHINA, "%.2f", kotlin.math.abs(d.delta))}"
                }
                showReceipt("✓ 衡序已记账 ${String.format(java.util.Locale.CHINA, "%.2f", txn.amount)}", d, txn.id)
            } else {
                // 确认模式同样走Service驻留合同：命中已有流水只登记驻留，绝不复用真实提交成功的回执/健康副作用。
                if (AutoBookRules.isOcrPageDedupReason(res.reason)) onSettled?.invoke(false)
                showDiagnosis(txn.appName, res.reason)
            }
        })
        root.addView(row)
    }, 10_000L, "$title · $detail（悬浮窗被拦时请关系统支付保护）")

    /** 已读屏但未落账：一次性提示原因，完整证据在设置页诊断。 */
    fun showDiagnosis(label: String, reason: String) = show({ root ->
        root.addView(text("衡序已读屏 · 未落账", 13, "#FFE5A93B", true))
        root.addView(text("$label：$reason", 11, "#FF969FA5").apply {
            setPadding(0, px(3), 0, 0)
            maxWidth = px(280)
        })
    }, 2_600L, "衡序已读屏 · 未落账：$label：$reason")

    fun dismiss() {
        main.post {
            dismissTask?.let { main.removeCallbacks(it) }
            dismissTask = null
            try { current?.let { wm.removeView(it) } } catch (_: Exception) { }
            current = null
        }
    }
}

/** 供设置页判断悬浮能力：只要无障碍服务在，悬浮回执通道即可用。 */
fun overlayAvailable(): Boolean = true
