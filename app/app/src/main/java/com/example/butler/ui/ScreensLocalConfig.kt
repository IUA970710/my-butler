package com.example.butler.ui

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.butler.data.CloudData
import com.example.butler.data.LiveWeatherConfig
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// A266（2026-12-18 用户拍板）：本机真值独立设置页。
// 背景：A261/A262 把「真数据 / 真坐标」入口贴在天气页与财务页 tab 栏右侧，
// 小字热区易误触；行业规范（Material Design / iOS HIG）要求低频敏感配置收敛到二级页。
// 功能不变：复用 LiveWeatherConfig / CloudData 既有 API，真值只存本机，本文件无真值字面量。
@Composable
fun LocalConfigScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()

    // 两区配置状态：进入即读，保存/清除后即时刷新（返回不陈旧）。
    var weatherImported by remember { mutableStateOf(LiveWeatherConfig.hasImport(ctx)) }
    var financeImported by remember { mutableStateOf(CloudData.hasLocalReport(ctx, "finance")) }

    // 子页状态：null=两区总览；"weather"/"finance"=对应分区详情。
    var section by remember { mutableStateOf<String?>(null) }

    // 清除二次确认目标：null 无；"weather"/"finance"。
    var clearTarget by remember { mutableStateOf<String?>(null) }

    if (section == null) {
        LocalConfigOverview(
            weatherImported = weatherImported,
            financeImported = financeImported,
            onOpenWeather = { section = "weather" },
            onOpenFinance = { section = "finance" },
            onBack = onBack
        )
    } else {
        when (section) {
            "weather" -> WeatherConfigSection(
                ctx = ctx,
                imported = weatherImported,
                onBack = { section = null },
                onSaved = { weatherImported = true },
                onRequestClear = { clearTarget = "weather" }
            )
            "finance" -> FinanceConfigSection(
                ctx = ctx,
                scope = scope,
                imported = financeImported,
                onBack = { section = null },
                onImported = { financeImported = true },
                onRequestClear = { clearTarget = "finance" }
            )
        }
    }

    // 清除二次确认弹窗（不可逆操作：真值只在本机）。
    if (clearTarget != null) {
        AlertDialog(
            onDismissRequest = { clearTarget = null },
            title = { Text("确认清除本机真值？") },
            text = {
                Text(
                    if (clearTarget == "weather")
                        "将删除本机保存的天气坐标与密钥，恢复公开占位坐标。此操作不可撤销。"
                    else
                        "将删除本机导入的真财务报告，恢复云端脱敏版。此操作不可撤销。"
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    when (clearTarget) {
                        "weather" -> {
                            LiveWeatherConfig.clear(ctx)
                            weatherImported = false
                        }
                        "finance" -> {
                            scope.launch {
                                withContext(Dispatchers.IO) {
                                    CloudData.clearLocalReport(ctx, "finance")
                                }
                                financeImported = false
                            }
                        }
                    }
                    clearTarget = null
                }) { Text("确认清除") }
            },
            dismissButton = {
                TextButton(onClick = { clearTarget = null }) { Text("取消") }
            }
        )
    }
}

@Composable
private fun ConfigTopBar(title: String, onBack: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 48.dp).padding(horizontal = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            "‹ 返回", color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.clickable(onClick = onBack)
        )
        Text(
            title, modifier = Modifier.weight(1f),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center,
            fontWeight = FontWeight.SemiBold,
            color = MaterialTheme.colorScheme.onSurface
        )
        Spacer(Modifier.padding(end = 48.dp))
    }
}

@Composable
private fun LocalConfigOverview(
    weatherImported: Boolean,
    financeImported: Boolean,
    onOpenWeather: () -> Unit,
    onOpenFinance: () -> Unit,
    onBack: () -> Unit
) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        ConfigTopBar("本机真值设置", onBack)
        Text(
            "本机真值只保存在这台手机上，不会上传到公开仓库。清空后自动恢复公开版。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 16.dp)
        )
        ConfigEntryCard(
            icon = "🌤", title = "天气真坐标",
            subtitle = "6 字段：居家/骑行经纬度 + 和风密钥",
            configured = weatherImported, onClick = onOpenWeather
        )
        ConfigEntryCard(
            icon = "💰", title = "财务真数据",
            subtitle = "导入本机生成的真报告，只存本机",
            configured = financeImported, onClick = onOpenFinance
        )
        Spacer(Modifier.weight(1f))
        Text(
            "真值为何不进公开仓库：仓库对所有人可见，真坐标、账户金额等敏感信息只能留在本机。" +
                "配置后 APP 在本机读取真值，功能与公开前一致。",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 24.dp)
        )
    }
}

