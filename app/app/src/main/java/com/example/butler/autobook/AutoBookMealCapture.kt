package com.example.butler.autobook

/** 手动明细识别请求状态：只在用户点按钮后短暂待命，一旦更新最近一笔外卖流水立即消费。 */
enum class MealCaptureState { IDLE, ARMED, COMPLETED, EXPIRED }

/**
 * 进程内一次性请求，不落盘、不联网。与 AutoBookService 同进程；由设置页按钮 arm，
 * 无障碍服务在用户切到外卖订单明细页时只对当屏读取一次并更新最近一笔流水，绝不后台偷读其他 App。
 */
object AutoBookMealCapture {
    const val WINDOW_MS = 120_000L
    private var armedUntilMs = 0L
    private var completedAtMs = 0L

    @Synchronized fun arm(now: Long = System.currentTimeMillis()): Long {
        armedUntilMs = now + WINDOW_MS
        completedAtMs = 0L
        return armedUntilMs
    }

    @Synchronized fun isArmed(now: Long = System.currentTimeMillis()): Boolean =
        armedUntilMs > 0L && now <= armedUntilMs

    @Synchronized fun finish(now: Long = System.currentTimeMillis()): Boolean {
        if (armedUntilMs <= 0L || now > armedUntilMs) return false
        armedUntilMs = 0L
        completedAtMs = now
        return true
    }

    @Synchronized fun clear() {
        armedUntilMs = 0L
        completedAtMs = 0L
    }

    @Synchronized fun state(now: Long = System.currentTimeMillis()): MealCaptureState = when {
        armedUntilMs > 0L && now <= armedUntilMs -> MealCaptureState.ARMED
        armedUntilMs > 0L -> MealCaptureState.EXPIRED
        completedAtMs > 0L -> MealCaptureState.COMPLETED
        else -> MealCaptureState.IDLE
    }
}
