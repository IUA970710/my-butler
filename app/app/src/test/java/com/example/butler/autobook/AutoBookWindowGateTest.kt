package com.example.butler.autobook

import org.junit.Assert.*
import org.junit.Test

/** 窗口一致性门禁：防跨 App 误读，同时不被 HyperOS/MIUI 的 windowId 映射差异卡死。 */
class AutoBookWindowGateTest {

    @Test
    fun strictMatchRequiresSamePackageAndWindowId() {
        assertTrue(AutoBookWindowGate.matches("com.tencent.mm", 101, "com.tencent.mm", 101))
        assertFalse(AutoBookWindowGate.matches("com.tencent.mm", 101, "com.example.butler", 101))
        assertFalse(AutoBookWindowGate.matches("com.tencent.mm", 101, "com.tencent.mm", 202))
        assertTrue(AutoBookWindowGate.matches("com.tencent.mm", 101, "com.tencent.mm", -1))
    }

    @Test
    fun sameAppFallbackAllowsWindowIdMismatch() {
        assertTrue(AutoBookWindowGate.sameApp("com.tencent.mm", "com.tencent.mm"))
        assertFalse(AutoBookWindowGate.sameApp("com.tencent.mm", "com.example.butler"))
        assertFalse(AutoBookWindowGate.sameApp("com.tencent.mm", null))
        assertFalse(AutoBookWindowGate.sameApp("", "com.tencent.mm"))
    }

    @Test
    fun noisePackagesAreRejected() {
        assertTrue(AutoBookWindowGate.isNoisePackage("com.miui.systemui"))
        assertTrue(AutoBookWindowGate.isNoisePackage("com.android.inputmethod.latin"))
        assertTrue(AutoBookWindowGate.isNoisePackage("com.miui.home"))
        assertFalse(AutoBookWindowGate.isNoisePackage("com.tencent.mm"))
        assertFalse(AutoBookWindowGate.isNoisePackage("com.eastmoney.android.berlin"))
    }
}
