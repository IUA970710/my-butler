package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.Switch
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.LocalAppDark
import com.example.butler.health.*

/** P3 补剂打卡真实界面：只登记自己已吃的补剂与剂量；不推荐剂量、不自动发提醒、不写财务。 */
@Composable
fun SupplementIntakeScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    var revision by remember { mutableStateOf(0) }
    var day by rememberSaveable { mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())) }
    var notice by remember { mutableStateOf<String?>(null) }
    var reminderOn by remember { mutableStateOf(HealthStore.supplementReminderEnabled(ctx)) }
    val items = remember(revision) { HealthStore.supplementLibrary(ctx) }
    val logs = remember(revision) { HealthStore.supplementLogs(ctx) }
    val summary = remember(items, logs, day) { SupplementIntakeRules.summarize(day, items, logs) }
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            AppBackButton(onBack = onBack)
            Text("补剂打卡", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Text("只记录自己实际吃过的补剂与剂量 · 仅存本机 · 不推荐剂量", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
            Row(Modifier.fillMaxWidth().padding(top = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("送达后约 30 分钟提醒", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Text("默认关闭 · 只按自己的补剂计划打卡，不推荐剂量 · 可随时关闭", fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant)
                }
                Switch(checked = reminderOn, onCheckedChange = { want ->
                    notice = null
                    when {
                        want && !SupplementReminderScheduler.notificationsAllowed(ctx) -> notice = "尚未允许通知：请先在系统设置允许衡序通知，提醒尚未开启。"
                        want && !SupplementReminderScheduler.canScheduleExact(ctx) -> notice = "尚未允许精确闹钟：请在系统设置允许衡序闹钟，提醒尚未开启。"
                        else -> { val r = SupplementReminderCoordinator.setEnabled(ctx, want); if (r == HealthWriteResult.OK) reminderOn = want else notice = "提醒开关未能保存或尚未授权，当前仍未开启，请重试。" }
                    }
                }, modifier = Modifier.testTag("supp_reminder_switch"))
            }
            Spacer(Modifier.height(7.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Text("‹ 前一天", Modifier.testTag("supp_prev_day").clickable { day = SupplementIntakeRules.shiftDay(day, -1); notice = null }.padding(8.dp), color = pal.accentText, fontWeight = FontWeight.SemiBold)
                Text(day, Modifier.testTag("supp_day"), fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("后一天 ›", Modifier.testTag("supp_next_day").clickable { day = SupplementIntakeRules.shiftDay(day, 1); notice = null }.padding(8.dp), color = pal.accentText, fontWeight = FontWeight.SemiBold)
            }
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 16.dp)) {
                Column(Modifier.fillMaxWidth().background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp).testTag("supp_summary")) {
                    Text("这一天的补剂汇总", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Spacer(Modifier.height(5.dp))
                    Text(SupplementIntakeRules.dailySummary(day, items, logs), fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("supp_summary_text"))
                    Text("只对照你在补剂库填写的每日目标；未设目标不算达标。异常/旧日志不推测达标。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
                }
                notice?.let { Text(it, fontSize = 12.sp, lineHeight = 18.sp, color = cs.error, modifier = Modifier.padding(top = 9.dp).testTag("supp_notice")) }
                Spacer(Modifier.height(11.dp))
                if (items.isEmpty()) Text("补剂库还是空的。请先到「食物 · 补剂 · 达标线」的补剂页签登记自己正在吃的内容与单次剂量，再回来打卡。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("supp_empty"))
                else Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    for (row in summary.rows) key(row.item.id) {
                        val label = when (row.state) {
                            SupplementCheckState.ACHIEVED -> "达到自设目标"; SupplementCheckState.BELOW -> "已打卡未到目标"
                            SupplementCheckState.TAKEN_NO_TARGET -> "已打卡未设目标"; SupplementCheckState.NOT_TAKEN -> "未打卡"
                            SupplementCheckState.UNKNOWN -> "数据异常，不判断是否达标"
                        }
                        Column(Modifier.fillMaxWidth().background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp)) {
                            Text(row.item.name, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                            Spacer(Modifier.height(4.dp))
                            if (row.item.components.isNotEmpty()) {
                                for (c in row.components) Text(c.component.name + " · 单次 " + trimNum(c.component.dosage) + " " + c.component.unit + " · 已记录 " + trimNum(c.total) + " " + c.component.unit + " · 目标 " + if (c.component.targetAmount > 0.0) trimNum(c.component.targetAmount) + " " + c.component.unit else "未设置", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                            } else Text("单次 " + trimNum(row.item.dosage) + " " + row.item.unit + " · 每日目标 " + if (row.item.targetAmount > 0.0) trimNum(row.item.targetAmount) + " " + row.item.unit else "未设置", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                            if (row.totalDose != null) Text("这一天已记录合计 " + trimNum(row.totalDose) + " " + row.item.unit + " · " + label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface, modifier = Modifier.padding(top = 4.dp).testTag("supp_status_" + row.item.id))
                            else Text(label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = if (row.state == SupplementCheckState.UNKNOWN) cs.error else cs.onSurface, modifier = Modifier.padding(top = 4.dp).testTag("supp_status_" + row.item.id))
                            Spacer(Modifier.height(7.dp))
                            if (row.state == SupplementCheckState.NOT_TAKEN) HealthPrimaryButton("打卡记一次", {
                                notice = null
                                val r = HealthStore.logSupplementTaken(ctx, row.item.id, day, System.currentTimeMillis())
                                if (r == HealthWriteResult.OK) revision++ else notice = HealthNutritionTokens.writeMessage(r, "补剂打卡", "打卡")
                            }, Modifier.fillMaxWidth().heightIn(min = 42.dp).testTag("supp_toggle_" + row.item.id))
                            else if (row.state != SupplementCheckState.UNKNOWN) HealthOutlinedButton("撤销这次打卡", {
                                notice = null
                                val r = HealthStore.removeSupplementTaken(ctx, day, row.item.id)
                                if (r == HealthWriteResult.OK) revision++ else notice = HealthNutritionTokens.writeMessage(r, "补剂打卡", "撤销")
                            }, Modifier.fillMaxWidth().heightIn(min = 42.dp).testTag("supp_toggle_" + row.item.id))
                            else Text("这条日志数值异常，请勿据此判断达标；不会自动覆盖或删除。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.error)
                        }
                    }
                }
                Spacer(Modifier.height(10.dp))
                LocalFoot("打卡只写本机 butler_health_v1，不改财务账；送达提醒尚未接入。")
            }
        }
    }
}
