package com.example.butler.presentation.health

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.health.FitCyclingImporter
import com.example.butler.health.HealthStore
import com.example.butler.health.HealthWriteResult
import com.example.butler.health.ManualWorkoutRules
import com.example.butler.health.MiHealthUiReadCapture
import com.example.butler.health.RecoveryCheckIn
import com.example.butler.health.RecoveryCheckInRules
import com.example.butler.health.WorkoutCalorieRules
import com.example.butler.health.WorkoutDraft
import com.example.butler.health.WorkoutEnergyBasis
import com.example.butler.health.WorkoutLog
import com.example.butler.health.WorkoutPlan
import com.example.butler.health.WorkoutPlanRules
import com.example.butler.health.WorkoutType
import com.example.butler.health.FitCyclingImporter.RideSample
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.UUID

/** 训练计划/按日打卡页状态、派生与写入编排；界面只做展示和动作转发。 */
internal class WorkoutPlanController(context: Context, private val scope: CoroutineScope) {
    private val ctx = context
    var actionError by mutableStateOf<String?>(null); private set
    var importNotice by mutableStateOf<String?>(null); private set
    var showReminderSettings by mutableStateOf(false); private set
    var selectedDay by mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())); private set
    var today by mutableStateOf(HealthStore.dayKey(System.currentTimeMillis())); private set
    var editing by mutableStateOf<Pair<String, WorkoutPlan?>?>(null); private set
    var energyPlan by mutableStateOf<WorkoutPlan?>(null); private set
    var showManualRide by mutableStateOf(false); private set
    var deletingRide by mutableStateOf<WorkoutLog?>(null); private set
    var deletingImportedRide by mutableStateOf<WorkoutLog?>(null); private set
    var showRecoveryEditor by mutableStateOf(false); private set
    var plans by mutableStateOf<List<WorkoutPlan>>(emptyList()); private set
    var logs by mutableStateOf<List<WorkoutLog>>(emptyList()); private set
    private var dayLogs: List<WorkoutLog> = emptyList()
    private var validIds: Set<String> = emptySet()
    var manualRides by mutableStateOf<List<WorkoutLog>>(emptyList()); private set
    var fileRides by mutableStateOf<List<WorkoutLog>>(emptyList()); private set
    var rideSamples by mutableStateOf<Map<String, List<RideSample>>>(emptyMap()); private set
    var uiReadOptIn by mutableStateOf(false); private set
    var uiReadSystem by mutableStateOf(false); private set
    var uiHearts by mutableStateOf<List<MiHealthUiReadCapture.HeartRecord>>(emptyList()); private set
    var uiSleeps by mutableStateOf<List<MiHealthUiReadCapture.SleepRecord>>(emptyList()); private set
    var recoveryCheckIn by mutableStateOf<RecoveryCheckIn?>(null); private set
    var doneIds by mutableStateOf<Set<String>>(emptySet()); private set
    var orphanLogs by mutableStateOf<List<WorkoutLog>>(emptyList()); private set
    val recoveryExplanation: String get() = RecoveryCheckInRules.EXPLANATION

    init { refresh() }

    fun refresh() {
        plans = HealthStore.workoutPlans(ctx)
        logs = HealthStore.workoutLogs(ctx)
        uiReadOptIn = MiHealthUiReadCapture.isOptedIn(ctx)
        uiReadSystem = MiHealthUiReadCapture.isSystemServiceEnabled(ctx)
        uiHearts = MiHealthUiReadCapture.heartRecords(ctx)
        uiSleeps = MiHealthUiReadCapture.sleepRecords(ctx)
        rideSamples = logs.filter { it.source == "IGPSPORT_FIT" }.associate { it.id to HealthStore.rideSamples(ctx, it.id) }
        recomputeDay()
    }

    private fun recomputeDay() {
        today = HealthStore.dayKey(System.currentTimeMillis())
        if (selectedDay > today) selectedDay = today
        dayLogs = logs.filter { it.source in listOf("PLAN", "PLAN_ESTIMATED") && WorkoutPlanRules.storedLocalDate(it) == selectedDay }
        validIds = plans.filter { WorkoutPlanRules.normalize(it) != null }.map { it.id }.toSet()
        manualRides = logs.filter { it.source == "MANUAL" && it.type == WorkoutType.CYCLING && WorkoutPlanRules.storedLocalDate(it) == selectedDay }
        fileRides = logs.filter { it.source == "IGPSPORT_FIT" && it.type == WorkoutType.CYCLING && WorkoutPlanRules.storedLocalDate(it) == selectedDay }
        recoveryCheckIn = HealthStore.recoveryCheckInFor(ctx, selectedDay)
        doneIds = dayLogs.mapNotNull { log -> plans.filter { WorkoutPlanRules.logId(it.id, selectedDay) == log.id }.map { it.id }.firstOrNull() }.toSet()
        orphanLogs = dayLogs.filter { log -> plans.none { WorkoutPlanRules.logId(it.id, selectedDay) == log.id } }
    }

    fun normalized(plan: WorkoutPlan): WorkoutPlan? = WorkoutPlanRules.normalize(plan)
    fun duplicate(plan: WorkoutPlan): Boolean = plans.count { it.id == plan.id } > 1
    fun completed(planId: String): Boolean = planId in doneIds
    fun scheduled(clean: WorkoutPlan): Boolean = WorkoutPlanRules.appliesOn(clean, selectedDay)
    fun doneLogFor(plan: WorkoutPlan): WorkoutLog? = dayLogs.firstOrNull { it.id == WorkoutPlanRules.logId(plan.id, selectedDay) }
    fun canComplete(): Boolean = selectedDay <= today

    fun shiftDay(delta: Int) {
        if (delta > 0 && selectedDay >= today) return
        selectedDay = shiftWorkoutDayKey(selectedDay, delta)
        actionError = null
        recomputeDay()
    }

    fun dismissActionError() { actionError = null }
    fun openEdit(clean: WorkoutPlan) { actionError = null; editing = "edit:" + clean.id to clean }
    fun openNewPlan() { actionError = null; editing = "new:" + UUID.randomUUID().toString() to null }
    fun closeEditor() { editing = null }
    fun openEnergy(clean: WorkoutPlan) { actionError = null; energyPlan = clean }
    fun closeEnergy() { energyPlan = null }
    fun openRecoveryEditor() { actionError = null; showRecoveryEditor = true }
    fun closeRecoveryEditor() { showRecoveryEditor = false }
    fun openManualRide() { actionError = null; importNotice = null; showManualRide = true }
    fun closeManualRide() { showManualRide = false }
    fun openReminderSettings() { showReminderSettings = true }
    fun closeReminderSettings() { showReminderSettings = false }
    fun reportPickerUnavailable() { actionError = "系统文件选择器不可用，未导入，原记录未改动" }
    fun clearImportNotice() { actionError = null; importNotice = null }

    fun toggleComplete(clean: WorkoutPlan) {
        actionError = null
        if (scheduled(clean) && selectedDay <= today) {
            val result = HealthStore.completeWorkoutPlanChecked(ctx, clean.id, selectedDay, System.currentTimeMillis())
            if (result == HealthWriteResult.OK) { refresh(); actionError = null } else actionError = "打卡未写入，本机记录未改动：" + healthWorkoutWriteError(result)
        }
    }

    fun undoComplete(clean: WorkoutPlan) {
        actionError = null
        val result = HealthStore.undoWorkoutPlanChecked(ctx, clean.id, selectedDay)
        if (result == HealthWriteResult.OK) { refresh(); actionError = null } else actionError = "撤销未写入，本机记录未改动：" + healthWorkoutWriteError(result)
    }

    fun importFit(uri: Uri) {
        actionError = null; importNotice = null
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                try {
                    val bytes = ctx.contentResolver.openInputStream(uri)?.use { input ->
                        val out = ByteArrayOutputStream(); val buffer = ByteArray(8192); var total = 0; var eof = false
                        while (!eof && total <= FitCyclingImporter.MAX_BYTES) { val n = input.read(buffer); if (n < 0) eof = true else if (n > 0) { total += n; if (total > FitCyclingImporter.MAX_BYTES) break; out.write(buffer, 0, n) } }
                        out.toByteArray()
                    } ?: return@withContext "未能打开所选文件，未导入，原记录未改动"
                    val now = System.currentTimeMillis(); val fit = FitCyclingImporter.inspect(bytes, now)
                    val parsed = fit.ride ?: return@withContext (fit.error ?: "FIT内容不可用，未导入") + "；原记录未改动"
                    val w = HealthStore.importDeviceCyclingLogChecked(ctx, FitCyclingImporter.logFor(parsed), parsed.samples)
                    if (w == HealthWriteResult.OK) "FIT文件校验通过：已导入或该文件此前已导入（同一文件不重复记）。仅保存骑行汇总，不保存GPS轨迹或逐点心率到健康账本。" else "导入未写入：" + healthWorkoutWriteError(w) + "。原记录未改动"
                } catch (_: SecurityException) { "没有读取该文件的授权，未导入，原记录未改动" } catch (_: Exception) { "读取FIT失败或文件损坏，未导入，原记录未改动" }
            }
            if (result.startsWith("FIT文件校验通过")) { refresh(); importNotice = result } else actionError = result
        }
    }

    fun updateUiReadOptIn() {
        val r = MiHealthUiReadCapture.setOptedIn(ctx, !uiReadOptIn)
        if (r) { refresh(); actionError = null } else actionError = "界面读取授权未保存，原设置未改动"
    }

    fun openAccessibilitySettings() {
        try { ctx.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        catch (_: Exception) { actionError = "无法打开系统无障碍设置，未改动任何授权" }
    }

    fun refreshUiRead() { refresh() }

    fun requestDeleteImported(ride: WorkoutLog) { actionError = null; deletingImportedRide = ride }
    fun dismissDeleteImported() { deletingImportedRide = null }
    fun cancelDeleteImported() { deletingImportedRide = null; actionError = null }
    fun confirmDeleteImported(ride: WorkoutLog) {
        val result = HealthStore.removeImportedCyclingLogChecked(ctx, ride.id)
        if (result == HealthWriteResult.OK) { refresh(); deletingImportedRide = null; actionError = null; importNotice = "已移除本机导入汇总；手机里的原FIT文件未改动。" }
        else actionError = "移除未写入，本机记录未改动：" + healthWorkoutWriteError(result)
    }

    fun requestDeleteManual(ride: WorkoutLog) { actionError = null; deletingRide = ride }
    fun dismissDeleteManual() { deletingRide = null }
    fun cancelDeleteManual() { deletingRide = null; actionError = null }
    fun confirmDeleteManual(ride: WorkoutLog) {
        val result = HealthStore.removeManualCyclingLogChecked(ctx, ride.id)
        if (result == HealthWriteResult.OK) { refresh(); deletingRide = null; actionError = null }
        else actionError = "撤销未写入，本机记录未改动：" + healthWorkoutWriteError(result)
    }

    fun editorFor(token: String, existing: WorkoutPlan?): WorkoutEditorController =
        WorkoutEditorController(token, existing, { closeEditor() }, { plan ->
            val result = HealthStore.saveWorkoutPlanChecked(ctx, plan)
            if (result == HealthWriteResult.OK) { refresh(); editing = null; null } else "保存未写入，本机原计划未改动：" + healthWorkoutWriteError(result)
        }, { plan ->
            val result = HealthStore.deleteWorkoutPlanChecked(ctx, plan.id)
            if (result == HealthWriteResult.OK) { refresh(); editing = null; null } else "删除未写入，本机计划仍保留：" + healthWorkoutWriteError(result)
        })

    fun energyControllerFor(plan: WorkoutPlan): WorkoutEnergyController {
        val existingLog = logs.firstOrNull { it.id == WorkoutPlanRules.logId(plan.id, selectedDay) }
        return WorkoutEnergyController(ctx, plan, existingLog, { energyPlan = null }, { weight, duration ->
            val result = HealthStore.estimateCompletedWorkoutChecked(ctx, plan.id, selectedDay, weight, duration)
            if (result == HealthWriteResult.OK) { refresh(); energyPlan = null; null } else "估算未保存，原打卡记录未改动：" + healthWorkoutWriteError(result)
        })
    }

    fun recoveryControllerFor(day: String): RecoverySelfReportController =
        RecoverySelfReportController(day, recoveryCheckIn, { showRecoveryEditor = false }, { v ->
            val result = HealthStore.saveRecoveryCheckInChecked(ctx, v)
            if (result == HealthWriteResult.OK) { refresh(); showRecoveryEditor = false; null } else "恢复自述未保存，原记录未改动：" + healthWorkoutWriteError(result)
        }, {
            val result = HealthStore.removeRecoveryCheckInChecked(ctx, selectedDay)
            if (result == HealthWriteResult.OK) { refresh(); showRecoveryEditor = false; null } else "恢复自述未清除，原记录未改动：" + healthWorkoutWriteError(result)
        })

    fun manualCyclingControllerFor(day: String): ManualCyclingController =
        ManualCyclingController(day, { showManualRide = false }, { ride ->
            val result = HealthStore.createManualCyclingLogChecked(ctx, ride)
            if (result == HealthWriteResult.OK) { refresh(); showManualRide = false; null } else "手动骑行未保存，本机原记录未改动：" + healthWorkoutWriteError(result)
        })

    private fun shiftWorkoutDayKey(day: String, delta: Int): String {
        return try {
            val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA).apply { isLenient = false }
            val cal = Calendar.getInstance(); cal.time = fmt.parse(day) ?: return day; cal.add(Calendar.DAY_OF_MONTH, delta); fmt.format(cal.time)
        } catch (_: Exception) { day }
    }
}

