package com.example.butler.health

import java.math.BigDecimal

/**
 * 小米运动健康“心率-日”页面可见文本的纯解析规则（P1 数据源底座）。
 * 输入是获授权的界面文本+屏幕矩形快照，不含像素/原始逐点序列；不读节点服务、不写存储、不联网、不估算。
 * 只有标题/页签/今日概览与各值锚点完整且相互一致才产出完整摘要；缺失/歧义/不一致一律拒绝，不部分入库。
 */
object MiHealthUiRules {
    data class TextNode(val text: String, val left: Int, val top: Int, val right: Int, val bottom: Int)
    data class HeartDaySummary(
        val measuredAtLabel: String,
        val topBpm: Int,
        val rangeMinBpm: Int,
        val rangeMaxBpm: Int,
        val avgBpm: Int,
        val restingBpm: Int,
        val source: String = SOURCE_HEART_DAY
    )
    data class Outcome(val summary: HeartDaySummary? = null, val error: String? = null)
    const val SOURCE_HEART_DAY = "MI_HEALTH_UI_HEART_DAY"
    private const val MAX_BPM = 300
    private val INT_BPM = Regex("^([0-9]{1,3})\\s*次/分$")
    private val RANGE_BPM = Regex("^([0-9]{1,3})\\s*[-–—~]\\s*([0-9]{1,3})\\s*次/分$")
    private val STAMP = Regex("^([0-9]{1,2})月([0-9]{1,2})日\\s+([0-9]{1,2}):([0-9]{2})$")

