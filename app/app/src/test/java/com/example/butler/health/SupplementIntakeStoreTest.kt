package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class) @Config(sdk = [35])
class SupplementIntakeStoreTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val fs = ""
    private val day = "2026-12-31"
    private val mg = SupplementItem("mg", "甘氨酸镁", 200.0, "mg", 400.0, 1L)
    private val c = SupplementItem("vc", "维生素C", 100.0, "mg", 0.0, 2L)
    @Before fun reset() { prefs.edit().clear().commit(); assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, mg)); assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, c)) }

    @Test fun checkedInFromLibraryOwnDoseSameDaySingleRowOtherDaySeparate() {
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 1000L))
        assertEquals(listOf(SupplementLog(day, "mg", 1000L, 200.0)), HealthStore.supplementLogs(ctx))
        // 同日再点原位更新确认时间，不叠第二条/不双计。
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 2000L))
        assertEquals(listOf(SupplementLog(day, "mg", 2000L, 200.0)), HealthStore.supplementLogs(ctx))
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "vc", day, 3000L))
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", "2027-01-01", 4000L))
        assertEquals(3, HealthStore.supplementLogs(ctx).size)
        assertEquals(setOf("mg", "vc"), HealthStore.takenSupplementIds(ctx, day))
        assertFalse(ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).contains(HealthStore.KEY_SUPPLEMENT_LOGS))
    }

    @Test fun invalidUnknownOrBadDateNeverWritesAndRemoveOnlyTarget() {
        for ((id, d, t) in listOf(Triple("ghost", day, 1L), Triple("mg", "2026-13-1", 1L), Triple("mg", day + " ", 1L), Triple("mg", day, 0L), Triple("", day, 1L))) {
            assertEquals(HealthWriteResult.FAILED, HealthStore.logSupplementTaken(ctx, id, d, t))
        }
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 1000L))
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "vc", day, 1000L))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeSupplementTaken(ctx, day, "ghost"))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeSupplementTaken(ctx, "bad", "mg"))
        assertEquals(HealthWriteResult.OK, HealthStore.removeSupplementTaken(ctx, day, "mg"))
        assertEquals(listOf("vc"), HealthStore.supplementLogs(ctx).map { it.supplementId })
        assertEquals(2, HealthStore.supplementLibrary(ctx).size) // 撤销打卡不删补剂资料
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 5000L))
        assertEquals(200.0, HealthStore.supplementLogs(ctx).first { it.supplementId == "mg" }.dose, 0.0)
    }

    @Test fun itemWithBadDoseCannotCreateLogAndAmbiguousExistingRowsReject() {
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, mg.copy(dosage = -1.0, updatedAt = 10L)))
        assertEquals(HealthWriteResult.FAILED, HealthStore.logSupplementTaken(ctx, "mg", day, 1000L))
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
        val raw = listOf(listOf(day, "mg", "1", "200"), listOf(day, "mg", "2", "200")).joinToString("") { it.joinToString(fs) }
        prefs.edit().putString(HealthStore.KEY_SUPPLEMENT_LOGS, raw).commit()
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeSupplementTaken(ctx, day, "mg"))
        assertEquals(2, HealthStore.supplementLogs(ctx).size)
    }

    @Test fun commitFailureRollsBackLogAndUndoWithoutLeakAndCapacityNeverEvicts() {
        assertEquals(HealthWriteResult.FAILED, HealthStore.logSupplementTaken(FailingWriteContext(ctx), "mg", day, 1000L))
        assertTrue(HealthStore.supplementLogs(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 1000L))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeSupplementTaken(FailingWriteContext(ctx), day, "mg"))
        assertEquals(listOf("mg"), HealthStore.supplementLogs(ctx).map { it.supplementId })
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "vc", day, 2000L))
        assertEquals(listOf("mg", "vc"), HealthStore.supplementLogs(ctx).map { it.supplementId })
        val fill = (0 until 1998).map { i -> listOf("2025-01-01", "old$i", "1", "1") }
        prefs.edit().putString(HealthStore.KEY_SUPPLEMENT_LOGS, (listOf(listOf(day, "mg", "1000", "200.0"), listOf(day, "vc", "1000", "100.0")) + fill).joinToString("") { it.joinToString(fs) }).commit()
        val before = HealthStore.supplementLogs(ctx).size
        assertEquals(2000, before)
        assertEquals(HealthWriteResult.LIMIT_REACHED, HealthStore.logSupplementTaken(ctx, "mg", "2027-01-01", 3000L))
        assertEquals(HealthWriteResult.OK, HealthStore.logSupplementTaken(ctx, "mg", day, 9000L)) // 满额编辑既有不增行仍允许
        assertEquals(2000, HealthStore.supplementLogs(ctx).size)
        assertEquals(9000L, HealthStore.supplementLogs(ctx).first { it.date == day && it.supplementId == "mg" }.takenAt)
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences = FailingPrefs(realBase.getSharedPreferences(name, mode))
    }
    private class FailingPrefs(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key, value); return this }
                override fun commit(): Boolean { real.commit(); return false }
            }
        }
    }
}
