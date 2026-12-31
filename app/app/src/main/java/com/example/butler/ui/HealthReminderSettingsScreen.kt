package com.example.butler.ui

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.LocalAppDark
import com.example.butler.health.*

private fun minText(m: Int): String = (m / 60).toString().padStart(2, '0') + ":" + (m % 60).toString().padStart(2, '0')
private fun parseClock(s: String): Int? {
    val m = Regex("^([0-9]{2}):([0-9]{2})$").matchEntire(s.trim()) ?: return null
    val h = m.groupValues[1].toInt(); val min = m.groupValues[2].toInt()
    return if (h in 0..23 && min in 0..59) h * 60 + min else null
}

/**
 * P5 用户可调提醒设置真实界面。
 * 本页保存规则后仅安排系统周期检查；预览不发送通知。是否投递由权限、有效记录与规则决定，不自动改用户营养目标。
 */
@Composable
fun HealthReminderSettingsScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    var saved by remember { mutableStateOf(HealthStore.healthReminderConfig(ctx)) }
    var draft by remember(saved) { mutableStateOf(saved) }
    var underClock by remember(saved) { mutableStateOf(minText(saved.undereatAfterMinute)) }
    var quietStart by remember(saved) { mutableStateOf(minText(saved.quietStartMinute)) }
    var quietEnd by remember(saved) { mutableStateOf(minText(saved.quietEndMinute)) }
    var inactivityDays by remember(saved) { mutableStateOf(saved.inactivityDays.toString()) }
    var recoveryDays by remember(saved) { mutableStateOf(saved.recoveryLoadDays.toString()) }
    var fatigueThreshold by remember(saved) { mutableStateOf(saved.recoveryFatigueThreshold.toString()) }
    var cooldown by remember(saved) { mutableStateOf(saved.cooldownMinutes.toString()) }
    var dailyCap by remember(saved) { mutableStateOf(saved.maxPerTypePerDay.toString()) }
    var actionError by remember { mutableStateOf<String?>(null) }
    var savedMessage by remember { mutableStateOf<String?>(null) }
    var preview by remember { mutableStateOf<List<ReminderDecision>?>(null) }
    var previewError by remember { mutableStateOf<String?>(null) }
    var confirmReset by remember { mutableStateOf(false) }
    val targets = remember { HealthStore.dailyTargets(ctx) }

    fun toggleOvereat() { draft = draft.copy(overeatEnabled = !draft.overeatEnabled); actionError = null; savedMessage = null }
    fun toggleUndereat() { draft = draft.copy(undereatEnabled = !draft.undereatEnabled); actionError = null; savedMessage = null }
    fun toggleInactivity() { draft = draft.copy(inactivityEnabled = !draft.inactivityEnabled); actionError = null; savedMessage = null }
    fun toggleRecovery() { draft = draft.copy(recoveryEnabled = !draft.recoveryEnabled); actionError = null; savedMessage = null }
    fun toggleQuiet() { draft = draft.copy(quietEnabled = !draft.quietEnabled); actionError = null; savedMessage = null }

    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp)); AppBackButton(onBack = onBack); Spacer(Modifier.height(2.dp))
            Text("提醒规则设置", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(3.dp))
            Text("由你开启才检查提醒 · 默认全关 · 阈值可调 · 不是医疗处方", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 18.dp)) {
                Text("保存并开启规则后会安排系统周期检查（间隔至少15分钟，可能因省电/后台限制延迟，不是准点闹钟）；预览本身不发通知。还需在系统设置允许衡序通知，未授权或关闭时不投递。连续训练天数与自我疲劳由你在训练页的恢复自述中手动填写；手环恢复数据尚未接入，填写自述不会立即触发通知。", fontSize = 12.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.fillMaxWidth().background(cs.surfaceVariant.copy(alpha=0.45f), RoundedCornerShape(10.dp)).padding(10.dp).testTag("reminder_not_wired_notice"))
                Spacer(Modifier.height(7.dp))
                Text(HealthReminderConfig.EXPLANATION, fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)

                ReminderSection("吃多提示", "当天已记录的热量、碳水、蛋白质或脂肪任一项超过你设置的上限时，可按你的规则提醒。", draft.overeatEnabled, "rem_enable_overeat", ::toggleOvereat, pal, cs) {
                    val limit = if (targets.enabled && targets.kcalMax > 0) trimNum(targets.kcalMax) + " kcal" else "尚未设置有效上限"
                    Text("你的热量上限：" + limit + "。在这里只读取营养目标；要改上下限请到摄入目标设置，提醒页不偷偷改你的目标。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                }
                ReminderSection("吃少提示", "到达你设定的一天核对时刻后，已记录的热量或任一宏量低于你设置的下限才提示；摄入未知不判断。", draft.undereatEnabled, "rem_enable_undereat", ::toggleUndereat, pal, cs) {
                    val lower = if (targets.enabled && targets.kcalMin > 0) trimNum(targets.kcalMin) + " kcal" else "尚未设置有效下限"
                    Text("你的热量下限：" + lower + "。核对时刻（HH:mm）：", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(4.dp))
                    ReminderField(underClock, { if (it.length <= 5) { underClock = it; actionError = null; savedMessage = null } }, "每天最早核对时刻", "rem_undereat_after", cs)
                }
                ReminderSection("久未训练提示", "只从最后一次真实记录的训练算起；没有历史训练记录时不推断“久未训练”。", draft.inactivityEnabled, "rem_enable_inactivity", ::toggleInactivity, pal, cs) {
                    Text("距上次训练达到多少天时提示（1–60天）：", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(4.dp))
                    ReminderField(inactivityDays, { if (it.length <= 2) { inactivityDays = it; actionError = null; savedMessage = null } }, "久未训练天数", "rem_inactivity_days", cs, "天")
                }
                ReminderSection("恢复休息提示", "必须同时达到“连续训练天数”和“你自己感到的疲劳”两个门槛；缺任一项都不提示，更不会凭一天饮食或步数下结论。", draft.recoveryEnabled, "rem_enable_recovery", ::toggleRecovery, pal, cs) {
                    Text("连续训练天数门槛（2–14天）：", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(4.dp))
                    ReminderField(recoveryDays, { if (it.length <= 2) { recoveryDays = it; actionError = null; savedMessage = null } }, "连续训练天数", "rem_recovery_days", cs, "天")
                    Spacer(Modifier.height(5.dp))
                    Text("自我疲劳评分门槛（0–10，越高越疲劳；默认7，可调）：", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(4.dp))
                    ReminderField(fatigueThreshold, { if (it.length <= 2) { fatigueThreshold = it; actionError = null; savedMessage = null } }, "自我疲劳评分", "rem_fatigue_threshold", cs, "/10")
                    Spacer(Modifier.height(4.dp))
                    Text("恢复提醒只是按你设定的保守规则建议考虑休息或降低强度；不是医疗诊断，也不会替代医生。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant)
                }

                Text("不打扰与频次（用户可调）", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface, modifier = Modifier.padding(top = 6.dp))
                ReminderSection("静默时段", "跨午夜也可，例如22:00到07:00；开始与结束不能相同。关闭后不使用静默。", draft.quietEnabled, "rem_enable_quiet", ::toggleQuiet, pal, cs) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        ReminderField(quietStart, { if (it.length <= 5) { quietStart = it; actionError = null; savedMessage = null } }, "开始 HH:mm", "rem_quiet_start", cs, modifier = Modifier.weight(1f))
                        ReminderField(quietEnd, { if (it.length <= 5) { quietEnd = it; actionError = null; savedMessage = null } }, "结束 HH:mm", "rem_quiet_end", cs, modifier = Modifier.weight(1f))
                    }
                }
                Text("同类提醒最短间隔（分钟，0–1440；0表示不设冷却）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
                Spacer(Modifier.height(4.dp))
                ReminderField(cooldown, { if (it.length <= 4) { cooldown = it; actionError = null; savedMessage = null } }, "冷却分钟", "rem_cooldown", cs, "分钟")
                Spacer(Modifier.height(5.dp))
                Text("每类提醒每天最多次数（1–24；各类分别计数）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                ReminderField(dailyCap, { if (it.length <= 2) { dailyCap = it; actionError = null; savedMessage = null } }, "每日同类上限", "rem_daily_cap", cs, "次")

                Spacer(Modifier.height(8.dp))
                EditorStatus(actionError, actionError != null, pal, cs)
                savedMessage?.let { Text(it, fontSize = 12.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium, color = pal.accentText, modifier = Modifier.padding(bottom = 5.dp).testTag("reminder_saved_message")) }
                Text("默认数值只是可恢复的保守起点，不是官方诊断截点。每周成人活动基线参考WHO（150–300分钟中等强度或75–150分钟高强度有氧，并至少2天肌肉强化）；恢复需综合连续多天负荷与主观疲劳等，本应用不将未达标当疾病，也不凭单日数据推断过度训练。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 7.dp).testTag("reminder_evidence_note"))

                HealthOutlinedButton("按已保存规则和当前记录预览（不发通知）", {
                    actionError = null; savedMessage = null; previewError = null
                    try { preview = HealthReminderRules.evaluate(saved, HealthReminderContextBuilder.build(ctx, System.currentTimeMillis(), saved)) } catch (_: Exception) { preview = null; previewError = "读取当前本机记录失败，本次不判断也不发提醒" }
                }, Modifier.fillMaxWidth().testTag("reminder_preview"))
                if (preview != null) Column(Modifier.fillMaxWidth().padding(top=5.dp, bottom=3.dp).testTag("reminder_preview_result")) {
                    Text("本次预览仅判断是否建议提醒，不会发通知，也不写入已提醒记录。", fontSize=11.sp, lineHeight=16.sp, color=cs.onSurfaceVariant, modifier=Modifier.padding(bottom=3.dp))
                    for (d in preview!!) Text(reminderLabel(d.type) + "：" + reminderDecisionLabel(d.status) + " · " + d.reason, fontSize=11.5.sp, lineHeight=17.sp, color=if(d.status==ReminderDecisionStatus.SEND) pal.accentText else cs.onSurfaceVariant, modifier=Modifier.padding(vertical=1.dp).testTag("reminder_preview_"+d.type.name))
                }
                previewError?.let { Text(it, fontSize=11.5.sp, color=cs.error, modifier=Modifier.padding(bottom=3.dp).testTag("reminder_preview_error")) }
                HealthOutlinedButton("打开系统通知权限/状态设置", { actionError = null; savedMessage = null; try { ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); savedMessage = "已打开系统通知设置；返回后是否可提醒取决于系统权限，后台检查仍需规则已开启并保存。" } catch (_: Exception) { actionError = "此设备未能打开通知设置，请手动到系统应用设置允许衡序通知" } }, Modifier.fillMaxWidth().testTag("reminder_notification_settings"))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    HealthOutlinedButton("恢复默认", { confirmReset = true; actionError = null; savedMessage = null }, Modifier.weight(0.85f).testTag("reminder_reset"))
                    HealthPrimaryButton("保存设置", {
                        actionError = null; savedMessage = null
                        val ua = parseClock(underClock); val qs = parseClock(quietStart); val qe = parseClock(quietEnd)
                        val days = inactivityDays.trim().toIntOrNull(); val rd = recoveryDays.trim().toIntOrNull(); val ft = fatigueThreshold.trim().toIntOrNull(); val cd = cooldown.trim().toIntOrNull(); val cap = dailyCap.trim().toIntOrNull()
                        if (ua == null || qs == null || qe == null) actionError = "时间请用24小时制 HH:mm（00:00–23:59），例如21:00或07:30"
                        else if (days == null || rd == null || ft == null || cd == null || cap == null) actionError = "天数、评分、分钟与次数必须是完整整数，不支持小数或留空"
                        else {
                            val candidate = draft.copy(undereatAfterMinute=ua, quietStartMinute=qs, quietEndMinute=qe, inactivityDays=days, recoveryLoadDays=rd, recoveryFatigueThreshold=ft, cooldownMinutes=cd, maxPerTypePerDay=cap)
                            val issues = HealthReminderRules.validate(candidate)
                            if (issues.isNotEmpty()) actionError = issues.first() else {
                                val r = HealthStore.saveHealthReminderConfig(ctx, candidate)
                                if (r == HealthWriteResult.OK) { saved = candidate; val any=candidate.overeatEnabled||candidate.undereatEnabled||candidate.inactivityEnabled||candidate.recoveryEnabled; val arranged=HealthReminderWorker.sync(ctx); savedMessage = if (!arranged) "规则已保存到本机，但后台检查安排/取消失败；本次界面不保证周期检查生效，请稍后重新保存规则。预览仍只读。" else if (any) "规则已保存。" + HealthReminderDelivery.progressText(ctx) else "已保存到本机；四类提醒均关闭，并已取消后台提醒检查，不会发送系统通知。" } else actionError = HealthNutritionTokens.writeMessage(r, "提醒设置", "保存")
                            }
                        }
                    }, Modifier.weight(1.15f).testTag("reminder_save"))
                }
                Spacer(Modifier.height(10.dp)); LocalFoot("提醒规则只写本机 butler_health_v1，不改营养目标、不写财务或云；实际提醒由系统调度，仅当规则开启、权限允许、记录完整且命中条件且不在静默/冷却/日上限内时尝试投递；投递意图落本机，不代表用户已看见。")
            }
        }
    }
    if (confirmReset) HealthBottomSheet(onDismiss = { confirmReset = false }) {
        SheetHandle(pal)
        Text("恢复默认提醒设置？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(8.dp))
        Text("将把四类提醒恢复为全部关闭，核对时刻、静默、冷却和各类阈值恢复保守起点；不会改你的热量/营养目标、身体数据、训练或消费记录，也不会删除已保存的提醒证据。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(10.dp)); EditorStatus(actionError, actionError != null, pal, cs); Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("保留当前", { confirmReset = false; actionError = null }, Modifier.weight(1f).testTag("reminder_reset_cancel"))
            HealthPrimaryButton("确认恢复默认", {
                val r = HealthStore.resetHealthReminderConfig(ctx)
                if (r == HealthWriteResult.OK) { saved = HealthReminderConfig(); confirmReset = false; val arranged=HealthReminderWorker.sync(ctx); savedMessage = if(arranged) "已恢复默认并保留其它记录；四类均关闭，后台检查已取消。" else "已恢复默认并保留其它记录；规则全关不会投递，但后台检查取消请求未确认，请稍后重新保存关闭状态。" } else { actionError = HealthNutritionTokens.writeMessage(r, "提醒设置", "恢复默认"); confirmReset = false }
            }, Modifier.weight(1f).testTag("reminder_reset_confirm"))
        }
    }
}

