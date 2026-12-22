package com.example.butler.autobook

import android.accessibilityservice.AccessibilityService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Toast
import java.util.Locale
import kotlin.math.abs
import com.example.butler.data.AssetStore
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors

/**
 * 只读屏无障碍服务：不调用 performAction / performGlobalAction，不模拟点击、不代用户操作支付。
 *
 * 事件仅在白名单 App 触发；采集文本后交 [AutoBookRules] / [AutoBookSnapshot] 本地解析，
 * 通过安全门槛后由 [AutoBookStore] 修正余额并留存证据，同时在支付页弹悬浮回执或确认卡片。
 */
class AutoBookService : AccessibilityService() {

    private data class RateState(
        var lastCollectMs: Long = 0L,
        var lastAcceptMs: Long = 0L,
        var lastSignature: String = "",
        var bucketStartMs: Long = 0L,
        var count: Int = 0
    )

    private val rates = ConcurrentHashMap<String, RateState>()
    private val skippedLimiter = ConcurrentHashMap<String, Long>()
    private val toastHandler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor { r ->
        Thread(r, "butler-autobook").apply { priority = Thread.MIN_PRIORITY }
    }
    private var overlay: AutoBookOverlay? = null
    @Volatile private var pendingKey: String = ""
    @Volatile private var pendingTs: Long = 0L

    private fun hint(msg: String) {
        if (!AutoBookStore.toastEnabled(this)) return
        toastHandler.post { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() }
    }

    private fun money(v: Double): String =
        String.format(Locale.CHINA, "%.2f", abs(v))

    private fun deltaText(txn: AutoTxn): String =
        txn.deltas.joinToString("，") { d ->
            "${d.account} ${if (d.delta >= 0) "+" else "-"}${money(d.delta)}"
        }

    companion object {
        private const val MAX_NODES = 350
        private const val MAX_DEPTH = 20
        private const val COLLECT_GAP_MS = 220L
        private const val ACCEPT_GAP_MS = 700L
        private const val MAX_PER_MINUTE = 12
        private const val SKIP_GAP_MS = 45_000L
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
    }

    override fun onDestroy() {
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

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event == null) return
        val type = event.eventType
        if (type != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED &&
            type != AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED) return
        if (!AutoBookStore.isEnabled(this)) return
        val pkg = event.packageName?.toString().orEmpty()
        if (pkg.isBlank() || pkg == packageName) return
        val cfg = AutoBookStore.config(this)
        if (pkg !in cfg.packages) return
        if (!coarseAllow(pkg)) return

        val root = try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) rootInActiveWindow else event.source
        } catch (_: Exception) { null }
        val captureLines = collectLines(root)
        if (captureLines.isEmpty()) {
            recordSkippedOnce(pkg, "未读到窗口节点（App 可能屏蔽无障碍或页面为空白）", "")
            return
        }
        val lines = captureLines.map { it.text }
        val signature = lines.joinToString("|").hashCode().toString()
        if (!fineAllow(pkg, signature)) return

        val items = AssetStore.load(this)
        // 第一重过滤：手动账户不进入规则候选，绝不产生 delta。
        val autoNames = AutoBookStore.autoAccountNames(
            items.map { AccountRef(it.name, it.amount, it.group) }, AutoBookStore.manualAccounts(this)
        )
        val refs = items.filter { it.name in autoNames }.map { AccountRef(it.name, it.amount, it.group) }
        val label = AutoBookRules.profileFor(pkg)?.label ?: AutoBookSnapshot.ruleFor(pkg)?.label ?: pkg
        hint("衡序正在抓取：$label")
        worker.execute {
            try {
                val result = AutoBookRules.analyze(lines, pkg, refs, cfg.minConfidence)
                if (result.ok && result.txn != null) {
                    handleResolved(result.txn)
                    return@execute
                }
                // 六类高频金融页快照（资产 / 收益 / 全部待还），仅锚点命中且金额唯一，遮蔽/歧义一律拒绝。
                val snapRule = AutoBookSnapshot.ruleFor(pkg)
                if (snapRule == null) {
                    val evidence = lines.joinToString(" | ").take(240)
                    recordSkippedOnce(pkg, result.reason, evidence)
                    showDiagnosis(label, result.reason)
                    return@execute
                }
                val snaps = AutoBookSnapshot.analyzeCapture(captureLines, pkg, refs)
                val valid = snaps.mapNotNull { it.txn }
                if (valid.isEmpty()) {
                    val reason = snaps.firstOrNull()?.reason ?: "未命中资产/收益锚点"
                    val evidence = captureLines.joinToString(" | ") { it.text }.take(240)
                    recordSkippedOnce(pkg, reason, evidence)
                    showDiagnosis(snapRule.label, reason)
                    return@execute
                }
                for (txn in valid) handleResolved(txn)
            } catch (e: Exception) {
                recordSkippedOnce(pkg, "解析异常: ${e.message}", "")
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
                overlay?.showReceipt("✓ 衡序已记账 ¥${money(txn.amount)}", "$dText · ${txn.category}", txn.id)
            } else if (txn.kind == TxKind.PROFIT_SNAPSHOT) {
                hint("已记录 ${txn.appName} 收益：${if (txn.amount >= 0) "+" else "-"}${money(txn.amount)}")
            } else {
                hint("已校准 ${txn.appName}：¥${money(txn.amount)}")
            }
        } else {
            recordSkippedOnce(txn.packageName, res.reason, txn.evidence)
            showDiagnosis(txn.appName, res.reason)
        }
    }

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
        return out
    }
}
