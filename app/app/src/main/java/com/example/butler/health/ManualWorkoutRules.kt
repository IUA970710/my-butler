package com.example.butler.health

/**
 * P4 手动补录已发生的训练/骑行（设备接入或文件解析未完成时的诚实降级）。
 * 用户输入的是自己的记录；来源固定 MANUAL，不冒充 iGPSPORT 自动读取或本应用MET估算。
 * 时间由调用方选用户发生时刻，不用保存时刻偷偷替代。
 */
object ManualWorkoutRules {
    private val idRegex = Regex("^manual-[A-Za-z0-9._:-]{1,56}$")
    private fun validRange(v: Double?, lo: Double, hi: Double) = v != null && v.isFinite() && v >= lo && v <= hi

    fun validateCycling(v: WorkoutLog, nowMs: Long = System.currentTimeMillis()): Map<String, String> {
        val e = linkedMapOf<String, String>()
        if (!idRegex.matches(v.id)) e["id"] = "手动记录编号格式无效"
        if (v.source != "MANUAL") e["source"] = "手动补录来源必须标为MANUAL，不能伪称设备读取或公式估算"
        if (v.type != WorkoutType.CYCLING) e["type"] = "这里只补录骑行记录"
        if (v.ts <= 0L || v.ts > nowMs) e["ts"] = "只记录已发生的骑行，请填写有效且不晚于当前时间的发生日期与时间"
        if (v.sets != 0 || v.reps != 0 || v.weightKg != null) e["strength"] = "骑行不应带力量组次/负重"
        if (!validRange(v.durationMin, 0.1, 1440.0)) e["duration"] = "骑行时长须大于0且不超过1440分钟"
        if (v.distanceKm != null && !validRange(v.distanceKm, 0.001, 1000.0)) e["distance"] = "距离如填写须大于0且不超过1000公里"
        if (v.kcal != null && !validRange(v.kcal, 1.0, 100000.0)) e["kcal"] = "卡路里如填写须大于0且不超过100000；不知道可留空，不填0冒充实测"
        return e
    }
    fun normalizeCycling(v: WorkoutLog, nowMs: Long = System.currentTimeMillis()): WorkoutLog? {
        if (validateCycling(v, nowMs).isNotEmpty()) return null
        return v.copy(type = WorkoutType.CYCLING, sets = 0, reps = 0, weightKg = null, durationMin = v.durationMin, distanceKm = v.distanceKm, kcal = v.kcal, source = "MANUAL")
    }
}
