package com.example.butler.presentation.health

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.SupplementIntakeRules
import com.example.butler.health.SupplementReminderCoordinator
import com.example.butler.health.SupplementReminderScheduler

/** 补剂打卡页状态与写入编排；界面只负责渲染这些状态并转发用户动作。 */
internal class SupplementIntakeController(context: Context) {
    private val ctx = context
    var day by mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())); private set
    var notice by mutableStateOf<String?>(null); private set
    var reminderOn by mutableStateOf(HealthStore.supplementReminderEnabled(ctx)); private set
    var items by mutableStateOf(HealthStore.supplementLibrary(ctx)); private set
    var logs by mutableStateOf(HealthStore.supplementLogs(ctx)); private set
    var summary by mutableStateOf(SupplementIntakeRules.summarize(day, items, logs)); private set

    private fun refresh() {
        items = HealthStore.supplementLibrary(ctx)
        logs = HealthStore.supplementLogs(ctx)
        summary = SupplementIntakeRules.summarize(day, items, logs)
    }

    fun dailySummary(): String = SupplementIntakeRules.dailySummary(day, items, logs)

    fun shiftDay(delta: Int) {
        day = SupplementIntakeRules.shiftDay(day, delta)
        notice = null
        summary = SupplementIntakeRules.summarize(day, items, logs)
    }

    fun setReminder(want: Boolean) {
        notice = null
        when {
            want && !SupplementReminderScheduler.notificationsAllowed(ctx) ->
                notice = "尚未允许通知：请先在系统设置允许衡序通知，提醒尚未开启。"
            want && !SupplementReminderScheduler.canScheduleExact(ctx) ->
                notice = "尚未允许精确闹钟：请先在系统设置允许衡序闹钟，提醒尚未开启。"
            else -> {
                val r = SupplementReminderCoordinator.setEnabled(ctx, want)
                if (r == HealthWriteResult.OK) reminderOn = want
                else notice = "提醒开关未能保存或尚未授权，当前仍未开启，请重试。"
            }
        }
    }

    fun logTaken(itemId: String) {
        notice = null
        val r = HealthStore.logSupplementTaken(ctx, itemId, day, System.currentTimeMillis())
        if (r == HealthWriteResult.OK) refresh() else notice = healthWriteMessage(r, "补剂打卡", "打卡")
    }

    fun removeTaken(itemId: String) {
        notice = null
        val r = HealthStore.removeSupplementTaken(ctx, day, itemId)
        if (r == HealthWriteResult.OK) refresh() else notice = healthWriteMessage(r, "补剂打卡", "撤销")
    }
}
