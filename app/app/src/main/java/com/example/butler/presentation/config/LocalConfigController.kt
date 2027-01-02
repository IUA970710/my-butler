package com.example.butler.presentation.config

import android.content.Context
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.data.CloudData
import com.example.butler.data.LiveWeatherConfig
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** 本机真值设置：天气/财务本机真数据是否导入、清除与导入；真值只存本机。 */
internal class LocalConfigController(private val context: Context, private val scope: CoroutineScope) {
    var weatherImported by mutableStateOf(LiveWeatherConfig.hasImport(context)); private set
    var financeImported by mutableStateOf(CloudData.hasLocalReport(context, "finance")); private set

    fun refresh() {
        weatherImported = LiveWeatherConfig.hasImport(context)
        financeImported = CloudData.hasLocalReport(context, "finance")
    }

    fun clearWeather() { LiveWeatherConfig.clear(context); weatherImported = false }

    fun clearFinance(onDone: () -> Unit) {
        scope.launch {
            withContext(Dispatchers.IO) { CloudData.clearLocalReport(context, "finance") }
            financeImported = false
            onDone()
        }
    }

    fun importFinance(uri: Uri, onResult: (Boolean) -> Unit) {
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                val text = try {
                    context.contentResolver.openInputStream(uri)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
                } catch (_: Exception) { null }
                text != null && CloudData.importLocalReport(context, "finance", text)
            }
            if (ok) refresh()
            onResult(ok)
        }
    }
}
/** 天气真坐标分区：草稿校验与本机保存，界面只渲染输入框与结果。 */
internal class WeatherCoordController(context: Context, imported: Boolean) {
    private val ctx = context
    private val current = LiveWeatherConfig.current(ctx)
    var homeLat by mutableStateOf(if (imported) current.homeLat else "")
    var homeLon by mutableStateOf(if (imported) current.homeLon else "")
    var rideLat by mutableStateOf(if (imported) current.rideLat else "")
    var rideLon by mutableStateOf(if (imported) current.rideLon else "")
    var raAk by mutableStateOf(if (imported && current.raAk != "YOUR_QWEATHER_KEY") current.raAk else "")
    var raNano by mutableStateOf(if (imported && current.raNano != "YOUR_QWEATHER_NANO_ID") current.raNano else "")
    var error by mutableStateOf("")

    fun save(): Boolean {
        val ok = LiveWeatherConfig.savePoints(ctx, homeLat, homeLon, rideLat, rideLon, raAk, raNano)
        if (!ok) error = "坐标必须是数字（如 22.70081），四项都要填。"
        return ok
    }
}
