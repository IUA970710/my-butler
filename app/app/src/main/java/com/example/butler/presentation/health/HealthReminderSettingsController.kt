package com.example.butler.presentation.health

import android.content.Context
import android.content.Intent
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.HealthReminderConfig
import com.example.butler.health.HealthReminderContextBuilder
import com.example.butler.health.HealthReminderDelivery
import com.example.butler.health.HealthReminderRules
import com.example.butler.health.HealthReminderWorker
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.ReminderDecision

/** 提醒规则设置页的状态、校验、预览与保存编排；界面只绑定字段并转发动作。 */
internal class HealthReminderSettingsController(context: Context) {
    private val ctx = context
    var saved by mutableStateOf(HealthStore.healthReminderConfig(ctx)); private set
    var draft by mutableStateOf(saved); private set
    var underClock by mutableStateOf(minText(saved.undereatAfterMinute)); private set
    var quietStart by mutableStateOf(minText(saved.quietStartMinute)); private set
    var quietEnd by mutableStateOf(minText(saved.quietEndMinute)); private set
    var inactivityDays by mutableStateOf(saved.inactivityDays.toString()); private set
    var recoveryDays by mutableStateOf(saved.recoveryLoadDays.toString()); private set
    var fatigueThreshold by mutableStateOf(saved.recoveryFatigueThreshold.toString()); private set
    var cooldown by mutableStateOf(saved.cooldownMinutes.toString()); private set
    var dailyCap by mutableStateOf(saved.maxPerTypePerDay.toString()); private set
    var actionError by mutableStateOf<String?>(null); private set
    var savedMessage by mutableStateOf<String?>(null); private set
    var preview by mutableStateOf<List<ReminderDecision>?>(null); private set
    var previewError by mutableStateOf<String?>(null); private set
    var confirmReset by mutableStateOf(false); private set
    var targets by mutableStateOf(HealthStore.dailyTargets(ctx)); private set

    private fun clearMessages() { actionError = null; savedMessage = null }

    private fun applySaved(c: HealthReminderConfig) {
        saved = c
        draft = c
        underClock = minText(c.undereatAfterMinute)
        quietStart = minText(c.quietStartMinute)
        quietEnd = minText(c.quietEndMinute)
        inactivityDays = c.inactivityDays.toString()
        recoveryDays = c.recoveryLoadDays.toString()
        fatigueThreshold = c.recoveryFatigueThreshold.toString()
        cooldown = c.cooldownMinutes.toString()
        dailyCap = c.maxPerTypePerDay.toString()
    }

    fun toggleOvereat() { draft = draft.copy(overeatEnabled = !draft.overeatEnabled); clearMessages() }
    fun toggleUndereat() { draft = draft.copy(undereatEnabled = !draft.undereatEnabled); clearMessages() }
    fun toggleInactivity() { draft = draft.copy(inactivityEnabled = !draft.inactivityEnabled); clearMessages() }
    fun toggleRecovery() { draft = draft.copy(recoveryEnabled = !draft.recoveryEnabled); clearMessages() }
    fun toggleQuiet() { draft = draft.copy(quietEnabled = !draft.quietEnabled); clearMessages() }

    fun updateUnderClock(v: String) { if (v.length <= 5) { underClock = v; clearMessages() } }
    fun updateQuietStart(v: String) { if (v.length <= 5) { quietStart = v; clearMessages() } }
    fun updateQuietEnd(v: String) { if (v.length <= 5) { quietEnd = v; clearMessages() } }
    fun updateInactivityDays(v: String) { if (v.length <= 2) { inactivityDays = v; clearMessages() } }
    fun updateRecoveryDays(v: String) { if (v.length <= 2) { recoveryDays = v; clearMessages() } }
    fun updateFatigueThreshold(v: String) { if (v.length <= 2) { fatigueThreshold = v; clearMessages() } }
    fun updateCooldown(v: String) { if (v.length <= 4) { cooldown = v; clearMessages() } }
    fun updateDailyCap(v: String) { if (v.length <= 2) { dailyCap = v; clearMessages() } }

