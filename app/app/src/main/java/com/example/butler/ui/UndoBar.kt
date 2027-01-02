package com.example.butler.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.data.LocalTask
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs

/**
 * 删除撤销条（UI 重构第一批 · 吸收日盈 Gain UndoBar 口径，等价替换原 AlertDialog）。
 *
 * 形态：磨砂小胶囊（非全宽），底部滑入；倒计时环走完自动消失（撤销窗口 5s）；
 * 横滑甩出可提前关闭。语义与原弹窗一致（撤销 / 确定），但不再阻塞全屏——
 * 列表在撤销窗口内保持可读。删除回调仍走 AppRootController.deleteLocal /
 * undoDeleteLocal / dismissUndoLocal 原链路，控制器零改动。
 * Robolectric 环境动画直出（本地任务撤销快照口径不变）。
 */
private const val UNDO_MS = 5000L
private val UndoBarBg = Color(0xF2272D32)
private val UndoBarLine = Color(0xFF4A5560)
private val UndoBarInk = Color(0xFFE6EBE9)
private val UndoBarSilver = Color(0xFFCFD5D9)
private val UndoBarTrack = Color(0xFF3A4249)

@Composable
internal fun UndoBarHost(
    deleted: LocalTask?,
    onUndo: () -> Unit,
    onDismiss: () -> Unit,
    undoLabel: String = "撤销",
    modifier: Modifier = Modifier
) {
    Box(modifier.fillMaxSize(), contentAlignment = Alignment.BottomCenter) {
        AnimatedVisibility(
            visible = deleted != null,
            enter = slideInVertically(tween(Motion.MEDIUM, easing = Motion.Emphasized)) { it } +
                fadeIn(tween(Motion.MEDIUM, easing = Motion.Emphasized)),
            exit = slideOutVertically(tween(Motion.SHORT, easing = Motion.Accelerate)) { it } +
                fadeOut(tween(Motion.SHORT))
        ) {
            // 退场动画期间保留最后一条已删除内容，避免文本闪空。
            var shown by remember { mutableStateOf(deleted) }
            LaunchedEffect(deleted) { if (deleted != null) shown = deleted }
            // 倒计时环：每次新删除重置为满环，5s 线性走空；走完自动关闭（撤销窗口结束）。
            val ring = remember { Animatable(1f) }
            val dragX = remember { Animatable(0f) }
            val scope = rememberCoroutineScope()
            LaunchedEffect(shown?.id) {
                if (shown != null) {
                    ring.snapTo(1f); dragX.snapTo(0f)
                    ring.animateTo(0f, tween(UNDO_MS.toInt(), easing = LinearEasing))
                    onDismiss()
                }
            }
            UndoBar(
                text = shown?.let { "已删除「${it.name}」" }.orEmpty(),
                ringProgress = ring.value,
                dragX = dragX.value,
                onDrag = { dx -> scope.launch { dragX.snapTo(dragX.value + dx) } },
                onDragEnd = {
                    if (abs(dragX.value) > 80f) onDismiss()
                    else scope.launch { dragX.animateTo(0f, Motion.snappy()) }
                },
                onUndo = { onUndo() },
                undoLabel = undoLabel
            )
        }
    }
}

@Composable
private fun UndoBar(
    text: String,
    ringProgress: Float,
    dragX: Float,
    onDrag: (Float) -> Unit,
    onDragEnd: () -> Unit,
    onUndo: () -> Unit,
    undoLabel: String,
) {
    val haptics = rememberHaptics()
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp)
            .graphicsLayer { translationX = dragX }
            .pointerInput(Unit) {
                detectHorizontalDragGestures(
                    onHorizontalDrag = { change, amount -> change.consume(); onDrag(amount) },
                    onDragEnd = { onDragEnd() },
                    onDragCancel = { onDragEnd() }
                )
            }
            .clip(RoundedCornerShape(999.dp))
            .background(UndoBarBg)
            .border(1.dp, UndoBarLine, RoundedCornerShape(999.dp))
            .heightIn(min = 44.dp)
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        // 倒计时环：撤销窗口剩余量。
        Canvas(Modifier.size(20.dp)) {
            drawCircle(color = UndoBarTrack, radius = size.minDimension / 2f, style = Stroke(width = 3f))
            drawArc(
                color = UndoBarSilver,
                startAngle = -90f, sweepAngle = 360f * ringProgress.coerceIn(0f, 1f), useCenter = false,
                style = Stroke(width = 3f, cap = StrokeCap.Round)
            )
        }
        Spacer(Modifier.size(10.dp))
        Text(text, fontSize = 13.sp, color = UndoBarInk, maxLines = 1)
        Spacer(Modifier.weight(1f))
        Text(
            undoLabel,
            fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
            color = UndoBarSilver,
            modifier = Modifier.pressScale(onClick = { haptics.confirm(); onUndo() })
        )
    }
}