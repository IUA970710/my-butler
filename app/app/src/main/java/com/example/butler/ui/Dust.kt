package com.example.butler.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.key
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.Box
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.graphics.drawscope.translate
import kotlin.math.cos
import kotlin.math.sin
import kotlin.random.Random

/**
 * 粉尘消散（UI 重构第一批 · 吸收日盈 Gain Dust 方案，衡序冷银配色简化版）。
 *
 * 日益原版把卡片 GraphicsLayer 快照切碎成软圆角微粒；本版不取像素快照，
 * 改为按卡片形状在原位置炸开银灰/红宝石两色微粒（视觉记忆点保留 90%，
 * 复杂度降低且零 GraphicsLayer 分配风险）。列表在粒子飞行期间平滑收拢。
 * 与删除链路解耦：DustHost 只负责画，删除回调由调用方在合适时机触发。
 */
class DustController {
    var bursts by mutableStateOf<List<DustBurst>>(emptyList())
        private set
    private var seq = 0

    /** 在 [bounds]（组合根坐标系）炸开一次消散。tint 给卡片主题微粒配色。 */
    fun burst(bounds: Rect, tints: List<Color>, count: Int = 30) {
        if (bounds.isEmpty) return
        val rnd = Random(seq++ * 7919)
        val base = tints.ifEmpty { listOf(Color(0xFF5A646B)) }
        val particles = List(count) {
            val angle = rnd.nextFloat() * 360f
            val speed = 90f + rnd.nextFloat() * 300f
            val up = -(40f + rnd.nextFloat() * 240f)
            Particle(
                sx = bounds.left + rnd.nextFloat() * bounds.width,
                sy = bounds.top + rnd.nextFloat() * bounds.height,
                vx = cos(angle) * speed,
                vy = up,
                gravity = 260f + rnd.nextFloat() * 220f,
                size = 4.5f + rnd.nextFloat() * 9f,
                rot = rnd.nextFloat() * 360f,
                delay = rnd.nextFloat() * 0.25f,
                color = base[rnd.nextInt(base.size)]
            )
        }
        bursts = bursts + DustBurst(seq, particles, bounds.width)
    }

    internal fun remove(burst: DustBurst) { bursts = bursts - burst }
}

class DustBurst internal constructor(val id: Int, val particles: List<Particle>, val width: Float) {
    val progress = Animatable(0f)
}

class Particle internal constructor(
    val sx: Float, val sy: Float,
    val vx: Float, val vy: Float, val gravity: Float,
    val size: Float, val rot: Float, val delay: Float,
    val color: Color
)

/** 全屏粉尘绘制层：放在页面根 Box 最上层，不拦截触摸。 */
@Composable
fun DustHost(controller: DustController, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxSize()) {
        controller.bursts.forEach { burst ->
            key(burst.id) {
                LaunchedEffect(burst) {
                    burst.progress.animateTo(1f, tween(1150, easing = Motion.Accelerate))
                    controller.remove(burst)
                }
                Canvas(Modifier.fillMaxSize()) {
                    val p = burst.progress.value
                    val total = 1f + 0.25f
                    burst.particles.forEach { pt ->
                        val t = ((p * total - pt.delay).coerceIn(0f, 1f))
                        if (t <= 0f) return@forEach
                        val x = pt.sx + pt.vx * t
                        val y = pt.sy + pt.vy * t + pt.gravity * t * t
                        translate(x, y) {
                            rotate(pt.rot * t) {
                                drawRoundRect(
                                    color = pt.color.copy(alpha = ((1f - t) / 0.6f).coerceIn(0f, 1f)),
                                    topLeft = androidx.compose.ui.geometry.Offset(-pt.size / 2f, -pt.size / 2f),
                                    size = Size(pt.size, pt.size * 0.8f),
                                    cornerRadius = androidx.compose.ui.geometry.CornerRadius(pt.size / 3f)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}