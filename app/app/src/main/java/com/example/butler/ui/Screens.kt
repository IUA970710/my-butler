package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.lazy.LazyColumn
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
import kotlin.math.roundToInt
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.NoticeRow
import com.example.butler.data.ReminderSchedule
import com.example.butler.data.UpdateInfo
import java.util.Locale

/** 薄客户端 GUI：只做数据呈现 + 本地任务管理，不做表单式云端输入。 */

private val DAY_LABELS = listOf("日", "一", "二", "三", "四", "五", "六")

/** 主看板：概览 + 未读提醒 + 本地提醒 + 云端任务。去掉了对话输入框。 */
@Composable
fun HomeScreen(
    localTasks: List<LocalTask>,
    cloudTaskCount: Int,
    dataUpdatedAt: String,
    loading: Boolean,
    latestNotice: NoticeRow?,
    onOpenNotice: (NoticeRow) -> Unit,
    onRefresh: () -> Unit,
    onOpenResults: () -> Unit,
    onOpenCloudTasks: () -> Unit,
    onAdd: () -> Unit,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    onSync: (LocalTask) -> Unit,
    updateInfo: UpdateInfo? = null,
    onOpenUpdate: () -> Unit = {}
) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize()) {
        // 顶部品牌栏
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("昊动", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold, color = cs.primary)
            Spacer(Modifier.weight(1f))
            Text("私人管家", style = MaterialTheme.typography.bodyMedium, color = cs.onSurfaceVariant)
        }

        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)
        ) {
            // 数据截至徽标 + 刷新入口：冷启动先显缓存，后台刷新，杜绝"卡 0"错觉。
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                val fresh = dataUpdatedAt.isNotBlank() && !dataUpdatedAt.startsWith("很久")
                Text(
                    (if (fresh) "● " else "○ ") + (dataUpdatedAt.ifBlank { "正在同步云端…" }),
                    style = MaterialTheme.typography.labelSmall,
                    color = if (fresh) cs.primary else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    if (loading) "同步中…" else "↻ 刷新",
                    style = MaterialTheme.typography.labelSmall,
                    color = cs.primary,
                    modifier = Modifier.clickable { onRefresh() }.padding(8.dp)
                )
            }
            if (updateInfo != null) {
                Spacer(Modifier.height(6.dp))
                Text("● 发现新版本 ${updateInfo?.versionName ?: ""}，点此更新 ›",
                    style = MaterialTheme.typography.labelSmall, color = cs.primary,
                    modifier = Modifier.clickable { onOpenUpdate() }.padding(4.dp))
            }

            // 概览卡
            Card(
                Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = cs.primaryContainer),
                shape = RoundedCornerShape(16.dp)
            ) {
                Row(Modifier.fillMaxWidth().padding(20.dp)) {
                    StatBlock("本地提醒", localTasks.count { it.enabled }.toString())
                    Spacer(Modifier.weight(1f))
                    StatBlock("已同步云端", localTasks.count { it.enabled && it.syncToCloud }.toString())
                    Spacer(Modifier.weight(1f))
                    // 未加载完显示"…"而非 0，消除"卡住"错觉。
                    StatBlock("云端任务 ›", if (loading && cloudTaskCount == 0) "…" else cloudTaskCount.toString(),
                        modifier = Modifier.clickable { onOpenCloudTasks() }.padding(4.dp))
                }
            }
            Spacer(Modifier.height(12.dp))

            // 未读通知卡：首页直达，不用进二级页找。
            latestNotice?.let { n ->
                Card(
                    Modifier.fillMaxWidth().clickable { onOpenNotice(n) },
                    colors = CardDefaults.cardColors(containerColor = cs.surface),
                    shape = RoundedCornerShape(14.dp)
                ) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("🔔", style = MaterialTheme.typography.titleMedium)
                            Spacer(Modifier.width(8.dp))
                            Text("最新提醒", style = MaterialTheme.typography.labelMedium, color = cs.primary)
                            Spacer(Modifier.weight(1f))
                            Text("查看详情 ›", style = MaterialTheme.typography.labelSmall, color = cs.primary)
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(n.title, style = MaterialTheme.typography.titleSmall, color = cs.onSurface)
                        Spacer(Modifier.height(4.dp))
                        Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant, maxLines = 2)
                        Spacer(Modifier.height(4.dp))
                        Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    }
                }
                Spacer(Modifier.height(12.dp))
            }

            Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("查看执行动态与报告")
            }
            Spacer(Modifier.height(20.dp))

            // 本地提醒（方案A 时间流清单：按到期分组 + 提前量徽章）
            SectionTitle("事项提醒（本机到点提醒）")
            if (localTasks.isEmpty()) {
                EmptyHint("还没有事项提醒，点右下角 ＋ 新建")
            } else {
                val (today, upcoming) = groupTasksByDue(localTasks)
                if (today.isNotEmpty()) {
                    Text("● 今天", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    today.forEach { task ->
                        LocalTaskCard(task, onEdit, onDelete, onToggle, onSync)
                        Spacer(Modifier.height(8.dp))
                    }
                }
                if (upcoming.isNotEmpty()) {
                    Text("● 即将到来", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    upcoming.forEach { task ->
                        LocalTaskCard(task, onEdit, onDelete, onToggle, onSync)
                        Spacer(Modifier.height(8.dp))
                    }
                }
            }
            Spacer(Modifier.height(16.dp))

            // 云端任务（只读）
            SectionTitle("云端任务（定时执行）")
            EmptyHint("原有的天气/ETF/机票/巡检任务由云端定时执行，可在「执行动态」里查看结果。")
            Spacer(Modifier.height(80.dp))
        }
    }

    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
        FloatingActionButton(
            onClick = onAdd,
            modifier = Modifier.padding(20.dp),
            containerColor = cs.primary,
            contentColor = cs.onPrimary
        ) { Text("＋", style = MaterialTheme.typography.headlineMedium) }
    }
    }
}

