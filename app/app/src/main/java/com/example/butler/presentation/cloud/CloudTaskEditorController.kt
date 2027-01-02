package com.example.butler.presentation.cloud

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore

/** 云端任务编辑：名称/通知标题/滚轮时间/日期窗口校验、保存构建与去返程互斥。 */
internal class CloudTaskEditorController(private val editing: CloudTask?, private val allTasks: List<CloudTask>) {
    var name by mutableStateOf(editing?.name ?: "")
    var notifyTitle by mutableStateOf(editing?.notifyTitle ?: "")
    var slot by mutableStateOf(editing?.let { CloudTaskStore.slotForCron(it.cron) }?.takeIf { it != "自定义" } ?: "08:30")
    var enabled by mutableStateOf(editing?.enabled ?: true)
    var preset by mutableStateOf("weather")
    var error by mutableStateOf("")
    var winStart by mutableStateOf(editing?.windowStart?.takeIf { it.isNotBlank() } ?: "2027-02-06")
    var winEnd by mutableStateOf(editing?.windowEnd?.takeIf { it.isNotBlank() } ?: "2027-02-28")
    val isEditing: Boolean get() = editing != null
    val presetsRow1: List<Pair<String, String>> get() = CloudTaskStore.PRESETS.take(2)
    val presetsRow2: List<Pair<String, String>> get() = CloudTaskStore.PRESETS.drop(2)
    val slotHour: Int get() = CloudTaskStore.parseSlot(slot)?.first ?: 8
    val slotMinute: Int get() = CloudTaskStore.parseSlot(slot)?.second ?: 30
    // A229：返程识别必须用 tags（含 return），不能只看 id=="flight_return"。
    val isReturnTask: Boolean get() = (editing?.let { isReturn(it) } ?: false) || preset == "flight_return"

    fun updateSlot(hour: Int, minute: Int) { slot = "${twoDigits(hour)}:${twoDigits(minute)}" }

    /** 返回构建好的任务；校验失败时写入 error 并返回 null，UI 据返回值给成功触感并向协调层提交。 */
    fun save(): CloudTask? {
        if (name.isBlank()) { error = "请填写任务名称"; return null }
        if (CloudTaskStore.parseSlot(slot) == null) { error = "执行时间格式应为 HH:mm（00:00–23:59）"; return null }
        if (isReturnTask && (!isDateOk(winStart) || !isDateOk(winEnd) || winStart > winEnd)) { error = "日期格式应为 YYYY-MM-DD，且最早日不晚于最晚日"; return null }
        val saved = if (editing == null) {
            CloudTaskStore.newFromPreset(preset, name.trim(), slot, enabled, notifyTitle.trim()).copy(
                windowStart = if (isReturnTask) winStart else "",
                windowEnd = if (isReturnTask) winEnd else ""
            )
        } else {
            editing.copy(
                name = name.trim(), notifyTitle = notifyTitle.trim(), cron = CloudTaskStore.cronForSlot(slot), enabled = enabled,
                windowStart = if (isReturnTask) winStart else editing.windowStart.orEmpty(),
                windowEnd = if (isReturnTask) winEnd else editing.windowEnd.orEmpty()
            )
        }
        // A79：去程/返程不能同时启用，机票监控页只显示一个；校验在保存前做。
        val savedIsReturn = isReturn(saved)
        val conflict = if (saved.enabled && savedIsReturn) {
            allTasks.any { it.id != saved.id && it.enabled && isOutbound(it) }
        } else if (saved.enabled && !savedIsReturn && isFlight(saved)) {
            allTasks.any { it.id != saved.id && it.enabled && isReturn(it) }
        } else false
        if (conflict) {
            error = if (savedIsReturn) "去程返程不能同时选：请先停用去程机票任务" else "去程返程不能同时选：请先停用返程机票任务"
            return null
        }
        error = ""
        return saved
    }

    companion object {
        fun isReturn(t: CloudTask): Boolean = t.id == "flight_return" || t.tags.any { it.equals("return", ignoreCase = true) }
        fun isFlight(t: CloudTask): Boolean = t.tags.any { it.equals("flight", ignoreCase = true) }
        fun isOutbound(t: CloudTask): Boolean = isFlight(t) && !isReturn(t)
        /** A77：轻量日期格式校验（YYYY-MM-DD），不引入 java.time——minSdk24 上 java.time 会崩。 */
        fun isDateOk(s: String): Boolean = Regex("^\\d{4}-\\d{2}-\\d{2}$").matches(s) && s.substring(5, 7).toIntOrNull() in 1..12 && s.substring(8, 10).toIntOrNull() in 1..31
        fun slotLabel(cron: String): String = CloudTaskStore.slotForCron(cron)
        private fun twoDigits(v: Int): String = String.format(java.util.Locale.ROOT, "%02d", v)
    }
}
