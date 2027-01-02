package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.widget.Toast
import java.util.Locale
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.SynchronousQueue
import java.util.concurrent.ThreadFactory
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.abs
import com.example.butler.data.AssetStore
import com.example.butler.health.HealthHooks
import com.example.butler.health.HealthStore
import java.util.concurrent.ConcurrentHashMap

/**
 * 只读屏无障碍服务：不调用 performAction / performGlobalAction，不模拟点击、不代用户操作支付。
 *
 * 关键防误读：AccessibilityEvent 是异步队列，rootInActiveWindow 是「此刻」的活跃窗口，
 * 二者可能不同。必须先做 [AutoBookWindowGate] 包名 + windowId 双校验，确认读到的就是
 * 事件所属目标窗口，才允许解析与写诊断，避免把衡序自身页面 / 桌面弹窗当作目标 App。
 */
class AutoBookService : AccessibilityService() {

    private data class RateState(
        var lastCollectMs: Long = 0L,
        var lastAcceptMs: Long = 0L,
        var lastSignature: String = "",
        var bucketStartMs: Long = 0L,
        var count: Int = 0
    )

    private data class WindowProbe(
        val pkg: String,
        val windowId: Int,
        val attempt: Int,
        val minConfidence: Int,
        val source: AccessibilityNodeInfo? = null,
        val createdAt: Long = System.currentTimeMillis()
    )

    /** 一次树遍历同时产出文本行与图片节点矩形，避免重复 IPC 与 OCR 误读图片内嵌文字。 */
    private data class RootCapture(
        val root: AccessibilityNodeInfo?,
        val lines: List<CaptureLine>,
        val imageRects: List<AutoBookOcrPost.Rect>
    )

    private val rates = ConcurrentHashMap<String, RateState>()
    private val skippedLimiter = ConcurrentHashMap<String, Long>()
    private val traceLimiter = ConcurrentHashMap<String, Long>()
    private val hintLimiter = ConcurrentHashMap<String, Long>()
    private val toastHandler = Handler(Looper.getMainLooper())
    private val captureHandler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor { r ->
        Thread(r, "butler-autobook").apply { priority = Thread.MIN_PRIORITY }
    }
    // 无障碍 IPC（rootInActiveWindow / windows / 节点树）单独放在有界线程池，绝不在主线程或解析 worker 上执行。
    private val ipcPool = ThreadPoolExecutor(
        0, 4, 30L, TimeUnit.SECONDS, SynchronousQueue(),
        ThreadFactory { r -> Thread(r, "butler-a11y").apply { isDaemon = true; priority = Thread.MIN_PRIORITY } }
    )
    // 看门狗只负责等待 IPC future 超时，不执行 IPC；并行等待避免单个 1.5s 超时堵住后续事件。
    private val guard = Executors.newFixedThreadPool(4) { r ->
        Thread(r, "butler-guard").apply { isDaemon = true; priority = Thread.MIN_PRIORITY }
    }
    private var overlay: AutoBookOverlay? = null
    private var etaIsland: AutoBookEtaIsland? = null
    // 正式灵动岛右侧「识别明细」的独立手动通路：用户点击才读当前屏；代次阻止离页/换单后的迟到OCR回写展示。
    @Volatile private var islandMealBusy = false
    @Volatile private var islandMealGeneration = 0L
    @Volatile private var islandMealActiveKey = ""
    private val islandMealLock = Any()
    // 测试模式独立悬浮胶囊：默认关，只展示当前帧纯解析结果，绝不写账本/营养/既有明细。
    private var mealTestIsland: AutoBookMealTestIsland? = null
    private var mealTestOverlayPkg: String? = null
    @Volatile private var mealTestBusy = false
    @Volatile private var mealTestGeneration = 0L
    // 双击主动关闭/终态后，同单墓碑含稳定键+店菜+ETA指纹，跨Store清缓存仍抑制旧帧；明确换店换菜的新单解除。
    private val dismissedFollow = AutoBookDeliveryEta.FollowGuard()
    // 手关时递增；已在worker里完成解析、稍后才post到主线程的旧show必须凭代次被拒绝，不能穿过关闭后的岛重新attach。
    @Volatile private var etaFollowGeneration = 0L
    private val etaOfferLock = Any()
    @Volatile private var pendingKey: String = ""
    @Volatile private var pendingTs: Long = 0L
    // 微信支付结果页缺扣款账户时，短时在内存里等会话列表的银行服务号提醒补证据；绝不落盘、绝不猜账户。
    private data class PendingWechat(val amount: Double, val lines: List<String>, val atMs: Long)
    @Volatile private var pendingWechat: PendingWechat? = null
    @Volatile private var pollActive = false
    private var lastPollPkg = ""
    private var lastPollWindowId = -1
    private var lastPollAt = 0L
    // 支付结果态近实时加速窗：仅在白名单支付页且尚未落账时启用，落账/离页/120s 即停。
    @Volatile private var fastPayPkg = ""
    @Volatile private var fastPayUntilMs = 0L
    @Volatile private var fastPaySpentPkg = ""
    // 仅本次进程内：记录OCR页已处理的具体交易身份（不是整包），仅同交易复读才抑制；新单/完整树结果始终放行。
    @Volatile private var ocrPageHold: AutoBookRules.OcrPageHold? = null
    // 仅本次进程内：京东完整支付结果页的稳定会话凭据。窗口切走/回旧页不丢；只有观察到新的收银台/确认支付阶段才清。
    private val ocrReceiptHolds = HashMap<String, Long>()

    private fun forgetOcrReceiptsOnFreshCheckout(pkg: String, lines: List<String>) {
        if (!AutoBookRules.isFreshCheckoutObservation(lines)) return
        // 明确新收银台/提交订单/确认支付旅程：只解除同包的旧外卖墓碑/结果页凭据；别App支付不能清本包，防跨业务旧帧重弹或重记。
        dismissedFollow.onFreshJourney(pkg)
        synchronized(ocrReceiptHolds) {
            val prefix = "$pkg|"
            val had = ocrReceiptHolds.keys.any { it.startsWith(prefix) }
            if (had) {
                ocrReceiptHolds.keys.removeAll { it.startsWith(prefix) }
                trace("新支付旅程", "$pkg 清本包上一笔结果页重访凭据")
            }
        }
    }

    private fun isReplayingOcrReceipt(txn: AutoTxn, now: Long): Boolean {
        val key = AutoBookRules.stablePaymentReceiptKey(txn) ?: return false
        synchronized(ocrReceiptHolds) {
            val at = ocrReceiptHolds[key] ?: return false
            return now - at in 0..AutoBookRules.OCR_RECEIPT_REPLAY_MS
        }
    }

    /** 树/OCR共用的完整结果页重访闸：命中只诊断不提交，返回true调用方必须结束本帧。 */
    private fun blockReceiptReplay(txn: AutoTxn): Boolean {
        if (!isReplayingOcrReceipt(txn, System.currentTimeMillis())) return false
        trace("同一支付结果页重访", "${txn.packageName} 凭据仍有效，不重复提交")
        return true
    }

    private fun hint(msg: String) {
        if (!AutoBookStore.toastEnabled(this)) return
        val now = System.currentTimeMillis()
        synchronized(hintLimiter) {
            if (now - (hintLimiter[msg] ?: 0L) < 8_000L) return
            hintLimiter[msg] = now
            if (hintLimiter.size > 60) hintLimiter.clear()
        }
        toastHandler.post { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() }
    }

    /** 服务运行轨迹（同阶段 20 秒内只写一次，避免高频事件刷屏；不含金额与账户文本）。 */
    private fun trace(stage: String, detail: String = "") {
        val key = "$stage|$detail"
        val now = System.currentTimeMillis()
        synchronized(traceLimiter) {
            val last = traceLimiter[key] ?: 0L
            if (now - last < 20_000L) return
            traceLimiter[key] = now
            if (traceLimiter.size > 100) traceLimiter.clear()
        }
        AutoBookStore.recordTrace(this, stage, detail)
    }

    private fun money(v: Double): String =
        String.format(Locale.CHINA, "%.2f", abs(v))

    private fun deltaText(txn: AutoTxn): String =
        txn.deltas.joinToString("，") { d ->
            "${d.account} ${if (d.delta >= 0) "+" else "-"}${money(d.delta)}"
        }