@Composable
private fun StatBlock(label: String, value: String, modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
        Text(label, style = MaterialTheme.typography.labelSmall, color = cs.onPrimaryContainer)
    }
}

@Composable
private fun SectionTitle(text: String) {
    Text(
        text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(bottom = 8.dp)
    )
}

@Composable
private fun EmptyHint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(vertical = 4.dp))
}

@Composable
private fun LocalTaskCard(
    task: LocalTask,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    onSync: (LocalTask) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Card(
        Modifier.fillMaxWidth().clickable { onEdit(task) },
        colors = CardDefaults.cardColors(containerColor = cs.surface),
        shape = RoundedCornerShape(12.dp),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp)
    ) {
        Column(Modifier.padding(14.dp, 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(RoundedCornerShape(3.dp)).background(categoryColor(task.cat)))
                Spacer(Modifier.width(8.dp))
                if (task.isPinned) {
                    Text("置顶", style = MaterialTheme.typography.labelSmall, color = cs.primary)
                    Spacer(Modifier.width(6.dp))
                }
                Text(task.name, style = MaterialTheme.typography.titleMedium,
                    color = if (task.enabled) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Switch(checked = task.enabled, onCheckedChange = { onToggle(task) })
            }
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(task.time, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight(500), color = cs.primary)
                Spacer(Modifier.width(10.dp))
                Text(ruleLabel(task), style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                if (task.advance > 0) {
                    Box(Modifier.clip(RoundedCornerShape(9.dp)).background(cs.primary).padding(horizontal = 8.dp, vertical = 2.dp)) {
                        Text("提前${task.advance}天", style = MaterialTheme.typography.labelSmall, color = cs.onPrimary)
                    }
                }
            }
            if (task.note.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(task.note, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    if (task.syncToCloud) "已同步" else "仅本机",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (task.syncToCloud) cs.primary else cs.onSurfaceVariant,
                    modifier = Modifier.clickable { onSync(task) }.padding(2.dp)
                )
                Spacer(Modifier.weight(1f))
                Text("编辑", style = MaterialTheme.typography.labelSmall, color = cs.primary,
                    modifier = Modifier.clickable { onEdit(task) }.padding(4.dp))
                Spacer(Modifier.width(6.dp))
                Text("删除", style = MaterialTheme.typography.labelSmall, color = cs.error,
                    modifier = Modifier.clickable { onDelete(task) }.padding(4.dp))
            }
        }
    }
}

