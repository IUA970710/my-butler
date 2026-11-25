package com.example.butler.ui

import android.content.Context
import android.util.Base64
import android.webkit.WebView
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.example.butler.data.GitHubApi
import com.example.butler.data.Preferences
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** 薄客户端：聊天界面（核心输入）+ WebView 结果页（数据呈现）。 */

@Composable
fun SetupScreen(onSaved: () -> Unit) {
    val ctx = LocalContext.current
    var token by remember { mutableStateOf(Preferences.getToken(ctx)) }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize().padding(20.dp)) {
        Text("首次配置", style = MaterialTheme.typography.headlineMedium)
        Spacer(Modifier.height(8.dp))
        Text(
            "填入 GitHub 只读 Token（Fine-grained，仅勾选 my-butler 的 Contents: Read）。" +
                "Token 只保存在本机，用于读取任务通知。",
            style = MaterialTheme.typography.bodyMedium
        )
        Spacer(Modifier.height(16.dp))
        OutlinedTextField(
            value = token,
            onValueChange = { token = it },
            label = { Text("GitHub Token") },
            modifier = Modifier.fillMaxWidth(),
            singleLine = true
        )
        if (error.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(error, color = MaterialTheme.colorScheme.error)
        }
        Spacer(Modifier.height(16.dp))
        Button(
            onClick = {
                if (token.isBlank()) {
                    error = "Token 不能为空"
                } else {
                    Preferences.setToken(ctx, token)
                    onSaved()
                }
            },
            modifier = Modifier.fillMaxWidth()
        ) { Text("保存并继续") }
    }
}

@Composable
fun ChatScreen(onOpenResults: () -> Unit) {
    var input by remember { mutableStateOf("") }
    val messages = remember { mutableStateListOf("管家已就绪，试试问我：'今天天气怎么样？'") }

    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Text("昊动 · 私人管家", style = MaterialTheme.typography.headlineMedium)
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

data class TaskRow(val id: String, val name: String, val enabled: Boolean, val cron: String)

suspend fun loadTasks(ctx: Context): List<TaskRow> = withContext(Dispatchers.IO) {
    try {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) return@withContext emptyList()
        val api = GitHubApi.create()
        val c = api.getContent(
            auth = "Bearer $token",
            accept = "application/vnd.github+json",
            version = "2022-11-28",
            owner = parts[0], repo = parts[1],
            path = "backend/config/tasks.json"
        )
        val raw = String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
        val map = Gson().fromJson(raw, Map::class.java)
        @Suppress("UNCHECKED_CAST")
        val arr = (map["tasks"] as? List<Map<String, Any>>) ?: emptyList()
        arr.map {
            TaskRow(
                id = it["id"]?.toString().orEmpty(),
                name = it["name"]?.toString().orEmpty(),
                enabled = it["enabled"] == true,
                cron = it["cron"]?.toString().orEmpty()
            )
        }
    } catch (e: Exception) {
        emptyList()
    }
}

suspend fun loadReportUrl(ctx: Context): String = withContext(Dispatchers.IO) {
    try {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) return@withContext ""
        val api = GitHubApi.create()
        val c = api.getContent(
            auth = "Bearer $token",
            accept = "application/vnd.github+json",
            version = "2022-11-28",
            owner = parts[0], repo = parts[1],
            path = "backend/data/report_mail.html"
        )
        val raw = String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
        val b64 = Base64.encodeToString(raw.toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
        "data:text/html;base64,$b64"
    } catch (e: Exception) {
        ""
    }
}

@Composable
fun ResultsScreen(tasks: List<TaskRow>, reportUrl: String, onBack: () -> Unit) {
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(8.dp)) {
            Button(onClick = onBack) { Text("返回") }
        }
        Text("任务列表", style = MaterialTheme.typography.titleLarge, modifier = Modifier.padding(horizontal = 16.dp))
        if (tasks.isEmpty()) {
            Text("暂无任务或读取失败", modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
        }
        tasks.forEach { task ->
            Text(
                "${if (task.enabled) "●" else "○"} ${task.name}  [${task.cron}]",
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 2.dp)
            )
        }
        Spacer(Modifier.height(8.dp))
        if (reportUrl.isNotBlank()) {
            AndroidView(
                factory = { ctx -> WebView(ctx).apply { loadUrl(reportUrl) } },
                modifier = Modifier.fillMaxSize().padding(8.dp)
            )
        } else {
            Text("报告加载失败或尚未生成", modifier = Modifier.padding(16.dp))
        }
    }
}
