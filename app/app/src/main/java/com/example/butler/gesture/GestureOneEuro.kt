package com.example.butler.gesture

import kotlin.math.abs
import kotlin.math.min

/**
 * Casiez et al. CHI 2012 One Euro Filter：静止高平滑、快速运动低延迟。
 * 关键点级滤波，用于 21 点 x/y 在算 ratios 前降噪，减少运动模糊导致的误判。
 */
class OneEuroFilter(
    private val minCutoff: Float = 1.0f,
    private val beta: Float = 0.05f,
    private val dCutoff: Float = 1.0f
) {
    private var initialized = false
    private var prevValue = 0f
    private var prevDeriv = 0f

    fun filter(value: Float, dtSec: Float): Float {
        val dt = if (dtSec.isFinite() && dtSec > 0f) min(dtSec, 0.25f) else 1f / 30f
        if (!initialized) {
            initialized = true
            prevValue = value
            prevDeriv = 0f
            return value
        }
        val deriv = (value - prevValue) / dt
        val ed = alpha(dCutoff, dt) * deriv + (1f - alpha(dCutoff, dt)) * prevDeriv
        val cutoff = minCutoff + beta * abs(ed)
        val out = alpha(cutoff, dt) * value + (1f - alpha(cutoff, dt)) * prevValue
        prevValue = out
        prevDeriv = ed
        return out
    }

    fun reset() {
        initialized = false
        prevValue = 0f
        prevDeriv = 0f
    }

    private fun alpha(cutoff: Float, dt: Float): Float {
        val tau = 1f / (2f * Math.PI.toFloat() * cutoff)
        return 1f / (1f + tau / dt)
    }
}

/** 21 点关键点滤波；landmarks=0 的帧由调用方 reset()，不污染滤波器状态。 */
class GestureLandmarkFilter(
    private val minCutoff: Float = 1.0f,
    private val beta: Float = 0.05f,
    private val dCutoff: Float = 1.0f
) {
    private val filters = Array(21) { OneEuroFilter(minCutoff, beta, dCutoff) to OneEuroFilter(minCutoff, beta, dCutoff) }
    private var lastTimestampMs = -1L

    fun filter(points: List<Pair<Float, Float>>, timestampMs: Long): List<Pair<Float, Float>> {
        if (points.size < 21) return points
        val dtSec = if (lastTimestampMs < 0L) 1f / 30f else (timestampMs - lastTimestampMs) / 1000f
        lastTimestampMs = timestampMs
        return points.take(21).mapIndexed { i, p ->
            val (fx, fy) = filters[i]
            fx.filter(p.first, dtSec) to fy.filter(p.second, dtSec)
        }
    }

    fun reset() {
        filters.forEach { (fx, fy) -> fx.reset(); fy.reset() }
        lastTimestampMs = -1L
    }
}
