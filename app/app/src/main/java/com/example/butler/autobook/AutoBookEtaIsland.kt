package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.AdaptiveIconDrawable
import android.graphics.drawable.BitmapDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import kotlin.math.roundToInt
import kotlin.math.abs

/**
 * 送达时间灵动岛：顶部居中常驻胶囊，关闭外卖 App 后仍由无障碍悬浮通道显示。
 *
 * UI 对齐成熟案例：
 * - 收起态参考小米超级岛 A/B 双区与 dynamicSpot 深色药丸：平台图标 + 送达时间 + 金色「识别明细」；
 * - 展开态参考小米超级岛深色大卡与美团配送态：平台图标 + 品牌色进度条；店名/菜品只在用户点击并可信识别后出现；
 * - 数据源仅来自本机无障碍读屏，不监听通知栏、不联网、不上传、不模拟点击。
 * 到点后显示「预计时间已到」并保留 10 分钟，随后自动收起。
 * 交互：轻点左侧/卡片展开或收起配送进度，右侧按钮只触发当前屏识别；左右轻滑主动关闭。
 */
class AutoBookEtaIsland(
    private val service: AccessibilityService,
    private val onRecognize: () -> Unit = {},
    private val onDismiss: (DeliveryEta) -> Unit = {}
) {

    private val wm = service.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val main = Handler(Looper.getMainLooper())
    private val dp: Float = service.resources.displayMetrics.density
    private fun px(v: Int) = (v * dp).roundToInt()

    private var root: LinearLayout? = null
    private var pillA: TextView? = null
    private var scanButton: TextView? = null
    private var dot: View? = null
    private var card: LinearLayout? = null
    private var cardTitle: TextView? = null
    private var cardSub: TextView? = null
    private var progressFill: View? = null
    private var cardDetails: TextView? = null
    private var statusView: TextView? = null
    private var avatar: TextView? = null
    @Volatile private var ownUiContext: Set<String> = emptySet()
    private var mealUi = AutoBookIslandMealUi()
    private var current: DeliveryEta? = null
    private var tick: Runnable? = null
    private var buttonReset: Runnable? = null
    // 记账成功确认与送达进度共用顶部居中位置，但不占用/改写正式 DeliveryEta 状态。
    private var receiptRoot: TextView? = null
    private var receiptDismiss: Runnable? = null
    @Volatile private var receiptTitle: String = ""

    // 收起态完整落在状态栏安全区内、宽度避开应用顶栏左右按键（返回键 / 更多 / 客服）。
    companion object {
        private const val TERMINAL_STAY_MS = 8_000L
        private const val RECEIPT_STAY_MS = 3_000L
        private const val MAX_ISLAND_WIDTH_DP = 188
        private const val COLLAPSED_HEIGHT_DP = 26
    }

    private data class Brand(val label: String, val short: String, val bg: String, val fg: String)

    private fun brand(pkg: String): Brand = when (pkg) {
        "com.sankuai.meituan.takeoutnew", "com.meituan.waimai" -> Brand("美团外卖", "美团", "#FFD100", "#FF1A1A1A")
        "me.ele", "com.ele.me" -> Brand("饿了么", "饿了么", "#FF0095FF", "#FFFFFFFF")
        "com.jd.jdtakeout", "com.jingdong.app.mall" -> Brand("京东外卖", "京东", "#FFE1251B", "#FFFFFFFF")
        else -> Brand("外卖", "外卖", "#FF333B42", "#FFFFFFFF")
    }

    private fun roundBg(color: String, r: Int, leftOnly: Boolean = false, rightOnly: Boolean = false): GradientDrawable =
        GradientDrawable().apply {
            setColor(Color.parseColor(color))
            val rr = px(r).toFloat()
            if (leftOnly) cornerRadii = floatArrayOf(rr, rr, 0f, 0f, 0f, 0f, rr, rr)
            else if (rightOnly) cornerRadii = floatArrayOf(0f, 0f, rr, rr, rr, rr, 0f, 0f)
            else cornerRadius = rr
        }

    /** 金色按钮内的扫描框：自绘描边，不依赖系统字体是否有对应 emoji。 */
    private inner class ScanGlyphDrawable : Drawable() {
        private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#FF211A06")
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
            strokeWidth = maxOf(1.4f, dp * 1.15f)
        }

        override fun draw(canvas: Canvas) {
            val b = bounds
            fun x(v: Float) = b.left + v * b.width() / 16f
            fun y(v: Float) = b.top + v * b.height() / 16f
            fun seg(x1: Float, y1: Float, x2: Float, y2: Float) {
                canvas.drawLine(x(x1), y(y1), x(x2), y(y2), stroke)
            }
            seg(2f, 5f, 2f, 2f); seg(2f, 2f, 5f, 2f)
            seg(11f, 2f, 14f, 2f); seg(14f, 2f, 14f, 5f)
            seg(14f, 11f, 14f, 14f); seg(14f, 14f, 11f, 14f)
            seg(5f, 14f, 2f, 14f); seg(2f, 14f, 2f, 11f)
            seg(5.2f, 6.2f, 10.8f, 6.2f)
            seg(5.2f, 8f, 10.8f, 8f)
            seg(5.2f, 9.8f, 10.8f, 9.8f)
        }

        override fun setAlpha(alpha: Int) { stroke.alpha = alpha }
        override fun setColorFilter(colorFilter: ColorFilter?) { stroke.colorFilter = colorFilter }
        @Deprecated("Deprecated in Drawable") override fun getOpacity(): Int = PixelFormat.TRANSLUCENT
        override fun getIntrinsicWidth(): Int = px(12)
        override fun getIntrinsicHeight(): Int = px(12)
    }

    /** 取对应外卖 App 的真实图标并裁成圆形（小米超级岛 / dynamicSpot 同口径）。 */
    private fun circularAppIcon(pkg: String, sizeDp: Int): Drawable? {
        val size = px(sizeDp)
        // 京东官方 Joy 标志：HyperOS 上系统 AdaptiveIcon 偶发丢前景，内置官方图标保证稳定显示。
        if (pkg == AutoBookOcr.JD_PKG || pkg == AutoBookDeliveryEta.JD_PKG) {
            val d = try { service.getDrawable(com.example.butler.R.drawable.ic_jd_logo) } catch (_: Exception) { null }
            if (d != null) {
                val b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
                d.setBounds(0, 0, size, size)
                d.draw(Canvas(b))
                return circleOf(b)
            }
        }
        val raw = try {
            service.packageManager.getApplicationInfo(pkg, 0).loadIcon(service.packageManager)
        } catch (_: Exception) { return null }
        val src = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val c = Canvas(src)
        c.drawColor(Color.WHITE)
        // 部分 ROM 直接 draw AdaptiveIconDrawable 会丢前景只剩底色（如京东红块），显式分层绘制。
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && raw is AdaptiveIconDrawable) {
            raw.background?.let { it.setBounds(0, 0, size, size); it.draw(c) }
            raw.foreground?.let { it.setBounds(0, 0, size, size); it.draw(c) }
        } else {
            raw.setBounds(0, 0, size, size)
            raw.draw(c)
        }
        // 仍然只剩单色块时拒绝展示，交给成熟矢量兜底，绝不出现纯色圆点。
        if (isFlatColor(src)) return null
        return circleOf(src)
    }

    /** 纯色块检测：中心与内圈采样点色差均极小即判定图标前景丢失。 */
    private fun isFlatColor(bmp: Bitmap): Boolean {
        val w = bmp.width
        val h = bmp.height
        if (w < 8 || h < 8) return true
        val center = bmp.getPixel(w / 2, h / 2)
        val cr = Color.red(center); val cg = Color.green(center); val cb = Color.blue(center)
        for (i in 1..3) {
            for (j in 1..3) {
                val p = bmp.getPixel(w * i / 4, h * j / 4)
                val dr = abs(Color.red(p) - cr)
                val dg = abs(Color.green(p) - cg)
                val db = abs(Color.blue(p) - cb)
                if (dr + dg + db > 42) return false
            }
        }
        return true
    }

    private fun circleOf(src: Bitmap): BitmapDrawable {
        val size = src.width
        val out = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            shader = BitmapShader(src, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP)
        }
        Canvas(out).drawCircle(size / 2f, size / 2f, size / 2f, paint)
        return BitmapDrawable(service.resources, out)
    }

    /** 系统图标异常时的兜底：平台短字圆标，不依赖任何自绘贴图。 */
    private fun letterIcon(pkg: String, sizeDp: Int): Drawable? {
        val size = px(sizeDp)
        val b = brand(pkg)
        val src = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val c = Canvas(src)
        c.drawColor(Color.parseColor(b.bg))
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor(b.fg)
            textSize = size * 0.58f
            textAlign = Paint.Align.CENTER
            typeface = Typeface.DEFAULT_BOLD
        }
        val fm = paint.fontMetrics
        c.drawText(b.short.take(1), size / 2f, size / 2f - (fm.ascent + fm.descent) / 2f, paint)
        return circleOf(src)
    }

    private fun text(s: String, size: Int, color: String, bold: Boolean = false): TextView =
        TextView(service).apply {
            this.text = s
            textSize = size.toFloat()
            setTextColor(Color.parseColor(color))
            if (bold) typeface = Typeface.DEFAULT_BOLD
        }

    private fun statusBarTop(): Int {
        val id = service.resources.getIdentifier("status_bar_height", "dimen", "android")
        return if (id > 0) service.resources.getDimensionPixelSize(id) else px(24)
    }

    private fun layoutParams(): WindowManager.LayoutParams = WindowManager.LayoutParams(
        WindowManager.LayoutParams.WRAP_CONTENT,
        WindowManager.LayoutParams.WRAP_CONTENT,
        WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
            WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
        PixelFormat.TRANSLUCENT
    ).apply {
        gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
        x = 0
        y = ((statusBarTop() - px(COLLAPSED_HEIGHT_DP)) / 2).coerceAtLeast(0)
    }

    private fun attach(view: View): Boolean {
        val lp = layoutParams()
        try {
            wm.addView(view, lp)
            return true
        } catch (_: Exception) {
            // 无障碍专属层被拦时，已授权 SAW 则回退应用层。
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(service)) return false
        lp.type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE
        }
        return try {
            wm.addView(view, lp)
            true
        } catch (_: Exception) {
            false
        }
    }

    private fun detach() {
        detachReceipt()
        tick?.let { main.removeCallbacks(it) }
        tick = null
        cancelButtonReset()
        try { root?.let { wm.removeView(it) } } catch (_: Exception) { }
        root = null
        pillA = null
        scanButton = null
        dot = null
        card = null
        cardTitle = null
        cardSub = null
        progressFill = null
        cardDetails = null
        statusView = null
        avatar = null
        ownUiContext = emptySet()
        mealUi = AutoBookIslandMealUi()
    }

    /** 只清成功确认胶囊及其计时器；送达ETA的current/root不在这里碰。 */
    private fun detachReceipt() {
        receiptDismiss?.let { main.removeCallbacks(it) }
        receiptDismiss = null
        receiptTitle = ""
        try { receiptRoot?.let { wm.removeView(it) } } catch (_: Exception) { }
        receiptRoot = null
    }

    /** 真实消费落账后的短暂顶部确认；不伪造DeliveryEta、不写账本。已有送达岛时不叠第二个窗。 */
    fun showCommitReceipt(title: String, stillWanted: () -> Boolean = { true }) {
        if (title.isBlank()) return
        main.post {
            if (!stillWanted()) return@post
            if (root != null) return@post
            val label = receiptRoot ?: TextView(service).apply {
                textSize = 13f
                setTextColor(Color.parseColor("#FFFFFFFF"))
                typeface = Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                maxLines = 1
                ellipsize = android.text.TextUtils.TruncateAt.END
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    setAutoSizeTextTypeUniformWithConfiguration(8, 13, 1, android.util.TypedValue.COMPLEX_UNIT_SP)
                }
                includeFontPadding = false
                setPadding(px(10), px(5), px(10), px(5))
                maxWidth = px(MAX_ISLAND_WIDTH_DP - 20)
                background = roundBg("#F40B0D0F", 22)
                compoundDrawablePadding = px(4)
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
                }
                if (!attach(this)) return@post
                receiptRoot = this
            }
            label.text = title
            receiptTitle = title
            receiptDismiss?.let { main.removeCallbacks(it) }
            receiptDismiss = Runnable { detachReceipt() }.also { main.postDelayed(it, RECEIPT_STAY_MS) }
        }
    }

    /** 当前真实渲染的动态行（标题/骑手副标题/胶囊时间/短暂确认），供OCR兜底只剔除自身回读，不猜页面内容。 */
    fun ownUiLines(): Set<String> = if (receiptTitle.isBlank()) ownUiContext else ownUiContext + receiptTitle

    private fun cancelButtonReset() {
        buttonReset?.let { main.removeCallbacks(it) }
        buttonReset = null
    }

    private fun renderButton() {
        val button = scanButton ?: return
        button.text = mealUi.buttonLabel
        button.contentDescription = when {
            mealUi.isBusy -> "正在识别当前屏的店铺和菜品"
            mealUi.hasRecognizedDetails -> "再次识别明细，当前结果保留到新识别成功"
            else -> "识别明细，读取当前屏店铺和菜品"
        }
    }

    /** 收起态只保留 HH:mm 送达，避免长文案把胶囊撑宽到应用顶栏按键上。 */
    private fun shortEta(eta: DeliveryEta): String {
        val hhmm = Regex("""(\d{1,2}:\d{2})""").find(eta.etaText)?.groupValues?.get(1)
        return if (hhmm != null) "$hhmm 送达" else eta.etaText.take(5)
    }

    @SuppressLint("SetTextI18n")
    private fun render(eta: DeliveryEta) {
        val now = System.currentTimeMillis()
        val terminal = eta.phase != DeliveryPhase.SCHEDULED
        val arrived = now >= eta.etaAtMs
        val mins = ((eta.etaAtMs - now) / 60_000L).coerceAtLeast(0L)
        val b = brand(eta.pkg)
        // 只有 App 页面明确给出终态才展示已完成/已送达/已取消；时钟到点仍只是「预计时间已到」，不冒充送达。
        val headline = when (eta.phase) {
            DeliveryPhase.DELIVERED -> eta.phaseText.ifBlank { "已送达" }
            DeliveryPhase.COMPLETED -> eta.phaseText.ifBlank { "订单已完成" }
            DeliveryPhase.CANCELED -> eta.phaseText.ifBlank { "订单已取消" }
            DeliveryPhase.SCHEDULED -> if (arrived) "预计时间已到 · 记得取餐" else "${eta.etaText} · 还剩 ${mins} 分钟"
        }
        val subText = when (eta.phase) {
            DeliveryPhase.DELIVERED -> "配送状态已更新，请留意取餐"
            DeliveryPhase.COMPLETED -> "配送已完成，及时取餐"
            DeliveryPhase.CANCELED -> "配送已结束"
            DeliveryPhase.SCHEDULED -> if (arrived) "预计时间已到，请留意取餐" else eta.riderInfo.ifBlank { "骑手正在送货" }
        }
        val pillText = when (eta.phase) {
            DeliveryPhase.DELIVERED -> "已送达"
            DeliveryPhase.COMPLETED -> "已完成"
            DeliveryPhase.CANCELED -> "已取消"
            DeliveryPhase.SCHEDULED -> if (arrived) "已到 · 取餐" else shortEta(eta)
        }
        // 上下文只能取自实际渲染值：详情行/标签/状态可能被OCR读成形近字，由过滤器对这几行做有界近似匹配，不猜外部页面。
        val own = ArrayList<String>(8)
        own += listOf(headline, subText, pillText, mealUi.buttonLabel, mealUi.status)
        own += mealUi.detailsText.split('\n')
        ownUiContext = own.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        pillA?.text = pillText
        // 按钮/店名/菜品只由 mealUi 提供；DeliveryEta 的自动解析字段绝不直接上卡。
        renderButton()
        val smallIcon = circularAppIcon(eta.pkg, 16) ?: letterIcon(eta.pkg, 16)
        dot?.background = smallIcon ?: roundBg(b.bg, 7)
        if (dot is TextView) (dot as TextView).text = ""
        cardTitle?.text = headline
        cardSub?.text = subText
        val bigIcon = circularAppIcon(eta.pkg, 44) ?: letterIcon(eta.pkg, 44)
        avatar?.background = bigIcon ?: roundBg(b.bg, 22)
        avatar?.text = if (bigIcon == null) b.short else ""
        avatar?.setTextColor(Color.parseColor(b.fg))
        val progress = if (terminal || arrived) 1f else {
            val span = (eta.etaAtMs - eta.capturedAtMs).coerceAtLeast(60_000L)
            val used = (now - eta.capturedAtMs).coerceIn(0L, span)
            (used.toFloat() / span.toFloat()).coerceIn(0.06f, 0.96f)
        }
        progressFill?.let { v ->
            v.layoutParams = (v.layoutParams as LinearLayout.LayoutParams).apply {
                weight = progress.toFloat()
            }
            v.background = roundBg(b.bg, 2)
        }
        cardDetails?.text = mealUi.detailsText
        cardDetails?.setTextColor(Color.parseColor(if (mealUi.hasRecognizedDetails) "#FFDCE2E6" else "#FFAEB7BC"))
        statusView?.text = mealUi.status
        statusView?.visibility = if (mealUi.status.isBlank()) View.GONE else View.VISIBLE
        card?.visibility = if (mealUi.detailsExpanded) View.VISIBLE else View.GONE
    }

    @SuppressLint("ClickableViewAccessibility")
    fun show(eta: DeliveryEta, stillWanted: () -> Boolean = { true }) {
        main.post {
            // worker异步offer到达主线程时可能用户已手关/终态墓碑已生效；必须在真正attach/render前再次核验，不靠入口一次检查。
            if (!stillWanted()) return@post
            // 真正送达信息到达：立即让出同一顶部位置给签约过的ETA胶囊，不叠窗、不晚3秒误恢复旧确认。
            detachReceipt()
            current = eta
            val nextUi = mealUi.forOrder(eta.pkg, eta.etaAtMs, eta.orderKey)
            if (nextUi.orderKey != mealUi.orderKey) {
                cancelButtonReset()
                mealUi = nextUi
            }
            if (root == null) {
                val shell = LinearLayout(service).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER_HORIZONTAL
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                        setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
                    }
                }
                // 收起态：深色胶囊固定安全宽度，左侧配送进度自适应，右侧金色按钮按内容宽。
                val pill = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    layoutParams = LinearLayout.LayoutParams(px(MAX_ISLAND_WIDTH_DP), LinearLayout.LayoutParams.WRAP_CONTENT)
                    background = roundBg("#F40B0D0F", 22)
                    setPadding(px(1), px(1), px(1), px(1))
                }
                val a = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
                    setPadding(px(8), px(4), px(6), px(4))
                }
                val d = View(service).apply { layoutParams = LinearLayout.LayoutParams(px(16), px(16)) }
                val ta = text("", 12, "#FFFFFFFF", true).apply {
                    setPadding(px(5), 0, 0, 0)
                    maxWidth = px(64)
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.END
                }
                a.addView(d)
                a.addView(ta)
                val tb = text("识别明细", 12, "#FF211A06", true).apply {
                    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
                    setPadding(px(8), 0, px(9), 0)
                    minHeight = px(24)
                    gravity = Gravity.CENTER
                    includeFontPadding = false
                    compoundDrawablePadding = px(4)
                    setCompoundDrawablesWithIntrinsicBounds(ScanGlyphDrawable(), null, null, null)
                    background = roundBg("#FFE7C44A", 12)
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.END
                    isClickable = true
                    setOnClickListener {
                        // 只触发识别；不经过胶囊的展开/收起手势，更不改账本。
                        if (!mealUi.isBusy) onRecognize()
                    }
                }
                pill.addView(a)
                pill.addView(tb)
                shell.addView(pill)

                // 展开态：深色大卡 + 圆形平台图标 + 品牌色进度条（同样限制在安全宽度内）
                val cardView = LinearLayout(service).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(px(MAX_ISLAND_WIDTH_DP), LinearLayout.LayoutParams.WRAP_CONTENT)
                    background = roundBg("#F4181B1E", 16)
                    setPadding(px(12), px(14), px(12), px(10))
                    visibility = View.GONE
                }
                val head = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                val av = text("", 12, "#FFFFFFFF", true).apply {
                    gravity = Gravity.CENTER
                    layoutParams = LinearLayout.LayoutParams(px(44), px(44))
                }
                val titles = LinearLayout(service).apply {
                    orientation = LinearLayout.VERTICAL
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                        marginStart = px(8)
                    }
                }
                val t1 = text("", 14, "#FFFFFFFF", true)
                val t2 = text("", 11, "#FFAEB7BC").apply { setPadding(0, px(2), 0, 0) }
                titles.addView(t1)
                titles.addView(t2)
                head.addView(av)
                head.addView(titles)
                cardView.addView(head)
                val bar = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, px(4)).apply {
                        topMargin = px(9)
                        bottomMargin = px(7)
                    }
                    background = roundBg("#FF333A40", 2)
                }
                val fill = View(service).apply {
                    layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 0.1f)
                }
                bar.addView(fill)
                cardView.addView(bar)
                val details = text("", 11, "#FFDCE2E6").apply { setLineSpacing(px(2).toFloat(), 1f) }
                cardView.addView(details)
                val status = text("", 10, "#FFE7C44A").apply {
                    setPadding(0, px(6), 0, 0)
                    maxLines = 2
                }
                cardView.addView(status)
                shell.addView(cardView)

                attachGesture(pill)
                attachGesture(tb, dragTarget = pill, tapButton = true)
                attachGesture(cardView)
                if (!attach(shell)) {
                    detach()
                    current = null
                    return@post
                }
                root = shell
                pillA = ta
                scanButton = tb
                dot = d
                card = cardView
                cardTitle = t1
                cardSub = t2
                progressFill = fill
                cardDetails = details
                statusView = status
                avatar = av
            }
            render(eta)
            scheduleTick()
        }
    }

    /** 左区/卡片轻点展开收起，按钮轻点只识别；从任一处横向轻滑超过阈值均主动关闭。 */
    @SuppressLint("ClickableViewAccessibility")
    private fun attachGesture(v: View, dragTarget: View = v, tapButton: Boolean = false) {
        var downX = 0f
        var downY = 0f
        var dx = 0f
        var dragging = false
        val threshold = px(36).toFloat()
        val startSlop = px(8).toFloat()
        v.setOnTouchListener { view, ev ->
            when (ev.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = ev.x
                    downY = ev.y
                    dx = 0f
                    dragging = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    dx = ev.x - downX
                    val dy = ev.y - downY
                    if (!dragging && abs(dx) > startSlop && abs(dx) > abs(dy) * 1.2f) dragging = true
                    if (dragging) {
                        dragTarget.translationX = dx * 0.55f
                        dragTarget.alpha = (1f - abs(dx) / px(150).toFloat()).coerceIn(0.3f, 1f)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    val dy = ev.y - downY
                    val dismiss = dragging && abs(dx) >= threshold
                    dragTarget.translationX = 0f
                    dragTarget.alpha = 1f
                    if (dismiss) {
                        dismissCurrent()
                    } else if (!dragging && abs(dx) < startSlop && abs(dy) < px(10).toFloat()) {
                        if (tapButton) {
                            // 走标准点击路径保留可访问性语义；滑动距离超阈值时不触发识别。
                            v.performClick()
                        } else {
                            val next = mealUi.toggleDetails()
                            if (next != mealUi) {
                                mealUi = next
                                current?.let { render(it) }
                            }
                        }
                    }
                    true
                }
                MotionEvent.ACTION_CANCEL -> {
                    dragTarget.translationX = 0f
                    dragTarget.alpha = 1f
                    true
                }
                else -> true
            }
        }
    }

    /** 由右侧按钮在主线程调用：进入短暂忙碌并返回本次订单键；重复点击/未挂载/无有效订单拒绝。 */
    fun beginRecognition(): String? {
        if (root == null || current == null) return null
        val next = mealUi.beginRecognition() ?: return null
        cancelButtonReset()
        mealUi = next
        renderButton()
        return next.orderKey
    }

    /** 服务中断/失效时清除在途忙碌外观；不清除之前已成功展示的可信结果。 */
    fun cancelRecognition() {
        main.post {
            val next = mealUi.cancelBusy()
            if (next == mealUi) return@post
            cancelButtonReset()
            mealUi = next
            renderButton()
        }
    }

    /** 正式识别成功（含未找到可更新流水）：仅接受本次忙碌代次，自动展开并展示可信当前屏结果。 */
    fun showRecognitionSuccess(key: String, shop: String, dish: String, updated: Boolean) {
        main.post {
            val next = mealUi.recognitionSucceeded(key, shop, dish, updated) ?: return@post
            cancelButtonReset()
            mealUi = next
            current?.let { render(it) }
        }
    }

    /** 未识别/超时/前台已切换等：只让按钮短暂反馈，绝不写店名菜品/改旧 status/强制展开。 */
    fun showRecognitionFailure(key: String, label: String = "未识别") {
        main.post {
            val next = mealUi.recognitionFailed(key, label) ?: return@post
            mealUi = next
            renderButton()
            cancelButtonReset()
            val reset = Runnable {
                val ready = mealUi.failureExpired(key, next.buttonLabel) ?: return@Runnable
                mealUi = ready
                buttonReset = null
                renderButton()
            }
            buttonReset = reset
            main.postDelayed(reset, 1_800L)
        }
    }

    private fun dismissCurrent() {
        val eta = current
        hide()
        if (eta != null) onDismiss(eta)
    }

    private fun scheduleTick() {
        tick?.let { main.removeCallbacks(it) }
        tick = object : Runnable {
            override fun run() {
                val eta = current ?: return
                val now = System.currentTimeMillis()
                if (!AutoBookStore.etaIslandEnabled(service)) {
                    AutoBookStore.clearEta(service)
                    hide()
                    return
                }
                if (eta.phase != DeliveryPhase.SCHEDULED) {
                    // 页面终态已确认：show已排定8秒短暂停留，此次到期直接清缓存收起。
                    AutoBookStore.clearEta(service)
                    hide()
                    return
                }
                if (!AutoBookDeliveryEta.isVisible(eta, now)) {
                    // 只收起旧倒计时，不擦仍可续接的同单身份；App之后在前台修正ETA/明确终态时由Service继续更新。
                    hide()
                    return
                }
                render(eta)
                main.postDelayed(this, 20_000L)
            }
        }.also { main.postDelayed(it, if (current?.phase == DeliveryPhase.SCHEDULED) 20_000L else TERMINAL_STAY_MS) }
    }

    fun hide() = main.post { detach(); current = null }
}
