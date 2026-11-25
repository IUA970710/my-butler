package com.example.butler.ui

import android.webkit.WebView
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.example.butler.data.TaskInfo

/** 薄客户端：聊天界面（核心输入）+ WebView 结果页（数据呈现）。 */

@Composable
fun ChatScreen(onOpenResults: () -> Unit) {
    var input by remember { mutableStateOf("") }
    val messages = remember { mutableStateListOf("管家已就绪，试试问我：'今天天气怎么样？'") }

    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Text("私人管家", style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(8.dp))
        Button(onClick = onOpenResults, modifier = Modifier.fillMaxWidth()) {
            Text("查看任务与报告")
        }
        Spacer(Modifier.height(16.dp))
        Column(Modifier.weight(1f)) {
            messages.forEach { Text("• $it", modifier = Modifier.padding(vertical = 4.dp)) }
        }
        Row(Modifier.fillMaxWidth()) {
            TextField(
                value = input,
                onValueChange = { input = it },
                modifier = Modifier.weight(1f),
                placeholder = { Text("输入指令…") }
            )
            Spacer(Modifier.width(8.dp))
            Button(onClick = {
                if (input.isNotBlank()) {
                    messages.add("你: $input")
                    messages.add("（对话能力后续接入云端 Agent）")
                    input = ""
                }
            }) { Text("发送") }
        }
    }
}

@Composable
fun ResultsScreen(tasks: List<TaskInfo>, reportUrl: String, onBack: () -> Unit) {
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(8.dp)) {
            Button(onClick = onBack) { Text("返回") }
        }
        Text("任务列表", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 16.dp))
        tasks.forEach { task ->
            Text("${task.name} — 下次 ${task.next_run}", modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp))
        }
        Spacer(Modifier.height(8.dp))
        AndroidView(
            factory = { ctx -> WebView(ctx).apply { loadUrl(reportUrl) } },
            modifier = Modifier.fillMaxSize().padding(8.dp)
        )
    }
}
