package com.example.butler.data

import com.example.butler.data.HabitTracker.HabitDay
import com.example.butler.data.HabitTracker.KEY_DRY
import com.example.butler.data.HabitTracker.KEY_RIDE
import com.example.butler.data.HabitTracker.KEY_VENT
import com.example.butler.data.HabitTracker.LEVEL_HIGH
import com.example.butler.data.HabitTracker.LEVEL_LOW
import com.example.butler.data.HabitTracker.LEVEL_MID
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 执行记录与智能提醒守卫（2026-12-21）。
 *
 * 覆盖用户拍板的全部场景：
 *  - 天气天天不宜却没执行 → 绝不催"次数少"（核心修正）
 *  - 天气给机会却没做 → 才催；连续适宜没做升级高优先级
 *  - 连续骑行过量 → 提醒休息；连续不宜后转好 → 抓紧窗口
 *  - 晾晒超期；统计口径（自然周/月）；90 天滚动；开窗达标线 ≥3 天
 */
class HabitTrackerTest {

    private val today = "2026-12-27"   // 周日；本周 = 12-21(一) ~ 12-27(日)

    private fun day(
        date: String, rOk: Boolean = false, vOk: Boolean = false, dOk: Boolean = false,
        rDone: Boolean = false, vDone: Boolean = false, dDone: Boolean = false
    ) = HabitDay(date, rOk, vOk, dOk, rDone, vDone, dDone)

    /** 本周（周一 12-21 至周日 12-27）连续 7 天。 */
    private fun week() = (21..27).map { "2026-12-$it" }

    // ---------- 核心：天气没给机会，不催次数 ----------
    @Test
    fun weatherNeverSuitable_noNagForLowCount() {
        val days = week().map { day(it, rOk = false, vOk = false, dOk = false) }
        val rideReminders = HabitTracker.reminders(days, today).filter { it.key == KEY_RIDE }
        assertTrue("天气不宜时不应催骑行次数", rideReminders.none { "适宜窗口" in it.text })
        assertEquals(listOf(LEVEL_LOW), rideReminders.map { it.level })
        assertTrue(rideReminders[0].text.contains("抓紧安排"))
    }

    @Test
    fun weatherNeverSuitable_ventAndDryAlsoNoNag() {
        val days = week().map { day(it) }
        val rem = HabitTracker.reminders(days, today)
        assertTrue(rem.none { "适宜窗口" in it.text && "建议 ≥" in it.text })
        assertTrue(rem.filter { it.key == KEY_VENT }.all { it.level == LEVEL_LOW })
        assertTrue(rem.filter { it.key == KEY_DRY }.all { it.level == LEVEL_LOW })
    }

    // ---------- 天气给机会却没做：才催 ----------
    @Test
    fun weatherGaveChance_butNoRide_nags() {
        val days = week().map { d -> day(d, rOk = true, vOk = true) }
        val rem = HabitTracker.reminders(days, today).first { it.key == KEY_RIDE }
        assertEquals(LEVEL_HIGH, rem.level)   // 连续适宜没做≥3 → 高
        assertTrue(rem.text.contains("本周骑行 0 次"))
        assertTrue(rem.text.contains("建议 ≥3 次/周"))
    }

    @Test
    fun skipStreakBelowThree_isMidNotHigh() {
        // 今天做了，打断连续没做的 streak → 降为中优先级。
        val ds = week().mapIndexed { i, d -> day(d, rOk = true, vOk = true, rDone = i == 6) }
        val rem = HabitTracker.reminders(ds, today).first { it.key == KEY_RIDE }
        assertEquals(LEVEL_MID, rem.level)
    }

    // ---------- 开窗达标线：每周 ≥3 天 ----------
    @Test
    fun ventThreshold_isThreeDaysPerWeek() {
        assertEquals(3, HabitTracker.Rules.VENT_MIN)
        val okDays = setOf("2026-12-22", "2026-12-24", "2026-12-26")
        // 3 天适宜全做 → 不催。
        val days = week().map { d -> day(d, vOk = d in okDays, vDone = d in okDays) }
        assertTrue(HabitTracker.reminders(days, today).filter { it.key == KEY_VENT }
            .none { "适宜窗口" in it.text })
        // 3 天适宜只做 2 天 → 催，文案写 ≥3。
        val days2 = week().map { d -> day(d, vOk = d in okDays, vDone = d in okDays - "2026-12-26") }
        val rem2 = HabitTracker.reminders(days2, today).first { it.key == KEY_VENT }
        assertTrue(rem2.text.contains("≥3 次/周"))
    }

    // ---------- 过量骑行 → 休息 ----------
    @Test
    fun tooMuchRide_nagsRest() {
        val days = week().map { d -> day(d, rOk = true, rDone = true) }
        val rem = HabitTracker.reminders(days, today).first { it.key == KEY_RIDE }
        assertEquals(LEVEL_HIGH, rem.level)
        assertTrue(rem.text.contains("休息"))
    }

