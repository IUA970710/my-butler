package com.example.butler.autobook

/**
 * 无障碍事件与目标窗口的一致性门禁（纯 JVM，可单测）。
 *
 * 背景：AccessbilityEvent 是异步队列，rootInActiveWindow 是「此刻」的全局活跃窗口，
 * 两者天然可能不同（延迟事件、窗口切换瞬间、系统弹窗/输入法/桌面叠加）。
 * 若直接用 rootInActiveWindow 解析并把文本当作目标 App 的证据，就会把别的页面
 * （例如衡序自身页面、桌面卸载弹窗）误读成支付/资产页，产生大量假诊断且永远抓不到金额。
 *
 * 规则：包名必须完全一致；双方 windowId 均有效（>0）时也必须一致。
 */
object AutoBookWindowGate {

    fun matches(
        eventPkg: String,
        eventWindowId: Int,
        rootPkg: String?,
        rootWindowId: Int?
    ): Boolean {
        if (eventPkg.isBlank() || rootPkg.isNullOrBlank()) return false
        if (!rootPkg.equals(eventPkg, ignoreCase = false)) return false
        if (eventWindowId > 0 && rootWindowId != null && rootWindowId > 0 && eventWindowId != rootWindowId) {
            return false
        }
        return true
    }

    /**
     * 严格同窗判断之后的兜底放行条件：读到的根节点包名就是事件目标 App。
     *
     * MIUI/HyperOS 上 AccessibilityEvent.windowId 与 rootInActiveWindow.windowId
     * 常因窗口令牌映射不同而天然不等；只要包名一致，读到的文本就属于目标 App，
     * 不会误读衡序自身或桌面弹窗，应当放行并记录一次窗口 ID 差异轨迹。
     */
    fun sameApp(eventPkg: String, rootPkg: String?): Boolean =
        eventPkg.isNotBlank() && !rootPkg.isNullOrBlank() && rootPkg == eventPkg

    /** 噪声窗口包名（非目标内容）：系统 UI、输入法、权限控制器、桌面/启动器。 */
    fun isNoisePackage(pkg: String): Boolean {
        val p = pkg.lowercase()
        return p.contains("systemui") || p.contains("inputmethod") || p.contains("ime") ||
            p.contains("permissioncontroller") || p.contains("launcher") ||
            p.contains(".home") || p == "android"
    }
}
