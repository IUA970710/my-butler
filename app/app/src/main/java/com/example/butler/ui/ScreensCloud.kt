package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.roundToInt
import java.util.concurrent.atomic.AtomicBoolean
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.presentation.cloud.CloudTaskEditorController
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LunarCalendar
import com.example.butler.data.NoticeRow
import com.example.butler.data.ReminderSchedule
import com.example.butler.data.UpdateInfo
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale


@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun CloudTaskList(
    tasks: List<CloudTask>,
    readError: String = "",
    onEdit: (CloudTask) -> Unit,
    onDelete: (CloudTask) -> Unit,
    onAdd: () -> Unit,
    // A168（2026-12-10 用户拍板）：列表滚动位置由调用方提升，编辑返回不丢位置。
    // 默认 null 走内部 remember（独立调用/测试零回归）。
    listState: androidx.compose.foundation.lazy.LazyListState? = null
) {
    val cs = MaterialTheme.colorScheme
    LazyColumn(Modifier.fillMaxSize(),
        state = listState ?: androidx.compose.foundation.lazy.rememberLazyListState(),
        contentPadding = PaddingValues(16.dp)) {
        item {
            Button(onClick = onAdd, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("＋ 新增云端任务")
            }
            Spacer(Modifier.height(12.dp))
        }
        if (tasks.isEmpty()) {
            // A90：显示真实原因，网络正常时不再误导用户去检查网络；
            // A232：改为统一空/错误状态视图，主操作「新增云端任务」直达 onAdd。
            item {
                AppStateView(
                    glyph = if (readError.isBlank()) "◇" else "!",
                    title = if (readError.isBlank()) "云端暂无任务" else "云端任务读取失败",
                    reason = if (readError.isBlank()) "可在下方新增并上传，由云端定时执行" else readError,
                    actionText = "新增云端任务",
                    onAction = onAdd
                )
            }
        } else {
            items(tasks, key = { it.id }) { t ->
                // A232：稳定 key + animateItem → 增删/重排有过渡，不闪跳。
                androidx.compose.foundation.layout.Box(Modifier.animateItem()) {
                    CloudTaskCard(t = t, onEdit = onEdit, onDelete = onDelete)
                }
            }
        }
        item { Spacer(Modifier.height(40.dp)) }
    }
}

