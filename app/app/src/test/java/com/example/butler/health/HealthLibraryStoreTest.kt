package com.example.butler.health

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.net.URLEncoder

/** A375 P1-B：UI 使用的可检测保存/删除结果，容量和落盘失败不得假报成功或悄悄挤掉旧条目。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HealthLibraryStoreTest {

    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)

    @Before
    fun reset() {
        prefs.edit().clear().commit()
    }

    @Test
    fun checkedFoodCrudReturnsOkAndPersistsWithoutTouchingAutobookPreferences() {
        val f1 = FoodItem("f1", "全麦面包", NutritionFacts(15.0, 4.0, 1.5, 88.0), 100L)
        val f2 = FoodItem("f2", "鸡胸肉", NutritionFacts(0.0, 23.0, 1.5, 110.0), 200L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, f1))
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, f2))
        assertEquals(setOf(f1, f2), HealthStore.foodLibrary(ctx).toSet())

        val edited = f2.copy(name = "鸡胸肉（100 g）", facts = NutritionFacts(0.0, 23.5, 1.2, 112.0), updatedAt = 300L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, edited))
        assertEquals(2, HealthStore.foodLibrary(ctx).size)
        assertEquals(edited, HealthStore.foodLibrary(ctx).single { it.id == "f2" })
        assertEquals(f1, HealthStore.foodLibrary(ctx).single { it.id == "f1" })

        // 旧门面仍可用，和新门面写的是同一个库。
        assertEquals(f1, HealthStore.foodLibrary(ctx).first { it.id == "f1" })
        assertEquals(HealthWriteResult.OK, HealthStore.removeFood(ctx, "f2"))
        assertEquals(listOf(f1), HealthStore.foodLibrary(ctx))
        assertFalse(ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).contains(HealthStore.KEY_FOOD_LIBRARY))
    }

    @Test
    fun checkedSupplementCrudPreservesOptionalTargetAsZeroAndUniqueIds() {
        val s1 = SupplementItem("s1", "甘氨酸镁", 200.0, "mg", 0.0, 10L)
        val s2 = SupplementItem("s2", "维生素 C", 100.0, "mg", 100.0, 20L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, s1))
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, s2))
        assertEquals(setOf(s1, s2), HealthStore.supplementLibrary(ctx).toSet())
        assertEquals(0.0, HealthStore.supplementLibrary(ctx).single { it.id == "s1" }.targetAmount, 0.0)
        val edited = s1.copy(name = "甘氨酸镁（晚餐）", targetAmount = 200.0, updatedAt = 30L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, edited))
        assertEquals(2, HealthStore.supplementLibrary(ctx).size)
        assertEquals(edited, HealthStore.supplementLibrary(ctx).single { it.id == "s1" })
        assertEquals(100.0, HealthStore.supplementLibrary(ctx).single { it.id == "s2" }.targetAmount, 0.0)
        assertEquals(HealthWriteResult.OK, HealthStore.removeSupplement(ctx, "s2"))
        assertEquals(listOf(edited), HealthStore.supplementLibrary(ctx))
        assertFalse(ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).contains(HealthStore.KEY_SUPPLEMENT_LIBRARY))
    }

    @Test
    fun checkedTargetsRoundTripAllEightBoundsAndEnabledFlag() {
        val targets = DailyTargets(1800.0, 2200.0, 180.0, 260.0, 100.0, 140.0, 50.0, 80.0, true)
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx, targets))
        assertEquals(targets, HealthStore.dailyTargets(ctx))
        val disabledDraft = targets.copy(enabled = false)
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx, disabledDraft))
        assertEquals(disabledDraft, HealthStore.dailyTargets(ctx))
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx, DailyTargets()))
        assertEquals(DailyTargets(), HealthStore.dailyTargets(ctx))
        assertEquals(targets, DailyTargets(1800.0, 2200.0, 180.0, 260.0, 100.0, 140.0, 50.0, 80.0, true))
    }

    private fun rawRows(rows: List<List<String>>): String {
        val rs = "\u0001"
        val fs = "\u0002"
        return rows.joinToString(rs) { row -> row.joinToString(fs) { URLEncoder.encode(it, "UTF-8") } }
    }

    @Test
    fun atCapacityNewFoodIsRejectedWithoutEvictingOldestButEditingExistingStillWorks() {
        val raw = rawRows((0 until 2000).map { i ->
            val n = i.toString().padStart(4, '0')
            listOf("f-$n", "旧食物$n", "1.0", "2.0", "3.0", "4.0", "10")
        })
        assertTrue(prefs.edit().putString(HealthStore.KEY_FOOD_LIBRARY, raw).commit())
        val incoming = FoodItem("new", "新增", NutritionFacts(0.0, 0.0, 0.0, 1.0), 99L)
        assertEquals(HealthWriteResult.LIMIT_REACHED, HealthStore.saveFood(ctx, incoming))
        val before = HealthStore.foodLibrary(ctx)
        assertEquals(2000, before.size)
        assertEquals("f-0000", before.first().id)
        assertFalse(before.any { it.id == "new" })

        val edit = before.first().copy(name = "已编辑", updatedAt = 123L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, edit))
        val after = HealthStore.foodLibrary(ctx)
        assertEquals(2000, after.size)
        assertEquals("已编辑", after.single { it.id == "f-0000" }.name)
        assertTrue(after.any { it.id == "f-1999" })
    }

    @Test
    fun atCapacityNewSupplementIsRejectedWithoutEvictingOldest() {
        val raw = rawRows((0 until 2000).map { i ->
            val n = i.toString().padStart(4, '0')
            listOf("s-$n", "旧补剂$n", "1.0", "粒", "0.0", "10")
        })
        assertTrue(prefs.edit().putString(HealthStore.KEY_SUPPLEMENT_LIBRARY, raw).commit())
        val incoming = SupplementItem("new", "新增", 1.0, "粒", 0.0, 99L)
        assertEquals(HealthWriteResult.LIMIT_REACHED, HealthStore.saveSupplement(ctx, incoming))
        val before = HealthStore.supplementLibrary(ctx)
        assertEquals(2000, before.size)
        assertEquals("s-0000", before.first().id)
        assertFalse(before.any { it.id == "new" })
    }

    @Test
    fun commitFailureReturnsFailedAndLeavesAllPreviouslyStoredDataIntact() {
        val oldFood = FoodItem("f-old", "旧食物", NutritionFacts(1.0, 2.0, 3.0, 4.0), 1L)
        val oldSupp = SupplementItem("s-old", "旧补剂", 1.0, "粒", 0.0, 1L)
        val oldTargets = DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, enabled = true)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, oldFood))
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, oldSupp))
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx, oldTargets))

        val failing = FailingWriteContext(ctx)
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveFood(failing, FoodItem("f-new", "新食物", NutritionFacts(kcal = 10.0))))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeFood(failing, "f-old"))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveSupplement(failing, SupplementItem("s-new", "新补剂", 2.0, "粒")))
        assertEquals(HealthWriteResult.FAILED, HealthStore.removeSupplement(failing, "s-old"))
        assertEquals(HealthWriteResult.FAILED, HealthStore.saveNutritionTargets(failing, DailyTargets(proteinMin = 100.0)))
        assertEquals(listOf(oldFood), HealthStore.foodLibrary(ctx))
        assertEquals(listOf(oldSupp), HealthStore.supplementLibrary(ctx))
        assertEquals(oldTargets, HealthStore.dailyTargets(ctx))

        // 回滚值必须留在内存：之后别的成功写入不能把刚才失败的新值/删除顺带落盘。
        val after = FoodItem("f-after", "失败后正常新增", NutritionFacts(kcal = 20.0), 2L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, after))
        assertEquals(listOf(oldFood, after), HealthStore.foodLibrary(ctx))
        assertEquals(listOf(oldSupp), HealthStore.supplementLibrary(ctx))
        assertEquals(oldTargets, HealthStore.dailyTargets(ctx))
    }

    @Test
    fun editingExistingItemsKeepsTheirListPosition() {
        val foodA = FoodItem("fa", "甲", NutritionFacts(kcal = 10.0), 1L)
        val foodB = FoodItem("fb", "乙", NutritionFacts(kcal = 20.0), 2L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, foodA))
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, foodB))
        val foodEdited = foodA.copy(name = "甲改", updatedAt = 3L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveFood(ctx, foodEdited))
        assertEquals(listOf("fa", "fb"), HealthStore.foodLibrary(ctx).map { it.id })
        assertEquals(foodEdited, HealthStore.foodLibrary(ctx).first())

        val suppA = SupplementItem("sa", "甲补剂", 1.0, "粒", 0.0, 1L)
        val suppB = SupplementItem("sb", "乙补剂", 2.0, "片", 10.0, 2L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, suppA))
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, suppB))
        val suppEdited = suppA.copy(dosage = 3.0, updatedAt = 4L)
        assertEquals(HealthWriteResult.OK, HealthStore.saveSupplement(ctx, suppEdited))
        assertEquals(listOf("sa", "sb"), HealthStore.supplementLibrary(ctx).map { it.id })
        assertEquals(suppEdited, HealthStore.supplementLibrary(ctx).first())
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase: Context = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences =
            FailingWritePreferences(realBase.getSharedPreferences(name, mode))
    }

    /** commit 先真实更新内存（及测试存储），但仍返回 false，刻意模拟真实 AOSP 写盘失败后不自回滚的行为。 */
    private class FailingWritePreferences(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor {
                    real.putString(key, value)
                    return this
                }
                override fun commit(): Boolean {
                    // 真实 AOSP：commitToMemory 先改 mMap，磁盘失败只返回 false，并不自行回滚内存。
                    real.commit()
                    return false
                }
            }
        }
    }
}
