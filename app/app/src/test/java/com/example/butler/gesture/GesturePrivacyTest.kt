package com.example.butler.gesture

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GesturePrivacyTest {
    @Test
    fun sensitiveForegroundPackagesAreBlocked() {
        assertTrue(GesturePrivacy.isSensitivePackage("com.tencent.mm"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.eg.android.AlipayGphone"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.android.settings"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.icbc.androidphone"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.miui.securitycenter"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.onepassword.android"))
        assertTrue(GesturePrivacy.isSensitivePackage("com.android.keyguard"))
    }

    @Test
    fun ordinaryAndOwnPackagesAreAllowed() {
        assertFalse(GesturePrivacy.isSensitivePackage(null))
        assertFalse(GesturePrivacy.isSensitivePackage(""))
        assertFalse(GesturePrivacy.isSensitivePackage("com.example.butler"))
        assertFalse(GesturePrivacy.isSensitivePackage("com.miui.home"))
        assertFalse(GesturePrivacy.isSensitivePackage("com.zhihu.android"))
    }
}
