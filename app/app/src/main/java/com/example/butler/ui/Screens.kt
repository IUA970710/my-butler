// A80（2026-12-01 用户拍板）：结果页顶栏「测试弹窗」按钮已移除（验证链路多次跑通、基本没用）。
// A178（2026-12-10）：「检查更新」入口只在首页，报告页顶栏不设。
package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.roundToInt
import java.util.concurrent.atomic.AtomicBoolean
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LunarCalendar
import com.example.butler.data.NoticeRow
import com.example.butler.data.ReminderSchedule
import com.example.butler.data.UpdateInfo
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

/** 薄客户端 GUI：只做数据呈现 + 本地任务管理，不做表单式云端输入。 */
/** 任务编辑页：名称、时间、重复、备注、开关、同步云端。 */
@Composable
fun TaskEditScreen(
    editing: LocalTask?,
    onSave: (LocalTask) -> Unit,
    onCancel: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    var name by remember { mutableStateOf(editing?.name ?: "") }
    var hour by remember { mutableStateOf(editing?.time?.split(":")?.getOrNull(0) ?: "08") }
    var minute by remember { mutableStateOf(editing?.time?.split(":")?.getOrNull(1) ?: "00") }
    var repeatDays by remember { mutableStateOf(editing?.repeatDays ?: emptyList()) }
    var rule by remember { mutableStateOf(editing?.rule ?: ReminderSchedule.WEEKLY) }
    var monthDay by remember { mutableStateOf((editing?.monthDay ?: 1).toString()) }
    var yearMonth by remember { mutableStateOf((editing?.yearMonth ?: 1).toString()) }
    var advanceDays by remember { mutableStateOf((editing?.advance ?: 0).toString()) }
    var category by remember { mutableStateOf(editing?.cat ?: "其他") }
    var pinned by remember { mutableStateOf(editing?.isPinned ?: false) }
    var note by remember { mutableStateOf(editing?.note ?: "") }
    var enabled by remember { mutableStateOf(editing?.enabled ?: true) }
    var calendarType by remember { mutableStateOf(if (editing?.isLunar == true) "lunar" else "solar") }
    var fundMode by remember { mutableStateOf(editing?.isFundMode ?: false) }
    var fundAmount by remember { mutableStateOf(editing?.fundAmountText ?: "") }
    var fundEarly by remember { mutableStateOf(editing?.isFundEarly ?: false) }
    var error by remember { mutableStateOf("") }
    val haptics = rememberHaptics() // A232：保存成功分层反馈
    // A232：校验失败（error 由空变非空）给一次 reject；成功分支内部单独 confirm。
    LaunchedEffect(error) { if (error.isNotBlank()) haptics.reject() }
    val ruleLabels = listOf(
        ReminderSchedule.WEEKLY to "每周（按星期）",
        ReminderSchedule.MONTHLY_DAY to "每月固定日",
        ReminderSchedule.MONTHLY_LAST to "每月最后一天",
        ReminderSchedule.YEARLY to "每年（生日）"
    )
    val categories = listOf("居住", "健康", "人情", "其他")

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(if (editing == null) "新建提醒" else "编辑提醒", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurface,
                modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.CenterEnd)
                    .clickable { onCancel() }.padding(horizontal = 8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            Text("提醒时间（滚轮选择）", style = MaterialTheme.typography.labelLarge, color = cs.onSurface)
            Spacer(Modifier.height(4.dp))
            // A230：时/分手动输入改滚轮。hour/minute 仍保留两位补零字符串状态，
            // 保存分支的 toIntOrNull 校验与 "%02d:%02d" 拼装契约完全不变。
            WheelTimePicker(
                hour = hour.toIntOrNull() ?: 8,
                minute = minute.toIntOrNull() ?: 0,
                onTimeChange = { h, m -> hour = twoDigits(h); minute = twoDigits(m) },
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(16.dp))
            Text("重复规则", style = MaterialTheme.typography.labelLarge, color = cs.onSurface)
            Spacer(Modifier.height(4.dp))
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                ruleLabels.chunked(2).forEach { pair ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        pair.forEach { (key, label) ->
                            Box(
                                Modifier.weight(1f).heightIn(min = 40.dp)
                                    .clip(RoundedCornerShape(16.dp))
                                    .background(if (rule == key) cs.primary else cs.surfaceVariant)
                                    .clickable { rule = key },
                                contentAlignment = Alignment.Center
                            ) {
                                Text(label, color = if (rule == key) cs.onPrimary else cs.onSurface,
                                    style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center)
                            }
                        }
                    }
                }
            }
            if (rule == ReminderSchedule.WEEKLY) {
                Spacer(Modifier.height(8.dp))
                Text("星期（不勾选=每天）", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    DAY_LABELS.forEachIndexed { idx, label ->
                        val selected = idx in repeatDays
                        Box(
                            Modifier.size(38.dp).clip(RoundedCornerShape(19.dp))
                                .background(if (selected) cs.primary else cs.surfaceVariant)
                                .clickable {
                                    repeatDays = if (idx in repeatDays) repeatDays - idx else repeatDays + idx
                                },
                            contentAlignment = Alignment.Center
                        ) {
                            Text(label, color = if (selected) cs.onPrimary else cs.onSurface,
                                style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }
            if (rule == ReminderSchedule.MONTHLY_DAY || rule == ReminderSchedule.YEARLY) {
                // 每年（生日）支持阳历/农历切换（Material 3 二选一用分段按钮，不用 Switch）。
                if (rule == ReminderSchedule.YEARLY) {
                    Spacer(Modifier.height(8.dp))
                    Text("历法", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                    Spacer(Modifier.height(4.dp))
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("solar" to "阳历（公历）", "lunar" to "农历（阴历）").forEach { (key, label) ->
                            Box(
                                Modifier.weight(1f).heightIn(min = 44.dp)
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(if (calendarType == key) cs.primary else cs.surfaceVariant)
                                    .clickable { calendarType = key },
                                contentAlignment = Alignment.Center
                            ) {
                                Text(label, color = if (calendarType == key) cs.onPrimary else cs.onSurface,
                                    style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center)
                            }
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (rule == ReminderSchedule.YEARLY) {
                        OutlinedTextField(
                            value = yearMonth, onValueChange = { yearMonth = it.filter { c -> c.isDigit() }.take(2) },
                            label = { Text(if (calendarType == "lunar") "农历月" else "月") },
                            modifier = Modifier.width(90.dp), singleLine = true)
                    }
                    OutlinedTextField(value = monthDay, onValueChange = { monthDay = it.filter { c -> c.isDigit() }.take(2) },
                        label = { Text(if (calendarType == "lunar") "农历日" else "日") },
                        modifier = Modifier.width(90.dp), singleLine = true)
                }
                if (rule == ReminderSchedule.YEARLY && calendarType == "lunar") {
                    Spacer(Modifier.height(8.dp))
                    val lm = yearMonth.toIntOrNull()
                    val ld = monthDay.toIntOrNull()
                    val now = Calendar.getInstance()
                    val thisYearLunar = if (lm != null && ld != null) LunarCalendar.lunarToSolar(LunarCalendar.currentLunarYear(now), lm, ld) else null
                    val nextLunar = if (lm != null && ld != null) LunarCalendar.nextLunarOccurrence(lm, ld, now) else null
                    Column(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                            .background(cs.surfaceVariant).padding(12.dp)
                    ) {
                        Text("农历生日对应的公历日期（自动换算）", style = MaterialTheme.typography.labelMedium, color = cs.onSurface)
                        val fmt = SimpleDateFormat("yyyy年M月d日 E", Locale.getDefault())
                        if (nextLunar != null) {
                            Text("下一次　${fmt.format(nextLunar.time)}", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                        }
                        if (thisYearLunar != null && nextLunar != null && thisYearLunar != nextLunar) {
                            Text("今年　　${fmt.format(thisYearLunar.time)}", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                        }
                        Text("每年自动重算，闰月默认过第一个月", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                    }
                }
            }
            if (!fundMode) {
                Spacer(Modifier.height(12.dp))
                OutlinedTextField(value = advanceDays, onValueChange = { advanceDays = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("提前几天提醒（0=仅当日）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            }
            Spacer(Modifier.height(12.dp))
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.weight(1f)) {
                    Text("股市资金准备", color = cs.onSurface)
                    Text("按交易日倒推卖出 / 转出 / 缴款", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                }
                Switch(checked = fundMode, onCheckedChange = { fundMode = it })
            }
            if (fundMode) {
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = fundAmount,
                    onValueChange = { fundAmount = it.filter { c -> c.isDigit() || c == '.' }.take(10) },
                    label = { Text("资金金额（选填，元）") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true
                )
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.weight(1f)) {
                        Text("提前一天到账", color = cs.onSurface)
                        Text("打开后转出日再提前一个交易日", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                    }
                    Switch(checked = fundEarly, onCheckedChange = { fundEarly = it })
                }
                Spacer(Modifier.height(8.dp))
                val previewTask = LocalTask(
                    id = "preview", name = "预览", time = "$hour:$minute",
                    repeatRule = rule, monthDay = monthDay.toIntOrNull(), yearMonth = yearMonth.toIntOrNull(),
                    fundMode = true, fundEarly = fundEarly
                )
                val plan = ReminderSchedule.fundPlan(previewTask, Calendar.getInstance())
                val fmt = SimpleDateFormat("M月d日 E", Locale.getDefault())
                Column(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .background(cs.surfaceVariant).padding(12.dp)
                ) {
                    Text("自动排程（按交易日倒推）", style = MaterialTheme.typography.labelMedium, color = cs.onSurface)
                    if (plan != null) {
                        // A34：预览文案跟随任务名，不写死用途（医保/房租同一套设置）。
                        val purpose = name.ifBlank { "该事项" }
                        val amountText = fundAmount.ifBlank { "${purpose}资金" }
                        Text("① ${fmt.format(plan.sell.time)} 09:15　卖出 $amountText", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                        Text("② ${fmt.format(plan.transfer.time)} 09:00　转到银行卡", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                        Text("③ ${fmt.format(plan.rent.time)} $hour:$minute　缴 $purpose", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                    } else {
                        Text("当前规则算不出交易日，保存后不会排三段提醒", style = MaterialTheme.typography.bodySmall, color = cs.onSurface)
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
            Text("分类", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                categories.forEach { c ->
                    Box(
                        Modifier.clip(RoundedCornerShape(16.dp))
                            .background(if (category == c) cs.primary else cs.surfaceVariant)
                            .heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                            .clickable { category = c }.padding(horizontal = 12.dp, vertical = 6.dp)
                    ) {
                        Text(c, color = if (category == c) cs.onPrimary else cs.onSurface,
                            style = MaterialTheme.typography.labelMedium)
                    }
                }
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("置顶", color = cs.onSurface, modifier = Modifier.weight(1f))
                Switch(checked = pinned, onCheckedChange = { pinned = it })
            }
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("备注（可选）") },
                modifier = Modifier.fillMaxWidth(), minLines = 2, maxLines = 4)
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用提醒", color = cs.onSurface, modifier = Modifier.weight(1f))
                Switch(checked = enabled, onCheckedChange = { enabled = it })
            }
            if (error.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = cs.error, style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(24.dp))
            Button(onClick = {
                val h = hour.toIntOrNull()
                val m = minute.toIntOrNull()
                val md = monthDay.toIntOrNull()
                val ym = yearMonth.toIntOrNull()
                val adv = if (fundMode) 0 else advanceDays.toIntOrNull()
                when {
                    name.isBlank() -> error = "请填写任务名称"
                    h == null || h !in 0..23 -> error = "小时需在 0-23 之间"
                    m == null || m !in 0..59 -> error = "分钟需在 0-59 之间"
                    rule == ReminderSchedule.MONTHLY_DAY && (md == null || md !in 1..31) -> error = "固定日需在 1-31 之间"
                    rule == ReminderSchedule.YEARLY && (ym == null || ym !in 1..12 || md == null || md !in 1..31) ->
                        error = "生日月 1-12、日 1-31"
                    adv == null || adv !in 0..30 -> error = "提前天数需在 0-30 之间"
                    else -> {
                        error = ""
                        haptics.confirm() // A232：校验通过即给成功级反馈
                        val time = String.format(Locale.getDefault(), "%02d:%02d", h, m)
                        onSave(
                            LocalTask(
                                id = editing?.id ?: "local-${System.currentTimeMillis()}",
                                name = name.trim(),
                                time = time,
                                repeatDays = repeatDays.sorted(),
                                repeatRule = rule,
                                monthDay = md,
                                yearMonth = ym,
                                advanceDays = adv,
                                category = category,
                                pinned = pinned,
                                note = note.trim(),
                                enabled = enabled,
                                syncToCloud = false,  // 2026-11-27 用户拍板移除同步功能：提醒本机执行
                                fundMode = fundMode,
                                fundAmount = fundAmount.trim(),
                                fundEarly = fundEarly,
                                calendarType = if (rule == ReminderSchedule.YEARLY) calendarType else null,
                                createdAt = editing?.createdAt ?: System.currentTimeMillis()
                            )
                        )
                    }
                }
            }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("保存")
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