/** 当日恢复自述弹层。 */
internal class RecoverySelfReportController(
    val day: String,
    val existing: RecoveryCheckIn?,
    private val onDismiss: () -> Unit,
    private val onSave: (RecoveryCheckIn) -> String?,
    private val onDelete: () -> String?
) {
    var days by mutableStateOf(existing?.consecutiveTrainingDays?.toString().orEmpty()); private set
    var fatigue by mutableStateOf(existing?.fatigueScore?.toString().orEmpty()); private set
    var note by mutableStateOf(existing?.note.orEmpty()); private set
    var attempted by mutableStateOf(false); private set
    var actionError by mutableStateOf<String?>(null); private set
    var confirmClear by mutableStateOf(false); private set
    private val daysText get() = days.trim()
    private val fatigueText get() = fatigue.trim()
    private val draft get() = RecoveryCheckIn(day, daysText.ifBlank { null }?.toIntOrNull(), fatigueText.ifBlank { null }?.toIntOrNull(), note, System.currentTimeMillis())
    // 纯规则只接收已解析整数，无法区分"留空"与"填了非整数"；这里在状态入口显式拒绝，不能把用户输入静默当未填。
    private val inputIssues get() = buildMap {
        if (daysText.isNotEmpty() && daysText.toIntOrNull() == null) put("consecutiveTrainingDays", "连续训练天数请填完整整数或留空，不能填文字/小数；未保存")
        if (fatigueText.isNotEmpty() && fatigueText.toIntOrNull() == null) put("fatigueScore", "自我疲劳评分请填0到10的完整整数或留空，不能填文字/小数；未保存")
    }
    val issues: Map<String, String> get() = if (attempted) inputIssues + RecoveryCheckInRules.validate(draft) else emptyMap()
    fun dismiss() = onDismiss()
    fun updateDays(v: String) { if (v.length <= 3) { days = v; actionError = null } }
    fun updateFatigue(v: String) { if (v.length <= 2) { fatigue = v; actionError = null } }
    fun updateNote(v: String) { if (v.length <= 140) { note = v; actionError = null } }
    fun requestClear() { actionError = null; confirmClear = true }
    fun cancelClear() { confirmClear = false; actionError = null }
    fun confirmClear() { val err = onDelete(); if (err != null) { actionError = err; confirmClear = false } }
    fun save() { attempted = true; actionError = null; if (inputIssues.isEmpty() && RecoveryCheckInRules.validate(draft).isEmpty()) actionError = onSave(draft) }
}