private fun repeatLabel(days: List<Int>): String = when {
    days.isEmpty() -> "每天"
    days.size == 7 -> "每天"
    days == listOf(1, 2, 3, 4, 5) -> "工作日"
    days == listOf(0, 6) -> "周末"
    else -> "每" + days.sorted().joinToString("、") { DAY_LABELS[it] }
}

/** 把事项按"今天到期 / 即将到来"分组；置顶项各组内排前。 */
private fun groupTasksByDue(tasks: List<LocalTask>): Pair<List<LocalTask>, List<LocalTask>> {
    val now = java.util.Calendar.getInstance()
    val today = java.util.Calendar.getInstance().apply {
        set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
        set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0)
    }
    val dueToday = mutableListOf<LocalTask>()
    val upcoming = mutableListOf<LocalTask>()
    tasks.forEach { task ->
        val occ = ReminderSchedule.nextOccurrence(task, now)
        val isToday = occ != null && !occ.before(today) && occ.before(
            (today.clone() as java.util.Calendar).apply { add(java.util.Calendar.DAY_OF_YEAR, 1) }
        )
        (if (isToday) dueToday else upcoming).add(task)
    }
    val cmp = compareBy<LocalTask> { !it.isPinned }.thenBy { it.time }
    return Pair(dueToday.sortedWith(cmp), upcoming.sortedWith(cmp))
}

/** 重复规则的中文短标签（卡片右下角展示）。 */
private fun ruleLabel(task: LocalTask): String = when (task.rule) {
    ReminderSchedule.MONTHLY_DAY -> "每月${task.day}号"
    ReminderSchedule.MONTHLY_LAST -> "每月最后一天"
    ReminderSchedule.YEARLY -> "${task.yearMonth ?: 1}月${task.day}日 · 每年"
    else -> repeatLabel(task.repeatDays)
}

