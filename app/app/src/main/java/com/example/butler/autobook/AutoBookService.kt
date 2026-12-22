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
 * 事件仅在白名单 App 的结果页触发；采集文本后交 [AutoBookRules] 本地解析，
 * 置信度与去重全部通过后才由 [AutoBookStore] 修正余额并留存证据。
 */
class AutoBookService : AccessibilityService() {

    private data class RateState(var lastMs: Long = 0L, var bucketStartMs: Long = 0L, var count: Int = 0)

    private val rates = ConcurrentHashMap<String, RateState>()
    private val toastHandler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor { r ->
        Thread(r, "butler-autobook").apply { priority = Thread.MIN_PRIORITY }
    }

    private fun hint(msg: String) {
        if (!AutoBookStore.toastEnabled(this)) return
        toastHandler.post { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() }
    }

    companion object {
        private const val MAX_NODES = 350
        private const val MAX_DEPTH = 20
        private const val COOLDOWN_MS = 2_500L
        private const val MAX_PER_MINUTE = 4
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
    }

    override fun onDestroy() {
        AutoBookStore.setServiceConnected(this, false)
        worker.shutdownNow()
        super.onDestroy()
    }

    override fun onInterrupt() {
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
        if (!allow(pkg)) return

        val root = try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) rootInActiveWindow else event.source
        } catch (_: Exception) { null }
        val collected = collectText(root)
        if (collected.isEmpty()) return
        val items = AssetStore.load(this)
        // 第一重过滤：手动账户不进入规则候选，绝不产生 delta。
        val autoNames = AutoBookStore.autoAccountNames(
            items.map { AccountRef(it.name, it.amount, it.group) }, AutoBookStore.manualAccounts(this)
        )
        val refs = items.filter { it.name in autoNames }.map { AccountRef(it.name, it.amount, it.group) }
        val lines = collected.toList()
        val captureLines = collectLines(root)
        worker.execute {
            try {
                val result = AutoBookRules.analyze(lines, pkg, refs, cfg.minConfidence)
                if (result.ok && result.txn != null) {
                    val res = AutoBookStore.commit(this@AutoBookService, result.txn)
                    if (!res.committed) {
                        AutoBookStore.recordSkipped(this@AutoBookService, pkg, res.reason, result.txn.evidence)
                    }
                    return@execute
                }
                // 六类高频金融页快照（资产 / 收益 / 全部待还），仅锚点命中且金额唯一，遮蔽/歧义一律拒绝。
                val snapRule = AutoBookSnapshot.ruleFor(pkg)
                if (snapRule == null) {
                    AutoBookStore.recordSkipped(this@AutoBookService, pkg, result.reason, lines.joinToString(" | ").take(240))
                    return@execute
                }
                val snaps = AutoBookSnapshot.analyzeCapture(captureLines, pkg, refs)
                val valid = snaps.mapNotNull { it.txn }
                if (valid.isEmpty()) return@execute // 首页频繁刷新，快照静默，不刷诊断
                hint("衡序正在抓取：${snapRule.label} · 资产/收益")
                for (txn in valid) {
                    val res = AutoBookStore.commit(this@AutoBookService, txn)
                    if (res.committed) {
                        val msg = if (txn.kind == TxKind.PROFIT_SNAPSHOT) {
                            "已记录 ${snapRule.label} 收益：${if (txn.amount >= 0) "+" else "-"}${String.format(Locale.CHINA, "%.2f", abs(txn.amount))}"
                        } else {
                            "已校准 ${snapRule.label}：¥${String.format(Locale.CHINA, "%.2f", txn.amount)}"
                        }
                        hint(msg)
                    } else {
                        AutoBookStore.recordSkipped(this@AutoBookService, pkg, res.reason, txn.evidence)
                    }
                }
            } catch (e: Exception) {
                AutoBookStore.recordSkipped(this@AutoBookService, pkg, "解析异常: ${e.message}", "")
            }
        }
    }

    private fun allow(pkg: String): Boolean {
        val now = System.currentTimeMillis()
        val st = rates.getOrPut(pkg) { RateState() }
        synchronized(st) {
            if (now - st.lastMs < COOLDOWN_MS) return false
            if (now - st.bucketStartMs > 60_000L) {
                st.bucketStartMs = now
                st.count = 0
            }
            if (st.count >= MAX_PER_MINUTE) return false
            st.lastMs = now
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

    private fun collectText(root: AccessibilityNodeInfo?): List<String> =
        collectLines(root).map { it.text }
}
