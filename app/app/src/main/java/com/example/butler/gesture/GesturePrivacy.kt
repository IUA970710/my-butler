package com.example.butler.gesture

import java.util.Locale

/**
 * 隐私红线：银行/支付/聊天/密码管理器/系统设置等敏感前台时暂停手势监听。
 * 包名来自无障碍事件只读桥接，不参与自动记账逻辑。
 */
object GesturePrivacy {
    private val BLOCKED_EXACT = setOf(
        "com.tencent.mm",
        "com.tencent.mobileqq",
        "com.eg.android.AlipayGphone",
        "com.alipay.android.app",
        "com.android.settings",
        "com.android.systemui",
        "com.android.keyguard",
        "com.miui.securitycenter",
        "com.miui.securityadd",
        "com.miui.pay",
        "com.xiaomi.payment"
    )
    private val BLOCKED_KEYWORDS = listOf(
        "bank", "icbc", "ccb", "abchina", "cmbchina", "unionpay",
        "alipay", "wallet", "payment", "password", "passwords", "vault", "keyguard"
    )

    fun isSensitivePackage(pkg: String?): Boolean {
        if (pkg.isNullOrBlank()) return false
        val lower = pkg.lowercase(Locale.ROOT)
        return lower in BLOCKED_EXACT || BLOCKED_KEYWORDS.any { lower.contains(it) }
    }
}
