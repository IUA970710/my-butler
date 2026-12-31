package com.example.butler.health

import java.math.BigDecimal
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

enum class SupplementCheckState { NOT_TAKEN, TAKEN_NO_TARGET, BELOW, ACHIEVED, UNKNOWN }
data class SupplementComponentTotal(val component: SupplementComponent, val total: Double, val state: SupplementCheckState)
data class SupplementDayRow(val item: SupplementItem, val state: SupplementCheckState, val totalDose: Double?, val validLogCount: Int, val components: List<SupplementComponentTotal> = emptyList())
data class SupplementDaySummary(val date: String, val rows: List<SupplementDayRow>, val unlinkedLogCount: Int) {
    fun count(state: SupplementCheckState): Int = rows.count { it.state == state }
    val hasUnknown: Boolean get() = rows.any { it.state == SupplementCheckState.UNKNOWN }
}

/** 打卡一次=吃一份；多成分每个成分各自比较自设每日目标，不推荐剂量。旧单成分日志口径不变。 */
object SupplementIntakeRules {
    private val datePattern = Regex("^\\d{4}-\\d{2}-\\d{2}$")
    fun validDate(date: String): Boolean = datePattern.matches(date)
    fun shiftDay(date: String, delta: Int): String {
        if (!validDate(date)) return date
        val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
        return try { val cal = Calendar.getInstance(); fmt.parse(date)?.let { cal.time = it } ?: return date; cal.add(Calendar.DAY_OF_MONTH, delta); fmt.format(cal.time) } catch (_: Exception) { date }
    }
    fun componentsOf(item: SupplementItem): List<SupplementComponent> = item.components.ifEmpty { listOf(SupplementComponent(item.name, item.dosage, item.unit, item.targetAmount)) }
    fun validItem(item: SupplementItem): Boolean = item.id.isNotBlank() && item.name.isNotBlank() && componentsOf(item).isNotEmpty() && componentsOf(item).all { it.name.isNotBlank() && it.unit.isNotBlank() && it.dosage.isFinite() && it.dosage > 0.0 && it.targetAmount.isFinite() && it.targetAmount >= 0.0 }
    fun validLog(item: SupplementItem, log: SupplementLog): Boolean = log.date == log.date.trim() && log.supplementId == item.id && log.takenAt > 0L && log.dose.isFinite() && log.dose > 0.0
    fun checkIn(item: SupplementItem, date: String, takenAt: Long): SupplementLog? {
        if (!validItem(item) || !validDate(date) || takenAt <= 0L) return null
        return SupplementLog(date, item.id, takenAt, if (item.components.isEmpty()) item.dosage else 1.0)
    }
    fun summarize(date: String, items: List<SupplementItem>, logs: List<SupplementLog>): SupplementDaySummary {
        val dayLogs = logs.filter { it.date == date }; val knownIds = items.map { it.id }.toSet()
        val rows = items.distinctBy { it.id }.map { item ->
            val mine = dayLogs.filter { it.supplementId == item.id }
            when {
                !validItem(item) -> SupplementDayRow(item, SupplementCheckState.UNKNOWN, null, 0)
                mine.isEmpty() -> SupplementDayRow(item, SupplementCheckState.NOT_TAKEN, null, 0)
                mine.any { !validLog(item, it) } -> SupplementDayRow(item, SupplementCheckState.UNKNOWN, null, 0)
                else -> {
                    val multi = item.components.isNotEmpty()
                    val totals = componentsOf(item).map { c ->
                        val exact = if (multi) BigDecimal.valueOf(c.dosage).multiply(BigDecimal.valueOf(mine.size.toLong())) else mine.fold(BigDecimal.ZERO) { acc, l -> acc.add(BigDecimal.valueOf(l.dose)) }
                        val total = exact.toDouble()
                        val state = when { c.targetAmount == 0.0 -> SupplementCheckState.TAKEN_NO_TARGET; total < c.targetAmount -> SupplementCheckState.BELOW; else -> SupplementCheckState.ACHIEVED }
                        SupplementComponentTotal(c, total, state)
                    }
                    val overflow = totals.any { !it.total.isFinite() }
                    val state = when { overflow -> SupplementCheckState.UNKNOWN; totals.all { it.state == SupplementCheckState.TAKEN_NO_TARGET } -> SupplementCheckState.TAKEN_NO_TARGET; totals.any { it.state == SupplementCheckState.BELOW } -> SupplementCheckState.BELOW; else -> SupplementCheckState.ACHIEVED }
                    SupplementDayRow(item, state, if (multi || overflow) null else totals.first().total, mine.size, totals)
                }
            }
        }
        return SupplementDaySummary(date, rows, dayLogs.count { it.supplementId !in knownIds })
    }
    fun dailySummary(date: String, items: List<SupplementItem>, logs: List<SupplementLog>): String {
        if (!validDate(date)) return "日期无效：无法汇总补剂打卡"
        val s = summarize(date, items, logs)
        if (s.rows.isEmpty()) return "还没有登记补剂：今天没有可打卡项目"
        val parts = mutableListOf<String>()
        fun add(state: SupplementCheckState, label: String) { val n = s.count(state); if (n > 0) parts.add(label + " " + n) }
        add(SupplementCheckState.ACHIEVED, "达到自设目标"); add(SupplementCheckState.BELOW, "已打卡未到目标"); add(SupplementCheckState.TAKEN_NO_TARGET, "已打卡未设目标"); add(SupplementCheckState.NOT_TAKEN, "未打卡"); add(SupplementCheckState.UNKNOWN, "数据异常")
        if (s.unlinkedLogCount > 0) parts.add("已删除补剂的旧打卡 " + s.unlinkedLogCount)
        return parts.joinToString(" · ")
    }
}
