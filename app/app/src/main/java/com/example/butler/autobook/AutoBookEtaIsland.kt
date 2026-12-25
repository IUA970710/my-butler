package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.Color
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
 * - 收起态参考小米超级岛 A/B 双区与 dynamicSpot 深色药丸：状态 + 店铺，品牌色只作小圆点；
 * - 展开态参考小米超级岛深色大卡与美团配送态：圆形平台图标 + 品牌色进度条 + 店铺/菜品；
 * - 数据源仅来自本机无障碍读屏，不监听通知栏、不联网、不上传、不模拟点击。
 * 到点后显示「预计时间已到」并保留 10 分钟，随后自动收起。
 * 交互：单击胶囊/卡片展开或收起，左右轻滑主动关闭（不占用额外按钮空间）。
 */
class AutoBookEtaIsland(
    private val service: AccessibilityService,
    private val onDismiss: (DeliveryEta) -> Unit = {}
) {

    private val wm = service.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val main = Handler(Looper.getMainLooper())
    private val dp: Float = service.resources.displayMetrics.density
    private fun px(v: Int) = (v * dp).roundToInt()

    private var root: LinearLayout? = null
    private var pillA: TextView? = null
    private var pillB: TextView? = null
    private var dot: View? = null
    private var card: LinearLayout? = null
    private var cardTitle: TextView? = null
    private var cardSub: TextView? = null
    private var progressFill: View? = null
    private var cardDetails: TextView? = null
    private var avatar: TextView? = null
    private var expanded = false
    private var current: DeliveryEta? = null
    private var tick: Runnable? = null

    // 收起态完整落在状态栏安全区内、宽度避开应用顶栏左右按键（返回键 / 更多 / 客服）。
    companion object {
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
        tick?.let { main.removeCallbacks(it) }
        tick = null
        try { root?.let { wm.removeView(it) } } catch (_: Exception) { }
        root = null
        pillA = null
        pillB = null
        dot = null
        card = null
        cardTitle = null
        cardSub = null
        progressFill = null
        cardDetails = null
        avatar = null
        expanded = false
    }

    /** 收起态只保留 HH:mm 送达，避免长文案把胶囊撑宽到应用顶栏按键上。 */
    private fun shortEta(eta: DeliveryEta): String {
        val hhmm = Regex("""(\d{1,2}:\d{2})""").find(eta.etaText)?.groupValues?.get(1)
        return if (hhmm != null) "$hhmm 送达" else eta.etaText.take(5)
    }

    @SuppressLint("SetTextI18n")
    private fun render(eta: DeliveryEta) {
        val now = System.currentTimeMillis()
        val arrived = now >= eta.etaAtMs
        val mins = ((eta.etaAtMs - now) / 60_000L).coerceAtLeast(0L)
        val b = brand(eta.pkg)
        val headline = if (arrived) "预计时间已到 · 记得取餐" else "${eta.etaText} · 还剩 ${mins} 分钟"
        pillA?.text = if (arrived) "已到 · 取餐" else shortEta(eta)
        pillB?.text = eta.shop.take(6).ifBlank { b.label }
        val smallIcon = circularAppIcon(eta.pkg, 16) ?: letterIcon(eta.pkg, 16)
        dot?.background = smallIcon ?: roundBg(b.bg, 7)
        if (dot is TextView) (dot as TextView).text = ""
        cardTitle?.text = headline
        cardSub?.text = if (arrived) "预计时间已到，请留意取餐" else eta.riderInfo.ifBlank { "骑手正在送货" }
        val bigIcon = circularAppIcon(eta.pkg, 44) ?: letterIcon(eta.pkg, 44)
        avatar?.background = bigIcon ?: roundBg(b.bg, 22)
        avatar?.text = if (bigIcon == null) b.short else ""
        avatar?.setTextColor(Color.parseColor(b.fg))
        val progress = if (arrived) 1f else {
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
        val lines = mutableListOf<String>()
        if (eta.shop.isNotBlank()) lines.add("店铺：${eta.shop}")
        if (eta.dish.isNotBlank()) lines.add("菜品：${eta.dish}")
        cardDetails?.text = lines.joinToString("\n")
        card?.visibility = if (expanded) View.VISIBLE else View.GONE
    }

    @SuppressLint("ClickableViewAccessibility")
    fun show(eta: DeliveryEta) {
        main.post {
            current = eta
            if (root == null) {
                val shell = LinearLayout(service).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER_HORIZONTAL
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                        setAccessibilityDataSensitive(View.ACCESSIBILITY_DATA_SENSITIVE_YES)
                    }
                }
                // 收起态：深色 A/B 双区药丸
                val pill = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                    background = roundBg("#F40B0D0F", 22)
                    setPadding(px(1), px(1), px(1), px(1))
                }
                val a = LinearLayout(service).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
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
                val tb = text("", 11, "#FFBCC4C9").apply {
                    setPadding(px(8), px(4), px(9), px(4))
                    background = roundBg("#FF1B1F23", 22, rightOnly = true)
                    maxWidth = px(56)
                    maxLines = 1
                    ellipsize = android.text.TextUtils.TruncateAt.END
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
                shell.addView(cardView)

                attachGesture(pill)
                attachGesture(cardView)
                if (!attach(shell)) {
                    detach()
                    current = null
                    return@post
                }
                root = shell
                pillA = ta
                pillB = tb
                dot = d
                card = cardView
                cardTitle = t1
                cardSub = t2
                progressFill = fill
                cardDetails = details
                avatar = av
            }
            render(eta)
            scheduleTick()
        }
    }

    /** 轻点展开/收起；横向轻滑超过阈值即主动关闭，滑动时给跟随位移与淡出反馈。 */
    @SuppressLint("ClickableViewAccessibility")
    private fun attachGesture(v: View) {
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
                        view.translationX = dx * 0.55f
                        view.alpha = (1f - abs(dx) / px(150).toFloat()).coerceIn(0.3f, 1f)
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    val dy = ev.y - downY
                    val dismiss = dragging && abs(dx) >= threshold
                    view.translationX = 0f
                    view.alpha = 1f
                    if (dismiss) {
                        dismissCurrent()
                    } else if (!dragging && abs(dx) < startSlop && abs(dy) < px(10).toFloat()) {
                        expanded = !expanded
                        current?.let { render(it) }
                    }
                    true
                }
                MotionEvent.ACTION_CANCEL -> {
                    view.translationX = 0f
                    view.alpha = 1f
                    true
                }
                else -> true
            }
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
                if (!AutoBookDeliveryEta.isVisible(eta, now) || !AutoBookStore.etaIslandEnabled(service)) {
                    AutoBookStore.clearEta(service)
                    hide()
                    return
                }
                render(eta)
                main.postDelayed(this, 20_000L)
            }
        }.also { main.postDelayed(it, 20_000L) }
    }

    fun hide() = main.post { detach(); current = null }
}