private val CATEGORY_COLORS = mapOf("居住" to "#2FB89A", "健康" to "#E8A13A", "人情" to "#98A5A6", "其他" to "#98A5A6")
private fun categoryColor(cat: String): androidx.compose.ui.graphics.Color =
    androidx.compose.ui.graphics.Color(android.graphics.Color.parseColor(CATEGORY_COLORS[cat] ?: "#98A5A6"))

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
    var sync by remember { mutableStateOf(editing?.syncToCloud ?: false) }
    var error by remember { mutableStateOf("") }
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
            Text("取消", color = cs.onSurface, modifier = Modifier.clickable { onCancel() }.padding(8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            Text("提醒时间", style = MaterialTheme.typography.labelLarge, color = cs.onSurface)
            Spacer(Modifier.height(4.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(value = hour, onValueChange = { hour = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("时") }, modifier = Modifier.width(90.dp), singleLine = true)
                Text(":", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface, modifier = Modifier.padding(horizontal = 8.dp))
                OutlinedTextField(value = minute, onValueChange = { minute = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("分") }, modifier = Modifier.width(90.dp), singleLine = true)
            }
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
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (rule == ReminderSchedule.YEARLY) {
                        OutlinedTextField(value = yearMonth, onValueChange = { yearMonth = it.filter { c -> c.isDigit() }.take(2) },
                            label = { Text("月") }, modifier = Modifier.width(90.dp), singleLine = true)
                    }
                    OutlinedTextField(value = monthDay, onValueChange = { monthDay = it.filter { c -> c.isDigit() }.take(2) },
                        label = { Text("日") }, modifier = Modifier.width(90.dp), singleLine = true)
                }
            }
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(value = advanceDays, onValueChange = { advanceDays = it.filter { c -> c.isDigit() }.take(2) },
                label = { Text("提前几天提醒（0=仅当日）") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(12.dp))
            Text("分类", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                categories.forEach { c ->
                    Box(
                        Modifier.clip(RoundedCornerShape(16.dp))
                            .background(if (category == c) cs.primary else cs.surfaceVariant)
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
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.weight(1f)) {
                    Text("同步到云端备份", color = cs.onSurface)
                    Text("换机可恢复；提醒仍由本机执行", style = MaterialTheme.typography.labelSmall, color = cs.onSurface)
                }
                Switch(checked = sync, onCheckedChange = { sync = it })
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
                val adv = advanceDays.toIntOrNull()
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
                                syncToCloud = sync,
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

/** 结果页：执行动态 + 天气报告。 */
@Composable
fun ResultsScreen(
    tasks: List<CloudTask>,
    notices: List<NoticeRow>,
    reports: Map<String, String>,
    loading: Boolean,
    onBack: () -> Unit,
    onReload: () -> Unit,
    onDismissNotice: (NoticeRow) -> Unit,
    onClearNotices: () -> Unit,
    onEditCloud: (CloudTask) -> Unit,
    onDeleteCloud: (CloudTask) -> Unit,
    onAddCloud: () -> Unit,
    onTestNotice: () -> Unit,
    onCheckUpdate: () -> Unit,
    initialReportTab: Int = -1,
    initialTab: Int = -1
) {
    val cs = MaterialTheme.colorScheme
    val context = LocalContext.current
    val dark = isSystemInDarkTheme()
    // WebView 池随结果页生命周期：离开结果页统一 destroy，杜绝每切一次泄漏一个 WebView。
    val webPool = remember { WebViewPool(context) }
    DisposableEffect(webPool) {
        onDispose { webPool.destroyAll() }
    }
    LaunchedEffect(dark) { webPool.configureDark(dark) }
    var tab by remember { mutableStateOf(if (initialTab >= 0) initialTab else if (initialReportTab >= 0) 1 else 0) }
    var reportTab by remember { mutableStateOf(if (initialReportTab >= 0) initialReportTab else 0) }
    var pendingDelete by remember { mutableStateOf<CloudTask?>(null) }
    var selectedNotice by remember { mutableStateOf<NoticeRow?>(null) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("返回", color = cs.primary, modifier = Modifier.clickable { onBack() })
            Spacer(Modifier.weight(1f))
            Text("测试弹窗", color = cs.primary, modifier = Modifier.clickable { onTestNotice() }.padding(4.dp))
            Text("检查更新", color = cs.primary, modifier = Modifier.clickable { onCheckUpdate() }.padding(4.dp))
            Text("刷新", color = cs.primary, modifier = Modifier.clickable { onReload() }.padding(4.dp))
        }
        TabRow(selectedTabIndex = tab) {
            Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("执行动态") })
            Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("数据报告") })
            Tab(selected = tab == 2, onClick = { tab = 2 }, text = { Text("云端任务") })
        }
        // 按需组合当前页：不再用 alpha 叠放多个滚动容器/原生 WebView，
        // 否则非活动页会争抢滑动手势，导致"手指在动、页面不随动"的偶发失灵。
        // 报告用 WebViewPool：池内 WebView 复用，只有活动 tab 的 WebView attach 到容器。
        Box(Modifier.fillMaxSize()) {
            when (tab) {
                0 -> NoticeList(notices, onDismiss = onDismissNotice, onOpen = { selectedNotice = it }, onClear = onClearNotices)
                1 -> ReportPanel(reports, reportTab, webPool) { reportTab = it }
                2 -> CloudTaskList(tasks, onEditCloud, { pendingDelete = it }, onAddCloud)
            }
            if (loading) {
                Box(
                    Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface.copy(alpha = 0.5f)),
                    contentAlignment = Alignment.Center
                ) { CircularProgressIndicator() }
            }
        }
    }
    pendingDelete?.let { task ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            title = { Text("删除云端任务") },
            text = { Text("确定删除「${task.name}」吗？删除后云端将不再执行该任务。") },
            confirmButton = {
                TextButton(onClick = { onDeleteCloud(task); pendingDelete = null }) {
                    Text("删除", color = cs.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) { Text("取消") }
            }
        )
    }
    selectedNotice?.let { n ->
        AlertDialog(
            onDismissRequest = { selectedNotice = null },
            title = { Text(n.title) },
            text = {
                Column {
                    Text(n.body, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
                    Spacer(Modifier.height(8.dp))
                    Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    val reportTabHint = when {
                        n.title.contains("天气") -> "天气"
                        n.title.contains("ETF") -> "ETF"
                        n.title.contains("机票") -> "机票"
                        else -> ""
                    }
                    if (reportTabHint.isNotBlank()) {
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "完整数据请到「数据报告 → $reportTabHint」页查看",
                            style = MaterialTheme.typography.bodySmall, color = cs.primary
                        )
                    }
                }
            },
            confirmButton = { TextButton(onClick = { selectedNotice = null }) { Text("关闭") } }
        )
    }
}