    private fun label(nodes: List<TextNode>, text: String): TextNode? {
        val hits = nodes.filter { it.text.trim() == text }
        return hits.singleOrNull()
    }
    data class SleepPhase(val percent: BigDecimal, val hours: Int, val minutes: Int) { val totalMinutes: Int get() = hours * 60 + minutes }
    /** 仅“睡眠详情”滚动后可见的分期汇总快照；不包含来源/设备推断，不解析参考区间为诊断。 */
    data class SleepDetailSnapshot(val awakeCount: Int, val awakeMinutes: Int, val rem: SleepPhase, val light: SleepPhase, val deep: SleepPhase, val efficiencyPercent: BigDecimal, val source: String = SOURCE_SLEEP_DETAIL)
    data class SleepOutcome(val detail: SleepDetailSnapshot? = null, val error: String? = null)
    const val SOURCE_SLEEP_DETAIL = "MI_HEALTH_UI_SLEEP_DETAIL"
    private val INTEGER_TEXT = Regex("^[0-9]{1,4}$")
    private val DECIMAL_TEXT = Regex("^[0-9]{1,3}(?:\\.[0-9]{1,2})?$")
    private fun integerNode(n: TextNode): Int? = if (INTEGER_TEXT.matches(n.text.trim())) n.text.trim().toIntOrNull() else null
    private fun unitAfter(nodes: List<TextNode>, n: TextNode): String? {
        val row = nodes.filter { it.text.trim() in setOf("%", "小时", "分钟", "次", "时", "分") && kotlin.math.abs(it.top - n.top) <= 40 && it.left >= n.right - 40 && it.left - n.right <= 40 && it.left >= n.left }
        val sameUnit = row.minByOrNull { it.left } ?: return null
        return sameUnit.text.trim()
    }
    private fun rowValues(nodes: List<TextNode>, label: TextNode): List<Pair<BigDecimal, String>> {
        val nums = nodes.filter { kotlin.math.abs(it.top - label.top) <= 8 && it.left >= label.right && (INTEGER_TEXT.matches(it.text.trim()) || DECIMAL_TEXT.matches(it.text.trim())) }.sortedBy { it.left }
        val out = ArrayList<Pair<BigDecimal, String>>(); for (n in nums) { val u = unitAfter(nodes, n) ?: return emptyList(); out.add(BigDecimal(n.text.trim()) to u) }; return out
    }
    private fun phase(nodes: List<TextNode>, name: String): SleepPhase? {
        val label = label(nodes, name) ?: return null
        val row = rowValues(nodes, label); if (row.size != 3) return null
        val pct = row[0].takeIf { it.second == "%" }?.first ?: return null
        val h = row[1].takeIf { it.second == "小时" }?.first?.takeIf { it.scale() <= 0 }?.intValueExact() ?: return null
        val m = row[2].takeIf { it.second == "分钟" }?.first?.takeIf { it.scale() <= 0 }?.intValueExact() ?: return null
        if (pct < BigDecimal.ZERO || pct > BigDecimal("100") || h !in 0..24 || m !in 0..59) return null
        return SleepPhase(pct, h, m)
    }
    private fun decimalPercentBelow(nodes: List<TextNode>, label: TextNode): BigDecimal? {
        val candidates = nodes.filter { it.top >= label.bottom && it.top - label.bottom <= 120 && kotlin.math.abs(it.left - label.left) <= 8 && DECIMAL_TEXT.matches(it.text.trim()) && unitAfter(nodes, it) == "%" }
        val value = candidates.singleOrNull()?.text?.trim()?.let { BigDecimal(it) } ?: return null
        return value.takeIf { it >= BigDecimal.ZERO && it <= BigDecimal("100") }
    }
    /** 可见树里若恰有一个合法睡眠日期则返回；仅用于关联同一页面的顶部/详情快照，不凭猜测补日期。 */
    fun visibleSleepDate(nodes: List<TextNode>): String? = nodes.map { it.text.trim() }.filter { SLEEP_DATE.matches(it) }.distinct().singleOrNull()
    enum class SleepSourceKind { XIAOMI_BAND }
    /** 仅睡眠页顶部“全天睡眠”可见快照；只归类来源，不保存设备名/账号。 */
    data class SleepDayOverview(val dateLabel: String, val totalMinutes: Int, val sourceKind: SleepSourceKind, val source: String = SOURCE_SLEEP_OVERVIEW)
    data class SleepOverviewOutcome(val overview: SleepDayOverview? = null, val error: String? = null)
    const val SOURCE_SLEEP_OVERVIEW = "MI_HEALTH_UI_SLEEP_OVERVIEW"
    private val SLEEP_DATE = Regex("^[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日$")
    private val BAND_SOURCE = Regex("^小米手环[ ]?[0-9A-Za-z]{1,12}$")
    private fun durationBelow(nodes: List<TextNode>, anchor: TextNode, unit: String): Int? {
        val nums = nodes.filter { it.top >= anchor.bottom && it.top - anchor.bottom <= 160 && INTEGER_TEXT.matches(it.text.trim()) && unitAfter(nodes, it) == unit }
        return nums.singleOrNull()?.text?.trim()?.toIntOrNull()
    }
    /**
     * 只解析睡眠日页顶部可见的“全天睡眠”时长、日期和来源；必须是来源小米手环且图例四类齐全的分期页面。
     * 手机来源/缺字段/非唯一数值/时间单位错误均拒绝，不把手机记录包装成手环；只返回归类，不写原始设备名。
     */
    fun parseSleepDayOverview(nodes: List<TextNode>): SleepOverviewOutcome {
        label(nodes, "睡眠") ?: return SleepOverviewOutcome(error = "缺少唯一睡眠标题")
        val dates = nodes.filter { SLEEP_DATE.matches(it.text.trim()) }.map { it.text.trim() }
        val date = dates.singleOrNull() ?: return SleepOverviewOutcome(error = "缺少唯一睡眠记录日期")
        for (t in listOf("日", "周", "月")) label(nodes, t) ?: return SleepOverviewOutcome(error = "缺少日/周/月页签，不能确认日视图")
        val today = label(nodes, "全天睡眠") ?: return SleepOverviewOutcome(error = "缺少唯一全天睡眠标题")
        for (stage in listOf("深睡", "浅睡", "快速眼动", "清醒")) label(nodes, stage) ?: return SleepOverviewOutcome(error = "不是含四类图例的手环分期记录，不导入")
        val h = durationBelow(nodes, today, "小时") ?: return SleepOverviewOutcome(error = "全天睡眠小时缺失或歧义")
        val m = durationBelow(nodes, today, "分钟") ?: return SleepOverviewOutcome(error = "全天睡眠分钟缺失或歧义")
        if (h !in 0..24 || m !in 0..59 || h * 60 + m <= 0) return SleepOverviewOutcome(error = "全天睡眠时长无效或为零")
        val sourceLabel = label(nodes, "数据来源：") ?: return SleepOverviewOutcome(error = "缺少唯一数据来源标签")
        val sourceValues = nodes.filter { kotlin.math.abs(it.top - sourceLabel.top) <= 8 && it.left >= sourceLabel.right - 1 && it.text.trim().isNotEmpty() }
        val rawSource = sourceValues.singleOrNull()?.text?.trim() ?: return SleepOverviewOutcome(error = "缺少唯一数据来源文本")
        val kind = when { BAND_SOURCE.matches(rawSource) -> SleepSourceKind.XIAOMI_BAND; else -> return SleepOverviewOutcome(error = "当前记录来源不是可确认的小米手环，不归为手环分期") }
        return SleepOverviewOutcome(overview = SleepDayOverview(date, h * 60 + m, kind))
    }

