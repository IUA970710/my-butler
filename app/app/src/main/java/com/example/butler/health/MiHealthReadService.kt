package com.example.butler.health

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/** 健康专用、只读可见文本的无障碍服务：不截图、不执行手势、不开应用、不读私有数据库；用户未开启App内授权时不处理。 */
class MiHealthReadService : AccessibilityService() {
    @Volatile private var lastAt = 0L
    private val nodes = ArrayList<MiHealthUiRules.TextNode>()
    private fun collect(n: AccessibilityNodeInfo?) { if (n == null) return; val r = Rect(); n.getBoundsInScreen(r); val t = n.text?.toString()?.trim().orEmpty(); if (t.isNotEmpty()) nodes.add(MiHealthUiRules.TextNode(t, r.left, r.top, r.right, r.bottom)); for (i in 0 until n.childCount) collect(n.getChild(i)) }
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        if (event?.packageName?.toString() != "com.mi.health" || !MiHealthUiReadCapture.isOptedIn(this)) return
        val now = System.currentTimeMillis(); if (now - lastAt < 1200L) return; lastAt = now
        try { val root = rootInActiveWindow ?: return; if (root.packageName?.toString() != "com.mi.health") return; nodes.clear(); collect(root); MiHealthUiReadCapture.ingest(applicationContext, nodes, now) } catch (_: Exception) { /* 任何读取失败不写半条，不崩溃，不扩大到其它应用。 */ }
    }
    override fun onInterrupt() {}
}