/** 手动补录骑行弹层。 */
internal class ManualCyclingController(
    private val initialDay: String,
    private val onDismiss: () -> Unit,
    private val onSave: (WorkoutLog) -> String?
) {
    private val suffix = UUID.randomUUID().toString()
    var date by mutableStateOf(initialDay); private set
    var time by mutableStateOf("12:00"); private set
    var duration by mutableStateOf(""); private set
    var distance by mutableStateOf(""); private set
    var kcal by mutableStateOf(""); private set
    var attempted by mutableStateOf(false); private set
    var inputError by mutableStateOf<String?>(null); private set
    var actionError by mutableStateOf<String?>(null); private set
    val ts: Long get() = try { SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).apply { isLenient = false }.parse(date.trim() + " " + time.trim())?.time ?: 0L } catch (_: Exception) { 0L }
    private val storedDay get() = date.trim().takeIf { WorkoutPlanRules.weekday(it) != null } ?: initialDay
    private val id get() = "manual-" + storedDay + "-" + suffix
    private val draft get() = WorkoutLog(id, ts, WorkoutType.CYCLING, 0, 0, null, duration.trim().toDoubleOrNull(), distance.trim().ifBlank { null }?.toDoubleOrNull(), kcal.trim().ifBlank { null }?.toDoubleOrNull(), "MANUAL")
    val issues: Map<String, String> get() = if (attempted) ManualWorkoutRules.validateCycling(draft) else emptyMap()
    val message: String? get() = inputError ?: issues.values.firstOrNull() ?: actionError
    fun dismiss() = onDismiss()
    fun updateDate(v: String) { if (v.length <= 10) { date = v; inputError = null; actionError = null } }
    fun updateTime(v: String) { if (v.length <= 5) { time = v; inputError = null; actionError = null } }
    fun updateDuration(v: String) { if (v.length <= 7) { duration = v; inputError = null; actionError = null } }
    fun updateDistance(v: String) { if (v.length <= 7) { distance = v; inputError = null; actionError = null } }
    fun updateKcal(v: String) { if (v.length <= 7) { kcal = v; inputError = null; actionError = null } }
    fun save() {
        attempted = true; actionError = null; inputError = null
        if ((distance.isNotBlank() && draft.distanceKm == null) || (kcal.isNotBlank() && draft.kcal == null)) inputError = "距离或卡路里填写了非数字，请改为有效数值或留空；未保存"
        else if (ManualWorkoutRules.validateCycling(draft).isEmpty()) actionError = onSave(draft)
    }
}