    /**
     * 只解析已滚动到下部的可见分期快照。顶部状态同时出现多个“清醒/快速眼动”标签会拒绝；
     * 缺失、单位错配、小数分钟、负数、超界或阶段总时长超一天一律不返回部分结果。
     */
    fun parseSleepDetail(nodes: List<TextNode>): SleepOutcome {
        val awake = label(nodes, "清醒") ?: return SleepOutcome(error = "缺少唯一清醒行，需在睡眠详情可见位置")
        val awakeRow = rowValues(nodes, awake)
        if (awakeRow.size != 2) return SleepOutcome(error = "清醒行不是次数+分钟两个唯一读数")
        val awakeCount = awakeRow[0].takeIf { it.second == "次" }?.first?.takeIf { it.scale() <= 0 }?.intValueExact() ?: return SleepOutcome(error = "清醒次数单位或数值无效")
        val awakeMinutes = awakeRow[1].takeIf { it.second == "分钟" }?.first?.takeIf { it.scale() <= 0 }?.intValueExact() ?: return SleepOutcome(error = "清醒分钟单位或数值无效")
        if (awakeCount !in 0..1000 || awakeMinutes !in 0..1440) return SleepOutcome(error = "清醒次数或分钟超合理显示范围")
        val rem = phase(nodes, "快速眼动") ?: return SleepOutcome(error = "快速眼动分期字段缺失、单位错配或无效")
        val light = phase(nodes, "浅睡") ?: return SleepOutcome(error = "浅睡分期字段缺失、单位错配或无效")
        val deep = phase(nodes, "深睡") ?: return SleepOutcome(error = "深睡分期字段缺失、单位错配或无效")
        val effLabel = label(nodes, "睡眠效率") ?: return SleepOutcome(error = "缺少唯一睡眠效率标签")
        val efficiency = decimalPercentBelow(nodes, effLabel) ?: return SleepOutcome(error = "睡眠效率百分比缺失或无效")
        val total = rem.totalMinutes + light.totalMinutes + deep.totalMinutes
        if (total <= 0 || total > 1440) return SleepOutcome(error = "分期总时长不在1..1440分钟内，拒绝导入")
        return SleepOutcome(detail = SleepDetailSnapshot(awakeCount, awakeMinutes, rem, light, deep, efficiency))
    }
    private fun bpmValueAbove(nodes: List<TextNode>, anchor: TextNode): Int? {
        val candidates = nodes.mapNotNull { n ->
            val m = INT_BPM.matchEntire(n.text.trim()) ?: return@mapNotNull null
            val v = m.groupValues[1].toIntOrNull() ?: return@mapNotNull null
            if (v !in 1..MAX_BPM) return@mapNotNull null
            if (kotlin.math.abs(n.left - anchor.left) > 8 || n.bottom > anchor.top) return@mapNotNull null
            val gap = anchor.top - n.bottom
            if (gap > 120) return@mapNotNull null
            n to v
        }
        // 只接受唯一、最近的同左边界上方读数；同距多值或只有模糊重叠不算。
        val nearestGap = candidates.minOfOrNull { it.first.bottom.let { b -> anchor.top - b } } ?: return null
        val nearest = candidates.filter { anchor.top - it.first.bottom == nearestGap }
        return nearest.singleOrNull()?.second
    }

