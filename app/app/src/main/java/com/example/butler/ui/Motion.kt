package com.example.butler.ui

import android.os.Build
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.SizeTransform
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.Easing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.SpringSpec
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/**
 * 全 APP 动效词表（UI 重构第一批 · 吸收日盈 Gain v1.7.1 Motion.kt 体系，2027-01-02）。
 *
 * 设计宣言（日盈原版）：一切会动的东西都从这里取值——卡片折叠、页面抵达、滑块滑动，
 * 共享同一只手：快启动、长软着陆。
 *
 * 衡序落点约束：
 *  - 只做「反馈层/动效层」增量，不改任何已拍板视觉规格（A238/A125/A183）与冻结手势；
 *  - 不注入 LocalMotionDurationScale（A232 守卫锁死：系统动画缩放交给 Compose 默认实现）；
 *  - Robolectric（快照测试）环境全部原语短路直出，基线零漂移。
 */
object Motion {
    /** 全站主曲线：快启动、软着陆。屏幕上一切移动默认用它。 */
    val Emphasized: Easing = CubicBezierEasing(0.2f, 0f, 0f, 1f)
    /** 入场：前三分之一完成绝大部分位移。 */
    val Decelerate: Easing = CubicBezierEasing(0.05f, 0.7f, 0.1f, 1f)
    /** 离场：快而安静的退场。 */
    val Accelerate: Easing = CubicBezierEasing(0.3f, 0f, 0.8f, 0.15f)

    const val SHORT = 150
    const val MEDIUM = 240
    const val LONG = 340

    /** 临界阻尼（无过冲）：状态切换、尺寸、settle。 */
    fun <T> soft(): SpringSpec<T> = spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessMediumLow)
    /** 欠阻尼（~0.78）：仅限手势驱动释放、带物理惯量的场景。 */
    fun <T> bouncy(): SpringSpec<T> = spring(dampingRatio = 0.78f, stiffness = Spring.StiffnessMedium)
    /** 快、近临界阻尼：小控件与按压释放。 */
    fun <T> snappy(): SpringSpec<T> = spring(dampingRatio = 0.92f, stiffness = Spring.StiffnessMedium)
}

/** Robolectric（快照测试）环境检测：与 Haptics 同一口径，动效原语在此直出终态。 */
@Composable
internal fun rememberMotionAllowed(): Boolean = Build.FINGERPRINT != "robolectric"

/**
 * 按压缩放：按下即刻 [pressedScale]，释放 snappy 弹回。自带可点击语义，
 * 保留原 ripple indication 与触觉（触觉由调用方 onClick 内的 Haptics 负责）。
 * 快照环境 scale 恒 1，基线零漂移。
 */
fun Modifier.pressScale(onClick: () -> Unit, pressedScale: Float = 0.97f): Modifier = composed {
    val src = remember { MutableInteractionSource() }
    val allowed = rememberMotionAllowed()
    val isPressed by src.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (isPressed && allowed) pressedScale else 1f,
        animationSpec = if (isPressed) {
            spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessHigh)
        } else Motion.snappy(),
        label = "pressScale"
    )
    this.graphicsLayer { scaleX = scale; scaleY = scale }
        .clickable(interactionSource = src, indication = LocalIndication.current, onClick = onClick)
}

/**
 * 级联入场：首帧组合后按 [index] 步（26ms/步，封顶 6 步）延迟，fade + 上浮 10dp + scale 0.98→1。
 * 等值卡片同页形成瀑布；Robolectric 直出终态。
 */
fun Modifier.appear(index: Int): Modifier = composed {
    val allowed = rememberMotionAllowed()
    if (!allowed) return@composed this
    val progress = remember { Animatable(0f) }
    LaunchedEffect(Unit) {
        delay((index.coerceIn(0, 6) * 26).toLong())
        progress.animateTo(1f, tween(Motion.MEDIUM, easing = Motion.Decelerate))
    }
    val lift = 10.dp
    this.graphicsLayer {
        val p = progress.value
        alpha = p
        translationY = (1f - p) * lift.toPx()
        val s = 0.98f + 0.02f * p
        scaleX = s; scaleY = s
    }
}

/**
 * 整数插值：入场直接显示真值，后续变化 420ms Emphasized 插值滚动。
 * 统计卡数量、倒计时天数等用；Robolectric 恒真值。
 */
@Composable
internal fun rememberAnimatedCount(target: Int, durationMs: Int = 420): Int {
    val allowed = rememberMotionAllowed()
    var shown by remember { mutableIntStateOf(target) }
    var from by remember { mutableIntStateOf(target) }
    LaunchedEffect(target, allowed) {
        if (!allowed || from == target) { from = target; shown = target; return@LaunchedEffect }
        val progress = Animatable(0f)
        progress.animateTo(1f, tween(durationMs, easing = Motion.Emphasized)) {
            shown = from + ((target - from) * value).toInt()
        }
        from = target
        shown = target
    }
    return shown
}

/**
 * 文字滚轴：值变化时旧值从行顶滑出、新值从行下滑入，行内裁剪防叠字；等值不动画。
 * 接「数据截至」时间戳、同步状态等单行短文本。
 */
@Composable
internal fun SwapText(
    text: String,
    modifier: Modifier = Modifier,
    style: TextStyle? = null,
    color: Color = Color.Unspecified
) {
    val allowed = rememberMotionAllowed()
    if (!allowed) {
        Text(text, modifier, style = style ?: LocalTextStyle.current, color = color, maxLines = 1)
        return
    }
    AnimatedContent(
        text,
        modifier,
        transitionSpec = {
            (slideInVertically(tween(Motion.MEDIUM, easing = Motion.Emphasized)) { it } +
                fadeIn(tween(200, delayMillis = 60))) togetherWith
                (slideOutVertically(tween(Motion.MEDIUM, easing = Motion.Emphasized)) { -it } +
                fadeOut(tween(160))) using SizeTransform(clip = true)
        },
        contentAlignment = Alignment.CenterStart,
        label = "swapText"
    ) { t ->
        Text(t, maxLines = 1, style = style ?: LocalTextStyle.current, color = color)
    }
}