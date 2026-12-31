package com.example.butler.health

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** A375 P1-B：食物/补剂/达标线的原始输入校验与无损保存准备（纯 JVM，不写存储）。 */
class HealthDraftRulesTest {

    private fun food(draft: FoodDraft = FoodDraft("全麦面包", "15", "4", "1.5", "88")): DraftValidation<FoodItem> =
        HealthDraftRules.validateFood(draft, now = 1234L, newId = { "new-food" })

    @Test
    fun foodValidTrimsNameAndProducesFactsWithoutRounding() {
        val result = food(FoodDraft("  全麦面包  ", "15.25", "0", "0.10", "88.5"))
        assertTrue(result.errors.isEmpty())
        assertEquals(FoodItem("new-food", "全麦面包", NutritionFacts(15.25, 0.0, 0.10, 88.5), 1234L), result.value)
    }

    @Test
    fun foodEditingKeepsIdentityWhileUpdatingValues() {
        val old = FoodItem("keep-me", "旧名称", NutritionFacts(1.0, 2.0, 3.0, 4.0), 99L)
        val result = HealthDraftRules.validateFood(FoodDraft("新名称", "0", "0", "0", "1"), old, 555L) {
            error("编辑不得换 id")
        }
        assertEquals("keep-me", result.value!!.id)
        assertEquals("新名称", result.value!!.name)
        assertEquals(555L, result.value!!.updatedAt)
    }

    @Test
    fun foodRejectsEveryBlankOrNonNumericFieldWithoutInventingZero() {
        val blank = food(FoodDraft("", "", "", "", ""))
        assertNull(blank.value)
        assertEquals(
            mapOf("name" to "请填写食物名称", "carb" to "请填写碳水", "protein" to "请填写蛋白质",
                "fat" to "请填写脂肪", "kcal" to "请填写热量"),
            blank.errors
        )
        val bad = food(FoodDraft("   ", "abc", "4..", "--", "NaN"))
        assertNull(bad.value)
        assertEquals(setOf("name", "carb", "protein", "fat", "kcal"), bad.errors.keys)
        assertEquals("碳水请输入数字", bad.errors["carb"])
        assertEquals("热量请输入数字", bad.errors["kcal"])
    }

    @Test
    fun foodRejectsNegativeNonFiniteAndAllZero() {
        val negative = food(FoodDraft("面包", "-0.1", "4", "1", "88"))
        assertNull(negative.value)
        assertEquals("碳水不能为负数", negative.errors["carb"])
        val huge = food(FoodDraft("面包", "1e999", "4", "1", "88"))
        assertNull(huge.value)
        assertEquals("碳水数值过大", huge.errors["carb"])
        val allZero = food(FoodDraft("白水", "0", "0.0", "0", "0"))
        assertNull(allZero.value)
        assertEquals(mapOf("facts" to "四项营养至少一项大于 0"), allZero.errors)
        // 至少一项 >0 即可；合法的 0 g 宏量保留为 0，不因 other fields 为 0 被拒。
        val zeroAllowed = food(FoodDraft("鸡胸肉", "0", "23", "0", "110"))
        assertTrue(zeroAllowed.errors.isEmpty())
        assertEquals(0.0, zeroAllowed.value!!.facts.carbG, 0.0)
    }

    @Test
    fun supplementValidWithAndWithoutDailyTarget() {
        val with = HealthDraftRules.validateSupplement(
            SupplementDraft("  甘氨酸镁 ", "200", " mg ", "200"), now = 77L, newId = { "s-new" }
        )
        assertEquals(SupplementItem("s-new", "甘氨酸镁", 200.0, "mg", 200.0, 77L), with.value)
        for (blank in listOf("", "  ", "0", "0.00")) {
            val without = HealthDraftRules.validateSupplement(
                SupplementDraft("维生素 C", "100", "mg", blank), now = 1L, newId = { "s2" }
            )
            assertTrue("目标输入=$blank 应为可选", without.errors.isEmpty())
            assertEquals(0.0, without.value!!.targetAmount, 0.0)
        }
    }

    @Test
    fun supplementEditingKeepsIdAndRejectsInvalidDoseUnitOrTarget() {
        val old = SupplementItem("sid", "旧补剂", 1.0, "粒", 0.0, 10L)
        val ok = HealthDraftRules.validateSupplement(SupplementDraft("新补剂", "1", "粒", ""), old, 20L) {
            error("编辑不得换 id")
        }
        assertEquals("sid", ok.value!!.id)
        assertEquals(20L, ok.value!!.updatedAt)

        val blank = HealthDraftRules.validateSupplement(SupplementDraft("", "", "", ""))
        assertNull(blank.value)
        assertEquals(setOf("name", "dosage", "unit"), blank.errors.keys)
        val invalid = HealthDraftRules.validateSupplement(
            SupplementDraft("镁", "0", "mg", "-10")
        )
        assertNull(invalid.value)
        assertEquals("单次剂量须大于 0", invalid.errors["dosage"])
        assertEquals("每日目标不能为负数", invalid.errors["targetAmount"])
        val nonNumeric = HealthDraftRules.validateSupplement(
            SupplementDraft("镁", "Infinity", "mg", "not-a-number")
        )
        assertNull(nonNumeric.value)
        assertEquals("单次剂量数值过大", nonNumeric.errors["dosage"])
        assertEquals("每日目标请输入数字", nonNumeric.errors["targetAmount"])
    }

