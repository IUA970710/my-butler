package com.example.butler.ui

import android.content.Context
import android.os.Build
import android.provider.Settings
import android.view.View
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.core.view.HapticFeedbackConstantsCompat

/**
 * A232（第一批高级交互）：分层触觉反馈封装。
 *
 * 复用 A231 滚轮已验证的震动通道（view.performHapticFeedback），
 * 把「成功 / 失败 / 开关 / 轻触」四类操作语义统一到一个入口，避免各页面各写一套。
 *
 * 设计约束（延续 A225/A231 教训）：
 *  - 语义常量全部取 HapticFeedbackConstantsCompat（API30+ 用 CONFIRM/REJECT/TOGGLE，
 *    低版本由 AndroidX 自动降级），比裸 HapticFeedbackConstants 更安全。
 *  - 遵循系统触摸反馈开关：flags=0，系统关了触摸反馈就不震，不强制。
 *  - TalkBack 开启时跳过：避免与语音播报叠加干扰。
 *  - 零新依赖 / 零 BOM 升级 / 零 desugaring（minSdk=24 不用 java.time）。
 *  - Robolectric（快照测试）环境 no-op，不弹真震动。
 *
 * 注意：本封装只负责「点按确认级」轻反馈，逐格滚轮 tick 仍走 WheelTimePicker 自己的
 * 55ms 节流通道（两种语义不同，不合并，避免破坏 A231 已验收的手感）。
 */
internal class Haptics(
    private val view: View?,
    private val context: Context,
    private val enabled: Boolean
) {
    /** 操作成功：保存成功、删除成功、刷新到新数据。 */
    fun confirm() = fire(HapticFeedbackConstantsCompat.CONFIRM)

    /** 操作失败：保存失败、读取失败、校验不通过。 */
    fun reject() = fire(HapticFeedbackConstantsCompat.REJECT)

    /** 开关切换：任务启用/停用、主题切换。on=true 用 TOGGLE_ON，false 用 TOGGLE_OFF。 */
    fun toggle(on: Boolean) = fire(
        if (on) HapticFeedbackConstantsCompat.TOGGLE_ON else HapticFeedbackConstantsCompat.TOGGLE_OFF
    )

    /** 轻触：进入编辑、展开更多等中性操作。 */
    fun impact() = fire(HapticFeedbackConstantsCompat.CLOCK_TICK)

    private fun fire(kind: Int) {
        val v = view ?: return
        if (!enabled) return
        // TalkBack 开启时不震，避免语音播报叠加（A231 同款判断）。
        val a11yOn = runCatching {
            Settings.Secure.getInt(context.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 0) == 1
        }.getOrDefault(false)
        if (a11yOn) return
        // flags=0 → 完全遵循系统「触摸反馈」开关；用户关了就不震。
        runCatching { v.performHapticFeedback(kind, 0) }
    }
}

/** 在 Composable 中取得操作级震动入口；Robolectric 下自动 no-op。 */
@Composable
internal fun rememberHaptics(): Haptics {
    val view = LocalView.current
    val context = LocalContext.current
    return remember(view, context) {
        Haptics(
            view = view,
            context = context,
            enabled = Build.FINGERPRINT != "robolectric"
        )
    }
}
