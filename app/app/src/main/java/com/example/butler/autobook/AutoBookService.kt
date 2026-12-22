package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.widget.Toast
import java.util.Locale
import kotlin.math.abs
import com.example.butler.data.AssetStore
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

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
        val source: AccessibilityNodeInfo? = null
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
    private var overlay: AutoBookOverlay? = null
    @Volatile private var pendingKey: String = ""
    @Volatile private var pendingTs: Long = 0L
    @Volatile private var pollActive = false
    private var lastPollPkg = ""
    private var lastPollWindowId = -1
    private var lastPollAt = 0L
    @Volatile private var lastCaptureStartPkg = ""
    @Volatile private var lastCaptureStartTs = 0L
    @Volatile private var lastCaptureDonePkg = ""
    @Volatile private var lastCaptureDoneTs = 0L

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

    /** 进入目标 App 即提示「正在抓取」，同一 App 6 秒内只提示一次，非白名单/非金融页不打扰。 */
    private fun showCaptureStart(pkg: String) {
        val rule = AutoBookSnapshot.ruleFor(pkg) ?: return
        val now = System.currentTimeMillis()
        if (pkg == lastCaptureStartPkg && now - lastCaptureStartTs < 6_000L) return
        lastCaptureStartPkg = pkg
        lastCaptureStartTs = now
        if (AutoBookStore.overlayEnabled(this)) overlay?.showStatus("正在抓取 ${rule.label}…", 2_000L)
        else hint("衡序正在抓取 ${rule.label}…")
    }

    /** 目标金额页解析结束（已更新或余额本就一致）提示可关闭页面；同一 App 20 秒内只提示一次。 */
    private fun showCaptureDone(pkg: String, label: String) {
        val now = System.currentTimeMillis()
        if (pkg == lastCaptureDonePkg && now - lastCaptureDoneTs < 20_000L) return
        lastCaptureDonePkg = pkg
        lastCaptureDoneTs = now
        if (AutoBookStore.overlayEnabled(this)) overlay?.showStatus("抓取完成 · 可关闭页面", 2_400L)
        else hint("衡序抓取完成，可关闭页面")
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
        private const val WINDOW_RETRY_MS = 100L
        private const val WINDOW_MAX_ATTEMPTS = 3
        private const val POLL_INTERVAL_MS = 800L
        private const val POLL_RECHECK_MS = 4_000L
        const val COMPONENT = "com.example.butler/.autobook.AutoBookService"

        fun isEnabled(ctx: android.content.Context): Boolean {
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
        AutoBookStore.setServiceConnected(this, true)
        overlay = AutoBookOverlay(this)
        trace("服务已连接", "overlay=${AutoBookStore.overlayEnabled(this)}")
        startForegroundProbe()
    }

    override fun onDestroy() {
        pollActive = false
        captureHandler.removeCallbacksAndMessages(null)
        overlay?.dismiss()
        overlay = null
        AutoBookStore.setServiceConnected(this, false)
        worker.shutdownNow()
        super.onDestroy()
    }

    override fun onInterrupt() {
        overlay?.dismiss()
        AutoBookStore.setServiceConnected(this, false)
    }

    /**
     * HyperOS 上部分目标 App（如中国银行 H5、东方财富）的窗口事件会被系统漏派发，
     * 即使 A11yWindow 已可见且节点树完整，服务也收不到 TYPE_WINDOW_STATE_CHANGED。
     * 后台轻量轮询焦点窗口：仅包名/窗口 ID 变化或 8 秒后复查，命中白名单才采集，
     * 与事件通道共用节流与去重，不增加落账风险。
     */
    private fun startForegroundProbe() {
        if (pollActive) return
        pollActive = true
        worker.execute(object : Runnable {
            override fun run() {
                if (!pollActive) return
                try { probeForeground() } catch (_: Exception) { }
                captureHandler.postDelayed({ worker.execute(this) }, POLL_INTERVAL_MS)
            }
        })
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
        val root = try { focused?.root } catch (_: Exception) { null }
            ?: try { rootInActiveWindow } catch (_: Exception) { null }
        val pkg = try { root?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        if (pkg.isBlank() || pkg == packageName || !enabled || pkg !in cfg.packages) {
            lastPollPkg = pkg
            lastPollWindowId = -1
            return
        }
        val wid = try { root?.windowId ?: -1 } catch (_: Exception) { -1 }
        val now = System.currentTimeMillis()
        val changed = pkg != lastPollPkg || wid != lastPollWindowId
        if (!changed && now - lastPollAt < POLL_RECHECK_MS) return
        lastPollPkg = pkg
        lastPollWindowId = wid
        lastPollAt = now
        trace("前台轮询", "$pkg w=$wid changed=$changed")
        if (changed) showCaptureStart(pkg)
        val probe = WindowProbe(pkg, wid, 0, cfg.minConfidence, root)
        handleCapture(pickRicherRoot(pkg, root), probe, pkg)
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null) return
        val type = event.eventType
        if (type != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED &&
            type != AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED &&
            type != AccessibilityEvent.TYPE_WINDOWS_CHANGED) return
        val pkg = event.packageName?.toString().orEmpty()
        val enabled = AutoBookStore.isEnabled(this)
        val cfg = AutoBookStore.config(this)
        // 入口留轨迹：即使总开关关 / 不在白名单 / 噪声包，也能一眼看出系统是否真的派发了事件。
        trace("事件", "$pkg type=$type on=$enabled wl=${pkg in cfg.packages}")
        if (!enabled) return
        if (pkg.isBlank() || pkg == packageName || AutoBookWindowGate.isNoisePackage(pkg)) return
        if (pkg !in cfg.packages) return
        trace("白名单命中", "$pkg w=${event.windowId}")
        showCaptureStart(pkg)
        if (!coarseAllow(pkg)) return

        val source = try { event.source } catch (_: Exception) { null }
        val sourcePkg = try { source?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        val probe = WindowProbe(pkg, event.windowId, 0, cfg.minConfidence, source)
        val immediateRoot = try { rootInActiveWindow } catch (_: Exception) { null }
        val immediatePkg = try { immediateRoot?.packageName?.toString().orEmpty() } catch (_: Exception) { "" }
        // HyperOS 上 rootInActiveWindow 可能一直指向衡序自身窗口；事件自带的 source 才是目标窗口。
        // 当场切换，避免延迟后跨进程节点失效，也不再误读衡序页面。
        if (!AutoBookWindowGate.sameApp(pkg, immediatePkg) && AutoBookWindowGate.sameApp(pkg, sourcePkg)) {
            trace("改用事件源窗口", "$pkg root=$immediatePkg src=$sourcePkg")
            handleCapture(pickRicherRoot(pkg, source), probe, sourcePkg)
            return
        }
        // 不再用自增 token 作废旧校验链：窗口内容持续变化时，作废机制会让重试永远走不完。
        captureHandler.postDelayed({ verifyAndCapture(probe) }, WINDOW_RETRY_MS)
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
                handleCapture(pickRicherRoot(probe.pkg, src), probe, srcPkg)
                return
            }
            if (probe.attempt + 1 < WINDOW_MAX_ATTEMPTS) {
                captureHandler.postDelayed({
                    verifyAndCapture(probe.copy(attempt = probe.attempt + 1))
                }, WINDOW_RETRY_MS)
                return
            }
            if (AutoBookWindowGate.sameApp(probe.pkg, rootPkg)) {
                trace("窗口ID差异已放行", "${probe.pkg} ev=${probe.windowId} root=$rootWindowId")
            } else {
                // HyperOS 重绑/窗口切换瞬间 rootInActiveWindow 可能指向衡序自身，event.source 也非目标包；
                // 此时按严格包名从系统 windows 列表找目标 App 自己的根，绝不误读衡序或桌面。
                val richer = pickRicherRoot(probe.pkg, null)
                if (richer != null && collectLines(richer).isNotEmpty()) {
                    trace("窗口列表兜底", "${probe.pkg} ev=${probe.windowId} root=$rootPkg")
                    handleCapture(richer, probe, probe.pkg)
                    return
                }
                trace("拒读非目标窗口", "ev=${probe.pkg}:${probe.windowId} root=$rootPkg:$rootWindowId")
                return
            }
        } else {
            trace("窗口校验通过", "${probe.pkg} w=$rootWindowId")
        }
        handleCapture(pickRicherRoot(probe.pkg, root), probe, rootPkg)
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
    private fun pickRicherRoot(pkg: String, source: AccessibilityNodeInfo?): AccessibilityNodeInfo? {
        if (Build.VERSION.SDK_INT >= 33) clearCache()
        val candidates = ArrayList<AccessibilityNodeInfo>(4)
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
        windowRoot(source)?.let { candidates.add(it) }
        return candidates.maxByOrNull { collectLines(it).size } ?: windowRoot(source)
    }

    private fun handleCapture(root: AccessibilityNodeInfo?, probe: WindowProbe, rootPkg: String) {
        // 节点遍历全部放后台线程：MIUI/HyperOS 对无障碍主线程阻塞敏感，超时会断连并停止派发事件。
        worker.execute {
            val captureLines = collectLines(root)
            if (captureLines.isEmpty()) {
                trace("窗口无节点", "${probe.pkg} root=$rootPkg")
                recordSkippedOnce(probe.pkg, "未读到窗口节点（App 可能屏蔽无障碍或页面为空白）", "")
                return@execute
            }
            val lines = captureLines.map { it.text }
            val signature = lines.joinToString("|").hashCode().toString()
            if (!fineAllow(probe.pkg, signature)) {
                trace("节流跳过", "${probe.pkg} 节点=${captureLines.size}")
                return@execute
            }
            trace("开始解析", "${probe.pkg} 节点=${captureLines.size}")

            val items = AssetStore.load(this)
            // 第一重过滤：手动账户不进入规则候选，绝不产生 delta。
            val autoNames = AutoBookStore.autoAccountNames(
                items.map { AccountRef(it.name, it.amount, it.group) }, AutoBookStore.manualAccounts(this)
            )
            val refs = items.filter { it.name in autoNames }.map { AccountRef(it.name, it.amount, it.group) }
            val cfg = AutoBookStore.config(this)
            try {
                val result = AutoBookRules.analyze(lines, probe.pkg, refs, cfg.minConfidence)
                if (result.ok && result.txn != null) {
                    handleResolved(result.txn)
                    return@execute
                }
                // 六类高频金融页快照（资产 / 收益 / 全部待还），仅锚点命中且金额唯一，遮蔽/歧义一律拒绝。
                val snapRule = AutoBookSnapshot.ruleFor(probe.pkg)
                if (snapRule == null) {
                    // 非目标页静默：只留本机诊断，不弹「未落账」提示。
                    val evidence = lines.joinToString(" | ").take(240)
                    recordSkippedOnce(probe.pkg, result.reason, evidence)
                    return@execute
                }
                val snaps = AutoBookSnapshot.analyzeCapture(captureLines, probe.pkg, refs)
                val valid = snaps.mapNotNull { it.txn }
                if (valid.isEmpty()) {
                    // 未命中目标锚点 = 不是目标页，静默记录，不打扰用户。
                    val reason = snaps.firstOrNull()?.reason ?: "未命中资产/收益锚点"
                    val evidence = captureLines.joinToString(" | ") { it.text }.take(240)
                    recordSkippedOnce(probe.pkg, reason, evidence)
                    // 已到目标金额页但余额本就一致：也给「抓取完成」回执，用户可安心关闭页面。
                    if (AutoBookSnapshot.hasBalanceAnchor(captureLines, probe.pkg)) showCaptureDone(probe.pkg, snapRule.label)
                    return@execute
                }
                for (txn in valid) handleResolved(txn)
            } catch (e: Exception) {
                recordSkippedOnce(probe.pkg, "解析异常: ${e.message}", "")
            }
        }
    }

    /** 落账或先确认：默认自动无感落账 + 悬浮回执；测试开关打开时弹确认卡片。 */
    private fun handleResolved(txn: AutoTxn) {
        val useOverlay = AutoBookStore.overlayEnabled(this)
        val dText = deltaText(txn)
        if (AutoBookStore.confirmBeforeCommit(this) && useOverlay) {
            val now = System.currentTimeMillis()
            if (txn.dedupKey == pendingKey && now - pendingTs < 8_000L) return
            pendingKey = txn.dedupKey
            pendingTs = now
            overlay?.showConfirm("确认记账？ ¥${money(txn.amount)}", "$dText · ${txn.category}", txn.evidence, txn)
                ?: commitNow(txn, dText, useOverlay)
            return
        }
        commitNow(txn, dText, useOverlay)
    }

    private fun commitNow(txn: AutoTxn, dText: String, useOverlay: Boolean) {
        val res = AutoBookStore.commit(this, txn)
        if (res.committed) {
            if (useOverlay) {
                val snapshot = txn.kind == TxKind.BALANCE_SYNC || txn.kind == TxKind.PROFIT_SNAPSHOT
                if (snapshot) {
                    lastCaptureDonePkg = txn.packageName
                    lastCaptureDoneTs = System.currentTimeMillis()
                }
                val title = if (snapshot) "✓ 抓取完成 · 可关闭页面" else "✓ 衡序已记账 ¥${money(txn.amount)}"
                overlay?.showReceipt(title, "$dText · ${txn.category}", txn.id)
            } else if (txn.kind == TxKind.PROFIT_SNAPSHOT) {
                hint("已记录 ${txn.appName} 收益：${if (txn.amount >= 0) "+" else "-"}${money(txn.amount)}")
            } else {
                hint("已校准 ${txn.appName}：¥${money(txn.amount)}")
            }
        } else {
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

    /** 只读遍历节点文本（带屏幕坐标，用于锚点与金额同行/同列配对）；不修改、不点击任何控件。 */
    private fun collectLines(root: AccessibilityNodeInfo?): List<CaptureLine> {
        if (root == null) return emptyList()
        val out = ArrayList<CaptureLine>(64)
        val stack = ArrayDeque<Pair<AccessibilityNodeInfo, Int>>()
        stack.add(root to 0)
        var visited = 0
        while (stack.isNotEmpty() && visited < MAX_NODES) {
            val (node, depth) = stack.removeLast()
            visited++
            try {
                if (node.isPassword) continue
                val text = node.text?.toString()?.trim().orEmpty()
                val desc = node.contentDescription?.toString()?.trim().orEmpty()
                val line = text.ifBlank { desc }
                if (line.isNotEmpty() && line.length <= 200) {
                    val rect = android.graphics.Rect()
                    try { node.getBoundsInScreen(rect) } catch (_: Exception) { }
                    out.add(CaptureLine(line, rect.left, rect.top))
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
        return out.sortedWith(compareBy<CaptureLine> { it.y / 45 }.thenBy { it.x })
    }
}