    @Test
    fun targetsBlankOrZeroMeanUnsetAndDefaultShapeIsDisabled() {
        val blank = HealthDraftRules.validateTargets(TargetsDraft())
        assertTrue(blank.errors.isEmpty())
        assertEquals(DailyTargets(), blank.value)
        assertFalse(blank.value!!.enabled)

        val mixed = HealthDraftRules.validateTargets(
            TargetsDraft(kcalMin = "1800", kcalMax = "2200", carbMax = "260", proteinMin = "100", fatMax = "0.0")
        )
        assertTrue(mixed.errors.isEmpty())
        assertEquals(DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, carbMax = 260.0, proteinMin = 100.0), mixed.value)
        assertFalse(mixed.value!!.enabled)
    }

    @Test
    fun targetsEnableOnlyWhenAtLeastOnePositiveBoundAndOneSidedRangeAllowed() {
        val noBound = HealthDraftRules.validateTargets(TargetsDraft(enabled = true))
        assertNull(noBound.value)
        assertEquals("开启达标判断前，至少填写一项大于 0 的目标", noBound.errors["enabled"])
        val allZero = HealthDraftRules.validateTargets(TargetsDraft(kcalMin = "0", kcalMax = "0.0", enabled = true))
        assertNull(allZero.value)
        assertEquals(setOf("enabled"), allZero.errors.keys)

        val onlyLower = HealthDraftRules.validateTargets(TargetsDraft(proteinMin = "100", enabled = true))
        assertTrue(onlyLower.errors.isEmpty())
        assertEquals(DailyTargets(proteinMin = 100.0, enabled = true), onlyLower.value)
        val onlyUpper = HealthDraftRules.validateTargets(TargetsDraft(kcalMax = "2200", enabled = true))
        assertEquals(DailyTargets(kcalMax = 2200.0, enabled = true), onlyUpper.value)
        // 下限=上限是允许的明确区间，不擅自改数。
        val equal = HealthDraftRules.validateTargets(TargetsDraft(carbMin = "200", carbMax = "200", enabled = true))
        assertTrue(equal.errors.isEmpty())
        assertEquals(DailyTargets(carbMin = 200.0, carbMax = 200.0, enabled = true), equal.value)
    }

    @Test
    fun targetsRejectReversedPairsOnTheirOwnRowEvenWhenDisabled() {
        val bad = HealthDraftRules.validateTargets(
            TargetsDraft(
                kcalMin = "2300", kcalMax = "1800", carbMin = "260", carbMax = "180",
                proteinMin = "140", proteinMax = "100", fatMin = "80", fatMax = "50", enabled = false
            )
        )
        assertNull(bad.value)
        assertEquals(mapOf(
            "kcal" to "热量下限不能高于上限", "carb" to "碳水下限不能高于上限",
            "protein" to "蛋白质下限不能高于上限", "fat" to "脂肪下限不能高于上限"
        ), bad.errors)
        // 只填了一侧时，0/空白 = 不设该侧限制，不参与反向比较。
        val upperOnly = HealthDraftRules.validateTargets(TargetsDraft(kcalMin = "", kcalMax = "100"))
        assertTrue(upperOnly.errors.isEmpty())
        assertEquals(DailyTargets(kcalMax = 100.0), upperOnly.value)
    }

    @Test
    fun targetsRejectInvalidAndNonFiniteValuesPerInputWithoutSaving() {
        val invalid = HealthDraftRules.validateTargets(
            TargetsDraft(kcalMin = "abc", kcalMax = "-1", carbMin = "1e999", proteinMax = "--", fatMin = " ")
        )
        assertNull(invalid.value)
        assertEquals("热量下限请输入有效数字", invalid.errors["kcalMin"])
        assertEquals("热量上限不能为负数", invalid.errors["kcalMax"])
        assertEquals("碳水下限数值过大", invalid.errors["carbMin"])
        assertEquals("蛋白质上限请输入有效数字", invalid.errors["proteinMax"])
        assertFalse(invalid.errors.containsKey("fatMin"))
        val enabledInvalid = HealthDraftRules.validateTargets(TargetsDraft(kcalMin = "abc", enabled = true))
        assertNull(enabledInvalid.value)
        assertFalse(enabledInvalid.errors.containsKey("enabled"))
        assertEquals("热量下限请输入有效数字", enabledInvalid.errors["kcalMin"])
    }

    @Test
    fun existingItemsPreloadEditableTextAndTargetsShowUnsetAsBlank() {
        val f = HealthDraftRules.foodDraft(FoodItem("f", "面包", NutritionFacts(15.0, 4.5, 0.0, 88.0)))
        assertEquals(FoodDraft("面包", "15", "4.5", "0", "88"), f)
        val s = HealthDraftRules.supplementDraft(SupplementItem("s", "镁", 200.0, "mg", 0.0))
        assertEquals(SupplementDraft("镁", "200", "mg", ""), s)
        val t = HealthDraftRules.targetsDraft(DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, enabled = true))
        assertEquals(TargetsDraft(kcalMin = "1800", kcalMax = "2200", enabled = true), t)
        // 编辑框往返不改变有效数值精度或启用态。
        val back = HealthDraftRules.validateTargets(t)
        assertEquals(DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, enabled = true), back.value)
        val decimal = HealthDraftRules.foodDraft(FoodItem("f", "半份", NutritionFacts(1.25, 0.0, 0.10, 88.5)))
        assertEquals("1.25", decimal.carb)
        assertEquals("0.1", decimal.fat)
        assertNotNull(HealthDraftRules.validateFood(decimal).value)
    }
}