/** 训练消耗估算弹层。 */
internal class WorkoutEnergyController(
    context: Context,
    val plan: WorkoutPlan,
    val existingLog: WorkoutLog?,
    private val onDismiss: () -> Unit,
    private val onSave: (Double?, Double?) -> String?
) {
    private val ctx = context
    var durationText by mutableStateOf(existingLog?.durationMin?.let(::healthTrimNum).orEmpty()); private set
    var weightText by mutableStateOf(HealthStore.bodyProfile(ctx).weightKg?.let(::healthTrimNum).orEmpty()); private set
    var actionError by mutableStateOf<String?>(null); private set
    private val weight get() = weightText.trim().toDoubleOrNull()
    private val duration get() = durationText.trim().toDoubleOrNull()
    private val preview get() = WorkoutCalorieRules.estimate(WorkoutDraft(plan.type, plan.sets, plan.reps, plan.weightKg, duration), weight)
    val previewKcal: Double? get() = preview.kcal
    val previewAvailable: Boolean get() = preview.basis == WorkoutEnergyBasis.ESTIMATED && preview.kcal != null
    val previewReason: String get() = preview.reason
    val previewMeta: String get() = WorkoutCalorieRules.FORMULA + " · MET=" + healthTrimNum(preview.met ?: 0.0) + "（" + preview.source + "）"
    fun dismiss() = onDismiss()
    fun updateDuration(v: String) { if (v.length <= 7) { durationText = v; actionError = null } }
    fun updateWeight(v: String) { if (v.length <= 6) { weightText = v; actionError = null } }
    fun save() { actionError = null; val pv = preview; if (pv.basis != WorkoutEnergyBasis.ESTIMATED || pv.kcal == null) actionError = pv.reason else actionError = onSave(weight, duration) }
}

