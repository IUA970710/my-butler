package com.example.butler.ui

import com.example.butler.data.LocalTask
import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Calendar

/** A181：本机提醒按「越临近触发越靠上」排序（用户 2026-12-10 截图纠正）。 */
class TaskDueSortTest {
    private fun monthly(name: String, time: String, day: Int) = LocalTask(
        id = name, name = name, time = time,
        repeatRule = "monthly_day", monthDay = day
    )

    private fun fixedNow(): Calendar = Calendar.getInstance().apply {
        set(Calendar.YEAR, 2026); set(Calendar.MONTH, Calendar.DECEMBER); set(Calendar.DAY_OF_MONTH, 10)
        set(Calendar.HOUR_OF_DAY, 12); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0)
    }

    @Test
    fun upcomingSortedByNearestOccurrence_notByClockTime() {
        // 固定 2026-12-10：每月1号→还有22天，11号→1天，20号→10天，28号→18天。
        // 原逻辑 thenBy time 会按触发时刻排，与剩余天数无关；A181 后必须按剩余天数升序。
        // 刻意让时刻与天数倒挂（22天的放最早时刻 08:00，1天的放最晚 21:00），
        // 只要排序正确即可证明不再按 time 排。
        val tasks = listOf(
            monthly("22天后_08点", "08:00", 1),
            monthly("18天后_20点", "20:00", 28),
            monthly("1天后_21点", "21:00", 11),
            monthly("10天后_07点", "07:00", 20)
        )
        val (_, upcoming) = groupTasksByDue(tasks, fixedNow())
        assertEquals(listOf("1天后_21点", "10天后_07点", "18天后_20点", "22天后_08点"), upcoming.map { it.name })
    }

    @Test
    fun pinnedTaskStillFirst_withinNearestOrdering() {
        val tasks = listOf(
            monthly("10天后", "07:00", 20),
            monthly("22天后_置顶", "08:00", 1).copy(pinned = true)
        )
        val (_, upcoming) = groupTasksByDue(tasks, fixedNow())
        assertEquals(listOf("22天后_置顶", "10天后"), upcoming.map { it.name })
    }

    @Test
    fun sortOrderMatchesDisplayedDaysUntilText() {
        // 排序键与卡片显示的"还有N天"必须同源：逐条取 daysUntilText 解析天数，
        // 断言排序后天数单调不减（今天=0）。
        val tasks = listOf(
            monthly("房租", "14:00", 1), monthly("医保", "20:00", 28),
            monthly("生日", "09:00", 11), monthly("体检", "09:30", 20)
        )
        val now = fixedNow()
        val (_, upcoming) = groupTasksByDue(tasks, now)
        val days = upcoming.map { t ->
            daysUntilText(t, now).removePrefix("还有").removeSuffix("天").toIntOrNull() ?: 0
        }
        assertEquals(days, days.sorted())
        assertEquals(listOf(1, 10, 18, 22), days)
    }
}