    fun runPreview() {
        actionError = null; savedMessage = null; previewError = null
        try { preview = HealthReminderRules.evaluate(saved, HealthReminderContextBuilder.build(ctx, System.currentTimeMillis(), saved)) }
        catch (_: Exception) { preview = null; previewError = "读取当前本机记录失败，本次不判断也不发提醒" }
    }

    fun openNotificationSettings() {
        actionError = null; savedMessage = null
        try {
            ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            savedMessage = "已打开系统通知设置；返回后是否可提醒取决于系统权限，后台检查仍需规则已开启并保存。"
        } catch (_: Exception) {
            actionError = "此设备未能打开通知设置，请手动到系统应用设置允许衡序通知"
        }
    }

    fun requestReset() { confirmReset = true; clearMessages() }
    fun dismissReset() { confirmReset = false; actionError = null }

    fun confirmReset() {
        val r = HealthStore.resetHealthReminderConfig(ctx)
        if (r == HealthWriteResult.OK) {
            applySaved(HealthReminderConfig())
            confirmReset = false
            val arranged = HealthReminderWorker.sync(ctx)
            savedMessage = if (arranged) "已恢复默认并保留其它记录；四类均关闭，后台检查已取消。" else "已恢复默认并保留其它记录；规则全关不会投递，但后台检查取消请求未确认，请稍后重新保存关闭状态。"
        } else {
            actionError = healthWriteMessage(r, "提醒设置", "恢复默认")
            confirmReset = false
        }
    }

    fun save() {
        clearMessages()
        val ua = parseClock(underClock); val qs = parseClock(quietStart); val qe = parseClock(quietEnd)
        val days = inactivityDays.trim().toIntOrNull(); val rd = recoveryDays.trim().toIntOrNull(); val ft = fatigueThreshold.trim().toIntOrNull(); val cd = cooldown.trim().toIntOrNull(); val cap = dailyCap.trim().toIntOrNull()
        if (ua == null || qs == null || qe == null) actionError = "时间请用24小时制 HH:mm（00:00–23:59），例如21:00或07:30"
        else if (days == null || rd == null || ft == null || cd == null || cap == null) actionError = "天数、评分、分钟与次数必须是完整整数，不支持小数或留空"
        else {
            val candidate = draft.copy(undereatAfterMinute = ua, quietStartMinute = qs, quietEndMinute = qe, inactivityDays = days, recoveryLoadDays = rd, recoveryFatigueThreshold = ft, cooldownMinutes = cd, maxPerTypePerDay = cap)
            val issues = HealthReminderRules.validate(candidate)
            if (issues.isNotEmpty()) actionError = issues.first() else {
                val r = HealthStore.saveHealthReminderConfig(ctx, candidate)
                if (r == HealthWriteResult.OK) {
                    applySaved(candidate)
                    val any = candidate.overeatEnabled || candidate.undereatEnabled || candidate.inactivityEnabled || candidate.recoveryEnabled
                    val arranged = HealthReminderWorker.sync(ctx)
                    savedMessage = if (!arranged) "规则已保存到本机，但后台检查安排/取消失败；本次界面不保证周期检查生效，请稍后重新保存规则。预览仍只读。" else if (any) "规则已保存。" + HealthReminderDelivery.progressText(ctx) else "已保存到本机；四类提醒均关闭，并已取消后台提醒检查，不会发送系统通知。"
                } else actionError = healthWriteMessage(r, "提醒设置", "保存")
            }
        }
    }

    private companion object {
        fun minText(m: Int): String = (m / 60).toString().padStart(2, '0') + ":" + (m % 60).toString().padStart(2, '0')
        fun parseClock(s: String): Int? {
            val m = Regex("^([0-9]{2}):([0-9]{2})$").matchEntire(s.trim()) ?: return null
            val h = m.groupValues[1].toInt(); val min = m.groupValues[2].toInt()
            return if (h in 0..23 && min in 0..59) h * 60 + min else null
        }
    }
}