@Composable
private fun NoticeList(
    notices: List<NoticeRow>,
    onDismiss: (NoticeRow) -> Unit,
    onOpen: (NoticeRow) -> Unit,
    onClear: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text("共 ${notices.size} 条", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            Spacer(Modifier.weight(1f))
            if (notices.isNotEmpty()) {
                Text("一键清空", color = cs.error, modifier = Modifier.clickable { onClear() }.padding(8.dp))
            }
        }
        if (notices.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("暂无执行记录", color = cs.onSurfaceVariant)
            }
        } else {
            // LazyColumn 只组合可见项：19+ 张卡不再一次性构造，切 tab 回来首帧大幅提速。
            val listState = rememberLazyListState()
            LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = PaddingValues(horizontal = 16.dp)) {
                items(notices, key = { it.id }) { n ->
                    SwipeableNoticeCard(n, onDismiss, onOpen)
                }
            }
        }
    }
}

/** 可左右甩出删除的通知卡片 + 首次出现弹出动画。 */
@Composable
private fun SwipeableNoticeCard(
    n: NoticeRow,
    onDismiss: (NoticeRow) -> Unit,
    onOpen: (NoticeRow) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val density = LocalDensity.current
    // 阈值降到 64dp：约一个拇指轻推的距离即可甩出，接近系统通知栏手感。
    val threshold = with(density) { 64.dp.toPx() }
    // 快速甩动判定：速度超过阈值（px/ms）时，即使距离不足也删除。
    val velocityThreshold = 0.35f
    // 拖动位移用普通 State 直接更新（非 suspend、零协程延迟，最跟手）；
    // 回弹/飞出动画才用 Animatable 驱动这个 State。
    var offsetX by remember { mutableStateOf(0f) }
    val scope = rememberCoroutineScope()
    // 入场淡入动画已移除：切 tab 重建时会重播 19 次 tween，是切换掉帧的放大源。
    // 甩出删除手势完整保留；卡片本身即时可见，无首帧空白。

    Box(
        Modifier
            .fillMaxWidth()
            .padding(bottom = 8.dp)
            .offset { IntOffset(offsetX.roundToInt(), 0) }
            .pointerInput(n.id) {
                // 速度状态保存在手势协程内，跨回调共享且重组不丢失。
                var lastTime = 0L
                var lastVelocity = 0f
                detectHorizontalDragGestures(
                    onDragStart = { lastTime = 0L; lastVelocity = 0f },
                    onDragEnd = {
                        val fastFlick = kotlin.math.abs(lastVelocity) > velocityThreshold
                        val shouldDismiss = kotlin.math.abs(offsetX) > threshold || fastFlick
                        scope.launch {
                            val target = if (shouldDismiss) {
                                val dir = if (offsetX >= 0f) 1f else -1f
                                with(density) { 1000.dp.toPx() } * dir
                            } else 0f
                            Animatable(offsetX).animateTo(target, tween(150)) { offsetX = value }
                            if (shouldDismiss) onDismiss(n)
                        }
                    }
                ) { _, dragAmount ->
                    val now = System.currentTimeMillis()
                    if (lastTime > 0L) {
                        val dt = (now - lastTime).coerceAtLeast(1)
                        lastVelocity = dragAmount / dt
                    }
                    lastTime = now
                    // 直接改 State，手势协程内立即可见，拖动完全跟手。
                    offsetX += dragAmount
                }
            }
    ) {
        Card(
            Modifier.fillMaxWidth().clickable { onOpen(n) },
            colors = CardDefaults.cardColors(containerColor = cs.surface),
            shape = RoundedCornerShape(12.dp)
        ) {
            Column(Modifier.padding(14.dp)) {
                Row {
                    Text(if (n.level == "error") "⚠ " else "• ", color = if (n.level == "error") cs.error else cs.primary)
                    Text(n.title, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                }
                Spacer(Modifier.height(4.dp))
                Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            }
        }
    }
}

private val REPORT_KEYS = arrayOf("weather", "etf", "flight")
private val REPORT_LABELS = arrayOf("天气日报", "ETF 看板", "机票监控")

/**
 * 报告面板：WebView 池化 + 唯一 AndroidView。
 *
 * 根治"切 tab 迟滞 + 每切一次泄漏一个 WebView"：
 *  - 三个 WebView 由 [pool] 持有、各 loadUrl 一次；切 tab 只是 attach/detach，不再重复加载 482KB。
 *  - 外层 AndroidView 用固定 key（无 key(current)），update 里只增删子 View，绝不 loadUrl。
 *  - 非活动 WebView 不 attach，避免多原生 WebView 争抢滑动手势（历史 6f883ff 的坑）。
 */
@Composable
private fun ReportPanel(
    reports: Map<String, String>,
    current: Int,
    pool: WebViewPool,
    onSelect: (Int) -> Unit
) {
    val idx = current.coerceIn(REPORT_KEYS.indices)
    val activeKey = REPORT_KEYS[idx]
    // 首次进入只加载当前 tab；其余延迟预热（首屏更快，切过去也已就绪）。
    // P0 修复：原用 Handler.postDelayed，快速切页销毁后回调仍执行 -> 对已销毁的
    // WebView loadUrl 会抛 "WebView was destroyed" 闪退。改用协程 delay：
    // LaunchedEffect 随 composable 离开自动取消，杜绝销毁后回调。
    LaunchedEffect(Unit) {
        reports[activeKey]?.let { pool.get(activeKey, it) }
        delay(600L)
        REPORT_KEYS.forEach { k -> reports[k]?.let { pool.get(k, it) } }
    }
    // 内容更新（云端拉取新报告）时刷新池内 URI，webPool 内部只在 uri 变化时 loadUrl。
    LaunchedEffect(reports) {
        REPORT_KEYS.forEach { k -> reports[k]?.let { pool.get(k, it) } }
    }
    Column(Modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = idx) {
            REPORT_LABELS.forEachIndexed { i, label ->
                Tab(selected = i == idx, onClick = { onSelect(i) }, text = { Text(label) })
            }
        }
        if (reports[activeKey].isNullOrBlank()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text("${REPORT_LABELS[idx]} 报告尚未生成，等待云端任务执行后自动出现",
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        } else {
            ReportHost(pool = pool, activeKey = activeKey)
        }
    }
}

/**
 * 唯一 WebView 宿主：factory 建一个空 FrameLayout 容器；update 把当前 key 的 WebView
 * attach 进来。因为 AndroidView 没有随 tab 变化的 key，Compose 不会重建它。
 */
@Composable
private fun ReportHost(pool: WebViewPool, activeKey: String) {
    AndroidView(
        factory = { ctx ->
            FrameLayout(ctx).apply {
                layoutParams = ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        },
        modifier = Modifier.fillMaxSize(),
        update = { container ->
            container.removeAllViews() // detach 上一个 tab 的 WebView（不 destroy，留在池里复用）
            val web = pool.get(activeKey, "") // uri 已在 ReportPanel 预热/加载，这里只取视图
            // P0 修复：快速切 tab 时 web 可能仍挂在旧 FrameLayout 上，直接 addView 会抛
            // "child already has a parent" 闪退。先从任意旧 parent 摘除再 attach，
            // 并整段兜底——任何 View 操作失败只允许退化为空容器，绝不让异常上抛主线程。
            runCatching {
                (web.parent as? ViewGroup)?.removeView(web)
                container.addView(
                    web,
                    ViewGroup.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
                )
            }
        }
    )
}

@Composable
private fun CloudTaskList(
    tasks: List<CloudTask>,
    onEdit: (CloudTask) -> Unit,
    onDelete: (CloudTask) -> Unit,
    onAdd: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp)) {
        item {
            Button(onClick = onAdd, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("＋ 新增云端任务")
            }
            Spacer(Modifier.height(12.dp))
        }
        if (tasks.isEmpty()) {
            item { Text("云端任务读取失败，请检查网络后刷新", color = cs.onSurfaceVariant) }
        } else {
            items(tasks, key = { it.id }) { t ->
                Card(Modifier.fillMaxWidth().padding(bottom = 8.dp),
                    colors = CardDefaults.cardColors(containerColor = cs.surface), shape = RoundedCornerShape(12.dp)) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(if (t.enabled) "●" else "○", color = if (t.enabled) cs.primary else cs.onSurfaceVariant)
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text(t.name, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                                Text(
                                    "每天 ${CloudTaskStore.slotForCron(t.cron)} · ${if (t.enabled) "启用中" else "已停用"}",
                                    style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant
                                )
                            }
                        }
                        Spacer(Modifier.height(8.dp))
                        Row {
                            Text("编辑", color = cs.primary,
                                modifier = Modifier.clickable { onEdit(t) }.padding(4.dp))
                            Spacer(Modifier.width(16.dp))
                            Text("删除", color = cs.error,
                                modifier = Modifier.clickable { onDelete(t) }.padding(4.dp))
                        }
                    }
                }
            }
        }
        item { Spacer(Modifier.height(40.dp)) }
    }
}