    fun parseHeartDay(nodes: List<TextNode>): Outcome {
        val title = label(nodes, "心率") ?: return Outcome(error = "不在独立心率页：未找到唯一标题")
        val overview = label(nodes, "今日概览") ?: return Outcome(error = "不在心率日概览：未找到今日概览")
        for (tab in listOf("日", "周", "月")) label(nodes, tab) ?: return Outcome(error = "缺少日/周/月页签，不能确认日视图")
        if (title.top >= overview.top) return Outcome(error = "心率标题位置异常，拒绝猜测")
        val stamps = nodes.filter { STAMP.matches(it.text.trim()) && it.bottom <= overview.top && it.top > title.bottom }.map { it.text.trim() }
        val stamp = stamps.singleOrNull() ?: return Outcome(error = "缺少唯一带时分的心率显示时间")
        val sm = STAMP.matchEntire(stamp)!!.groupValues
        val month = sm[1].toInt(); val day = sm[2].toInt(); val hour = sm[3].toInt(); val minute = sm[4].toInt()
        if (month !in 1..12 || day !in 1..31 || hour !in 0..23 || minute !in 0..59) return Outcome(error = "心率显示时间格式无效")
        val topCandidates = nodes.filter { it.bottom <= overview.top && it.top > title.bottom }.mapNotNull { n ->
            val m = INT_BPM.matchEntire(n.text.trim()) ?: return@mapNotNull null
            val v = m.groupValues[1].toIntOrNull() ?: return@mapNotNull null
            if (v !in 1..MAX_BPM) null else n to v
        }
        val top = topCandidates.singleOrNull()?.second ?: return Outcome(error = "缺少唯一顶部心率读数")
        val rangeLabel = label(nodes, "心率范围") ?: return Outcome(error = "缺少今日心率范围标签")
        val rangeNodes = nodes.filter { RANGE_BPM.matches(it.text.trim()) && kotlin.math.abs(it.left - rangeLabel.left) <= 8 && it.bottom <= rangeLabel.top && rangeLabel.top - it.bottom <= 120 }
        val range = rangeNodes.singleOrNull() ?: return Outcome(error = "缺少唯一今日心率范围读数")
        val rm = RANGE_BPM.matchEntire(range.text.trim())!!.groupValues
        val min = rm[1].toInt(); val max = rm[2].toInt()
        if (min !in 1..MAX_BPM || max !in 1..MAX_BPM || min > max) return Outcome(error = "今日心率范围无效")
        val avgLabel = label(nodes, "平均心率") ?: return Outcome(error = "缺少平均心率标签")
        val restingLabel = label(nodes, "静息心率") ?: return Outcome(error = "缺少静息心率标签")
        val avg = bpmValueAbove(nodes, avgLabel) ?: return Outcome(error = "缺少唯一且无歧义的平均心率值")
        val resting = bpmValueAbove(nodes, restingLabel) ?: return Outcome(error = "缺少唯一且无歧义的静息心率值")
        if (avg !in min..max) return Outcome(error = "平均心率不在所显示今日范围内，界面不一致不导入")
        return Outcome(summary = HeartDaySummary(stamp, top, min, max, avg, resting))
    }
}
