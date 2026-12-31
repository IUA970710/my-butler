package com.example.butler.health

import android.accessibilityservice.AccessibilityService
import android.graphics.Rect
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo

/** 复用已启用的AutoBookService事件，只对com.mi.health分支旁路处理健康只读；不执行手势/截图/全局动作/写其它存储。 */
object MiHealthReadBridge {
    @Volatile private var lastAt = 0L
    private val nodes = ArrayList<MiHealthUiRules.TextNode>()
    private fun collect(n: AccessibilityNodeInfo?) { if (n == null) return; val r = Rect(); n.getBoundsInScreen(r); val t = n.text?.toString()?.trim().orEmpty(); if (t.isNotEmpty()) nodes.add(MiHealthUiRules.TextNode(t, r.left, r.top, r.right, r.bottom)); for (i in 0 until n.childCount) collect(n.getChild(i)) }
    fun handle(service: AccessibilityService, event: AccessibilityEvent?): Boolean {
        if (event?.packageName?.toString() != "com.mi.health") return false
        if (!MiHealthUiReadCapture.isOptedIn(service)) return true
        val now = System.currentTimeMillis(); if (now - lastAt < 1200L) return true; lastAt = now
        try { val root = service.rootInActiveWindow ?: return true; if (root.packageName?.toString() != "com.mi.health") return true; nodes.clear(); collect(root); MiHealthUiReadCapture.ingest(service.applicationContext, nodes, now) } catch (_: Exception) { }
        return true
    }
}