    companion object {
        private const val MAX_NODES = 1200
        private const val MAX_DEPTH = 64
        private const val COLLECT_GAP_MS = 80L
        private const val ACCEPT_GAP_MS = 150L
        private const val MAX_PER_MINUTE = 12
        private const val SKIP_GAP_MS = 45_000L
        private const val WINDOW_RETRY_MS = 60L
        private const val WINDOW_MAX_ATTEMPTS = 16
        private const val POLL_INTERVAL_MS = 800L
        private const val POLL_RECHECK_MS = 1_200L
        // 加速子循环只增量调度，不修改上面既有轮询常量；支付会话内结果态可见后 ≤120ms 捕获。
        private const val FAST_PAY_POLL_MS = 120L
        // 一次固定支付会话预算从首次观察到明确收银台交互起算、绝不续期；覆盖 H5 收银台/密码/结果页耗时，落账或离页立即停。
        internal const val FAST_PAY_WINDOW_MS = 180_000L
        // 正式手动识别独立看门狗：覆盖截图/OCR静默或异常迟到，超时只轻失败并杀代次，绝不卡死按钮。
        private const val ISLAND_MEAL_WATCHDOG_MS = 8_000L
        // 只认收银台正在输入/选择扣款的明确交互信号；结果态、待付款/历史订单、钱包付款码和普通商品页均不启动。
        // 快路只是性能优化，宁可少启动也不能因『待支付/实付金额/支付方式』出现在列表或详情而消耗真实支付预算。
        private val PAY_CONTEXT_TOKENS = listOf(
            "收银台", "确认支付", "确认付款", "输入支付密码", "请输入支付密码", "验证支付密码", "选择支付方式"
        )
        // 结果页/回执可显示支付渠道和营销（如“指纹支付”“免密支付”）；出现明确已结算语义时整帧否决，不重开快速路。
        private val PAY_RESULT_VETO_TOKENS = listOf(
            "支付成功", "付款成功", "交易成功", "支付完成", "已支付", "订单已支付", "支付凭证", "账单详情"
        )

        fun isPaymentContext(lines: List<String>): Boolean {
            if (lines.any { line -> AutoBookRules.isPaymentResultHeading(line) || PAY_RESULT_VETO_TOKENS.any { line.contains(it, true) } }) return false
            return lines.any { line -> PAY_CONTEXT_TOKENS.any { token -> line.contains(token, true) } }
        }

        /** 纯决策供行为测试：仅明确收银台交互且本轮预算未耗尽、未在加速窗内才允许 arm，绝不续期。 */
        fun shouldArmFastPay(
            pkg: String, lines: List<String>, now: Long,
            fastUntilMs: Long, currentPkg: String, spentPkg: String
        ): Boolean {
            if (!AutoBookOcr.isSupported(pkg)) return false
            if (now < fastUntilMs && currentPkg == pkg) return false
            if (spentPkg == pkg) return false
            return isPaymentContext(lines)
        }
        private const val WECHAT_PENDING_MS = 180_000L
        private const val DISMISS_FOLLOW_HOLD_MS = 5 * 60_000L
        private const val TERMINAL_FOLLOW_HOLD_MS = 60_000L
        private const val IPC_TIMEOUT_MS = 1_500L
        private const val STALE_CAPTURE_MS = 10_000L
        private const val FOREGROUND_FALLBACK_MS = 1_500L
        private val fastTickInFlight = AtomicBoolean(false)
        private val fastPayLock = Any()
        const val COMPONENT = "com.example.butler/.autobook.AutoBookService"
        /** 手势投送模块只读桥接：不参与无障碍事件流，仅提供系统截图入口与前台包名。 */
        @Volatile var activeScreenshotService: AutoBookService? = null
        @Volatile var foregroundPackage: String? = null
        @Volatile var foregroundPackageAt: Long = 0L
        /** 设置页「识别菜品明细」唯一入口：仅已连接且启用的服务可接受一次性请求；不读后台 App。 */
        fun armManualMealDetail(now: Long = System.currentTimeMillis()): Boolean {
            val svc = activeScreenshotService ?: return false
            if (!isEnabled(svc)) return false
            AutoBookMealCapture.arm(now)
            return true
        }
        /** 设置页测试开关即时生效；真正显示仍由服务核对当前前台是否为支持的外卖订单页。 */
        fun refreshMealTestOverlay() { activeScreenshotService?.syncMealTestOverlay() }
        /** 订单/预计时间确定同一单；自动读屏的店名噪声不再影响滑动关闭的抑制键与正式识别展示键。 */
        private fun etaKey(eta: DeliveryEta): String = eta.orderKey.ifBlank { "${eta.pkg}|${eta.etaAtMs}" }

        fun isEnabled(ctx: android.content.Context): Boolean {
            // 覆盖安装/ROM 强停可能只清空全局开关或只摘除组件列表，两者必须同时校验。
            val on = try {
                android.provider.Settings.Secure.getInt(
                    ctx.contentResolver, android.provider.Settings.Secure.ACCESSIBILITY_ENABLED, 0
                ) == 1
            } catch (_: Exception) { false }
            if (!on) return false
            val raw = try {
                android.provider.Settings.Secure.getString(
                    ctx.contentResolver, android.provider.Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES
                ).orEmpty()
            } catch (_: Exception) { "" }
            return raw.split(':').any { it.equals(COMPONENT, true) || it.contains("AutoBookService", true) }
        }
    }

    override fun onServiceConnected() {
        super.onServiceConnected()
        activeScreenshotService = this
        AutoBookStore.setServiceConnected(this, true)
        overlay = AutoBookOverlay(this)
        etaIsland = AutoBookEtaIsland(
            this,
            onRecognize = { requestIslandMealRecognition() },
            onDismiss = { dismissed ->
                synchronized(etaOfferLock) {
                    etaFollowGeneration++
                    invalidateIslandMealRecognition()
                    dismissedFollow.suppress(dismissed, System.currentTimeMillis(), DISMISS_FOLLOW_HOLD_MS)
                    AutoBookStore.clearEta(this)
                }
            }
        )
        // 服务重启/开机后恢复仍在有效期内的送达胶囊，不依赖美团前台。
        val savedEta = AutoBookStore.loadEta(this)
        if (savedEta != null) {
            val usable = !AutoBookDeliveryEta.isPollutedEta(savedEta) && AutoBookDeliveryEta.isTracking(savedEta)
            if (!usable || !AutoBookStore.etaIslandEnabled(this) || AutoBookStore.mealTestMode(this)) {
                AutoBookStore.clearEta(this)
            } else if (AutoBookDeliveryEta.isVisible(savedEta)) {
                etaIsland?.show(savedEta)
            }
            // 复审P2-1：到点+10分钟已不可见但仍在2小时同单跟踪窗的记录保留不展示，等服务重连后前台的ETA修正/终态。
        }
        trace("服务已连接", "overlay=${AutoBookStore.overlayEnabled(this)}")
        startForegroundProbe()
    }

    override fun onDestroy() {
        activeScreenshotService = null
        foregroundPackage = null
        foregroundPackageAt = 0L
        synchronized(etaOfferLock) { etaFollowGeneration++ }
        ocrPageHold = null
        synchronized(ocrReceiptHolds) { ocrReceiptHolds.clear() }
        pollActive = false
        invalidateIslandMealRecognition()
        captureHandler.removeCallbacksAndMessages(null)
        overlay?.dismiss()
        overlay = null
        etaIsland?.hide()
        etaIsland = null
        mealTestGeneration++
        mealTestIsland?.hide()
        mealTestIsland = null
        mealTestOverlayPkg = null
        mealTestBusy = false
        AutoBookStore.setServiceConnected(this, false)
        AutoBookMealCapture.clear()
        worker.shutdownNow()
        guard.shutdownNow()
        ipcPool.shutdownNow()
        super.onDestroy()
    }

    override fun onInterrupt() {
        overlay?.dismiss()
        invalidateIslandMealRecognition()
        etaIsland?.cancelRecognition()
        mealTestGeneration++
        mealTestIsland?.hide()
        mealTestOverlayPkg = null
        mealTestBusy = false
        AutoBookStore.setServiceConnected(this, false)
        AutoBookMealCapture.clear()
    }

    /**
     * HyperOS 上部分目标 App（如中国银行 H5、东方财富）的窗口事件会被系统漏派发，
     * 即使 A11yWindow 已可见且节点树完整，服务也收不到 TYPE_WINDOW_STATE_CHANGED。
     * 后台轻量轮询焦点窗口：仅包名/窗口 ID 变化或 4 秒后复查，命中白名单才采集，
     * 与事件通道共用节流与去重，不增加落账风险。轮询同样走 IPC 看门狗线程，不阻塞主线程。
     */
    private val pollTick = object : Runnable {
        override fun run() {
            if (!pollActive) return
            runIpcGuarded(IPC_TIMEOUT_MS, task = { probeForeground() }, onFailure = { })
            try { captureHandler.postDelayed(this, POLL_INTERVAL_MS) } catch (_: Exception) { }
        }
    }

    private fun startForegroundProbe() {
        if (pollActive) return
        pollActive = true
        try { captureHandler.postDelayed(pollTick, POLL_INTERVAL_MS) } catch (_: Exception) { }
    }

    private fun isFastPay(pkg: String, now: Long = System.currentTimeMillis()): Boolean = synchronized(fastPayLock) {
        fastPayUntilMs > now && fastPayPkg == pkg
    }

    /** 仅明确收银台交互首次进入时开启固定180s加速，绝不续期；仍走树优先 + 规则 + 去重链路。 */
    private fun armFastPay(pkg: String, lines: List<String>) {
        val now = System.currentTimeMillis()
        val armed = synchronized(fastPayLock) {
            if (!shouldArmFastPay(pkg, lines, now, fastPayUntilMs, fastPayPkg, fastPaySpentPkg)) return@synchronized false
            fastPayPkg = pkg
            fastPayUntilMs = now + FAST_PAY_WINDOW_MS
            fastPaySpentPkg = pkg
            true
        }
        if (!armed) return
        trace("支付态加速开始", pkg)
        captureHandler.removeCallbacks(fastPayTick)
        try { captureHandler.postDelayed(fastPayTick, FAST_PAY_POLL_MS) } catch (_: Exception) { }
    }

    /** 真正离页才释放上一轮标记；H5切换瞬间读到空白/衡序自身包名不得误清。 */
    private fun clearFastPaySpentIfLeft(pkg: String) {
        if (pkg.isBlank() || pkg == packageName) return
        synchronized(fastPayLock) {
            if (fastPaySpentPkg.isNotBlank() && fastPaySpentPkg != pkg) fastPaySpentPkg = ""
        }
    }

    private fun disarmFastPay(reason: String) {
        val changed = synchronized(fastPayLock) {
            if (reason == "已落账") {
                // 结算可能发生在预算已超时/普通慢路落账之后：不能因 until==0 早退，否则同包下一单永久失去快速路。
                val had = fastPayUntilMs != 0L || fastPaySpentPkg.isNotBlank()
                fastPayUntilMs = 0L
                fastPayPkg = ""
                fastPaySpentPkg = ""
                had
            } else {
                if (fastPayUntilMs == 0L) return@synchronized false
                fastPayUntilMs = 0L
                fastPayPkg = ""
                // 超时/离页保留本轮 spent 标记：仍停在同一收银台时普通轮询不能重启；真正落账或换到别包才释放。
                true
            }
        }
        if (!changed) return
        captureHandler.removeCallbacks(fastPayTick)
        trace("支付态加速结束", reason)
    }

    private val fastPayTick = object : Runnable {
        override fun run() {
            if (!pollActive || !isFastPay(fastPayPkg)) {
                disarmFastPay("超时或离页")
                return
            }
            // IPC超过120ms时不叠发第二个探针；释放后下个节拍自然恢复，过期probe仍由原门禁丢弃。
            if (fastTickInFlight.compareAndSet(false, true)) {
                runIpcGuarded(IPC_TIMEOUT_MS, task = { probeForeground() }, onFailure = { }, onDone = { fastTickInFlight.set(false) })
            }
            if (isFastPay(fastPayPkg)) {
                try { captureHandler.postDelayed(this, FAST_PAY_POLL_MS) } catch (_: Exception) { }
            }
        }
    }

