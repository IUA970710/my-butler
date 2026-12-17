package com.example.butler.ui

import android.media.AudioAttributes
import android.media.SoundPool
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import android.view.HapticFeedbackConstants
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.exponentialDecay
import androidx.compose.animation.core.spring
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.pager.PageSize
import androidx.compose.foundation.pager.PagerDefaults
import androidx.compose.foundation.pager.PagerSnapDistance
import androidx.compose.foundation.pager.VerticalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.HapticFeedbackConstantsCompat
import com.example.butler.R
import kotlinx.coroutines.launch
import java.util.Locale
import kotlin.math.abs
import kotlin.random.Random

/**
 * A230 → A231：通用滚轮时间选择器（贴近 HyperOS 系统时钟滚轮手感），
 * 零新依赖 / 零 BOM 升级 / 零 desugaring（minSdk=24 不用 java.time）。
 *
 * A231 改造：由手写 detectVerticalDragGestures 步进器改为 VerticalPager 阻尼滚动——
 * 手指跟移 + 惯性衰减 + 无回弹吸附；滚动停止后才回调业务状态，避免中间值
 * 触发 cronForSlot / 闹钟重排。每跨一格触发轻震与短 tick 音，
 * 默认跟随系统触摸反馈/触摸音开关；TalkBack 下跳过震动。
 *
 * 契约：onTimeChange 回调的 (hour, minute) 恒在 0..23 / 0..59；两位补零由调用方做，
 * 本组件只负责「选中值」语义。虚拟超长页索引实现 wrap（23 上翻到 0），不会卡边界。
 */
@Composable
fun WheelTimePicker(
    hour: Int,
    minute: Int,
    onTimeChange: (hour: Int, minute: Int) -> Unit,
    modifier: Modifier = Modifier
) {
    val feedback = rememberWheelFeedback()
    Row(modifier, verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Center) {
        WheelColumn(label = "时", value = hour.coerceIn(0, 23), count = 24,
            onValueChange = { onTimeChange(it, minute) }, feedback = feedback)
        Text(":", color = MaterialTheme.colorScheme.onSurface,
            fontSize = 20.sp, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 2.dp))
        WheelColumn(label = "分", value = minute.coerceIn(0, 59), count = 60,
            onValueChange = { onTimeChange(hour, it) }, feedback = feedback)
    }
}

private const val WHEEL_VISIBLE_ROWS = 5
private val WheelRowHeight = 40.dp
private val WheelColumnWidth = 76.dp

/** 逐格反馈：轻震（API34 用更细颗粒的 SEGMENT_FREQUENT_TICK）+ 短 tick 音。 */
private class WheelFeedback(val tick: () -> Unit)