/** 云端任务编辑页：只暴露用户可理解的字段，脚本配置由预设模板固定。 */
@Composable
fun CloudTaskEditScreen(
    editing: CloudTask?,
    onSave: (CloudTask) -> Unit,
    onCancel: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    var name by remember { mutableStateOf(editing?.name ?: "") }
    var notifyTitle by remember { mutableStateOf(editing?.notifyTitle ?: "") }
    var slot by remember {
        mutableStateOf(editing?.let { CloudTaskStore.slotForCron(it.cron) }?.takeIf { it != "自定义" } ?: "08:30")
    }
    var enabled by remember { mutableStateOf(editing?.enabled ?: true) }
    var preset by remember { mutableStateOf("weather") }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                if (editing == null) "新建云端任务" else "编辑云端任务",
                style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold
            )
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurfaceVariant, modifier = Modifier.clickable { onCancel() }.padding(8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            if (editing == null) {
                Text("任务类型（脚本配置由预设决定）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                Row(Modifier.fillMaxWidth()) {
                    CloudTaskStore.PRESETS.take(2).forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { preset = key }, Modifier.weight(1f).padding(end = 4.dp))
                    }
                }
                Spacer(Modifier.height(4.dp))
                Row(Modifier.fillMaxWidth()) {
                    CloudTaskStore.PRESETS.drop(2).forEach { (key, label) ->
                        ChoiceChip(label, preset == key, { preset = key }, Modifier.weight(1f).padding(start = 4.dp))
                    }
                }
                Spacer(Modifier.height(16.dp))
            } else {
                Text("任务类型：${presetLabel(editing)}（脚本配置不可修改）",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(16.dp))
            }

            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = notifyTitle, onValueChange = { notifyTitle = it },
                label = { Text("通知标题（留空则用任务名称）") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))

            Text("执行时间（仅支持云端已配置的档位）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            Row(Modifier.fillMaxWidth()) {
                CloudTaskStore.TIME_SLOTS.take(3).forEach { (label, _) ->
                    ChoiceChip(label, slot == label, { slot = label }, Modifier.weight(1f).padding(end = 4.dp))
                }
            }
            Spacer(Modifier.height(4.dp))
            Row(Modifier.fillMaxWidth()) {
                CloudTaskStore.TIME_SLOTS.drop(3).forEach { (label, _) ->
                    ChoiceChip(label, slot == label, { slot = label }, Modifier.weight(1f).padding(start = 4.dp))
                }
            }
            Spacer(Modifier.height(16.dp))

            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用任务", modifier = Modifier.weight(1f))
                Switch(checked = enabled, onCheckedChange = { enabled = it })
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
                if (name.isBlank()) {
                    error = "请填写任务名称"
                } else {
                    error = ""
                    val saved = if (editing == null) {
                        CloudTaskStore.newFromPreset(preset, name.trim(), slot, enabled)
                    } else {
                        editing.copy(
                            name = name.trim(),
                            notifyTitle = notifyTitle.trim(),
                            cron = CloudTaskStore.cronForSlot(slot),
                            enabled = enabled
                        )
                    }
                    onSave(saved)
                }
            }, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("保存")
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

