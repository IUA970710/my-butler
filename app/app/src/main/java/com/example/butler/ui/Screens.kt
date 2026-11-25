package com.example.butler.ui

import android.webkit.WebView
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.example.butler.data.CloudData
import com.example.butler.data.LocalTask
import com.example.butler.data.NoticeRow
import com.example.butler.data.TaskRow
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

/** 薄客户端 GUI：只做数据呈现 + 本地任务管理，不做表单式云端输入。 */

private val DAY_LABELS = listOf("日", "一", "二", "三", "四", "五", "六")

/** 主看板：概览 + 本地提醒 + 云端任务。去掉了对话输入框。 */
@Composable
fun HomeScreen(
    localTasks: List<LocalTask>,
    onOpenResults: () -> Unit,
    onAdd: () -> Unit,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    onSync: (LocalTask) -> Unit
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
                    StatBlock("云端任务", "6")
                }
            }
            Spacer(Modifier.height(12.dp))
            Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
                Text("查看执行动态与报告")
            }
            Spacer(Modifier.height(20.dp))

            // 本地提醒
            SectionTitle("本地提醒（本机到点提醒）")
            if (localTasks.isEmpty()) {
                EmptyHint("还没有本地提醒，点右下角 ＋ 新建")
            } else {
                localTasks.forEach { task ->
                    LocalTaskCard(task, onEdit, onDelete, onToggle, onSync)
                    Spacer(Modifier.height(8.dp))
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
private fun StatBlock(label: String, value: String) {
    val cs = MaterialTheme.colorScheme
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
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
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(task.time, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, color = cs.primary)
                Spacer(Modifier.width(12.dp))
                Text(task.name, style = MaterialTheme.typography.titleMedium,
                    color = if (task.enabled) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Switch(checked = task.enabled, onCheckedChange = { onToggle(task) })
            }
            if (task.note.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(task.note, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(repeatLabel(task.repeatDays), style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                Text(
                    if (task.syncToCloud) "☁ 已同步" else "仅本机",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (task.syncToCloud) cs.primary else cs.onSurfaceVariant,
                    modifier = Modifier.clickable { onSync(task) }.padding(4.dp)
                )
                Spacer(Modifier.width(8.dp))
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
    var note by remember { mutableStateOf(editing?.note ?: "") }
    var enabled by remember { mutableStateOf(editing?.enabled ?: true) }
    var sync by remember { mutableStateOf(editing?.syncToCloud ?: false) }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(if (editing == null) "新建提醒" else "编辑提醒", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
            Spacer(Modifier.weight(1f))
            Text("取消", color = cs.onSurfaceVariant, modifier = Modifier.clickable { onCancel() }.padding(8.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("任务名称") },
                modifier = Modifier.fillMaxWidth(), singleLine = true)
            Spacer(Modifier.height(16.dp))
            Text("提醒时间", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(value = hour, onValueChange = { hour = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("时") }, modifier = Modifier.width(90.dp), singleLine = true)
                Text(":", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.padding(horizontal = 8.dp))
                OutlinedTextField(value = minute, onValueChange = { minute = it.filter { c -> c.isDigit() }.take(2) },
                    label = { Text("分") }, modifier = Modifier.width(90.dp), singleLine = true)
            }
            Spacer(Modifier.height(16.dp))
            Text("重复（不勾选=每天）", style = MaterialTheme.typography.labelLarge, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(4.dp))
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
                        Text(label, color = if (selected) cs.onPrimary else cs.onSurfaceVariant,
                            style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(value = note, onValueChange = { note = it }, label = { Text("备注（可选）") },
                modifier = Modifier.fillMaxWidth(), minLines = 2, maxLines = 4)
            Spacer(Modifier.height(16.dp))
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Text("启用提醒", modifier = Modifier.weight(1f))
                Switch(checked = enabled, onCheckedChange = { enabled = it })
            }
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.weight(1f)) {
                    Text("同步到云端备份")
                    Text("换机可恢复；提醒仍由本机执行", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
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
                when {
                    name.isBlank() -> error = "请填写任务名称"
                    h == null || h !in 0..23 -> error = "小时需在 0-23 之间"
                    m == null || m !in 0..59 -> error = "分钟需在 0-59 之间"
                    else -> {
                        error = ""
                        val time = String.format(Locale.getDefault(), "%02d:%02d", h, m)
                        onSave(
                            LocalTask(
                                id = editing?.id ?: "local-${System.currentTimeMillis()}",
                                name = name.trim(),
                                time = time,
                                repeatDays = repeatDays.sorted(),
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
    tasks: List<TaskRow>,
    notices: List<NoticeRow>,
    reportHtml: String,
    loading: Boolean,
    onBack: () -> Unit,
    onReload: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    var tab by remember { mutableStateOf(0) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("返回", color = cs.primary, modifier = Modifier.clickable { onBack() })
            Spacer(Modifier.weight(1f))
            Text("刷新", color = cs.primary, modifier = Modifier.clickable { onReload() }.padding(8.dp))
        }
        TabRow(selectedTabIndex = tab) {
            Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("执行动态") })
            Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("天气报告") })
            Tab(selected = tab == 2, onClick = { tab = 2 }, text = { Text("云端任务") })
        }
        if (loading) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
        } else when (tab) {
            0 -> NoticeList(notices)
            1 -> ReportView(reportHtml)
            2 -> CloudTaskList(tasks)
        }
    }
}

@Composable
private fun NoticeList(notices: List<NoticeRow>) {
    val cs = MaterialTheme.colorScheme
    if (notices.isEmpty()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            Text("暂无执行记录", color = cs.onSurfaceVariant)
        }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        notices.forEach { n ->
            Card(Modifier.fillMaxWidth().padding(bottom = 8.dp),
                colors = CardDefaults.cardColors(containerColor = cs.surface), shape = RoundedCornerShape(12.dp)) {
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
}

@Composable
private fun ReportView(reportHtml: String) {
    if (reportHtml.isBlank()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("报告尚未生成") }
    } else {
        AndroidView(
            factory = { ctx -> WebView(ctx).apply { settings.javaScriptEnabled = false; loadUrl(reportHtml) } },
            modifier = Modifier.fillMaxSize()
        )
    }
}

@Composable
private fun CloudTaskList(tasks: List<TaskRow>) {
    val cs = MaterialTheme.colorScheme
    if (tasks.isEmpty()) {
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { Text("云端任务读取失败") }
        return
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        tasks.forEach { t ->
            Card(Modifier.fillMaxWidth().padding(bottom = 8.dp),
                colors = CardDefaults.cardColors(containerColor = cs.surface), shape = RoundedCornerShape(12.dp)) {
                Row(Modifier.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(if (t.enabled) "●" else "○", color = if (t.enabled) cs.primary else cs.onSurfaceVariant)
                    Spacer(Modifier.width(10.dp))
                    Column {
                        Text(t.name, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                        Text(friendlyCron(t.cron), style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

/** 把 cron 表达式转成友好时间描述，去掉技术细节。 */
private fun friendlyCron(cron: String): String {
    val p = cron.trim().split(" ")
    if (p.size < 5) return cron
    val min = p[0].padStart(2, '0')
    val hour = p[1].padStart(2, '0')
    val dom = p[2]; val mon = p[3]; val dow = p[4]
    return when {
        dom == "*" && mon == "*" && dow == "*" -> "每天 $hour:$min"
        dom == "*" && mon == "*" && dow != "*" -> "每周 $dow $hour:$min"
        else -> "定时执行 $hour:$min"
    }
}