@Composable
private fun rememberWheelFeedback(): WheelFeedback {
    val context = LocalContext.current
    val view = LocalView.current
    val isRobolectric = Build.FINGERPRINT == "robolectric"

    val soundPool = remember(isRobolectric) {
        if (isRobolectric) null
        else runCatching {
            SoundPool.Builder()
                .setMaxStreams(4)
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_SONIFICATION)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build()
                )
                .build()
        }.getOrNull()
    }
    val tickId = remember(soundPool) { soundPool?.load(context, R.raw.wheel_tick, 1) ?: 0 }
    DisposableEffect(soundPool) {
        onDispose { soundPool?.release() }
    }

    val lastTickAt = remember { mutableStateOf(0L) }
    return remember(soundPool, tickId, context, view) {
        WheelFeedback(tick = {
            val now = SystemClock.elapsedRealtime()
            if (now - lastTickAt.value < 55L) return@WheelFeedback
            lastTickAt.value = now

            // TalkBack 开启时不震，避免与语音播报叠加干扰。
            val a11yOn = Settings.Secure.getInt(
                context.contentResolver, Settings.Secure.ACCESSIBILITY_ENABLED, 0
            ) == 1
            if (!a11yOn) {
                runCatching {
                    if (Build.VERSION.SDK_INT >= 34) {
                        view.performHapticFeedback(HapticFeedbackConstants.SEGMENT_FREQUENT_TICK)
                    } else {
                        view.performHapticFeedback(HapticFeedbackConstantsCompat.CLOCK_TICK)
                    }
                }
            }
            // 跟随系统「触摸提示音」开关；USAGE_ASSISTANCE_SONIFICATION 保证 Android 8+ 可出声。
            if (soundPool != null && tickId > 0 && Settings.System.getInt(
                    context.contentResolver, Settings.System.SOUND_EFFECTS_ENABLED, 1
                ) == 1
            ) {
                runCatching {
                    val rate = 0.96f + Random.nextFloat() * 0.08f
                    soundPool.play(tickId, 0.22f, 0.22f, 1, 0, rate)
                }
            }
        })
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun WheelColumn(
    label: String,
    value: Int,
    count: Int,
    onValueChange: (Int) -> Unit,
    feedback: WheelFeedback,
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    val scope = rememberCoroutineScope()
    // 从 int 中段取整倍数起步：虚拟页索引足够大，实际使用永远不会撞到边界。
    val pageBase = remember(count) { (Int.MAX_VALUE / 2 / count) * count }
    val pagerState = rememberPagerState(initialPage = pageBase + value, pageCount = { Int.MAX_VALUE })
    val curValue by rememberUpdatedState(value)
    val curChange by rememberUpdatedState(onValueChange)
    val curTick by rememberUpdatedState(feedback.tick)

    fun pageOf(v: Int): Int {
        val cur = wrapIndex(pagerState.currentPage - pageBase, count)
        return pagerState.currentPage - cur + v
    }
    fun target(absPage: Int) { scope.launch { pagerState.animateScrollToPage(absPage) } }
    fun step(delta: Int) { target(pageOf(wrapIndex(curValue + delta, count))) }

    // 外部值变化（预设/编辑回填）→ 同步滚到对应页，不触发额外写回。
    LaunchedEffect(value) {
        val cur = wrapIndex(pagerState.currentPage - pageBase, count)
        if (cur != value) pagerState.animateScrollToPage(pageOf(value))
    }

    // 每跨过一格给一次轻反馈（含拖动、fling、点击邻行、无障碍动作）。
    val reported = remember { mutableStateOf(wrapIndex(pagerState.currentPage - pageBase, count)) }
    LaunchedEffect(Unit) {
        snapshotFlow { pagerState.currentPage }.collect { page ->
            val v = wrapIndex(page - pageBase, count)
            if (v != reported.value) {
                reported.value = v
                curTick()
            }
        }
    }

    // 关键：滚动完全停止后才提交，避免中间值写回 slot / hour / minute 触发任务重排。
    LaunchedEffect(pagerState.isScrollInProgress) {
        if (!pagerState.isScrollInProgress) {
            val v = wrapIndex(pagerState.currentPage - pageBase, count)
            if (v != curValue) curChange(v)
        }
    }

    Box(
        modifier
            .width(WheelColumnWidth)
            .height(WheelRowHeight * WHEEL_VISIBLE_ROWS)
            .semantics {
                contentDescription = "$label ${twoDigits(curValue)}"
                stateDescription = "$label ${twoDigits(curValue)}"
                customActions = listOf(
                    CustomAccessibilityAction("增加$label") { step(1); true },
                    CustomAccessibilityAction("减少$label") { step(-1); true }
                )
            },
        contentAlignment = Alignment.Center
    ) {
        // 中心选中带：跟随主题（A225 深色低对比教训）。
        Box(
            Modifier.align(Alignment.Center)
                .size(width = WheelColumnWidth - 8.dp, height = WheelRowHeight)
                .clip(RoundedCornerShape(10.dp))
                .background(cs.surfaceVariant)
                .clearAndSetSemantics {}
        )
        VerticalPager(
            state = pagerState,
            modifier = Modifier.fillMaxSize(),
            pageSize = PageSize.Fixed(WheelRowHeight),
            contentPadding = PaddingValues(vertical = WheelRowHeight * ((WHEEL_VISIBLE_ROWS - 1) / 2)),
            beyondViewportPageCount = 3,
            flingBehavior = PagerDefaults.flingBehavior(
                state = pagerState,
                pagerSnapDistance = PagerSnapDistance.atMost(24),
                decayAnimationSpec = exponentialDecay<Float>(frictionMultiplier = 1.35f),
                snapAnimationSpec = spring(
                    stiffness = Spring.StiffnessMediumLow,
                    dampingRatio = Spring.DampingRatioNoBouncy
                ),
                snapPositionalThreshold = 0.35f
            )
        ) { page ->
            val v = wrapIndex(page - pageBase, count)
            val dist = abs(page - pagerState.currentPage).coerceAtMost(2)
            val alpha = when (dist) { 0 -> 1f; 1 -> 0.62f; else -> 0.34f }
            val fontSize = when (dist) { 0 -> 19.sp; 1 -> 16.sp; else -> 14.sp }
            Box(
                Modifier.fillMaxWidth().height(WheelRowHeight)
                    .alpha(alpha)
                    .clickable { target(page) }
                    .clearAndSetSemantics {},
                contentAlignment = Alignment.Center
            ) {
                Text(
                    twoDigits(v),
                    color = cs.onSurface,
                    fontSize = fontSize,
                    fontWeight = if (dist == 0) FontWeight.Bold else FontWeight.Normal,
                    textAlign = TextAlign.Center
                )
            }
        }
    }
}

/** 两位补零（00..59 / 00..23）。与 CloudTaskStore.parseSlot 的 HH:mm 口径一致。 */
internal fun twoDigits(v: Int): String = String.format(Locale.ROOT, "%02d", v)

/** 虚拟页索引 → 0..count-1；写成原表达式以锁死 wrap 契约。 */
private fun wrapIndex(v: Int, count: Int): Int = (v % count + count) % count