@Composable
private fun ChoiceChip(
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
        Text(text, color = if (selected) cs.onPrimary else cs.onSurfaceVariant,
            style = MaterialTheme.typography.bodyMedium)
    }
}

private fun presetLabel(task: CloudTask): String = when (task.tags.firstOrNull()) {
    "weather" -> "天气日报"
    "etf" -> "ETF 看板"
    "flight" -> "机票监控"
    "watchdog" -> "任务巡检"
    else -> "自定义任务"
}

/**
 * 首次启动的推送/保活引导：国产 ROM 会杀后台、冻结轮询、拦截横幅。
 * 三步引导用户放开限制，是"早上准时收到提醒"的必要条件。
 * 用 Dialog 而非全屏页，用户可快速跳过，不阻塞首帧。
 */
@Composable
fun PushGuideDialog(
    onGoSettings: () -> Unit,
    onDismiss: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("让提醒准时到达", fontWeight = FontWeight.Bold) },
        text = {
            Column {
                Text(
                    "国产手机会限制后台应用。按下面三步设置，昊动才能准时提醒你。",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant
                )
                Spacer(Modifier.height(12.dp))
                GuideStep("1", "电池优化 → 不优化", "设置 → 电池 → 电池优化")
                GuideStep("2", "允许自启动", "设置 → 应用 → 自启动管理")
                GuideStep("3", "允许通知横幅", "锁屏也能看到提醒")
            }
        },
        confirmButton = {
            TextButton(onClick = { onGoSettings(); onDismiss() }) { Text("去设置") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("跳过") }
        }
    )
}

@Composable
private fun GuideStep(num: String, title: String, hint: String) {
    val cs = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(28.dp).clip(RoundedCornerShape(14.dp)).background(cs.primaryContainer),
            contentAlignment = Alignment.Center
        ) { Text(num, color = cs.primary, style = MaterialTheme.typography.labelMedium) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
            Text(hint, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
        }
    }
}