/** 新建/调整/删除训练计划弹层。 */
internal class WorkoutEditorController(
    token: String,
    val existing: WorkoutPlan?,
    private val onDismiss: () -> Unit,
    private val onSave: (WorkoutPlan) -> String?,
    private val onDelete: (WorkoutPlan) -> String?
) {
    private val id = existing?.id ?: token.substringAfter("new:")
    var type by mutableStateOf(if (existing?.type == WorkoutType.WEIGHTED) WorkoutType.WEIGHTED else WorkoutType.BODYWEIGHT); private set
    var name by mutableStateOf(existing?.name.orEmpty()); private set
    var sets by mutableStateOf(existing?.sets?.toString().orEmpty()); private set
    var reps by mutableStateOf(existing?.reps?.toString().orEmpty()); private set
    var weight by mutableStateOf(existing?.weightKg?.let(::healthTrimNum).orEmpty()); private set
    var note by mutableStateOf(existing?.note.orEmpty()); private set
    var days by mutableStateOf(existing?.targetDays?.split(',')?.mapNotNull { it.trim().toIntOrNull() }?.filter { it in 1..7 }?.toSet() ?: emptySet()); private set
    var attempted by mutableStateOf(false); private set
    var actionError by mutableStateOf<String?>(null); private set
    var confirmDelete by mutableStateOf(false); private set
    private val draft get() = WorkoutPlan(id, name, type, sets.toIntOrNull() ?: 0, reps.toIntOrNull() ?: 0, if (type == WorkoutType.WEIGHTED) weight.trim().toDoubleOrNull() else null, days.sorted().joinToString(","), note, System.currentTimeMillis())
    val issues: Map<String, String> get() = if (attempted) WorkoutPlanRules.validate(draft) else emptyMap()
    fun fieldIssue(key: String): String? = if (attempted) issues[key] else null
    fun dismiss() = onDismiss()
    fun updateType(t: WorkoutType) { type = t; actionError = null }
    fun updateName(v: String) { if (v.length <= 60) { name = v; actionError = null } }
    fun updateSets(v: String) { if (v.length <= 4) { sets = v; actionError = null } }
    fun updateReps(v: String) { if (v.length <= 5) { reps = v; actionError = null } }
    fun updateWeight(v: String) { if (v.length <= 8) { weight = v; actionError = null } }
    fun updateNote(v: String) { if (v.length <= 300) { note = v; actionError = null } }
    fun toggleDay(d: Int) { days = if (d in days) days - d else days + d; actionError = null }
    fun requestDelete() { confirmDelete = true; actionError = null }
    fun cancelDelete() { confirmDelete = false; actionError = null }
    fun confirmDelete() { val error = existing?.let(onDelete); if (error != null) { actionError = error; confirmDelete = false } }
    fun save() { attempted = true; actionError = null; if (WorkoutPlanRules.validate(draft).isEmpty()) actionError = onSave(draft) }
}