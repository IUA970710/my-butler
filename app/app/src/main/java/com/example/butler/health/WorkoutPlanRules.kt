package com.example.butler.health

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.format.DateTimeParseException

/**
 * P4 训练计划与按日完成规则（纯JVM）。
 * - 训练/次数/负重由用户自己设定；不生成处方、不猜目标、不因一天没练给医学结论。
 * - 目标星期用ISO 1=周一…7=周日，","分隔去重升序；只在用户指定星期日可打钩。
 * - 计划快照与完成记录分离，调整/删除计划不抹已发生的完成历史。
 */
object WorkoutPlanRules {
    private val idPattern = Regex("^[A-Za-z0-9._:-]{1,64}$")

    fun canonicalDays(raw: String): String? {
        val parts = raw.split(',').map { it.trim() }.filter { it.isNotEmpty() }
        if (parts.isEmpty()) return null
        if (parts.any { !Regex("[1-7]").matches(it) }) return null // 拒全角/带符号数字，避免toInt宽松转换
        val days = parts.map { it.toInt() }
        if (days.any { it !in 1..7 } || days.toSet().size != days.size) return null
        return days.sorted().joinToString(",")
    }

    fun weekday(date: String): Int? = try { LocalDate.parse(date, java.time.format.DateTimeFormatter.ISO_LOCAL_DATE).dayOfWeek.value } catch (_: DateTimeParseException) { null }
    fun appliesOn(plan: WorkoutPlan, date: String): Boolean { val d = canonicalDays(plan.targetDays) ?: return false; return weekday(date)?.let { it.toString() in d.split(",") } == true }
    fun logId(planId: String, date: String): String = "plan:" + planId + ":" + date

    /** 返回 字段→可读错误；空映射才可保存。不把未知类型/超界值静默截断。 */
    fun validate(v: WorkoutPlan): Map<String, String> {
        val e = linkedMapOf<String, String>()
        if (!idPattern.matches(v.id)) e["id"] = "计划编号格式无效"
        val name = v.name.trim()
        if (name.isEmpty()) e["name"] = "请填写计划名称"
        if (name.length > 60) e["name"] = "计划名称最多60字"
        if (v.note.length > 300) e["note"] = "备注最多300字"
        if (v.type !in listOf(WorkoutType.BODYWEIGHT, WorkoutType.WEIGHTED)) e["type"] = "训练计划只支持徒手或负重"
        if (v.sets !in 1..100) e["sets"] = "组数应在1到100之间"
        if (v.reps !in 1..1000) e["reps"] = "每组次数应在1到1000之间"
        if (v.type == WorkoutType.WEIGHTED) {
            val w = v.weightKg
            if (w == null || !w.isFinite() || w <= 0.0 || w > 1000.0) e["weightKg"] = "负重请填大于0且不超过1000公斤"
        } else if (v.weightKg != null) e["weightKg"] = "徒手计划不填额外负重"
        if (v.updatedAt <= 0L) e["updatedAt"] = "更新时间无效"
        if (canonicalDays(v.targetDays) == null) e["targetDays"] = "请选择每周训练日（周一至周日，不重复）"
        return e
    }

    fun normalize(v: WorkoutPlan): WorkoutPlan? {
        if (validate(v).isNotEmpty()) return null
        return v.copy(name = v.name.trim(), note = v.note.trim(), weightKg = if (v.type == WorkoutType.WEIGHTED) v.weightKg else null, targetDays = canonicalDays(v.targetDays)!!)
    }

    fun snapshot(plan: WorkoutPlan, date: String): WorkoutLog? {
        val p = normalize(plan) ?: return null
        val day = weekday(date) ?: return null
        if (!appliesOn(p, date)) return null
        val ts = try { LocalDate.parse(date).atStartOfDay(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli() } catch (_: Exception) { return null }
        return WorkoutLog(id = logId(p.id, date), ts = ts, type = p.type, sets = p.sets, reps = p.reps, weightKg = p.weightKg, kcal = null, source = "PLAN")
    }
}