private fun reminderLabel(t: ReminderType): String = when (t) { ReminderType.OVEREAT -> "吃多提示"; ReminderType.UNDEREAT -> "吃少提示"; ReminderType.EXERCISE_DUE -> "久未训练提示"; ReminderType.REST_DUE -> "恢复休息提示"; else -> "提醒" }
private fun reminderDecisionLabel(s: ReminderDecisionStatus): String = when (s) { ReminderDecisionStatus.SEND -> "规则上建议提醒"; ReminderDecisionStatus.SKIP_DISABLED -> "未开启"; ReminderDecisionStatus.SKIP_NOT_DUE -> "尚未达到你的条件"; ReminderDecisionStatus.SKIP_INSUFFICIENT_DATA -> "数据不足或无效，不判断"; ReminderDecisionStatus.SKIP_NO_TARGET -> "未设有效目标"; ReminderDecisionStatus.SKIP_QUIET -> "处于你的静默时段"; ReminderDecisionStatus.SKIP_COOLDOWN -> "同类冷却未满"; ReminderDecisionStatus.SKIP_DAILY_CAP -> "已达每日次数上限" }

@Composable
private fun ReminderSection(title: String, desc: String, enabled: Boolean, tag: String, onToggle: () -> Unit, pal: HealthNutritionPalette, cs: androidx.compose.material3.ColorScheme, body: @Composable () -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 8.dp).background(if (enabled) pal.accentText.copy(alpha=0.06f) else cs.surfaceVariant.copy(alpha=0.25f), RoundedCornerShape(12.dp)).border(1.dp, if (enabled) pal.accentText.copy(alpha=0.55f) else pal.cardBorder.copy(alpha=0.7f), RoundedCornerShape(12.dp)).padding(11.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(title, Modifier.weight(1f), fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Text(if (enabled) "已开启 · 点此关闭" else "未开启 · 点此开启", Modifier.testTag(tag).clickable(onClick = onToggle).padding(5.dp), fontSize = 11.5.sp, fontWeight = FontWeight.SemiBold, color = if (enabled) pal.accentText else cs.onSurfaceVariant)
        }
        Text(desc, fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 5.dp))
        body()
    }
}

@Composable
private fun ReminderField(value: String, onChange: (String) -> Unit, label: String, tag: String, cs: androidx.compose.material3.ColorScheme, unit: String = "", modifier: Modifier = Modifier.fillMaxWidth()) {
    HealthInputBox(value, onChange, label, modifier.testTag(tag), unit = unit, minHeight = 54.dp)
}