@Composable
private fun ConfigEntryCard(
    icon: String, title: String, subtitle: String,
    configured: Boolean, onClick: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    Row(
        Modifier.fillMaxWidth()
            .heightIn(min = 72.dp)
            .background(cs.surfaceVariant.copy(alpha = 0.5f), RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(14.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(icon, style = MaterialTheme.typography.titleLarge)
        Spacer(Modifier.padding(horizontal = 8.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Text(
                subtitle, style = MaterialTheme.typography.labelSmall,
                color = cs.onSurface
            )
            Text(
                if (configured) "已配置" else "未配置",
                style = MaterialTheme.typography.labelSmall,
                color = if (configured) cs.primary else cs.onSurfaceVariant,
                modifier = Modifier.padding(top = 4.dp)
            )
        }
        Text("›", color = cs.onSurfaceVariant, style = MaterialTheme.typography.titleLarge)
    }
    Spacer(Modifier.height(10.dp))
}

@Composable
private fun WeatherConfigSection(
    ctx: android.content.Context,
    imported: Boolean,
    onBack: () -> Unit,
    onSaved: () -> Unit,
    onRequestClear: () -> Unit
) {
    val current = remember { LiveWeatherConfig.current(ctx) }
    var homeLat by remember {
        mutableStateOf(if (imported) current.homeLat else "")
    }
    var homeLon by remember {
        mutableStateOf(if (imported) current.homeLon else "")
    }
    var rideLat by remember {
        mutableStateOf(if (imported) current.rideLat else "")
    }
    var rideLon by remember {
        mutableStateOf(if (imported) current.rideLon else "")
    }
    var raAk by remember {
        mutableStateOf(if (imported && current.raAk != "YOUR_QWEATHER_KEY") current.raAk else "")
    }
    var raNano by remember {
        mutableStateOf(if (imported && current.raNano != "YOUR_QWEATHER_NANO_ID") current.raNano else "")
    }
    var error by remember { mutableStateOf("") }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        ConfigTopBar("天气真坐标", onBack)
        Text(
            "坐标用于按经纬度匹配最近气象站，取实况温度/湿度/风速。只存本机，不上传。" +
                "留空密钥则用公开占位（实时实况仍可用，逐小时预报可能受限）。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 12.dp)
        )
        ConfigField("居家点 纬度", homeLat) { homeLat = it }
        ConfigField("居家点 经度", homeLon) { homeLon = it }
        ConfigField("骑行点 纬度", rideLat) { rideLat = it }
        ConfigField("骑行点 经度", rideLon) { rideLon = it }
        ConfigField("和风 key（可选）", raAk) { raAk = it }
        ConfigField("和风 nano id（可选）", raNano) { raNano = it }
        if (error.isNotBlank()) {
            Text(error, color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.labelSmall,
                modifier = Modifier.padding(top = 6.dp))
        }
        Spacer(Modifier.height(14.dp))
        Button(
            onClick = {
                if (LiveWeatherConfig.savePoints(ctx, homeLat, homeLon, rideLat, rideLon, raAk, raNano)) {
                    onSaved()
                    onBack()
                } else {
                    error = "坐标必须是数字（如 22.70081），四项都要填。"
                }
            },
            modifier = Modifier.fillMaxWidth()
        ) { Text("保存") }
        if (imported) {
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = onRequestClear,
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = MaterialTheme.colorScheme.error
                )
            ) { Text("清除本机配置（恢复公开版）") }
        }
    }
}

@Composable
private fun ConfigField(label: String, value: String, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value, onValueChange = onChange,
        label = { Text(label) }, singleLine = true,
        modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp)
    )
}

@Composable
private fun FinanceConfigSection(
    ctx: android.content.Context,
    scope: CoroutineScope,
    imported: Boolean,
    onBack: () -> Unit,
    onImported: () -> Unit,
    onRequestClear: () -> Unit
) {
    var error by remember { mutableStateOf("") }
    val importLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        if (uri != null) {
            scope.launch {
                val ok = withContext(Dispatchers.IO) {
                    val text = try {
                        ctx.contentResolver.openInputStream(uri)
                            ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
                    } catch (_: Exception) { null }
                    text != null && CloudData.importLocalReport(ctx, "finance", text)
                }
                if (ok) { onImported() } else { error = "导入失败：请选择本机生成的真报告 HTML 文件。" }
            }
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
        ConfigTopBar("财务真数据", onBack)
        Text(
            "导入本机生成的真财务报告 HTML（来自你本机的 Excel 重建流程）。文件只在 APP 本机读取，" +
                "不会上传到公开仓库。公开版始终为空，避免泄露账户与金额。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 12.dp)
        )
        Text(
            if (imported) "当前状态：已配置（正在使用本机真数据）"
            else "当前状态：未配置（使用公开脱敏版）",
            style = MaterialTheme.typography.bodyMedium,
            color = if (imported) MaterialTheme.colorScheme.primary
                    else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 12.dp)
        )
        if (error.isNotBlank()) {
            Text(error, color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.labelSmall,
                modifier = Modifier.padding(bottom = 8.dp))
        }
        Button(
            onClick = { importLauncher.launch("text/html") },
            modifier = Modifier.fillMaxWidth()
        ) { Text(if (imported) "重新导入本机真报告" else "导入本机真报告") }
        if (imported) {
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = onRequestClear,
                modifier = Modifier.fillMaxWidth(),
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = MaterialTheme.colorScheme.error
                )
            ) { Text("清除本机真数据（恢复公开版）") }
        }
    }
}
