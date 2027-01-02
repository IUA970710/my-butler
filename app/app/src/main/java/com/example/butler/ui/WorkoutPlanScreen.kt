package com.example.butler.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectTapGestures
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import com.example.butler.LocalAppDark
import com.example.butler.health.RideSampleCurve
import com.example.butler.health.WorkoutLog
import com.example.butler.health.WorkoutPlan
import com.example.butler.health.WorkoutType
import com.example.butler.presentation.health.ManualCyclingController
import com.example.butler.presentation.health.RecoverySelfReportController
import com.example.butler.presentation.health.WorkoutEditorController
import com.example.butler.presentation.health.WorkoutEnergyController
import com.example.butler.presentation.health.WorkoutPlanController
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * P4 训练计划/按日打卡真实入口。
 * 计划内容完全由用户设定；状态、规则校验、FIT导入与写入都在 WorkoutPlanController 及弹层控制器。
 */
@Composable
fun WorkoutPlanScreen(onBack: () -> Unit, showBack: Boolean = true) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val controller = remember { WorkoutPlanController(ctx, scope) }
    val fitPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) controller.importFit(uri)
    }
    val showReminderSettings = controller.showReminderSettings
    if (showReminderSettings) {
        HealthReminderSettingsScreen(onBack = { controller.closeReminderSettings() })
        return
    }
    val cs = MaterialTheme.colorScheme
    val dark = LocalAppDark.current
    val pal = HealthNutritionTokens.palette(dark)
    val today = controller.today
    val selectedDay = controller.selectedDay
    val actionError = controller.actionError
    val importNotice = controller.importNotice
    val plans = controller.plans
    val manualRides = controller.manualRides
    val fileRides = controller.fileRides
    val recoveryCheckIn = controller.recoveryCheckIn
    val orphanLogs = controller.orphanLogs
    val uiReadOptIn = controller.uiReadOptIn
    val uiReadSystem = controller.uiReadSystem
    val uiHearts = controller.uiHearts
    val uiSleeps = controller.uiSleeps
    val editing = controller.editing
    val energyPlan = controller.energyPlan
    val showManualRide = controller.showManualRide
    val deletingRide = controller.deletingRide
    val deletingImportedRide = controller.deletingImportedRide
    val showRecoveryEditor = controller.showRecoveryEditor
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            if (showBack) AppBackButton(onBack = onBack)
            Spacer(Modifier.height(2.dp))
            Text("训练计划与打卡", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(3.dp))
            Text("动作、组次与星期都由你设定 · 仅存本机 · 完成只记事实，不冒算消耗", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Text("‹ 前一天", Modifier.testTag("workout_prev_day").clickable { controller.shiftDay(-1) }.padding(8.dp), color = pal.accentText, fontWeight = FontWeight.SemiBold)
                Text(selectedDay, Modifier.testTag("workout_day"), fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("后一天 ›", Modifier.testTag("workout_next_day").clickable(enabled = selectedDay < today) { controller.shiftDay(1) }.padding(8.dp), color = if (selectedDay < today) pal.accentText else cs.onSurfaceVariant.copy(alpha = 0.45f), fontWeight = FontWeight.SemiBold)
            }
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(bottom = 18.dp)) {
                actionError?.let { Text(it, fontSize = 12.sp, lineHeight = 18.sp, color = cs.error, modifier = Modifier.padding(bottom = 6.dp).testTag("workout_action_error")) }
                Text("我的训练计划", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("按这里的星期自己安排；不在计划日的日期不能打卡。调整或删除计划不会改写过去已完成的记录。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 8.dp))
                if (plans.isEmpty()) {
                    Text("还没有训练计划。可以新建徒手或负重计划，自己决定练什么、练多少、哪天练；应用不会根据体重或手环替你开训练处方。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant, modifier = Modifier.fillMaxWidth().border(1.dp, pal.cardBorder.copy(alpha = 0.7f), RoundedCornerShape(12.dp)).padding(14.dp).testTag("workout_empty"))
                } else Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                    for (plan in plans) key(plan.id) {
                        val clean = controller.normalized(plan)
                        val duplicate = controller.duplicate(plan)
                        val completed = controller.completed(plan.id)
                        val doneLog = controller.doneLogFor(plan)
                        val scheduled = clean?.let { controller.scheduled(it) } == true
                        Column(Modifier.fillMaxWidth().testTag("workout_plan_" + plan.id).background(cs.surfaceVariant.copy(alpha = 0.35f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(12.dp)) {
                            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                Text(plan.name.ifBlank { "未命名计划" }, Modifier.weight(1f), fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                                Text(if (clean == null || duplicate) "计划数据异常 · 只读" else if (completed) "已完成" else if (!controller.canComplete()) "未来日期 · 不可打卡" else if (scheduled) "计划日可打卡" else "非计划日", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = if (completed) pal.accentText else cs.onSurfaceVariant)
                            }
                            Spacer(Modifier.height(4.dp))
                            if (clean == null || duplicate) {
                                Text("这条计划有空值、越界或重复编号，不能用于打卡；请修正后再试，不会当作消耗或达标。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant)
                            } else {
                                val load = if (clean.type == WorkoutType.WEIGHTED) " · 负重 " + trimNum(clean.weightKg ?: 0.0) + " kg" else " · 徒手无额外负重"
                                Text((if (clean.type == WorkoutType.WEIGHTED) "负重训练" else "徒手训练") + load, fontSize = 12.sp, color = cs.onSurfaceVariant)
                                Text(clean.sets.toString() + " 组 × " + clean.reps.toString() + " 次 · 每周 " + workoutDayLabel(clean.targetDays), fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp))
                                if (clean.note.isNotBlank()) Text(clean.note, fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp))
                                if (completed) {
                                    Spacer(Modifier.height(4.dp))
                                    Text(doneLog?.kcal?.let { "估算消耗 " + trimNum(it) + " kcal · " + trimNum(doneLog.durationMin ?: 0.0) + " 分钟 · 粗略估算，不是实测" } ?: "消耗未估算：打卡只记录计划事实，可自行填写实际时长获取参考估算。", fontSize = 11.5.sp, lineHeight = 17.sp, color = if (doneLog?.kcal != null) pal.accentText else cs.onSurfaceVariant, modifier = Modifier.testTag("workout_energy_status_" + clean.id))
                                }
                                Spacer(Modifier.height(7.dp))
                                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    HealthOutlinedButton("调整计划", { controller.openEdit(clean) }, Modifier.weight(0.9f).testTag("workout_edit_" + clean.id))
                                    if (completed) HealthOutlinedButton("撤销打卡", { controller.undoComplete(clean) }, Modifier.weight(1.1f).testTag("workout_toggle_" + clean.id))
                                    else HealthPrimaryButton(if (!controller.canComplete()) "未来不可打卡" else if (scheduled) "完成打卡" else "非计划日", { controller.toggleComplete(clean) }, Modifier.weight(1.1f).testTag("workout_toggle_" + clean.id))
                                }
                                if (completed) {
                                    Spacer(Modifier.height(6.dp))
                                    HealthOutlinedButton(if (doneLog?.kcal != null) "按当前体重/时长重新估算" else "填写实际时长，估算消耗", { controller.openEnergy(clean) }, Modifier.fillMaxWidth().testTag("workout_energy_edit_" + clean.id))
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(9.dp))
                HealthOutlinedButton("＋ 新建训练计划", { controller.openNewPlan() }, Modifier.fillMaxWidth().testTag("workout_new"))
                Spacer(Modifier.height(10.dp))
                // A380 三批：肌肉区域示意（真实点选交互）；动作→区域为动作名关键词启发，非实测激活。
                val scheduledNames = plans.mapNotNull { plan ->
                    val cleanPlan = controller.normalized(plan)
                    if (cleanPlan != null && controller.scheduled(cleanPlan)) plan.name.ifBlank { "未命名计划" } else null
                }
                HxMuscleMapCard(scheduledNames)
                Spacer(Modifier.height(7.dp))
                Spacer(Modifier.height(8.dp))
                Column(Modifier.fillMaxWidth().testTag("workout_recovery_card").background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(11.dp)) {
                    Text("当日恢复自述（由你自己填写）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Text(controller.recoveryExplanation, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
                    Text(recoveryCheckIn?.let { "已记录：" + (it.consecutiveTrainingDays?.let { d -> "连续训练 " + d + " 天" } ?: "连续训练天数未填") + " · " + (it.fatigueScore?.let { f -> "自我疲劳 " + f + "/10" } ?: "自我疲劳未填") + (if (it.note.isBlank()) "" else " · 备注：" + it.note) } ?: "这一天还没有自述。缺失不会补0，也不会单独据此发恢复提醒。", fontSize = 11.5.sp, lineHeight = 17.sp, color = if (recoveryCheckIn == null) cs.onSurfaceVariant else pal.accentText, modifier = Modifier.padding(top = 4.dp).testTag("workout_recovery_summary"))
                    Spacer(Modifier.height(5.dp))
                    HealthOutlinedButton(if (recoveryCheckIn == null) "填写当日恢复自述" else "调整或清除当日自述", { controller.openRecoveryEditor() }, Modifier.fillMaxWidth().testTag("workout_recovery_edit"))
                }
                // A378 P2 手环数据只作可选参考展示：明确不参与恢复判断，也不改用户自述（P5 契约：恢复结论只来自真实记录与用户自述）。
                if (uiHearts.isNotEmpty() || uiSleeps.isNotEmpty()) {
                    Column(Modifier.fillMaxWidth().padding(top = 7.dp).testTag("workout_band_reference_card").background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(11.dp)) {
                        Text("手环摘要 · 仅作参考", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                        Text("以下是你授权读取到的心率/睡眠界面摘要，只作参考展示：不参与恢复提醒判断，不会自动填入恢复自述，也不改训练计划；没有原始逐点序列，缺项一律显示未知。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 3.dp))
                        uiHearts.lastOrNull()?.let { h ->
                            Text("最近心率摘要 " + h.measuredAtLabel + " · 顶部读数 " + h.topBpm + " 次/分 · 当日范围 " + h.rangeMinBpm + "–" + h.rangeMaxBpm + " · 平均 " + h.avgBpm + " · 静息 " + h.restingBpm + "（界面汇总，非逐点原始流）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp).testTag("workout_band_reference_heart"))
                        }
                        uiSleeps.lastOrNull()?.let { s ->
                            Text("最近睡眠摘要 " + s.dateLabel + " · 全天 " + s.totalMinutes + " 分钟 · 清醒 " + s.awakeCount + " 次/" + s.awakeMinutes + " 分钟 · 快速眼动 " + s.remPercent + "%/" + s.remMinutes + " 分钟 · 浅睡 " + s.lightPercent + "%/" + s.lightMinutes + " 分钟 · 深睡 " + s.deepPercent + "%/" + s.deepMinutes + " 分钟 · 效率 " + s.efficiencyPercent + "%（界面分期汇总，非原始逐点）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp).testTag("workout_band_reference_sleep"))
                        }
                        Text("恢复提醒仍只由你自己的连续训练天数与自我疲劳决定；手环数据不会被当成恢复依据。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp).testTag("workout_band_reference_note"))
                    }
                }
                Text("手动补录骑行（设备未接时的降级）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text("可手动填写你自己设备上看到的骑行记录，只标为手动上报，不冒充 iGPSPORT 自动读取或本应用公式估算。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 2.dp, bottom = 5.dp))
                HealthOutlinedButton("＋ 手动补录骑行", { controller.openManualRide() }, Modifier.fillMaxWidth().testTag("workout_manual_new"))
                Spacer(Modifier.height(5.dp))
                HealthOutlinedButton("从iGPSPORT导出的FIT文件导入（只读汇总+逐点，不自动同步）", { controller.clearImportNotice(); try { fitPicker.launch(arrayOf("*" + "/" + "*")) } catch (_: Exception) { controller.reportPickerUnavailable() } }, Modifier.fillMaxWidth().testTag("workout_fit_import"))
                importNotice?.let { Text(it, fontSize = 11.5.sp, lineHeight = 17.sp, color = pal.accentText, modifier = Modifier.padding(top = 3.dp).testTag("workout_fit_import_notice")) }
                for (ride in fileRides) key(ride.id) {
                    Column(Modifier.fillMaxWidth().padding(top = 7.dp).testTag("workout_file_card_" + ride.id).background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(11.dp)) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) { Text("iGPSPORT FIT 文件导入 · 骑行", Modifier.weight(1f), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface); Text("设备上报 · 非公式估算", fontSize = 11.sp, color = cs.onSurfaceVariant) }
                        Text(workoutRideClock(ride.ts) + " · 时长 " + trimNum(ride.durationMin ?: 0.0) + " 分钟" + (ride.distanceKm?.let { " · 距离 " + trimNum(it) + " km" } ?: " · 距离文件未提供") + " · " + (ride.kcal?.let { "设备上报 " + trimNum(it) + " kcal（非本应用公式）" } ?: "热量文件未提供（不当作0）"), fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_file_summary_" + ride.id))
                        val samples = controller.rideSamples[ride.id].orEmpty()
                        var showSamples by remember(ride.id) { mutableStateOf(false) }
                        Spacer(Modifier.height(4.dp))
                        var samplesPage by remember(ride.id) { mutableStateOf(0) }
                        if (samples.isEmpty()) Text("这个文件没有可用的逐点距离/心率/踏频/功率/速度；不补造。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("workout_file_samples_empty_" + ride.id))
                        else {
                            val summary = remember(samples, ride.durationMin) { RideSampleCurve.summary(samples, ride.durationMin) }
                            val pageCount = remember(samples) { RideSampleCurve.pageCount(samples.size) }
                            val safePage = if (pageCount <= 0) 0 else samplesPage.coerceIn(0, pageCount - 1)
                            val pageItems = remember(samples, safePage) { RideSampleCurve.page(samples, safePage) }
                            val avgHr = summary.avgHeartRate; val maxHr = summary.maxHeartRate
                            val avgPw = summary.avgPowerW; val maxPw = summary.maxPowerW
                            val avgCad = summary.avgCadenceRpm; val maxCad = summary.maxCadenceRpm
                            val hrText = if (avgHr == null) "未知" else "均 " + trimNum(avgHr) + " / 最高 " + (maxHr?.toString() ?: "未知")
                            val pwText = if (avgPw == null) "未知" else "均 " + trimNum(avgPw) + " / 最高 " + (maxPw?.toString() ?: "未知")
                            val cadText = if (avgCad == null) "未知" else "均 " + trimNum(avgCad) + " / 最高 " + (maxCad?.toString() ?: "未知")
                            Text("逐点已存本机：" + samples.size + " 条 · 展开可看速度摘要与全量逐点分页", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("workout_file_samples_" + ride.id))
                            Text("逐点摘要 · 总点数 " + summary.total + " · 距离 " + (summary.distanceKm?.let { trimNum(it) + " km" } ?: "未知") + " · 平均速度 " + (summary.avgSpeedKmh?.let { trimNum(it) + " km/h" } ?: "未知") + " · 最大速度 " + (summary.maxSpeedKmh?.let { trimNum(it) + " km/h" } ?: "未知") + " · 有速度值的点数 " + summary.speedPointCount + " / " + summary.total + " · 心率 " + hrText + " bpm · 功率 " + pwText + " W · 踏频 " + cadText + " rpm", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_file_samples_summary_" + ride.id))
                            Text("速度是设备上报的逐点换算值，不是实测生理指标；缺失项一律显示未知，不插值、不补估、不用0冒充。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp).testTag("workout_file_samples_speed_note_" + ride.id))
                            Text(summary.note, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp).testTag("workout_file_samples_note_" + ride.id))
                            HealthOutlinedButton(if (showSamples) "收起逐点" else "浏览全部逐点（共 " + samples.size + " 条）", { showSamples = !showSamples; samplesPage = 0 }, Modifier.fillMaxWidth().padding(top = 6.dp).testTag("workout_file_samples_toggle_" + ride.id))
                            if (showSamples) {
                                Text("共 " + samples.size + " 条 · 第 " + (safePage + 1) + "/" + pageCount + " 页", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 5.dp).testTag("workout_file_samples_page_info_" + ride.id))
                                Row(Modifier.fillMaxWidth().padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    HealthOutlinedButton("上一页", { samplesPage = (safePage - 1).coerceAtLeast(0) }, Modifier.weight(1f).testTag("workout_file_samples_page_prev_" + ride.id))
                                    HealthOutlinedButton("下一页", { samplesPage = (safePage + 1).coerceAtMost(if (pageCount <= 0) 0 else pageCount - 1) }, Modifier.weight(1f).testTag("workout_file_samples_page_next_" + ride.id))
                                }
                                for ((idx, s) in pageItems.withIndex()) Text("+" + (s.offsetSec / 60).toString().padStart(2, '0') + ":" + (s.offsetSec % 60).toString().padStart(2, '0') + "（偏移 " + s.offsetSec + " 秒） · 距离 " + (s.distanceKm?.let { trimNum(it) + " km" } ?: "未知") + " · 速度 " + (s.speedKmh?.let { trimNum(it) + " km/h" } ?: "未知") + " · 心率 " + (s.heartRateBpm?.toString() ?: "未知") + " · 踏频 " + (s.cadenceRpm?.toString() ?: "未知") + " · 功率 " + (s.powerW?.let { "$it W" } ?: "未知"), fontSize = 10.5.sp, lineHeight = 15.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("workout_file_samples_row_" + ride.id + "_" + idx))
                            }
                        }
                        Spacer(Modifier.height(5.dp)); Text("来源为CRC校验通过的FIT；只存本机逐点时间/距离/心率/踏频/功率/速度，不读不存GPS经纬度或设备名。移除本机记录不会删除原FIT文件。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.testTag("workout_file_boundary_" + ride.id))
                        Spacer(Modifier.height(5.dp)); HealthDangerButton("移除这条导入骑行记录", { controller.requestDeleteImported(ride) }, Modifier.fillMaxWidth().testTag("workout_file_delete_" + ride.id))
                    }
                }
                Column(Modifier.fillMaxWidth().padding(top = 12.dp).testTag("workout_ui_read_card").background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(11.dp)) {
                    Text("小米运动健康界面只读采集（默认关闭）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Text("仅在你授权开启后复用衡序现有无障碍服务读取小米运动健康当前可见的心率/睡眠摘要文字，保存在本机健康账本，不上传、不截图、不代点。只需一个无障碍开关，无需另开健康服务。若记录不是手环来源或没有分期字段，不保存为手环睡眠；跨页未完整时保留顶部/详情已确认部分。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
                    Text("App内授权：" + (if (uiReadOptIn) "已开启" else "未开启") + " · 系统无障碍（自动记账共用）：" + (if (uiReadSystem) "已启用" else "未启用"), fontSize = 11.5.sp, color = if (uiReadOptIn && uiReadSystem) pal.accentText else cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_ui_read_status"))
                    Row(Modifier.fillMaxWidth().padding(top = 5.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        HealthOutlinedButton(if (uiReadOptIn) "暂停界面读取" else "开启界面读取授权", { controller.updateUiReadOptIn() }, Modifier.weight(1f).testTag("workout_ui_read_toggle"))
                        HealthOutlinedButton("打开系统无障碍设置", { controller.openAccessibilitySettings() }, Modifier.weight(1f).testTag("workout_ui_read_settings"))
                    }
                    for (h in uiHearts.takeLast(2)) Text("心率界面摘要 " + h.measuredAtLabel + " · 顶部读数 " + h.topBpm + " 次/分 · 当日范围 " + h.rangeMinBpm + "–" + h.rangeMaxBpm + " · 平均 " + h.avgBpm + " · 静息 " + h.restingBpm + "（非逐点原始流）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_ui_read_heart"))
                    for (s in uiSleeps.takeLast(2)) Text("手环睡眠界面摘要 " + s.dateLabel + " · 全天 " + s.totalMinutes + " 分钟 · 清醒 " + s.awakeCount + " 次/" + s.awakeMinutes + " 分钟 · 快速眼动 " + s.remPercent + "%/" + s.remMinutes + " 分钟 · 浅睡 " + s.lightPercent + "%/" + s.lightMinutes + " 分钟 · 深睡 " + s.deepPercent + "%/" + s.deepMinutes + " 分钟 · 效率 " + s.efficiencyPercent + "%（界面分期汇总，非原始逐点）", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_ui_read_sleep"))
                    if (uiHearts.isEmpty() && uiSleeps.isEmpty()) Text("本机还没有经你授权读取的界面摘要；未启用时不会采集。", fontSize = 11.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_ui_read_empty"))
                    HealthOutlinedButton("刷新界面读取结果", { controller.refreshUiRead() }, Modifier.fillMaxWidth().padding(top = 5.dp).testTag("workout_ui_read_refresh"))
                }
                for (ride in manualRides) key("manual-" + ride.id) {
                    Column(Modifier.fillMaxWidth().padding(top = 7.dp).testTag("workout_manual_card_" + ride.id).background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp)).border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp)).padding(11.dp)) {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text("手动上报 · 骑行", Modifier.weight(1f), fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                            Text("非设备自动读取", fontSize = 11.sp, color = cs.onSurfaceVariant)
                        }
                        Text(workoutRideClock(ride.ts) + " · 时长 " + trimNum(ride.durationMin ?: 0.0) + " 分钟" + (ride.distanceKm?.let { " · 距离 " + trimNum(it) + " km" } ?: " · 距离未填") + " · " + (ride.kcal?.let { "手动上报 " + trimNum(it) + " kcal（非公式估算）" } ?: "热量未填（不当作0）"), fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp).testTag("workout_manual_summary_" + ride.id))
                        Spacer(Modifier.height(5.dp))
                        HealthDangerButton("撤销这条手动骑行", { controller.requestDeleteManual(ride) }, Modifier.fillMaxWidth().testTag("workout_manual_delete_" + ride.id))
                    }
                }
                if (orphanLogs.isNotEmpty()) {
                    Spacer(Modifier.height(14.dp))
                    Text("已删除计划的历史完成记录", fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                    Text("这些是过去真实做过的训练，不随计划删除而消失；不计入当前计划的完成状态。有估算值时保留并明确标为粗略估算，不是实测消耗；没有时长时就不显示热量。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 6.dp))
                    for (log in orphanLogs) key(log.id) {
                        val raw = log.id.removePrefix("plan:").substringBeforeLast(":")
                        Text("已删除计划「" + raw + "」 · " + log.sets + " 组 × " + log.reps + " 次" + (log.weightKg?.let { " · " + trimNum(it) + " kg" } ?: " · 徒手") + (if (log.source == "PLAN_ESTIMATED" && log.kcal != null) " · 估算消耗 " + trimNum(log.kcal) + " kcal（粗略估算，不是实测）" else " · 消耗未估算"), fontSize = 12.sp, lineHeight = 18.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(vertical = 3.dp).testTag("workout_history_" + log.id))
                    }
                }
                Spacer(Modifier.height(10.dp))
                HealthOutlinedButton("提醒规则与后台检查设置（周期检查，不保证准点）", { controller.openReminderSettings() }, Modifier.fillMaxWidth().testTag("workout_open_reminder_settings"))
                Spacer(Modifier.height(8.dp))
                LocalFoot("训练计划只写本机健康数据，不改财务、不读系统健康权限；消耗只在用户填实际时长后按公开MET参考估算，App自动采集尚未开放；用户主动选择的iGPSPORT FIT导出文件可只读导入汇总。")
            }
        }
    }
    editing?.let { (token, existing) ->
        val editor = remember(token, existing?.id) { controller.editorFor(token, existing) }
        WorkoutEditorSheet(dark, editor)
    }
    energyPlan?.let { ep ->
        val energy = remember(ep.id, selectedDay) { controller.energyControllerFor(ep) }
        WorkoutEnergySheet(dark, energy)
    }
    if (showRecoveryEditor) {
        val recovery = remember(selectedDay, recoveryCheckIn) { controller.recoveryControllerFor(selectedDay) }
        RecoverySelfReportSheet(dark, recovery)
    }
    if (showManualRide) {
        val manual = remember(selectedDay) { controller.manualCyclingControllerFor(selectedDay) }
        ManualCyclingSheet(dark, manual)
    }
    deletingImportedRide?.let { ride -> HealthBottomSheet(onDismiss = { controller.dismissDeleteImported() }) {
        SheetHandle(pal)
        Text("移除这条FIT导入记录？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(8.dp))
        Text("只移除本机健康账本中这次文件导入的骑行汇总，不删除或修改手机里的原FIT文件，不影响训练计划、手动骑行、其它导入或财务。移除后再次选择同一文件可重新导入。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(10.dp)); EditorStatus(actionError, actionError != null, pal, cs); Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("保留记录", { controller.cancelDeleteImported() }, Modifier.weight(1f).testTag("workout_file_delete_cancel"))
            HealthDangerButton("确认移除", { controller.confirmDeleteImported(ride) }, Modifier.weight(1f).testTag("workout_file_delete_confirm"))
        }
    } }
    deletingRide?.let { ride -> HealthBottomSheet(onDismiss = { controller.dismissDeleteManual() }) {
        SheetHandle(pal)
        Text("撤销这条手动骑行？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(8.dp))
        Text("只移除这条明确标为手动上报的骑行记录，不影响训练计划、计划打卡、公式估算、其它骑行或财务。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(10.dp)); EditorStatus(actionError, actionError != null, pal, cs); Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("保留记录", { controller.cancelDeleteManual() }, Modifier.weight(1f).testTag("workout_manual_delete_cancel"))
            HealthDangerButton("确认撤销", { controller.confirmDeleteManual(ride) }, Modifier.weight(1f).testTag("workout_manual_delete_confirm"))
        }
    } }
}

private fun workoutRideClock(ts: Long): String = try { SimpleDateFormat("HH:mm", Locale.CHINA).format(Date(ts)) } catch (_: Exception) { "--:--" }
private fun workoutDayLabel(days: String): String = days.split(',').mapNotNull { it.toIntOrNull() }.joinToString("、") { listOf("周一","周二","周三","周四","周五","周六","周日").getOrNull(it - 1) ?: "" }

@Composable
private fun RecoverySelfReportSheet(dark: Boolean, controller: RecoverySelfReportController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val day = controller.day
    val existing = controller.existing
    val days = controller.days
    val fatigue = controller.fatigue
    val note = controller.note
    val attempted = controller.attempted
    val actionError = controller.actionError
    val issues = controller.issues
    if (controller.confirmClear && existing != null) {
        HealthBottomSheet(onDismiss = { controller.dismiss() }) {
            SheetHandle(pal); Text("清除这一天的恢复自述？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface); Spacer(Modifier.height(8.dp))
            Text("只移除 " + day + " 你填写的连续训练天数、自我疲劳评分和备注，不删除训练记录、计划、提醒设置或其它日期。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(10.dp)); EditorStatus(actionError, actionError != null, pal, cs); Spacer(Modifier.height(10.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                HealthOutlinedButton("保留自述", { controller.cancelClear() }, Modifier.weight(1f).testTag("recovery_clear_cancel"))
                HealthDangerButton("确认清除", { controller.confirmClear() }, Modifier.weight(1f).testTag("recovery_clear_confirm"))
            }
        }
        return
    }
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal); SheetHeader(if (existing == null) "填写当日恢复自述" else "调整当日恢复自述", { controller.dismiss() })
        Text(day + " · 以下由你自己记录，不自动读取训练/手环。两项可只填一项或都留空清除；留空不会当作0。保存后只是供你参考，不会立即发系统提醒。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 6.dp))
        HealthInputBox(days, { controller.updateDays(it) }, "连续训练天数（可留空）", Modifier.fillMaxWidth().testTag("recovery_days"), unit = "天", isError = attempted && (issues.containsKey("consecutiveTrainingDays") || issues.containsKey("empty")))
        issues["consecutiveTrainingDays"]?.let { Text(it, fontSize = 11.5.sp, color = cs.error); Spacer(Modifier.height(3.dp)) }
        Spacer(Modifier.height(4.dp))
        HealthInputBox(fatigue, { controller.updateFatigue(it) }, "自我疲劳评分（可留空）", Modifier.fillMaxWidth().testTag("recovery_fatigue"), unit = "/10", isError = attempted && (issues.containsKey("fatigueScore") || issues.containsKey("empty")))
        issues["fatigueScore"]?.let { Text(it, fontSize = 11.5.sp, color = cs.error); Spacer(Modifier.height(3.dp)) }
        Text("0=不疲劳，10=非常疲劳；只作你自己的参考，不是医疗诊断。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 4.dp))
        HealthInputBox(note, { controller.updateNote(it) }, "备注（可选，最多140字）", Modifier.fillMaxWidth().testTag("recovery_note"), isError = attempted && issues.containsKey("note"))
        Spacer(Modifier.height(5.dp)); EditorStatus(actionError ?: issues.values.firstOrNull(), actionError != null || (attempted && issues.isNotEmpty()), pal, cs)
        Spacer(Modifier.height(7.dp))
        if (existing != null) { HealthDangerButton("清除当日自述", { controller.requestClear() }, Modifier.fillMaxWidth().testTag("recovery_clear")); Spacer(Modifier.height(6.dp)) }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("取消", { controller.dismiss() }, Modifier.weight(0.75f).testTag("recovery_cancel"))
            HealthPrimaryButton("保存自述", { controller.save() }, Modifier.weight(1.25f).testTag("recovery_save"))
        }
    }
}

@Composable
private fun ManualCyclingSheet(dark: Boolean, controller: ManualCyclingController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val date = controller.date; val time = controller.time; val duration = controller.duration; val distance = controller.distance; val kcal = controller.kcal
    val attempted = controller.attempted
    val inputError = controller.inputError
    val issues = controller.issues
    val ts = controller.ts
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal)
        SheetHeader("手动补录骑行", { controller.dismiss() })
        Text("只记录你自己看到的已发生骑行，不自动读取 iGPSPORT、不按公式猜热量。卡路里和距离没有可留空，不会当作0。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 6.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthInputBox(date, { controller.updateDate(it) }, "骑行日期", Modifier.weight(1.15f).testTag("manual_ride_date"), isError = attempted && ts == 0L)
            HealthInputBox(time, { controller.updateTime(it) }, "开始时间", Modifier.weight(0.85f).testTag("manual_ride_time"), isError = attempted && ts == 0L)
        }
        if (attempted && ts == 0L) Text("请填写有效的骑行日期和24小时时间（yyyy-MM-dd 与 HH:mm）", fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(top = 3.dp))
        Spacer(Modifier.height(5.dp))
        HealthInputBox(duration, { controller.updateDuration(it) }, "实际骑行时长（必填）", Modifier.fillMaxWidth().testTag("manual_ride_duration"), unit = "分钟", isError = attempted && issues.containsKey("duration"))
        Spacer(Modifier.height(5.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthInputBox(distance, { controller.updateDistance(it) }, "距离（可选）", Modifier.weight(1f).testTag("manual_ride_distance"), unit = "km", isError = attempted && (issues.containsKey("distance") || inputError != null))
            HealthInputBox(kcal, { controller.updateKcal(it) }, "卡路里（可选）", Modifier.weight(1f).testTag("manual_ride_kcal"), unit = "kcal", isError = attempted && (issues.containsKey("kcal") || inputError != null))
        }
        Text("距离/热量若填写必须是数字；卡路里可抄设备显示的上报值。组数、负重、时长估算不用于这条手动骑行。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp, bottom = 5.dp))
        EditorStatus(controller.message, attempted && controller.message != null, pal, cs)
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("取消", { controller.dismiss() }, Modifier.weight(0.75f).testTag("manual_ride_cancel"))
            HealthPrimaryButton("保存手动骑行", { controller.save() }, Modifier.weight(1.25f).testTag("manual_ride_save"))
        }
    }
}

@Composable
private fun WorkoutEnergySheet(dark: Boolean, controller: WorkoutEnergyController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val plan = controller.plan
    val durationText = controller.durationText; val weightText = controller.weightText; val actionError = controller.actionError
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal)
        SheetHeader("估算这次训练消耗（可选）", { controller.dismiss() })
        Text("只估算「" + plan.name + "」这次已完成的训练，不修改计划或其它日志。不会自动联网、读手环或使用上报值；仅按下列公开MET条目、体重和实际时长计算。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 6.dp))
        HealthInputBox(durationText, { controller.updateDuration(it) }, "本次实际训练时长", Modifier.fillMaxWidth().testTag("workout_energy_duration"), unit = "分钟")
        Spacer(Modifier.height(5.dp))
        HealthInputBox(weightText, { controller.updateWeight(it) }, "用于估算的体重", Modifier.fillMaxWidth().testTag("workout_energy_weight"), unit = "kg")
        Text("体重默认取身体数据；这里修改只用于本次估算，不会写回身体数据。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
        Spacer(Modifier.height(7.dp))
        val kcal = controller.previewKcal
        if (controller.previewAvailable && kcal != null) {
            Text("估算参考 " + trimNum(kcal) + " kcal", fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = pal.accentText, modifier = Modifier.testTag("workout_energy_preview"))
            Text(controller.previewMeta, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
            Text(controller.previewReason, fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp).testTag("workout_energy_disclaimer"))
        } else {
            Text(controller.previewReason, fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.error, modifier = Modifier.padding(top = 2.dp).testTag("workout_energy_unavailable"))
            Text("不会默认体重、用组数猜时长或写入0 kcal；原打卡仍保留为未估算。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
        }
        Spacer(Modifier.height(6.dp))
        EditorStatus(actionError, actionError != null, pal, cs)
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("暂不估算", { controller.dismiss() }, Modifier.weight(0.8f).testTag("workout_energy_cancel"))
            HealthPrimaryButton("保存为估算消耗", { controller.save() }, Modifier.weight(1.2f).testTag("workout_energy_save"))
        }
    }
}

@Composable
private fun WorkoutEditorSheet(dark: Boolean, controller: WorkoutEditorController) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(dark)
    val existing = controller.existing
    val type = controller.type
    val name = controller.name; val sets = controller.sets; val reps = controller.reps; val weight = controller.weight; val note = controller.note; val days = controller.days
    val attempted = controller.attempted; val actionError = controller.actionError; val confirmDelete = controller.confirmDelete; val issues = controller.issues
    if (confirmDelete && existing != null) {
        HealthBottomSheet(onDismiss = { controller.dismiss() }) {
            SheetHandle(pal)
            Text("删除这个训练计划？", fontSize = 19.sp, lineHeight = 26.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(8.dp))
            Text("将移除「" + existing.name.ifBlank { "未命名计划" } + "」及以后的可打卡安排；不会删除过去已发生的打卡历史，也不会改财务或设备数据。", fontSize = 12.5.sp, lineHeight = 19.sp, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(10.dp)); EditorStatus(actionError, true, pal, cs); Spacer(Modifier.height(12.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                HealthOutlinedButton("保留计划", { controller.cancelDelete() }, Modifier.weight(1f).testTag("workout_delete_cancel"))
                HealthDangerButton("确认删除", { controller.confirmDelete() }, Modifier.weight(1f).testTag("workout_delete_confirm"))
            }
        }
        return
    }
    HealthBottomSheet(onDismiss = { controller.dismiss() }) {
        SheetHandle(pal)
        SheetHeader(if (existing == null) "新建训练计划" else "调整训练计划", { controller.dismiss() })
        Text("这些数字由你按自己的训练习惯设定；应用只记录，不根据它们开处方或判断健康。负重填的是每组使用的额外重量。", fontSize = 11.5.sp, lineHeight = 17.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 6.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for ((t, label) in listOf(WorkoutType.BODYWEIGHT to "徒手", WorkoutType.WEIGHTED to "负重")) HealthOutlinedButton(label, { controller.updateType(t) }, Modifier.weight(1f).testTag("workout_type_" + t.name))
        }
        Spacer(Modifier.height(6.dp))
        HealthInputBox(name, { controller.updateName(it) }, "计划名称", Modifier.fillMaxWidth().testTag("workout_input_name"), isError = controller.fieldIssue("name") != null)
        controller.fieldIssue("name")?.let { Text(it, fontSize = 11.5.sp, color = cs.error) }
        Spacer(Modifier.height(5.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthInputBox(sets, { controller.updateSets(it) }, "组数", Modifier.weight(1f).testTag("workout_input_sets"), unit = "组", isError = controller.fieldIssue("sets") != null)
            HealthInputBox(reps, { controller.updateReps(it) }, "每组次数", Modifier.weight(1f).testTag("workout_input_reps"), unit = "次", isError = controller.fieldIssue("reps") != null)
        }
        (controller.fieldIssue("sets") ?: controller.fieldIssue("reps"))?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(top = 2.dp)) }
        if (type == WorkoutType.WEIGHTED) {
            Spacer(Modifier.height(5.dp))
            HealthInputBox(weight, { controller.updateWeight(it) }, "每组负重", Modifier.fillMaxWidth().testTag("workout_input_weight"), unit = "kg", isError = controller.fieldIssue("weightKg") != null)
            controller.fieldIssue("weightKg")?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(top = 2.dp)) }
        }
        Spacer(Modifier.height(7.dp))
        Text("每周练哪几天（可多选，由你调整）", fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(4.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            for ((d, label) in listOf(1 to "一", 2 to "二", 3 to "三", 4 to "四", 5 to "五", 6 to "六", 7 to "日")) {
                val on = d in days
                Box(Modifier.weight(1f).testTag("workout_day_chip_" + d).background(if (on) pal.accentText.copy(alpha = 0.18f) else cs.surfaceVariant.copy(alpha = 0.4f), RoundedCornerShape(8.dp)).border(1.dp, if (on) pal.accentText else pal.cardBorder, RoundedCornerShape(8.dp)).clickable { controller.toggleDay(d) }.padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
                    Text(label, fontSize = 12.sp, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal, color = if (on) pal.accentText else cs.onSurface)
                }
            }
        }
        controller.fieldIssue("targetDays")?.let { Text(it, fontSize = 11.5.sp, color = cs.error, modifier = Modifier.padding(top = 3.dp)) }
        Spacer(Modifier.height(5.dp))
        HealthInputBox(note, { controller.updateNote(it) }, "备注（可选）", Modifier.fillMaxWidth().testTag("workout_input_note"), isError = controller.fieldIssue("note") != null)
        controller.fieldIssue("note")?.let { Text(it, fontSize = 11.5.sp, color = cs.error) }
        Spacer(Modifier.height(6.dp))
        EditorStatus(actionError ?: issues.values.firstOrNull(), actionError != null || (attempted && issues.isNotEmpty()), pal, cs)
        if (issues.isEmpty() && actionError == null) Text("保存前不会改任何记录；完成后可单独调整或删除计划，历史打卡仍保留为当时的事实。", fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(bottom = 5.dp))
        if (existing != null) {
            HealthDangerButton("删除计划", { controller.requestDelete() }, Modifier.fillMaxWidth().testTag("workout_delete"))
            Spacer(Modifier.height(6.dp))
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            HealthOutlinedButton("取消", { controller.dismiss() }, Modifier.weight(0.75f).testTag("workout_editor_cancel"))
            HealthPrimaryButton(if (existing == null) "保存计划" else "保存调整", { controller.save() }, Modifier.weight(1.25f).testTag("workout_editor_save"))
        }
    }
}

/** 肌肉区域热点（归一化坐标）：cx/cy 圆心、rx/ry 半径；两侧肌群用两个椭圆表示同一区域。 */
private data class HxMuscleSpot(val cx: Float, val cy: Float, val rx: Float, val ry: Float)
private data class HxMuscleRegion(val name: String, val spots: List<HxMuscleSpot>)

private object HxMuscleMap {
    val front = listOf(
        HxMuscleRegion("胸", listOf(HxMuscleSpot(0.50f, 0.28f, 0.13f, 0.045f))),
        HxMuscleRegion("腹", listOf(HxMuscleSpot(0.50f, 0.40f, 0.09f, 0.075f))),
        HxMuscleRegion("肩", listOf(HxMuscleSpot(0.50f, 0.22f, 0.16f, 0.030f))),
        HxMuscleRegion("手臂", listOf(HxMuscleSpot(0.27f, 0.31f, 0.045f, 0.075f), HxMuscleSpot(0.73f, 0.31f, 0.045f, 0.075f))),
        HxMuscleRegion("大腿前", listOf(HxMuscleSpot(0.43f, 0.66f, 0.055f, 0.085f), HxMuscleSpot(0.57f, 0.66f, 0.055f, 0.085f))),
        HxMuscleRegion("小腿", listOf(HxMuscleSpot(0.43f, 0.82f, 0.045f, 0.055f), HxMuscleSpot(0.57f, 0.82f, 0.045f, 0.055f)))
    )
    val back = listOf(
        HxMuscleRegion("背", listOf(HxMuscleSpot(0.50f, 0.30f, 0.13f, 0.080f))),
        HxMuscleRegion("肩", listOf(HxMuscleSpot(0.50f, 0.22f, 0.16f, 0.030f))),
        HxMuscleRegion("手臂", listOf(HxMuscleSpot(0.27f, 0.31f, 0.045f, 0.075f), HxMuscleSpot(0.73f, 0.31f, 0.045f, 0.075f))),
        HxMuscleRegion("臀", listOf(HxMuscleSpot(0.50f, 0.50f, 0.10f, 0.038f))),
        HxMuscleRegion("大腿后", listOf(HxMuscleSpot(0.43f, 0.64f, 0.055f, 0.085f), HxMuscleSpot(0.57f, 0.64f, 0.055f, 0.085f))),
        HxMuscleRegion("小腿", listOf(HxMuscleSpot(0.43f, 0.82f, 0.045f, 0.055f), HxMuscleSpot(0.57f, 0.82f, 0.045f, 0.055f)))
    )
    /** 动作名关键词启发映射：不是实测肌肉激活；匹配不到显诚实空态。 */
    val keywords: Map<String, List<String>> = mapOf(
        "胸" to listOf("卧推", "推胸", "飞鸟", "俯卧撑", "夹胸"),
        "肩" to listOf("推举", "平举", "肩", "飞鸟"),
        "手臂" to listOf("弯举", "臂屈伸", "三头", "二头", "臂"),
        "背" to listOf("引体", "划船", "下拉", "硬拉", "背"),
        "腹" to listOf("卷腹", "平板", "仰卧", "腹", "核心"),
        "臀" to listOf("臀桥", "臀"),
        "大腿前" to listOf("深蹲", "腿举", "弓步", "蹲", "腿屈伸"),
        "大腿后" to listOf("腿弯举", "硬拉", "腘"),
        "小腿" to listOf("提踵", "小腿")
    )

    fun inSpot(nx: Float, ny: Float, s: HxMuscleSpot): Boolean {
        val dx = (nx - s.cx) / s.rx
        val dy = (ny - s.cy) / s.ry
        return dx * dx + dy * dy <= 1.6f // 半径放宽 ~1.26 倍，手指容错
    }
}

/**
 * A380 三批：肌肉区域示意卡（真实交互）。前视/后视切换，点图上区域或名称 chip 选中；
 * 选中后按动作名关键词提示今日计划中的相关动作；映射为启发式并在文案中如实声明，
 * 无匹配/今日无计划动作显诚实空态。纯展示与选择，不写任何数据。
 */
@Composable
private fun HxMuscleMapCard(scheduledNames: List<String>) {
    val cs = MaterialTheme.colorScheme
    val pal = HealthNutritionTokens.palette(LocalAppDark.current)
    var view by remember { mutableStateOf(0) } // 0 前视 / 1 后视
    var sel by remember { mutableStateOf<String?>(null) }
    val views = listOf("前视", "后视")
    val regions = if (view == 0) HxMuscleMap.front else HxMuscleMap.back
    Column(
        Modifier.fillMaxWidth().testTag("workout_muscle_card")
            .background(cs.surfaceVariant.copy(alpha = 0.28f), RoundedCornerShape(12.dp))
            .border(1.dp, pal.cardBorder.copy(alpha = 0.8f), RoundedCornerShape(12.dp))
            .padding(11.dp)
    ) {
        Text("肌肉区域示意 · 点选看今日相关动作", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        Spacer(Modifier.height(6.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            views.forEachIndexed { i, label ->
                val on = i == view
                Text(
                    label, fontSize = 12.sp, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                    color = if (on) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.clip(RoundedCornerShape(99.dp))
                        .background(if (on) pal.accentText.copy(alpha = 0.18f) else Color.Transparent)
                        .clickable { view = i; sel = null }
                        .padding(horizontal = 12.dp, vertical = 4.dp)
                        .testTag("workout_muscle_view_" + label)
                )
            }
        }
        Spacer(Modifier.height(4.dp))
        Canvas(
            Modifier.fillMaxWidth().height(190.dp)
                .pointerInput(view) {
                    detectTapGestures { off ->
                        val nx = off.x / size.width
                        val ny = off.y / size.height
                        val hit = regions.firstOrNull { r -> r.spots.any { s -> HxMuscleMap.inSpot(nx, ny, s) } }
                        sel = if (hit != null && hit.name == sel) null else hit?.name
                    }
                }
        ) {
            val ink = cs.onSurface
            val w = size.width
            val h = size.height
            // 简化人形：头/躯干/四肢
            drawCircle(ink.copy(alpha = 0.30f), radius = w * 0.045f, center = Offset(w * 0.5f, h * 0.09f))
            drawRoundRect(
                ink.copy(alpha = 0.20f),
                topLeft = Offset(w * 0.36f, h * 0.155f), size = Size(w * 0.28f, h * 0.40f),
                cornerRadius = CornerRadius(w * 0.06f, w * 0.06f)
            )
            drawLine(ink.copy(alpha = 0.20f), Offset(w * 0.36f, h * 0.20f), Offset(w * 0.24f, h * 0.44f), strokeWidth = 3f)
            drawLine(ink.copy(alpha = 0.20f), Offset(w * 0.64f, h * 0.20f), Offset(w * 0.76f, h * 0.44f), strokeWidth = 3f)
            drawLine(ink.copy(alpha = 0.20f), Offset(w * 0.44f, h * 0.56f), Offset(w * 0.42f, h * 0.92f), strokeWidth = 4f)
            drawLine(ink.copy(alpha = 0.20f), Offset(w * 0.56f, h * 0.56f), Offset(w * 0.58f, h * 0.92f), strokeWidth = 4f)
            // 区域热点：选中实心高亮，未选中描边
            regions.forEach { r ->
                val active = r.name == sel
                r.spots.forEach { s ->
                    val topLeft = Offset((s.cx - s.rx) * w, (s.cy - s.ry) * h)
                    val sz = Size(s.rx * 2f * w, s.ry * 2f * h)
                    if (active) drawOval(pal.accentText.copy(alpha = 0.45f), topLeft, sz)
                    else drawOval(ink.copy(alpha = 0.35f), topLeft, sz, style = Stroke(2f))
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        listOf(regions.map { it.name }.chunked(3)).forEach { chunkList ->
            chunkList.forEach { chunk ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(vertical = 2.dp)) {
                    chunk.forEach { name ->
                        val on = name == sel
                        Text(
                            name, fontSize = 12.sp,
                            fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                            color = if (on) cs.onSurface else cs.onSurfaceVariant,
                            modifier = Modifier.clip(RoundedCornerShape(99.dp))
                                .background(if (on) pal.accentText.copy(alpha = 0.18f) else Color.Transparent)
                                .clickable { sel = if (on) null else name }
                                .padding(horizontal = 10.dp, vertical = 3.dp)
                                .testTag("workout_muscle_region_" + name)
                        )
                    }
                }
            }
        }
        Spacer(Modifier.height(4.dp))
        if (sel != null) {
            val kws = HxMuscleMap.keywords[sel] ?: emptyList()
            val matched = scheduledNames.filter { n -> kws.any { n.contains(it) } }
            Text(
                if (matched.isEmpty()) "「" + sel + "」· 今日计划动作里没有按关键词匹配到该区域的动作"
                else "「" + sel + "」· 今日相关：" + matched.joinToString(" · "),
                fontSize = 12.sp, lineHeight = 17.sp,
                color = if (matched.isEmpty()) cs.onSurfaceVariant else cs.onSurface,
                modifier = Modifier.testTag("workout_muscle_result")
            )
        } else {
            Text(
                if (scheduledNames.isEmpty()) "今日没有计划日动作；区域提示为空不是数据错误。"
                else "点图上区域或名称选中；映射按动作名关键词提示（如「卧推」→胸），不是实测肌肉激活。",
                fontSize = 11.sp, lineHeight = 16.sp, color = cs.onSurfaceVariant,
                modifier = Modifier.testTag("workout_muscle_hint")
            )
        }
    }
}
