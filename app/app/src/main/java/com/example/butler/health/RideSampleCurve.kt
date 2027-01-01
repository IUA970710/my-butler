package com.example.butler.health

/**
 * 骑行逐点摘要 + 全量分页访问规则（纯 JVM 规则，无 Android 依赖）：
 * 只对设备上报的逐点原始值做统计与按页切片；不落盘、不联网、不插值、不补估。
 * 任何缺失项一律保持未知(null)，绝不用 0 冒充未知值。
 */
object RideSampleCurve {
    /** 每页逐点条数：全量逐点分页访问的固定步长。 */
    const val PAGE_SIZE = 120

    /** 全程平均速度上限(km/h)：超出视为不可信，保持未知。 */
    private const val MAX_AVG_SPEED_KMH = 200.0

    /** 说明文案：诚实交代数据来源与未知项处理方式。 */
    private const val NOTE: String =
        "以上均为设备上报逐点在本机的统计结果，不是实测生理指标；缺失字段保持未知，不插值不补估；不读取也不保存GPS经纬度。"

    data class Summary(
        val total: Int,
        val distanceKm: Double?,          // 末条距离（设备累计距离），null=文件未提供
        val avgSpeedKmh: Double?,         // 全程平均速度 = 末条距离 / 时长（两者都可得时），null=缺任一
        val maxSpeedKmh: Double?,         // 逐点速度最大值，无速度点则 null
        val avgHeartRate: Double?,        // 心率均值，无则 null
        val maxHeartRate: Int?,
        val avgPowerW: Double?,
        val maxPowerW: Int?,
        val avgCadenceRpm: Double?,
        val maxCadenceRpm: Int?,
        val speedPointCount: Int,         // 有速度值的点数
        val note: String
    )

    /**
     * 逐点摘要：缺失项一律 null（不是 0）；距离取最后一条非空 distanceKm；
     * 平均速度 = 距离km / (durationMin/60) 小时（两者齐全且结果在 0..200 km/h 才给出）。
     */
    fun summary(samples: List<FitCyclingImporter.RideSample>, durationMin: Double?): Summary {
        val distanceKm = samples.mapNotNull { it.distanceKm }.lastOrNull()
        val speeds = samples.mapNotNull { it.speedKmh }
        val heartRates = samples.mapNotNull { it.heartRateBpm }
        val powers = samples.mapNotNull { it.powerW }
        val cadences = samples.mapNotNull { it.cadenceRpm }
        return Summary(
            total = samples.size,
            distanceKm = distanceKm,
            avgSpeedKmh = averageSpeedKmh(distanceKm, durationMin),
            maxSpeedKmh = speeds.maxOrNull(),
            avgHeartRate = heartRates.takeIf { it.isNotEmpty() }?.average(),
            maxHeartRate = heartRates.maxOrNull(),
            avgPowerW = powers.takeIf { it.isNotEmpty() }?.average(),
            maxPowerW = powers.maxOrNull(),
            avgCadenceRpm = cadences.takeIf { it.isNotEmpty() }?.average(),
            maxCadenceRpm = cadences.maxOrNull(),
            speedPointCount = speeds.size,
            note = NOTE
        )
    }

    /**
     * 分页切片：从第 page 页（0 起）取 PAGE_SIZE 条；page<0 或越界返回空列表，
     * 绝不返回重复或错序数据，顺序保持原样（已按时间升序）。
     */
    fun page(samples: List<FitCyclingImporter.RideSample>, page: Int): List<FitCyclingImporter.RideSample> {
        if (page < 0) return emptyList()
        val from = page.toLong() * PAGE_SIZE
        if (from >= samples.size.toLong()) return emptyList()
        val to = minOf(from + PAGE_SIZE, samples.size.toLong()).toInt()
        return samples.subList(from.toInt(), to).toList()
    }

    /** 总条数对应的页数：total<=0 时为 0，否则向上取整。 */
    fun pageCount(total: Int): Int {
        if (total <= 0) return 0
        return ((total.toLong() + PAGE_SIZE - 1) / PAGE_SIZE).toInt()
    }

    /** 平均速度：距离或时长缺失、为零、非有限值、结果越界时一律保持未知(null)。 */
    private fun averageSpeedKmh(distanceKm: Double?, durationMin: Double?): Double? {
        if (distanceKm == null || durationMin == null) return null
        if (!distanceKm.isFinite() || !durationMin.isFinite()) return null
        if (distanceKm < 0.0) return null
        if (durationMin <= 0.0) return null
        val hours = durationMin / 60.0
        if (!hours.isFinite() || hours <= 0.0) return null
        val speed = distanceKm / hours
        if (!speed.isFinite() || speed < 0.0 || speed > MAX_AVG_SPEED_KMH) return null
        return speed
    }
}
