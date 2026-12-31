package com.example.butler.health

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