    /**
     * 所有可能阻塞的无障碍 IPC（rootInActiveWindow / windows / 节点树遍历）都放到有界 IPC 线程池，
     * 由看门狗线程等待最多 [timeoutMs]：HyperOS 上切页瞬间顶层节点查询实测可阻塞 151 秒，
     * 若发生在主线程会卡死 Looper、整个服务后续事件全部失声；超时直接取消并走重试/轮询兜底。
     */
    private fun runIpcGuarded(timeoutMs: Long, task: () -> Unit, onFailure: () -> Unit, onDone: () -> Unit = {}) {
        try {
            guard.execute {
                try {
                    val fut = try {
                        ipcPool.submit(Callable { task() })
                    } catch (_: Exception) {
                        onFailure(); return@execute
                    }
                    try {
                        fut.get(timeoutMs, TimeUnit.MILLISECONDS)
                    } catch (_: TimeoutException) {
                        fut.cancel(true)
                        onFailure()
                    } catch (_: Exception) {
                        onFailure()
                    }
                } finally {
                    try { onDone() } catch (_: Exception) { }
                }
            }
        } catch (_: Exception) { try { onDone() } catch (_: Exception) { } }
    }

    private fun scheduleVerify(probe: WindowProbe, delayMs: Long) {
        if (System.currentTimeMillis() - probe.createdAt > STALE_CAPTURE_MS) return
        captureHandler.postDelayed({
            runIpcGuarded(IPC_TIMEOUT_MS, task = { verifyAndCapture(probe) }, onFailure = {
                if (System.currentTimeMillis() - probe.createdAt <= STALE_CAPTURE_MS &&
                    probe.attempt + 1 < WINDOW_MAX_ATTEMPTS) {
                    if (probe.attempt == 0) trace("窗口校验超时", "${probe.pkg} ev=${probe.windowId}")
                    scheduleVerify(probe.copy(attempt = probe.attempt + 1), WINDOW_RETRY_MS)
                }
            })
        }, delayMs)
    }

    private fun probeForeground() {
        // Android 的 AccessibilityInteractionClient 节点缓存仅由事件失效；H5 WebView 会抑制
        // TYPE_WINDOW_CONTENT_CHANGED，导致 getWindows()/getRootInActiveWindow() 返回陈旧树。
        // API 33+ 每次新鲜读取前清缓存，绕开 WebView 事件节流（与 active 事件通道互补）。
        if (Build.VERSION.SDK_INT >= 33) clearCache()
        val enabled = AutoBookStore.isEnabled(this)
        val cfg = AutoBookStore.config(this)
        val ws = try { windows } catch (_: Exception) { null }.orEmpty()
        val focused = ws.firstOrNull { w ->
            try { w.isFocused && w.type == AccessibilityWindowInfo.TYPE_APPLICATION } catch (_: Exception) { false }
        }
        var root = try { focused?.root } catch (_: Exception) { null }
            ?: try { rootInActiveWindow } catch (_: Exception) { null }
        var pkg = try { root?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        // H5 收银台窗口添加超时期间焦点可能仍指向旧页/空：用无障碍事件已更新的前台包名
        // 在 windows 列表找同包窗口兜底，仍只读无障碍树，不绕过窗口门与规则安全门槛。
        if (pkg.isBlank() || pkg == packageName || pkg !in cfg.packages) {
            val fg = foregroundPackage
            if (!fg.isNullOrBlank() && fg in cfg.packages) {
                val alt = ws.firstOrNull { w ->
                    try {
                        val r = w.root
                        w.type == AccessibilityWindowInfo.TYPE_APPLICATION &&
                            AutoBookWindowGate.sameApp(fg, r?.packageName?.toString().orEmpty())
                    } catch (_: Exception) { false }
                }?.let { try { it.root } catch (_: Exception) { null } }
                if (alt != null) {
                    root = alt
                    pkg = fg
                }
            }
        }
        if (pkg.isBlank() || pkg == packageName || !enabled || pkg !in cfg.packages) {
            if (islandMealBusy) cancelIslandMealRecognitionForPageChange()
            syncMealTestOverlay(pkg)
            // 空包/衡序自身可能是H5切窗瞬间的陈旧读取，不等于离开支付App；只有读到真实别的包才结算。
            if (pkg.isNotBlank() && pkg != packageName) {
                if (!enabled || !isFastPay(pkg)) disarmFastPay("前台已离开加速页")
                clearFastPaySpentIfLeft(pkg)
            }
            lastPollPkg = pkg
            lastPollWindowId = -1
            return
        }
        // 白名单内从美团直接切微信等合法App也属于真实离页：立即停本包快速探针并释放，不能等180s预算耗尽。
        if (pkg != fastPayPkg) {
            disarmFastPay("前台已离开加速页")
            clearFastPaySpentIfLeft(pkg)
        }
        val wid = try { root?.windowId ?: -1 } catch (_: Exception) { -1 }
        // 同一小程序/外卖包内换 Activity/返回首页时窗口ID变化；在途手动识别必须作废，不能只比包名。
        if (islandMealBusy && lastPollWindowId != -1 && wid != lastPollWindowId) cancelIslandMealRecognitionForPageChange()
        val now = System.currentTimeMillis()
        val changed = pkg != lastPollPkg || wid != lastPollWindowId
        if (!changed && !isFastPay(pkg, now) && now - lastPollAt < POLL_RECHECK_MS) return
        lastPollPkg = pkg
        lastPollWindowId = wid
        lastPollAt = now
        syncMealTestOverlay(pkg)
        trace("前台轮询", "$pkg w=$wid changed=$changed")
        val probe = WindowProbe(pkg, wid, 0, cfg.minConfidence, root)
        handleCapture(pickRicherRoot(pkg, root, root), probe, pkg)
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null) return
        val type = event.eventType
        if (type != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED &&
            type != AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED &&
            type != AccessibilityEvent.TYPE_WINDOWS_CHANGED) return
        val pkg = event.packageName?.toString().orEmpty()
        // 健康只读复用本服务，仅处理小米运动健康包；先隔离返回，后续支付/外卖逻辑和状态不受该包影响。
        if (com.example.butler.health.MiHealthReadBridge.handle(this, event)) return
        // 只读前台包名桥接：仅窗口状态切换且非噪声包才更新，避免 SystemUI/输入法事件覆盖真实前台
        if (type == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED && pkg.isNotBlank() &&
            pkg != packageName && !AutoBookWindowGate.isNoisePackage(pkg)) {
            foregroundPackage = pkg
            foregroundPackageAt = SystemClock.elapsedRealtime()
            // 新窗口/回桌面/切App都是新页面会话：清OCR驻留锁，避免锁到随后直接打开的同包新单；纯动态文字刷新不产生该事件。
            ocrPageHold = null
            // 返回同包首页/列表或切到其他 App 都是新窗口状态：立即杀在途正式代次，迟到OCR不可写回。
            if (islandMealBusy) cancelIslandMealRecognitionForPageChange()
        }
        syncMealTestOverlay()
        val enabled = AutoBookStore.isEnabled(this)
        val cfg = AutoBookStore.config(this)
        // 入口留轨迹：即使总开关关 / 不在白名单 / 噪声包，也能一眼看出系统是否真的派发了事件。
        trace("事件", "$pkg type=$type on=$enabled wl=${pkg in cfg.packages}")
        if (!enabled) return
        if (pkg.isBlank() || pkg == packageName || AutoBookWindowGate.isNoisePackage(pkg)) return
        if (pkg !in cfg.packages) return
        trace("白名单命中", "$pkg w=${event.windowId}")
        if (!coarseAllow(pkg)) return

        val source = try { event.source } catch (_: Exception) { null }
        // HyperOS 上 rootInActiveWindow 可能一直指向衡序自身窗口；事件自带的 source 才是目标窗口。
        // 关键：主线程只做白名单与节流，绝不在主线程校验/遍历任何节点（IPC 会阻塞，见 runIpcGuarded）。
        // 统一延迟后交给看门狗保护的 IPC 线程：包名不符时 verifyAndCapture 会自动回退 source / windows 列表。
        val probe = WindowProbe(pkg, event.windowId, 0, cfg.minConfidence, source)
        // 不再用自增 token 作废旧校验链：窗口内容持续变化时，作废机制会让重试永远走不完。
        scheduleVerify(probe, WINDOW_RETRY_MS)
    }