    @Test
    fun consecutiveRideThreeDays_nagsRestEvenBelowWeeklyMax() {
        val done = setOf("2026-12-25", "2026-12-26", "2026-12-27")
        val days = week().map { d -> day(d, rOk = true, rDone = d in done) }
        val rem = HabitTracker.reminders(days, today).first { it.key == KEY_RIDE }
        assertTrue(rem.text.contains("休息"))
    }

    // ---------- 连续不宜后转好 → 抓紧窗口 ----------
    @Test
    fun turnGoodAfterBadStreak_urgesSeizeWindow() {
        val days = week().mapIndexed { i, d -> day(d, rOk = i == 6) }
        val rem = HabitTracker.reminders(days, today).first { it.key == KEY_RIDE }
        assertEquals(LEVEL_LOW, rem.level)
        assertTrue(rem.text.contains("今天转好"))
        assertTrue(rem.text.contains("抓紧安排"))
    }

    // ---------- 晾晒超期 ----------
    @Test
    fun dryStale_nagsHigh() {
        // 上次晒 12-16（距今 11 天），本周有日照窗口，今天没晒 → 高优先级。
        val days = (16..27).map { d -> day("2026-12-$d", dOk = true, dDone = d == 16) }
        val rem = HabitTracker.reminders(days, today).first { it.key == KEY_DRY }
        assertEquals(LEVEL_HIGH, rem.level)
        assertTrue(rem.text.contains("天没晒被褥"))
    }

    // ---------- 统计口径 ----------
    @Test
    fun weekIsNaturalWeek_startingMonday() {
        assertEquals("2026-12-21", HabitTracker.weekStart("2026-12-27"))  // 周日 → 本周一
        assertEquals("2026-12-21", HabitTracker.weekStart("2026-12-21"))  // 周一本身
        assertEquals("2026-12-21", HabitTracker.weekStart("2026-12-24"))  // 周四
    }

    @Test
    fun weekAndMonthDoneCount_correct() {
        val days = listOf(
            day("2026-12-01", rDone = true),   // 本月但非本周
            day("2026-12-21", rDone = true),
            day("2026-12-25", rDone = true),
            day("2026-12-27", rDone = false)
        )
        assertEquals(2, HabitTracker.weekDone(days, today, KEY_RIDE))
        assertEquals(3, HabitTracker.monthDone(days, today, KEY_RIDE))
    }

    @Test
    fun futureDaysExcluded_fromStats() {
        val days = listOf(day("2026-12-28", rDone = true))
        assertEquals(0, HabitTracker.weekDone(days, today, KEY_RIDE))
    }

    // ---------- 90 天滚动 ----------
    @Test
    fun prune_keepsOnlyRecent90Days() {
        // 2026-12-27 往前 89 天 = cutoff；边界内保留，边界外与未来淘汰。
        val cut = java.util.Calendar.getInstance().apply {
            set(2026, 11, 27, 0, 0, 0); set(java.util.Calendar.MILLISECOND, 0)
            add(java.util.Calendar.DAY_OF_MONTH, -89)
        }.let { "%04d-%02d-%02d".format(it.get(java.util.Calendar.YEAR), it.get(java.util.Calendar.MONTH)+1, it.get(java.util.Calendar.DAY_OF_MONTH)) }
        val before = java.util.Calendar.getInstance().apply {
            set(2026, 11, 27, 0, 0, 0); set(java.util.Calendar.MILLISECOND, 0)
            add(java.util.Calendar.DAY_OF_MONTH, -90)
        }.let { "%04d-%02d-%02d".format(it.get(java.util.Calendar.YEAR), it.get(java.util.Calendar.MONTH)+1, it.get(java.util.Calendar.DAY_OF_MONTH)) }
        val kept = HabitTracker.prune(
            listOf(day(before), day(cut), day(today), day("2026-12-28")), today, 90
        )
        assertEquals(listOf(cut, today), kept.map { it.date })
    }

    // ---------- 编解码 / 故障注入 ----------
    @Test
    fun encodeDecode_roundTrip() {
        val d = day(today, rOk = true, dOk = true, vDone = true)
        val parsed = HabitDay.parse(d.encode())!!
        assertEquals(d, parsed)
        assertTrue(parsed.rideOk)
        assertTrue(parsed.ventDone)
        assertFalse(parsed.ventOk)
    }

    @Test
    fun parseMalformed_returnsNull_faultInjection() {
        assertTrue(HabitDay.parse("bad") == null)
        assertTrue(HabitDay.parse("2026-12-21|1|") == null)
        assertTrue(HabitDay.parse("") == null)
    }

    @Test
    fun remindersWithEmptyHistory_allHealthy() {
        val rem = HabitTracker.reminders(emptyList(), today)
        assertEquals(1, rem.size)
        assertEquals(LEVEL_LOW, rem[0].level)
    }

    @Test
    fun rules_rideWindowAndWeekMin() {
        assertEquals(3, HabitTracker.Rules.windowMin(KEY_RIDE))
        assertEquals(3, HabitTracker.Rules.weekMin(KEY_RIDE))
        assertEquals(5, HabitTracker.Rules.RIDE_MAX)
        assertEquals(1, HabitTracker.Rules.windowMin(KEY_DRY))
    }
}