// A158：云端任务卡片抽成真实共享组件，截图测试与实机调用同一份代码。
@Composable
internal fun CloudTaskCard(
    t: CloudTask,
    onEdit: (CloudTask) -> Unit,
    onDelete: (CloudTask) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val tk = HomeCardTokens
    val appDark = com.example.butler.LocalAppDark.current
    // A380 大改第二批：与 LocalTaskCard 同画风（玻璃 rim 半透明卡 + 红色时间行 + 同款编辑/删除钮）。
    // 语义不变：无开关（云端启用态经编辑页改），●/○ 状态点保留。
    Card(
        Modifier.fillMaxWidth().padding(bottom = 8.dp)
            .border(tk.CardBorderWidth, if (appDark) tk.GlassRimDark else tk.GlassRimLight, RoundedCornerShape(12.dp)),
        colors = CardDefaults.cardColors(containerColor = cs.surface.copy(
            alpha = if (appDark) tk.CardSurfaceAlpha else tk.CardSurfaceAlphaLight)),
        shape = RoundedCornerShape(12.dp)
    ) {
        Column(Modifier.padding(tk.CompactCardPad)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(RoundedCornerShape(3.dp))
                    .background(if (t.enabled) cs.primary else cs.onSurfaceVariant))
                Spacer(Modifier.width(8.dp))
                Text(t.name, fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                    color = if (t.enabled) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
            }
            Spacer(Modifier.height(tk.CompactTextGap))
            Row(verticalAlignment = Alignment.Bottom) {
                Column(Modifier.weight(1f)) {
                    Text("每天 " + CloudTaskEditorController.slotLabel(t.cron),
                        fontSize = 18.sp, fontWeight = FontWeight.Bold,
                        color = if (t.enabled) Color(0xFFC05664) else Color(0xFFD27B87).copy(alpha = 0.75f))
                    Spacer(Modifier.height(2.dp))
                    Text(if (t.enabled) "启用中" else "已停用",
                        style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
                CardEditDeleteActions(onEdit = { onEdit(t) }, onDelete = { onDelete(t) })
            }
        }
    }
}
/** 云端任务编辑页：只暴露用户可理解的字段，脚本配置由预设模板固定。 */
@Composable
fun CloudTaskEditScreen(
    editing: CloudTask?,
    allTasks: List<CloudTask> = emptyList(),
    onSave: (CloudTask) -> Unit,
    onCancel: () -> Unit
) {
    val editor = remember(editing, allTasks) { CloudTaskEditorController(editing, allTasks) }
    val name = editor.name
    val notifyTitle = editor.notifyTitle
    val slot = editor.slot
    val enabled = editor.enabled
    val preset = editor.preset
    val error = editor.error
    val winStart = editor.winStart
    val winEnd = editor.winEnd
    val isReturnTask = editor.isReturnTask
    val slotHour = editor.slotHour
    val slotMinute = editor.slotMinute
    val cs = MaterialTheme.colorScheme
    val haptics = rememberHaptics() // A232：保存成功/校验失败分层反馈
    LaunchedEffect(error) { if (error.isNotBlank()) haptics.reject() }
    // A77：返程机票的比价日期窗口（用户回深日期会变，必须可自选）。
    // A85：window_* 已改为可空（Gson 对去程任务填 null），用 ?. + 默认值兜底。
    // A229：返程识别必须用 tags（含 return），不能只看 id=="flight_return"——
    // 用户新建的返程任务 id 是 custom-xxx，旧判断会让编辑页丢掉日期窗口字段。

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                if (editing == null) "新建云端任务" else "编辑云端任务",
                style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                color = cs.onSurface
            )
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurfaceVariant,
                modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.CenterEnd)
                    .clickable { onCancel() }.padding(horizontal = 8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            if (editing == null) {
                Text("任务类型（脚本配置由预设决定）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    editor.presetsRow1.forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { editor.preset = key }, Modifier.weight(1f))
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    editor.presetsRow2.forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { editor.preset = key }, Modifier.weight(1f))
                    }
                }
                Spacer(Modifier.height(16.dp))
            } else {
                Text("任务类型：${presetLabel(editing)}（脚本配置不可修改）",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(16.dp))
            }

            OutlinedTextField(value = name, onValueChange = { editor.name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = notifyTitle, onValueChange = { editor.notifyTitle = it },
                label = { Text("通知标题（留空则用任务名称）") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))

            Text("执行时间（每天，滚轮选择，24小时制）",
                style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            // A230：手动输入改滚轮。wheel 回调的时/分由 twoDigits 严格两位补零拼回
            // HH:mm，继续走 parseSlot/cronForSlot 契约（A226 任意时间双源兜底不变）。
            WheelTimePicker(
                hour = slotHour,
                minute = slotMinute,
                onTimeChange = { h, m -> editor.updateSlot(h, m) },
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(16.dp))

            // A77：仅返程机票显示比价日期窗口。格式 YYYY-MM-DD，云端 check.py 按此窗口取价。
            if (isReturnTask) {
                Text("比价日期范围（哈尔滨 → 深圳，可自选）",
                    style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                OutlinedTextField(value = winStart, onValueChange = { editor.winStart = it },
                    label = { Text("最早出发日 YYYY-MM-DD") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(value = winEnd, onValueChange = { editor.winEnd = it },
                    label = { Text("最晚出发日 YYYY-MM-DD") },
                    modifier = Modifier.fillMaxWidth(), singleLine = true)
                Spacer(Modifier.height(4.dp))
                Text("保存后下次触发即按新日期比价；航司固定龙江/春秋/南航/海航/长龙，评分沿用现行机制。",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(16.dp))
            }

            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用任务", modifier = Modifier.weight(1f), color = cs.onSurface)
                Switch(checked = enabled, onCheckedChange = { editor.enabled = it })
            }
            Spacer(Modifier.height(8.dp))
            Text("保存后下次触发即生效；新增任务会复用预设脚本，同类脚本建议只保留一个任务。",
                style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            if (error.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(error, color = cs.error, style = MaterialTheme.typography.bodySmall)
            }
            Spacer(Modifier.height(24.dp))
            Button(onClick = {
                val saved = editor.save()
                if (saved != null) {
                    haptics.confirm() // A232：校验通过即给成功级反馈
                    onSave(saved)
                }
            }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("保存")
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

// A79：去程/返程互斥判定。返程 = id 为 flight_return 或 tags 含 return；
// 去程 = tags 含 flight 且不含 return。用于「同时启用」校验与机票页动态选报告。
internal fun isReturn(t: CloudTask): Boolean = CloudTaskEditorController.isReturn(t)

internal fun isFlight(t: CloudTask): Boolean = CloudTaskEditorController.isFlight(t)

internal fun isOutbound(t: CloudTask): Boolean = CloudTaskEditorController.isOutbound(t)

/** 报告选择必须与任务编辑同一口径：返程按tags(return)识别，不能只认旧固定id；新建返程id是custom-*。 */
internal fun flightReportKeyFor(tasks: List<CloudTask>): String {
    val outboundEnabled = tasks.any { it.enabled && isOutbound(it) }
    val returnEnabled = tasks.any { it.enabled && isFlight(it) && isReturn(it) }
    return if (returnEnabled && !outboundEnabled) "flight_return" else "flight"
}

/** A77：轻量日期格式校验（YYYY-MM-DD），不引入 java.time——minSdk24 上 java.time 会崩。 */
internal fun isDateOk(s: String): Boolean = CloudTaskEditorController.isDateOk(s)

@Composable
internal fun ChoiceChip(
    text: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    Box(
        modifier.clip(RoundedCornerShape(18.dp))
            .background(if (selected) cs.primary else cs.surfaceVariant)
            .clickable { onClick() }
            .padding(vertical = 10.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(text, color = if (selected) cs.onPrimary else cs.onSurface,
            style = MaterialTheme.typography.bodyMedium)
    }
}

internal fun presetLabel(task: CloudTask): String {
    // A229：返程任务 tags 首元素是 "flight"，旧 when(firstOrNull) 会误显示"机票监控"。
    if (task.tags.any { it.equals("return", ignoreCase = true) }) return "返程机票"
    return when (task.tags.firstOrNull()) {
        "weather" -> "天气日报"
        "etf" -> "ETF 看板"
        "flight" -> "机票监控"
        "watchdog" -> "任务巡检"
        else -> "自定义任务"
    }
}

/**
 * 首次启动的推送/保活引导：国产 ROM 会杀后台、冻结轮询、拦截横幅。
 * 三步引导用户放开限制，是"早上准时收到提醒"的必要条件。
 * 用 Dialog 而非全屏页，用户可快速跳过，不阻塞首帧。
 */