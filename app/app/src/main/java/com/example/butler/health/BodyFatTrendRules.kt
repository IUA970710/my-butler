package com.example.butler.health

import java.time.LocalDate
import java.time.format.DateTimeParseException

/** 一条本机记录的体脂/体重样本；缺失项保持 null，不用 0 或默认值填补。 */
data class BodyFatSample(val date: String, val bodyFatPct: Double?, val weightKg: Double?)

/**
 * 体脂/体重趋势的纯规则对象：只汇总本机记录的数值。
 * - 日期必须是真实的 yyyy-MM-dd；非法样本直接丢弃，不参与趋势。
 * - 变化量只在最早与最新两端都有该数据时给出，缺项保持未知，不是 0。
 * - 纯 JVM：不引用 Android、网络、通知或存储；不做健康判断、不给减脂处方。
 */
object BodyFatTrendRules {
    const val EXPLANATION: String =
        "体脂与体重趋势只汇总你在本机记录的数值：按日期升序排列，同一天以最后一条为准。" +
            "缺失的项保持未知，不用默认值填补；这不是设备实测数据。" +
            "只作日常记录参考，不做健康判断、不给减脂处方，也不替代医生或营养师。"

    const val MIN_PCT = 3.0
    const val MAX_PCT = 60.0
    const val MIN_WEIGHT_KG = 20.0
    const val MAX_WEIGHT_KG = 300.0

    /** 体脂变化超过该百分点才算上升/下降，其余为持平。 */
    private const val DIRECTION_EPSILON_PCT = 0.5

    private val DATE_PATTERN = Regex("""\d{4}-\d{2}-\d{2}""")

    /** yyyy-MM-dd 且是真实日历日期。 */
    fun validDate(date: String): Boolean {
        if (!DATE_PATTERN.matches(date)) return false
        return try {
            LocalDate.parse(date)
            true
        } catch (_: DateTimeParseException) {
            false
        }
    }

    /** 返回中文错误：字段名 -> 原因；合法样本返回空表。 */
    fun validate(sample: BodyFatSample): Map<String, String> {
        val errors = LinkedHashMap<String, String>()
        if (!validDate(sample.date)) errors["date"] = "日期须为 yyyy-MM-dd 的真实日历日期"

        val fat = sample.bodyFatPct
        val weight = sample.weightKg
        if (fat == null && weight == null) {
            errors["bodyFatPct"] = "体脂率与体重至少填写一项"
            return errors
        }
        if (fat != null && !validBodyFat(fat)) {
            errors["bodyFatPct"] = "体脂率须在 $MIN_PCT% 到 $MAX_PCT% 之间"
        }
        if (weight != null && !validWeight(weight)) {
            errors["weightKg"] = "体重须在 $MIN_WEIGHT_KG kg 到 $MAX_WEIGHT_KG kg 之间"
        }
        return errors
    }

    /** 全空或非法返回 null；合法样本原样返回，缺失项仍为 null。 */
    fun normalize(sample: BodyFatSample): BodyFatSample? {
        if (validate(sample).isNotEmpty()) return null
        return sample
    }

    data class Trend(
        val samples: List<BodyFatSample>,   // 按日期升序
        val latestBodyFatPct: Double? = null,
        val latestWeightKg: Double? = null,
        val bodyFatChangePct: Double? = null,   // 最新 - 最早（百分点），仅当两端都有体脂率
        val weightChangeKg: Double? = null,     // 最新 - 最早（kg），仅当两端都有体重
        val direction: String = "未知",         // 上升 / 下降 / 持平 / 未知
        val note: String = ""
    )

    /**
     * 汇总趋势：先丢弃非法样本，再按日期升序；同日期多条时只保留最后一条。
     * 变化量缺任一端即为 null（未知），绝不补 0。
     */
    fun trend(samples: List<BodyFatSample>): Trend {
        val byDate = LinkedHashMap<String, BodyFatSample>()
        for (raw in samples) {
            val sample = normalize(raw) ?: continue
            byDate[sample.date] = sample // 同日期：后出现的覆盖前面的
        }
        val ordered = byDate.values.sortedBy { it.date }

        val first = ordered.firstOrNull()
        val last = ordered.lastOrNull()
        val latestBodyFatPct = last?.bodyFatPct
        val latestWeightKg = last?.weightKg

        var bodyFatChange: Double? = null
        var weightChange: Double? = null
        if (ordered.size >= 2 && first != null && last != null) {
            val firstFat = first.bodyFatPct
            val lastFat = last.bodyFatPct
            if (firstFat != null && lastFat != null) bodyFatChange = lastFat - firstFat
            val firstWeight = first.weightKg
            val lastWeight = last.weightKg
            if (firstWeight != null && lastWeight != null) weightChange = lastWeight - firstWeight
        }

        val direction = if (bodyFatChange == null) "未知"
        else if (bodyFatChange > DIRECTION_EPSILON_PCT) "上升"
        else if (bodyFatChange < -DIRECTION_EPSILON_PCT) "下降"
        else "持平"

        val note = "以上是你在本机记录的体脂与体重趋势，不是设备实测数据；" +
            "缺失项保持未知，不用默认值填补；只作日常记录参考，不做健康判断、不给减脂处方。"

        return Trend(
            samples = ordered,
            latestBodyFatPct = latestBodyFatPct,
            latestWeightKg = latestWeightKg,
            bodyFatChangePct = bodyFatChange,
            weightChangeKg = weightChange,
            direction = direction,
            note = note
        )
    }

    private fun validBodyFat(pct: Double): Boolean =
        pct.isFinite() && pct >= MIN_PCT && pct <= MAX_PCT

    private fun validWeight(kg: Double): Boolean =
        kg.isFinite() && kg >= MIN_WEIGHT_KG && kg <= MAX_WEIGHT_KG
}