    /**
     * 延迟重读 + 包名/windowId 双校验；root 不是目标 App 时回退事件 source。
     * 重试耗尽后只要根节点包名仍等于事件包名，说明读到的就是目标 App
     * （HyperOS/MIUI 上 windowId 映射常不同），放行并留轨迹；包名不同才拒读，绝不误读别的应用。
     */
    private fun verifyAndCapture(probe: WindowProbe) {
        val root = try { rootInActiveWindow } catch (_: Exception) { null }
        val rootPkg = try { root?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        val rootWindowId = try { root?.windowId ?: -1 } catch (_: Exception) { -1 }
        if (!AutoBookWindowGate.matches(probe.pkg, probe.windowId, rootPkg, rootWindowId)) {
            val src = try { probe.source } catch (_: Exception) { null }
            val srcPkg = try { src?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
            if (AutoBookWindowGate.sameApp(probe.pkg, srcPkg)) {
                trace("改用事件源窗口", "${probe.pkg} root=$rootPkg src=$srcPkg")
                // rootPkg 必须是当前全局前台包（可能为桌面），不能传 probe.pkg，否则桌面会被当成目标 App。
                handleCapture(pickRicherRoot(probe.pkg, src), probe, rootPkg)
                return
            }
            // HyperOS 窗口切换瞬间 rootInActiveWindow 会短暂停在衡序自身，目标窗口要数百毫秒
            // 才进入系统 windows 列表。每次重试都按严格包名主动找目标窗口，命中即采集。
            val richer = pickRicherRoot(probe.pkg, null)
            if (richer.lines.isNotEmpty()) {
                trace("窗口列表兜底", "${probe.pkg} ev=${probe.windowId} root=$rootPkg attempt=${probe.attempt}")
                handleCapture(richer, probe, probe.pkg)
                return
            }
            if (probe.attempt + 1 < WINDOW_MAX_ATTEMPTS) {
                scheduleVerify(probe.copy(attempt = probe.attempt + 1), WINDOW_RETRY_MS)
                return
            }
            if (AutoBookWindowGate.sameApp(probe.pkg, rootPkg)) {
                trace("窗口ID差异已放行", "${probe.pkg} ev=${probe.windowId} root=$rootWindowId")
            } else {
                trace("拒读非目标窗口", "ev=${probe.pkg}:${probe.windowId} root=$rootPkg:$rootWindowId")
                return
            }
        } else {
            trace("窗口校验通过", "${probe.pkg} w=$rootWindowId")
        }
        handleCapture(pickRicherRoot(probe.pkg, root, root), probe, rootPkg)
    }

    /** 事件 source 可能是局部控件（如底部 tab），沿 parent 上溯到同 App 窗口根，避免只读到 8 个噪声节点。 */
    private fun windowRoot(node: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        var cur = node
        val pkg = try { cur?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        for (i in 0 until 24) {
            val p = try { cur?.parent } catch (_: Exception) { null } ?: break
            val pp = try { p.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
            if (pkg.isNotBlank() && pp.isNotBlank() && !AutoBookWindowGate.sameApp(pkg, pp)) break
            cur = p
        }
        return cur
    }

    /**
     * HyperOS 下 rootInActiveWindow 可能指向桌面、event.source 又只是底部 tab（8 节点），
     * 整页内容在 windows 列表的另一窗口里。按包名筛选全部同 App 窗口，选文本最全的根。
     */
    private fun pickRicherRoot(
        pkg: String,
        source: AccessibilityNodeInfo?,
        active: AccessibilityNodeInfo? = null
    ): RootCapture {
        if (Build.VERSION.SDK_INT >= 33) clearCache()
        // 东方财富：交易日连续竞价期间总资产实时波动，必须在节点遍历之前直接返回，避免无谓 IPC。
        if (pkg == AutoBookMarketHours.EAST_MONEY_PKG && AutoBookMarketHours.isTradingHours()) {
            trace("交易时段暂停校准", "东方财富 09:30-11:30/13:00-15:00 仅在非交易时段抓取")
            return RootCapture(null, emptyList(), emptyList())
        }
        // 同 App 可能同时保留多个 Activity 窗口（如抖音支付壳包：旧支付结果页 + 新订单页）。
        // 当前焦点窗口才是用户正在看的页面；按「文本最多」选会被残留旧页盖住，导致订单页被误判为支付页。
        val focusedWin = try {
            windows?.firstOrNull { w ->
                try { w.isFocused && w.type == AccessibilityWindowInfo.TYPE_APPLICATION } catch (_: Exception) { false }
            }
        } catch (_: Exception) { null }
        val focusedRoot = try { focusedWin?.root } catch (_: Exception) { null }
        val fp = try { focusedRoot?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        if (focusedWin != null && AutoBookWindowGate.sameApp(pkg, fp)) {
            val (lines, images) = collectLines(focusedRoot)
            trace("焦点窗口优先", "$pkg lines=${lines.size}")
            // root 为空时不回退同 App 残留旧页：宁可让树<3行的 OCR 兜底，也不读旧窗口文本。
            return RootCapture(focusedRoot, lines, images)
        }
        val candidates = ArrayList<AccessibilityNodeInfo>(5)
        val ws = try { windows } catch (_: Exception) { null }
        if (!ws.isNullOrEmpty()) {
            for (w in ws) {
                val r = try { w.root } catch (_: Exception) { null } ?: continue
                val wp = try { r.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
                if (AutoBookWindowGate.sameApp(pkg, wp)) candidates.add(r)
            }
        }
        // 原始 event.source 保留为候选：它有时就是 H5 内容子树，比整页根更快命中金额。
        if (source != null) candidates.add(source)
        // rootInActiveWindow 已通过严格包名校验时也必须入候选：部分 App（如微信）不从 windows 列表暴露根。
        if (active != null) candidates.add(active)
        windowRoot(source)?.let { candidates.add(it) }
        // 一次遍历同时得到文本行与图片矩形，handleCapture 直接复用，杜绝二次全树 IPC。
        return candidates.map { it to collectLines(it) }.maxByOrNull { it.second.first.size }
            ?.let { RootCapture(it.first, it.second.first, it.second.second) }
            ?: run {
                val fallback = active ?: windowRoot(source)
                val (lines, images) = collectLines(fallback)
                RootCapture(fallback, lines, images)
            }
    }

    private fun foregroundPkg(): String? {
        val active = try { rootInActiveWindow?.packageName?.toString() } catch (_: Exception) { null }
        // 只有系统返回空/本应用自身才回退到最近可信窗口事件包；桌面/别的App绝不能被旧包名顶替。
        if (!active.isNullOrBlank() && active != packageName) return active
        val recent = foregroundPackage
        if (recent.isNullOrBlank() || recent == packageName || AutoBookWindowGate.isNoisePackage(recent)) return null
        val age = SystemClock.elapsedRealtime() - foregroundPackageAt
        if (age !in 0..FOREGROUND_FALLBACK_MS) return null
        // 陈旧包名不能给别App画面命名：还必须在系统窗口列表里有聚焦的同包应用窗。
        return if (try {
                windows.orEmpty().any { w ->
                    try {
                        w.isFocused && w.type == AccessibilityWindowInfo.TYPE_APPLICATION &&
                            AutoBookWindowGate.sameApp(recent, w.root?.packageName?.toString())
                    } catch (_: Exception) { false }
                }
            } catch (_: Exception) { false }) recent else null
    }

    private fun handleCapture(capture: RootCapture, probe: WindowProbe, rootPkg: String) {
        val root = capture.root
        // 桌面/系统 UI 不是任何目标 App：滞后事件切到桌面后绝不能继续解析或触发 OCR。
        if (AutoBookWindowGate.isNoisePackage(rootPkg)) {
            trace("桌面噪声窗口丢弃", "$rootPkg ev=${probe.pkg}")
            return
        }
        // 东方财富：交易日连续竞价期间总资产实时波动，会导致反复抓取/校准；只在非交易时段校准。
        // 放在节点遍历之前，交易时段直接返回，避免无谓的无障碍 IPC 与轨迹刷屏（trace 自带 20s 节流）。
        if (probe.pkg == AutoBookMarketHours.EAST_MONEY_PKG && AutoBookMarketHours.isTradingHours()) {
            trace("交易时段暂停校准", "东方财富 09:30-11:30/13:00-15:00 仅在非交易时段抓取")
            return
        }
        // 过期结果丢弃：看门狗超时后旧线程可能很晚才返回（真机实测被冻结/阻塞 151 秒），
        // 迟到落账会误导用户（人早已离开目标页），超过新鲜窗口一律丢弃，交给新事件/轮询重新抓。
        val age = System.currentTimeMillis() - probe.createdAt
        if (age > STALE_CAPTURE_MS) {
            trace("过期抓取丢弃", "${probe.pkg} age=$age")
            return
        }
        // 节点遍历在调用方的受看门狗保护 IPC 线程完成；解析/落账走串行 worker，主线程始终空闲可收事件。
        val captureLines = capture.lines
        val treeTexts = captureLines.map { it.text }
        val ocrAtEntry = AutoBookOcr.isSupported(probe.pkg) &&
            (captureLines.size < 3 || AutoBookOrderDetail.needsOcr(treeTexts))
        worker.execute {
            if (System.currentTimeMillis() - probe.createdAt > STALE_CAPTURE_MS) {
                trace("过期抓取丢弃", "${probe.pkg} parse")
                return@execute
            }
            // 自绘支付/外卖页（Taro 或小程序容器把文字画在 View 上）：无障碍树不足 3 行时并行走本机截图 OCR，
            // 按通用规则解析支付结果或店名/菜品/预计送达，不绑定具体商家、订单或金额。
            if (ocrAtEntry) requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, treeTexts)
            if (captureLines.isEmpty()) {
                val diag = try { " cls=${root?.className} kids=${root?.childCount}" } catch (_: Exception) { "" }
                trace("窗口无节点", "${probe.pkg} root=$rootPkg$diag")
                if (!AutoBookOcr.isSupported(probe.pkg)) {
                    recordSkippedOnce(probe.pkg, "未读到窗口节点（App 可能屏蔽无障碍或页面为空白）", "")
                }
                return@execute
            }
            val lines = treeTexts
            forgetOcrReceiptsOnFreshCheckout(probe.pkg, lines)
            // 只有同包且树仍呈支付结果表面才保驻留；此处绝不提前return，完整树解析出的新结果必须正常放行。
            ocrPageHold = AutoBookRules.retainedOcrHold(ocrPageHold, probe.pkg, lines)
            // 仅真实支付上下文首次进入时开启固定 20s 加速；普通聊天/商品/点餐不 arm，
            // 加速窗内不续期，真正落账由 commitNow 立即停止并释放预算。
            armFastPay(probe.pkg, lines)
            // 订单详情页顶部有效区诊断（不上传，仅本机轨迹）：用于通用阶段2回填取证。
            if (lines.any { it.contains("待发货") || it.contains("订单详情") || it.contains("查看订单") }) {
                trace("订单页树", lines.take(16).joinToString(" | ").take(120))
            }
            val signature = AutoBookRules.canonicalEvidenceOf(AutoBookRules.evidenceOf(lines)).hashCode().toString()
            // 防重复落账按「是否仍停在同一结果页」判定，不按金额/当日一刀切：
            // 同一支付页长时间停留，签名不变就不再重复解析；离开页面后清空记忆，
            // 一天点两次同金额外卖仍会各自真实记账。
            val lastCommittedSig = AutoBookStore.lastCommitSig(this)
            if (lastCommittedSig == signature) {
                trace("同页已记账", "$probe.pkg")
                return@execute
            }
            if (lastCommittedSig != null) AutoBookStore.setLastCommitSig(this, null)
            // 送达时间灵动岛 + 菜品回填：在节流之前观察，避免首次进入订单页被配额吞掉。
            observeDeliveryEta(probe.pkg, lines)
            observeOrderDetail(probe.pkg, lines)
            // 真机取证：手动进目标页时，加载期高频事件会耗尽 fineAllow 的 12次/分钟配额，
            // 等「账户总览」完整节点已读到却仍被节流吞掉（trace: 节流跳过 节点=31），用户永远等不到落账。
            // 命中六类快照锚点即已到目标页：绕过分钟配额与同签名 5s 节流，仅保留 150ms 硬间隔；
            // 重复落账由 AutoBookStore 的证据去重 + 时间窗去重兜底，不会重复记。
            val onTargetPage = AutoBookSnapshot.hasBalanceAnchor(captureLines, probe.pkg)
            if (!onTargetPage && !fineAllow(probe.pkg, signature)) {
                trace("节流跳过", "${probe.pkg} 节点=${captureLines.size}")
                return@execute
            }
            if (onTargetPage) {
                val now = System.currentTimeMillis()
                val st = rates.getOrPut(probe.pkg) { RateState() }
                synchronized(st) {
                    if (now - st.lastAcceptMs < ACCEPT_GAP_MS) return@execute
                    st.lastAcceptMs = now
                }
            }
            trace("开始解析", "${probe.pkg} 节点=${captureLines.size}")

            val items = AssetStore.load(this)
            // 第一重过滤：手动账户不进入规则候选，绝不产生 delta。
            val autoNames = AutoBookStore.autoAccountNames(
                items.map { AccountRef(it.name, it.amount, it.group) }, AutoBookStore.manualAccounts(this)
            )
            val refs = items.filter { it.name in autoNames }.map { AccountRef(it.name, it.amount, it.group) }
            val cfg = AutoBookStore.config(this)
            // 微信可见会话列表给原内存待补补账户：树完整也能读，不能只在树<3的OCR回调里处理。
            // 严格复用已支付同额+唯一银行提醒；没有可信待补就结束此帧，不把会话列表当支付结果。
            if (probe.pkg == "com.tencent.mm") {
                val wechatHint = AutoBookWechatHint.parse(lines)
                if (wechatHint.isChatList) {
                    val recovered = commitWithChatListHint(wechatHint, refs, cfg)
                    if (!recovered) trace("会话列表补证未完成", "微信待补缺失、超时或银行/金额不唯一")
                    return@execute
                }
            }
            try {
                val result = AutoBookRules.analyze(lines, probe.pkg, refs, cfg.minConfidence)
                // 与OCR同一唯一缺账户判定：完整树结果页若能读金额但缺扣款账户，也进入原180秒内存待补。
                var queuedWechatPending = false
                if (!result.ok && probe.pkg == "com.tencent.mm") {
                    AutoBookWechatHint.pendingAmountForMissingAccount(lines, probe.pkg, result)?.let { amt ->
                        pendingWechat = PendingWechat(amt, lines, System.currentTimeMillis())
                        queuedWechatPending = true
                        trace("待补付款账户", probe.pkg)
                    }
                }
                if (result.ok && result.txn != null) {
                    // 这一路已取得真实完整支付结果，旧的内存待补不得留到之后的会话列表再次补账。
                    if (probe.pkg == "com.tencent.mm") pendingWechat = null
                    // 完整树结果优先于OCR驻留，但必须与OCR共用完整京东结果页重访闸：先树已记账后回旧页，窗口变化不能再次提交。
                    if (blockReceiptReplay(result.txn)) return@execute
                    ocrPageHold = null
                    handleResolved(result.txn)
                    return@execute
                }
                // 六类高频金融页快照（资产 / 收益 / 全部待还），仅锚点命中且金额唯一，遮蔽/歧义一律拒绝。
                // 树先行解析失败但页面已出现独立支付结果标题、仅缺金额/账户：同帧允许一次受控离线OCR补读可见弹层。
                // 仅对原本不会走OCR的树路径补救；已请求过的绝不重复，付款前/负向页/非白名单包决策为否。
                val supplementalOcr = AutoBookRules.needsSupplementalOcr(
                    lines, probe.pkg, result.reason, ocrAtEntry, AutoBookOcr.isSupported(probe.pkg)
                )
                val snapRule = AutoBookSnapshot.ruleFor(probe.pkg)
                if (snapRule == null) {
                    // 非目标页静默：只留本机诊断，不弹「未落账」提示。
                    val evidence = lines.joinToString(" | ").take(240)
                    // 已进入内存待补不是最终失败：返回会话列表成功补全后不得仍在“未落账诊断”里留假失败。
                    if (!queuedWechatPending) recordSkippedOnce(probe.pkg, result.reason, evidence)
                    if (supplementalOcr) requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, lines)
                    return@execute
                }
                val snaps = AutoBookSnapshot.analyzeCapture(captureLines, probe.pkg, refs)
                val valid = snaps.mapNotNull { it.txn }
                if (valid.isEmpty()) {
                    val fail = snaps.firstOrNull()?.reason
                    if (fail == null && onTargetPage) {
                        // 目标页金额与衡序余额一致（delta=0）不会产生流水：静默留轨迹，别误记成未命中锚点。
                        trace("余额已对齐", "${probe.pkg} 目标页金额一致，无需校准")
                    } else {
                        // 未命中目标锚点 = 不是目标页，静默记录，不打扰用户。
                        val reason = fail ?: result.reason
                        val evidence = captureLines.joinToString(" | ") { it.text }.take(240)
                        recordSkippedOnce(probe.pkg, reason, evidence)
                    }
                    if (supplementalOcr) requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, lines)
                    return@execute
                }
                for (txn in valid) handleResolved(txn)
            } catch (e: Exception) {
                recordSkippedOnce(probe.pkg, "解析异常: ${e.message}", "")
            }
        }
    }

    /** 自绘页面无无障碍文本时的离线 OCR 兜底：通用规则落账 + 外卖订单信息，截图与文字均不落盘。 */
    private fun requestOcrFallback(
        pkg: String, windowId: Int, imageRects: List<AutoBookOcrPost.Rect> = emptyList(),
        treeLines: List<String> = emptyList()
    ) {
        val fg = foregroundPkg()
        if (fg != pkg) {
            trace("OCR前台不一致丢弃", "$pkg fg=$fg")
            return
        }
        // 微信图片发送/查看页的树可能只有一个发送进度；整屏OCR会把图片里的另一笔支付截图读成微信支付，必须在请求前拦住。
        if (pkg == "com.tencent.mm" && AutoBookWechatHint.isImageTransferSurface(treeLines)) {
            trace("OCR跳过", "$pkg 图片发送/查看非支付界面")
            return
        }
        trace("OCR请求", "$pkg w=$windowId")
        AutoBookOcr.request(this, pkg, windowId, excludeRects = imageRects, onResult = { lines ->
            // 发送进度可能瞬时消失；若原始OCR像素仍明确含图片发送预览/原图查看控件，整帧不进入支付/订单解析。
            // 必须先于自身UI剔除判断：剔除可能清掉叠在图片上的自身文案，但不可顺带删掉证明“这是图片查看器”的控件。
            if (pkg == "com.tencent.mm" && AutoBookWechatHint.isImageTransferSurface(treeLines, lines)) {
                trace("OCR跳过", "$pkg 图片内嵌文字非支付凭证")
                return@request
            }
            // OCR是全屏兜底时唯一可能读回本应用悬浮层的入口：支付/配送/订单明细共用剔除后的真实页面行。
            val pageLines = AutoBookOwnUiFilter.withoutOwnIslandUi(lines, etaIsland?.ownUiLines().orEmpty())
            if (pageLines.isEmpty()) return@request
            if (foregroundPkg() != pkg) {
                trace("OCR前台已切换丢弃", pkg)
                return@request
            }
            forgetOcrReceiptsOnFreshCheckout(pkg, pageLines)
            worker.execute {
                if (foregroundPkg() != pkg) {
                    trace("OCR前台已切换丢弃", pkg)
                    return@execute
                }
                trace("OCR文本", pageLines.joinToString(" | ").take(120))
                if (!commitOcrPayment(pageLines, pkg)) {
                    observeDeliveryEta(pkg, pageLines)
                    observeOrderDetail(pkg, pageLines)
                }
            }
        }, onError = { err ->
            trace("OCR未完成", "$pkg $err")
        }, isForeground = { foregroundPkg() == pkg }, fast = isFastPay(pkg))
    }

    /** OCR 读到的支付结果页走同一套规则与账户过滤，失败则静默交回外卖 ETA 观察。 */
    private fun commitOcrPayment(lines: List<String>, pkg: String): Boolean {
        // H5/Taro 收银台常只有 <3 行树，不能只在无障碍树文本上识别支付上下文。
        // OCR 一旦读到支付页同样进入同一固定预算加速；不绕过树优先、规则、唯一账户或去重。
        armFastPay(pkg, lines)
        val items = AssetStore.load(this)
        val autoNames = AutoBookStore.autoAccountNames(
            items.map { AccountRef(it.name, it.amount, it.group) }, AutoBookStore.manualAccounts(this)
        )
        val refs = items.filter { it.name in autoNames }.map { AccountRef(it.name, it.amount, it.group) }
        val cfg = AutoBookStore.config(this)
        val hint = if (pkg == "com.tencent.mm") AutoBookWechatHint.parse(lines) else AutoBookWechatHint.Hint(null, emptyList())
        return try {
            if (hint.isChatList) return commitWithChatListHint(hint, refs, cfg)
            val result = AutoBookRules.analyze(lines, pkg, refs, cfg.minConfidence)
            if (!result.ok && result.reason.startsWith("付款账户无法唯一匹配")) {
                AutoBookRules.extractedAmount(lines)?.let { amt ->
                    pendingWechat = PendingWechat(amt, lines, System.currentTimeMillis())
                    trace("待补付款账户", pkg)
                }
                return false
            }
            val txn = if (result.ok) result.txn else null
            if (txn == null) {
                // 非缺账户的可疑失败保留阶段原因（不含金额/OCR原文）；正常加载帧不刷未落账队列。
                if (result.reason != "非结果页（未命中场景信号）") trace("OCR未落账", "$pkg ${result.reason}".take(100))
                return false
            }
            // 驻留只拦同一笔OCR复读，不按整包/粗金额拦截：不同金额、账户或回执引用是真正新单，先解除旧驻留再正常提交。
            when (AutoBookRules.ocrHoldVerdict(ocrPageHold, pkg, txn)) {
                AutoBookRules.OcrHoldVerdict.SAME_PAGE_DUPLICATE -> {
                    trace("同页已记账", "$pkg OCR同一交易复读，不重复提交")
                    return true
                }
                AutoBookRules.OcrHoldVerdict.NEW_TRANSACTION -> ocrPageHold = null
                AutoBookRules.OcrHoldVerdict.NONE -> Unit
            }
            // 同一京东完整结果页切走/回看：促销尾部变化不等于新支付。只在本进程已观察到新收银台/确认支付页后才放行同额同渠道新支付。
            if (blockReceiptReplay(txn)) return true
            // 正式OCR支付一律登记驻留（含树为空的纯自绘/小程序页）：只按具体交易去重，不依赖树文本存在。
            handleResolved(txn, pkg)
            if (pkg == "com.tencent.mm") pendingWechat = null
            trace("OCR支付已解析", pkg)
            true
        } catch (e: Exception) {
            trace("OCR解析异常", "$pkg ${e.message}".take(100))
            false
        }
    }

    /** 会话列表的「已支付¥X + 银行交易成功提醒」与原支付页金额一致且账户唯一时，补账户后落账。 */
    private fun commitWithChatListHint(
        hint: AutoBookWechatHint.Hint, refs: List<AccountRef>, cfg: AutoBookConfig
    ): Boolean {
        val pending = pendingWechat ?: return false
        val now = System.currentTimeMillis()
        if (now - pending.atMs > WECHAT_PENDING_MS) {
            pendingWechat = null
            return false
        }
        val payAmount = hint.payAmount ?: return false
        if (abs(payAmount - pending.amount) > 0.005) return false
        val account = AutoBookWechatHint.resolveAccount(hint.banks, refs) ?: return false
        val result = AutoBookRules.analyze(pending.lines + "支付方式：$account", "com.tencent.mm", refs, cfg.minConfidence)
        val txn = if (result.ok) result.txn else null
        if (txn == null) {
            trace("跨屏账户补全失败", result.reason.take(60))
            return false
        }
        // 补全结果与OCR直付共用同一驻留/完整结果页回访闸：先完成过、返回会话列表再补，也不能跨过Store时间窗重复提交。
        when (AutoBookRules.ocrHoldVerdict(ocrPageHold, "com.tencent.mm", txn)) {
            AutoBookRules.OcrHoldVerdict.SAME_PAGE_DUPLICATE -> {
                pendingWechat = null
                trace("同页已记账", "微信补全命中已记账交易，不重复提交")
                return true
            }
            AutoBookRules.OcrHoldVerdict.NEW_TRANSACTION -> ocrPageHold = null
            AutoBookRules.OcrHoldVerdict.NONE -> Unit
        }
        if (blockReceiptReplay(txn)) {
            pendingWechat = null
            return true
        }
        pendingWechat = null
        handleResolved(txn, "com.tencent.mm")
        trace("OCR支付已解析", "com.tencent.mm+chatlist")
        return true
    }


    /** 测试模式独立胶囊只在当前确实位于支持的外卖订单页时显示；正式灵动岛暂让其位，数据不动。 */
    private fun syncMealTestOverlay(pkgOverride: String? = null) {
        val pkg = pkgOverride ?: foregroundPackage
        val testOn = AutoBookStore.mealTestMode(this) && isEnabled(this)
        val target = testOn && pkg != null && pkg != packageName && AutoBookDeliveryEta.supports(pkg)
        if (target) {
            val p = pkg!!
            if (mealTestOverlayPkg != p) {
                mealTestGeneration++
                invalidateIslandMealRecognition()
                val island = mealTestIsland ?: AutoBookMealTestIsland(this) { requestMealTestCapture() }.also { mealTestIsland = it }
                etaIsland?.hide()
                island.show(p)
                mealTestOverlayPkg = p
                mealTestBusy = false
            }
        } else if (mealTestOverlayPkg != null) {
            mealTestGeneration++
            mealTestIsland?.hide()
            mealTestOverlayPkg = null
            mealTestBusy = false
        }
    }

    /** 用户点击测试胶囊：对当前外卖页做一次只读解析并展示，绝不进入commit/回填/营养钩子。 */
    private fun requestMealTestCapture() {
        if (!AutoBookStore.mealTestMode(this) || !isEnabled(this)) {
            finishMealTest("测试模式已关闭或无障碍未连接")
            return
        }
        val pkg = foregroundPackage
        if (pkg.isNullOrBlank() || pkg == packageName || !AutoBookDeliveryEta.supports(pkg)) {
            finishMealTest("请切到美团/京东外卖订单明细页再点（不会记账）")
            return
        }
        if (mealTestBusy) return
        mealTestBusy = true
        val gen = mealTestGeneration
        mealTestIsland?.setBusy()
        runIpcGuarded(IPC_TIMEOUT_MS, task = { captureMealTest(pkg, gen) }, onFailure = {
            finishMealTest("读取超时，请停在当前页再点一次（未记账）", pkg, gen)
        })
    }

    private fun captureMealTest(pkg: String, gen: Long) {
        if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return
        if (foregroundPackage != pkg) { finishMealTest("前台已切换，请回到订单页再点（未记账）", pkg, gen); return }
        if (Build.VERSION.SDK_INT >= 33) clearCache()
        val capture = pickRicherRoot(pkg, null)
        val lines = capture.lines.map { it.text }
        val wid = try { capture.root?.windowId ?: -1 } catch (_: Exception) { -1 }
        if (AutoBookOcr.isSupported(pkg) && (lines.size < 3 || AutoBookOrderDetail.needsOcr(lines))) {
            requestMealTestOcr(pkg, wid, capture.imageRects, 0, gen)
        } else {
            worker.execute {
                if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return@execute
                if (foregroundPackage != pkg) { finishMealTest("前台已切换，请回到订单页再点（未记账）", pkg, gen); return@execute }
                finishMealTest(AutoBookMealProbe.inspect(lines, pkg, source = "无障碍树").text(), pkg, gen)
            }
        }
    }

    private fun requestMealTestOcr(pkg: String, wid: Int, rects: List<AutoBookOcrPost.Rect>, attempt: Int, gen: Long) {
        if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return
        if (!AutoBookStore.mealTestMode(this) || foregroundPackage != pkg) {
            finishMealTest("已离开测试页或关闭测试模式（未记账）", pkg, gen)
            return
        }
        AutoBookOcr.request(this, pkg, wid, onResult = { lines ->
            worker.execute {
                if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return@execute
                if (foregroundPackage != pkg || !AutoBookStore.mealTestMode(this)) {
                    finishMealTest("前台已切换，测试结果已丢弃（未记账）", pkg, gen)
                } else {
                    finishMealTest(AutoBookMealProbe.inspect(lines, pkg, source = "离线OCR").text(), pkg, gen)
                }
            }
        }, onError = { err ->
            if (err == "OCR忙" && attempt < 6) {
                try { captureHandler.postDelayed({ requestMealTestOcr(pkg, wid, rects, attempt + 1, gen) }, 250) } catch (_: Exception) { finishMealTest("识别忙，请再点一次（未记账）", pkg, gen) }
            } else {
                finishMealTest("识别未完成：$err（未记账）", pkg, gen)
            }
        }, isForeground = { gen == mealTestGeneration && foregroundPackage == pkg && AutoBookStore.mealTestMode(this) }, excludeRects = rects, fast = false, manual = true)
    }

    /** 代次校验：离页/切包/关闭/重建后迟到的旧OCR或超时回调不得覆盖新测试态或清掉新请求的忙碌标记。 */
    private fun finishMealTest(text: String, pkg: String? = null, gen: Long? = null) {
        if (pkg != null && (gen != mealTestGeneration || mealTestOverlayPkg != pkg)) return
        mealTestBusy = false
        mealTestIsland?.showMessage(text)
    }


    private fun invalidateIslandMealRecognition() {
        synchronized(islandMealLock) {
            islandMealGeneration++
            islandMealBusy = false
            islandMealActiveKey = ""
        }
    }

    private fun isIslandMealActive(key: String, gen: Long): Boolean = synchronized(islandMealLock) {
        gen == islandMealGeneration && islandMealBusy && islandMealActiveKey == key
    }

    /** 同包换页/切换前台时立即作废在途正式识别并复位按钮；不猜新页面内容、不写任何数据。 */
    private fun cancelIslandMealRecognitionForPageChange() {
        val wasBusy = synchronized(islandMealLock) {
            if (!islandMealBusy) false else {
                islandMealGeneration++
                islandMealBusy = false
                islandMealActiveKey = ""
                true
            }
        }
        if (wasBusy) etaIsland?.cancelRecognition()
    }

    /** 正式灵动岛右侧点击唯一入口：只对当前外卖页发起一次手动采集，不经过自动支付/测试回调。 */
    private fun requestIslandMealRecognition() {
        if (islandMealBusy) return
        if (AutoBookStore.loadEta(this)?.phase?.let { it != DeliveryPhase.SCHEDULED } == true) {
            trace("手动明细不启动", "已明确送达/完成/取消的订单只做终态提示")
            return
        }
        val key = etaIsland?.beginRecognition() ?: return
        if (!isEnabled(this) || !AutoBookStore.isEnabled(this) || AutoBookStore.mealTestMode(this)) {
            etaIsland?.showRecognitionFailure(key, "未开启")
            trace("手动明细未启动", "自动记账/无障碍未启用或处于只读测试模式")
            return
        }
        if (!AutoBookStore.etaIslandEnabled(this)) {
            etaIsland?.showRecognitionFailure(key, "未开启")
            return
        }
        val pkg = foregroundPackage
        val expectedPkg = key.substringBefore('|')
        if (pkg.isNullOrBlank() || pkg != expectedPkg || pkg == packageName || !AutoBookDeliveryEta.supports(pkg)) {
            etaIsland?.showRecognitionFailure(key, "未识别")
            trace("手动明细未识别", "当前不在该订单的外卖页")
            return
        }
        val gen = synchronized(islandMealLock) {
            islandMealGeneration++
            islandMealBusy = true
            islandMealActiveKey = key
            islandMealGeneration
        }
        runIpcGuarded(IPC_TIMEOUT_MS, task = { captureIslandMeal(pkg, key, gen) }, onFailure = {
            finishIslandMealFailure(key, gen, "请重试")
        })
        captureHandler.postDelayed({ finishIslandMealFailure(key, gen, "请重试") }, ISLAND_MEAL_WATCHDOG_MS)
    }

    private fun captureIslandMeal(pkg: String, key: String, gen: Long) {
        if (!isIslandMealActive(key, gen)) return
        if (foregroundPackage != pkg || AutoBookStore.mealTestMode(this) || !AutoBookStore.etaIslandEnabled(this)) {
            finishIslandMealFailure(key, gen, "未识别")
            return
        }
        if (Build.VERSION.SDK_INT >= 33) clearCache()
        val capture = pickRicherRoot(pkg, null)
        val lines = capture.lines.map { it.text }
        val wid = try { capture.root?.windowId ?: -1 } catch (_: Exception) { -1 }
        if (AutoBookOcr.isSupported(pkg) && (lines.size < 3 || AutoBookOrderDetail.needsOcr(lines))) {
            requestIslandMealOcr(pkg, wid, capture.imageRects, 0, key, gen)
        } else {
            worker.execute {
                if (!isIslandMealActive(key, gen)) return@execute
                if (foregroundPackage != pkg || AutoBookStore.mealTestMode(this)) {
                    finishIslandMealFailure(key, gen, "未识别")
                    return@execute
                }
                processIslandMealLines(lines, pkg, key, gen)
            }
        }
    }

    private fun requestIslandMealOcr(pkg: String, wid: Int, rects: List<AutoBookOcrPost.Rect>, attempt: Int, key: String, gen: Long) {
        if (!isIslandMealActive(key, gen)) return
        if (foregroundPackage != pkg || AutoBookStore.mealTestMode(this) || !AutoBookStore.etaIslandEnabled(this)) {
            finishIslandMealFailure(key, gen, "未识别")
            return
        }
        AutoBookOcr.request(this, pkg, wid, onResult = { lines ->
            worker.execute {
                if (!isIslandMealActive(key, gen)) return@execute
                if (foregroundPackage != pkg || AutoBookStore.mealTestMode(this)) {
                    finishIslandMealFailure(key, gen, "未识别")
                } else {
                    processIslandMealLines(lines, pkg, key, gen, etaIsland?.ownUiLines().orEmpty())
                }
            }
        }, onError = { err ->
            if (err == "OCR忙" && attempt < 6) {
                try {
                    captureHandler.postDelayed({ requestIslandMealOcr(pkg, wid, rects, attempt + 1, key, gen) }, 250)
                } catch (_: Exception) {
                    finishIslandMealFailure(key, gen, "请重试")
                }
            } else {
                finishIslandMealFailure(key, gen, "请重试")
            }
        }, isForeground = {
            isIslandMealActive(key, gen) && foregroundPackage == pkg && AutoBookStore.etaIslandEnabled(this) && !AutoBookStore.mealTestMode(this)
        }, excludeRects = rects, fast = false, manual = true)
    }

    /** 仅当前点击代次且本屏仍可信时回填最近一笔同来源流水；未识别/无流水绝不猜也不宣称已更新。 */
    private fun processIslandMealLines(
        lines: List<String>, pkg: String, key: String, gen: Long,
        ownUiLines: Collection<String> = emptyList()
    ) {
        if (!isIslandMealActive(key, gen)) return
        if (foregroundPackage != pkg || AutoBookStore.mealTestMode(this) || !AutoBookStore.etaIslandEnabled(this)) {
            finishIslandMealFailure(key, gen, "未识别")
            return
        }
        val now = System.currentTimeMillis()
        val report = AutoBookMealProbe.inspect(lines, pkg, now, source = "当前屏", ownUiLines = ownUiLines)
        val trusted = if (report.recognized) AutoBookMerchantQuality.trustedMealDetail(report.shop, report.dish) else null
        if (trusted == null) {
            finishIslandMealFailure(key, gen, "未识别")
            trace("手动明细未识别", "$pkg 当前屏无完整可信店铺与菜品/未过质量闸门")
            return
        }
        val (trustedShop, trustedDish) = trusted
        // 最终代次校验与唯一回填在同一临界区：关闭/换单/切换只读测试后，迟到的识别结果连账本也不得触碰。
        val updated = synchronized(islandMealLock) {
            if (!isIslandMealActive(key, gen)) return
            val applied = AutoBookStore.attachMerchantToRecentTxn(this, pkg, trustedShop, trustedDish, now, manual = true)
            islandMealBusy = false
            islandMealActiveKey = ""
            applied
        }
        etaIsland?.showRecognitionSuccess(key, trustedShop, trustedDish, updated)
        if (updated) trace("手动菜品明细已更新", "$pkg $trustedShop · $trustedDish".take(100))
        else trace("手动明细已识别未更新", "$pkg 无可更新的同来源流水")
    }

    private fun finishIslandMealFailure(key: String, gen: Long, label: String) {
        synchronized(islandMealLock) {
            if (!isIslandMealActive(key, gen)) return
            islandMealBusy = false
            islandMealActiveKey = ""
        }
        etaIsland?.showRecognitionFailure(key, label)
    }
    /** 观察外卖订单页：记录预计送达时间到本机并常驻胶囊，同时把店名/菜品回填到最近一笔消费流水。 */
    private fun observeDeliveryEta(pkg: String, lines: List<String>) {
        if (!AutoBookDeliveryEta.supports(pkg)) return
        val now = System.currentTimeMillis()
        val followGen = etaFollowGeneration
        // 订单详情页可能只露出中段（用户下滑后看菜品，首屏不再含预计送达）：先取本屏字段，再与有效胶囊合并。
        val partial = AutoBookDeliveryEta.parseOrder(lines, now, pkg) ?: run {
            trace("OCR未匹配订单", "$pkg ${lines.size}行")
            return
        }
        val saved = AutoBookStore.loadEta(this)
        val merged = AutoBookDeliveryEta.mergePartial(saved, pkg, partial, now)
        // 推荐流商户/「月售」元信息/复制店名作菜品都是脏数据：不写库、不展示、不回填流水。
        if (AutoBookDeliveryEta.isPollutedEta(merged)) {
            trace("订单信息噪声拒绝", "$pkg ${merged.shop} · ${merged.dish}".take(100))
            return
        }
        // 手关/终态墓碑先于Store合并：清缓存后同单后续帧（含延后ETA或只剩ETA/骑手的旧帧）仍被抑制，直到明确新单或有限TTL。
        if (dismissedFollow.shouldSuppress(partial, now)) {
            trace("关闭或终态同单后续帧抑制", "$pkg ${partial.phase}")
            return
        }
        val terminalMatched = partial.phase != DeliveryPhase.SCHEDULED && saved != null &&
            saved.pkg == pkg && saved.phase == DeliveryPhase.SCHEDULED && !AutoBookDeliveryEta.isPollutedEta(saved) &&
            AutoBookDeliveryEta.isTracking(saved, now) && AutoBookDeliveryEta.terminalIdentityMatches(saved, partial)
        if (partial.phase != DeliveryPhase.SCHEDULED) {
            // 历史完成单、同店别的订单或身份不足的浮层不能关掉当前在跟踪的单；只认前台明确终态+同单店菜证据。
            if (!terminalMatched || saved == null) {
                trace("非当前单终态忽略", "$pkg ${partial.phase} · ${partial.shop} · ${partial.dish}".take(100))
                return
            }
            val ended = merged.copy(orderKey = saved.orderKey.ifBlank { "${saved.pkg}|${saved.etaAtMs}" })
            if (!AutoBookStore.etaIslandEnabled(this) || AutoBookStore.mealTestMode(this)) return
            synchronized(etaOfferLock) {
                if (followGen != etaFollowGeneration) {
                    trace("终态offer已过期", pkg)
                    return
                }
                // 终态短暂保留+进程内墓碑：自动收起清缓存后，旧活动帧迟到也不能把同一单重新点亮为倒计时；新单才解除。
                dismissedFollow.suppress(ended, now, TERMINAL_FOLLOW_HOLD_MS)
                AutoBookStore.saveEta(this, ended)
            }
            if (ended.phase == DeliveryPhase.CANCELED) try { com.example.butler.health.SupplementReminderCoordinator.cancelOrder(this, ended.orderKey) } catch (_: Exception) { }
            cancelIslandMealRecognitionForPageChange()
            etaIsland?.show(ended) { followGen == etaFollowGeneration }
            trace("订单终态已同步", "$pkg ${ended.phase}")
            return
        }
        if (saved != null && saved.phase != DeliveryPhase.SCHEDULED && saved.pkg == pkg &&
            AutoBookDeliveryEta.sameOrderContinuity(saved, partial)) {
            trace("终态后旧活动帧忽略", pkg)
            return
        }
        // 真正新单由服务分配会话键；同单改ETA已在merge继承原键，不因时间修正重置菜品明细或取消识别。
        val eta = if (merged.orderKey.isBlank()) merged.copy(orderKey = "${merged.pkg}|${merged.etaAtMs}") else merged
        // 原ETA+10分钟只收起倒计时；若跟踪窗仍有效，保留店菜/稳定键在Store等前台App的修正ETA或明确终态，不把过期旧ETA重新亮相。
        if (!AutoBookDeliveryEta.isVisible(eta, now)) {
            trace("ETA已过展示窗仅保留同单跟踪", pkg)
            return
        }
        if (eta.shop.isNotBlank() || eta.dish.isNotBlank()) {
            if (eta.etaAtMs > 0L) {
                HealthHooks.onMealDetected(eta.shop, eta.dish, eta.etaAtMs, pkg, eta.mealPortions)
                // P3默认关闭；仅用户显式启用且授权后按同单orderKey重排提醒，不改财务/识别逻辑。
                try { com.example.butler.health.SupplementReminderCoordinator.onMealDetected(this, eta.shop, eta.dish, pkg, eta.etaAtMs, now, eta.orderKey) } catch (_: Exception) { }
            }
            // 用户明确点「识别菜品明细」后，才允许用本屏校验通过的店名/菜品更新最近一笔外卖流水；
            // 自动轮询只更新送达时间胶囊/营养钩子，绝不把支付成功页或未就绪详情页的 OCR 文案写进财务明细。
            if (AutoBookMealCapture.isArmed(now) && eta.shop.isNotBlank() && eta.dish.isNotBlank() &&
                AutoBookStore.attachMerchantToRecentTxn(this, pkg, eta.shop, eta.dish, now, manual = true)) {
                AutoBookMealCapture.finish(now)
                trace("手动菜品明细已更新", "$pkg ${eta.shop} · ${eta.dish}".take(100))
                hint("菜品明细已更新：${eta.dish.take(24)}")
            }
            // 营养份量独立存 butler_health_v1，仅关联刚支付的交易 ID；绝不改财务流水或展示菜名。
            if (eta.shop.isNotBlank() && eta.mealPortions.isNotEmpty()) {
                HealthStore.recordDetectedMeal(
                    this, pkg, eta.shop, eta.etaAtMs, now, eta.mealPortions,
                    AutoBookStore.recentExpenseTxnId(this, pkg, now)
                )
            }
        }
        if (eta.etaAtMs <= 0L) {
            trace("订单信息已识别", "$pkg ${eta.shop} · ${eta.dish}".take(100))
            return
        }
        val key = etaKey(eta)
        if (!AutoBookStore.etaIslandEnabled(this) || AutoBookStore.mealTestMode(this)) return
        val prev = AutoBookStore.loadEta(this)
        val changed = prev == null || prev.orderKey != eta.orderKey || prev.phase != eta.phase ||
            prev.phaseText != eta.phaseText || prev.etaAtMs != eta.etaAtMs || prev.shop != eta.shop ||
            prev.dish != eta.dish || prev.riderInfo != eta.riderInfo || now - prev.capturedAtMs > 60_000L
        if (changed) {
            var offered = false
            synchronized(etaOfferLock) {
                // worker末尾与主线程手关可能交错：同一把锁内核对代次/墓碑后再保存，随后post到主线程还须再次核验。
                if (followGen != etaFollowGeneration || dismissedFollow.shouldSuppress(eta, now)) {
                    trace("送达时间offer已过期", pkg)
                    return
                }
                // 自动进度只驱动配送卡；换到新订单键时作废上一单尚未返回的正式识别，防止迟到结果串单。
                if (islandMealBusy && islandMealActiveKey != key) invalidateIslandMealRecognition()
                AutoBookStore.saveEta(this, eta)
                offered = true
            }
            if (offered) {
                etaIsland?.show(eta) {
                    followGen == etaFollowGeneration && !dismissedFollow.shouldSuppress(eta, System.currentTimeMillis())
                }
                trace("送达时间已识别", pkg)
            }
        }
    }

    /** 购物阶段2：订单详情页顶部商品名回填到刚落账的同包消费，只改 merchant。 */
    private fun observeOrderDetail(pkg: String, lines: List<String>) {
        val item = AutoBookOrderDetail.parse(lines) ?: return
        if (AutoBookStore.attachOrderDetailToRecentTxn(this, pkg, item)) {
            trace("订单明细回填", "$pkg $item".take(110))
        }
    }

    /** 当前OCR页对应的具体交易已真实在账：记录语义身份供同页复读去重；不改Store默认证据签名。 */
    private fun markOcrPageCommitted(txn: AutoTxn, holdOcrPkg: String?) {
        if (holdOcrPkg != null) ocrPageHold = AutoBookRules.OcrPageHold(holdOcrPkg, AutoBookRules.ocrTxnIdentity(txn))
        // 重访凭据针对完整结果页本身，不依赖这一帧走树还是OCR；混用入口的首笔也要登记，防止之后回访被当新单。
        AutoBookRules.stablePaymentReceiptKey(txn)?.let { key ->
            val now = System.currentTimeMillis()
            synchronized(ocrReceiptHolds) {
                ocrReceiptHolds.keys.removeAll { now - (ocrReceiptHolds[it] ?: 0L) > AutoBookRules.OCR_RECEIPT_REPLAY_MS }
                ocrReceiptHolds[key] = now
            }
        }
    }

    /** 落账或先确认：其它App默认自动无感落账；me.ele结果文案可能与历史已支付详情重叠，必须由用户确认本次支付后才写账。 */
    private fun handleResolved(txn: AutoTxn, holdOcrPkg: String? = null) {
        val useOverlay = AutoBookStore.overlayEnabled(this)
        val dText = deltaText(txn)
        val requireElemeConfirm = txn.packageName == "me.ele"
        // 无悬浮确认通道时宁可不记也不静默提交旧单；不能走下方原有自动兜底。
        if (requireElemeConfirm && (!useOverlay || overlay == null)) {
            trace("待用户确认记账", "me.ele 仅允许确认后记账，悬浮确认通道不可用")
            return
        }
        if ((AutoBookStore.confirmBeforeCommit(this) || requireElemeConfirm) && useOverlay) {
            val now = System.currentTimeMillis()
            if (txn.dedupKey == pendingKey && now - pendingTs < 8_000L) return
            pendingKey = txn.dedupKey
            pendingTs = now
            overlay?.showConfirm("确认记账？ ¥${money(txn.amount)}", "$dText · ${txn.category}", txn.evidence, txn,
                onSettled = { committed ->
                    if (committed) {
                        // 按钮由overlay直接写Store：仅真实提交成功才补跑与自动落账相同的结算副作用，旧回执由overlay显示。
                        afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = false)
                    } else {
                        // 命中去重没有新写账：只登记同交易驻留，不弹成功岛、不跑健康钩子、不按已落账释放预算。
                        markOcrPageCommitted(txn, holdOcrPkg)
                    }
                })
                ?: commitNow(txn, dText, useOverlay, holdOcrPkg)
            return
        }
        commitNow(txn, dText, useOverlay, holdOcrPkg)
    }

    /** 真实Store提交成功后的唯一后置处理；自动落账与确认模式共用，防一条路漏停表/漏灵岛/漏健康钩子。 */
    private fun afterCommitted(
        txn: AutoTxn, dText: String, useOverlay: Boolean, holdOcrPkg: String?, showLegacyReceipt: Boolean
    ) {
        markOcrPageCommitted(txn, holdOcrPkg)
        // 包括预算早已超时后走慢路才成功的情况：无条件释放本包本轮标记，下个新收银台会话可重新加速。
        disarmFastPay("已落账")
        HealthHooks.onExpenseCommitted(txn.id, txn.packageName, txn.amount, txn.merchant)
        // 若份量先于落账被读到，此时补上交易关联；只写健康本机存储，不改财务记录。
        HealthStore.linkPendingMealPortions(this, txn.packageName, txn.id, txn.ts)
        if (useOverlay) {
            if (showLegacyReceipt) overlay?.showReceipt("✓ 衡序已记账 ¥${money(txn.amount)}", "$dText · ${txn.category}", txn.id)
            // 顶部灵动岛是用户确认记账成功的正式位置；仅真实消费落账后短暂展示。
            // 尊重开关/只读测试模式；送达信息一到由 etaIsland.show 让位，不叠窗。
            if (txn.kind == TxKind.EXPENSE && AutoBookStore.etaIslandEnabled(this) && !AutoBookStore.mealTestMode(this)) {
                etaIsland?.showCommitReceipt("✓ 衡序已记账 ¥${money(txn.amount)}") {
                    activeScreenshotService === this && AutoBookStore.etaIslandEnabled(this) && !AutoBookStore.mealTestMode(this)
                }
            }
        } else if (txn.kind == TxKind.PROFIT_SNAPSHOT) {
            hint("已记录 ${txn.appName} 收益：${if (txn.amount >= 0) "+" else "-"}${money(txn.amount)}")
        } else {
            hint("已校准 ${txn.appName}：¥${money(txn.amount)}")
        }
    }

    private fun commitNow(txn: AutoTxn, dText: String, useOverlay: Boolean, holdOcrPkg: String? = null) {
        val res = AutoBookStore.commit(this, txn)
        if (res.committed) {
            afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = true)
        } else {
            // 只对真正命中去重的既有流水登记；配置未启用、账户未匹配、暂存/恢复失败不是已记账，必须让原页重试。
            if (AutoBookRules.shouldRememberPaymentReceipt(false, res.reason, holdOcrPkg, AutoBookRules.stablePaymentReceiptKey(txn))) {
                markOcrPageCommitted(txn, holdOcrPkg)
                trace("同页已记账", "${txn.packageName} 命中已有流水，登记驻留")
            }
            recordSkippedOnce(txn.packageName, res.reason, txn.evidence)
            // 命中目标页但只是重复扫描/收益未变，同样静默；只提示真正的配置异常。
            if (res.reason !in SILENT_COMMIT_REASONS) showDiagnosis(txn.appName, res.reason)
        }
    }

    private val SILENT_COMMIT_REASONS = setOf("证据去重命中", "同来源同金额时间窗去重", "收益无变化")

    private fun showDiagnosis(label: String, reason: String) {
        if (AutoBookStore.overlayEnabled(this)) overlay?.showDiagnosis(label, reason)
        else hint("衡序未落账：$reason")
    }

    private fun recordSkippedOnce(pkg: String, reason: String, evidence: String) {
        val key = "$pkg|$reason"
        val now = System.currentTimeMillis()
        synchronized(skippedLimiter) {
            val last = skippedLimiter[key] ?: 0L
            if (now - last < SKIP_GAP_MS) return
            skippedLimiter[key] = now
            if (skippedLimiter.size > 120) skippedLimiter.clear()
        }
        AutoBookStore.recordSkipped(this, pkg, reason, evidence)
    }

    /** 粗略节流：避免高频内容变化反复遍历节点树。 */
    private fun coarseAllow(pkg: String): Boolean {
        val now = System.currentTimeMillis()
        val st = rates.getOrPut(pkg) { RateState() }
        synchronized(st) {
            if (now - st.lastCollectMs < COLLECT_GAP_MS) return false
            st.lastCollectMs = now
            return true
        }
    }

    /** 精细节流：同一页面指纹与短时重复事件合并，窗口切换优先。 */
    private fun fineAllow(pkg: String, signature: String): Boolean {
        val now = System.currentTimeMillis()
        val st = rates.getOrPut(pkg) { RateState() }
        synchronized(st) {
            if (now - st.lastAcceptMs < ACCEPT_GAP_MS) return false
            if (signature == st.lastSignature && now - st.lastAcceptMs < 5_000L) return false
            if (now - st.bucketStartMs > 60_000L) {
                st.bucketStartMs = now
                st.count = 0
            }
            if (st.count >= MAX_PER_MINUTE) return false
            st.lastAcceptMs = now
            st.lastSignature = signature
            st.count += 1
            return true
        }
    }

    /** 只读遍历节点文本（带屏幕坐标，用于锚点与金额同行/同列配对），同时收集图片节点矩形供 OCR 剔除图内文字。 */
    private fun collectLines(root: AccessibilityNodeInfo?): Pair<List<CaptureLine>, List<AutoBookOcrPost.Rect>> {
        if (root == null) return emptyList<CaptureLine>() to emptyList()
        val out = ArrayList<CaptureLine>(64)
        val images = ArrayList<AutoBookOcrPost.Rect>(16)
        val stack = ArrayDeque<Pair<AccessibilityNodeInfo, Int>>()
        stack.add(root to 0)
        var visited = 0
        while (stack.isNotEmpty() && visited < MAX_NODES) {
            val (node, depth) = stack.removeLast()
            visited++
            try {
                if (node.isPassword) continue
                val rect = android.graphics.Rect()
                try { node.getBoundsInScreen(rect) } catch (_: Exception) { }
                val cls = try { node.className?.toString().orEmpty() } catch (_: Exception) { "" }
                if ((cls.contains("Image", true) || cls.contains("SurfaceView", true)) &&
                    rect.width() >= 60 && rect.height() >= 60) {
                    images.add(AutoBookOcrPost.Rect(rect.left, rect.top, rect.right, rect.bottom))
                }
                val text = node.text?.toString()?.trim().orEmpty()
                val desc = node.contentDescription?.toString()?.trim().orEmpty()
                val line = text.ifBlank { desc }
                if (line.isNotEmpty() && line.length <= 200) {
                    // 同时保留节点右边界：多列资产表格需按表头实际横向归属配对，不能只靠左侧 x 或放大距离阈值。
                    out.add(CaptureLine(line, rect.left, rect.top, rect.right))
                }
                if (depth < MAX_DEPTH && node.childCount > 0) {
                    for (i in 0 until node.childCount) {
                        val child = node.getChild(i) ?: continue
                        stack.add(child to depth + 1)
                    }
                }
            } catch (_: Exception) {
                // 跨进程窗口/已销毁节点直接跳过，绝不让无障碍服务抛异常。
            }
        }
        // 节点树 DFS 出栈顺序与屏幕阅读顺序相反；按屏幕行/列归一化，保证锚点与金额配对稳定。
        return out.sortedWith(compareBy<CaptureLine> { it.y / 45 }.thenBy { it.x }) to images
    }
}
