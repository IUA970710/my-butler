package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

class HealthMetabolismRulesTest {
    private fun bmr(
        weight: Double?,
        height: Double?,
        age: Int?,
        sex: BiologicalSex = BiologicalSex.MALE,
        bodyFat: Double? = null
    ) = HealthMetabolismRules.BmrInput(weight, height, age, sex, bodyFat)

    @Test fun usableBodyFatUsesKatchMcArdleAndIgnoresSex() {
        val r = HealthMetabolismRules.basalMetabolicRate(bmr(80.0, 175.0, 30, BiologicalSex.UNKNOWN, 20.0))
        assertEquals(HealthMetabolismRules.BmrStatus.KNOWN, r.status)
        assertTrue(r.formula.contains("Katch"))
        // 370 + 21.6 * (80.0 * (1 - 20.0/100)) = 370 + 1382.4 = 1752.4
        assertEquals(1752.4, r.kcal!!, 0.05)
        // 体脂率闭区间边界仍然可用
        assertTrue(HealthMetabolismRules.basalMetabolicRate(bmr(80.0, 175.0, 30, BiologicalSex.UNKNOWN, 3.0)).formula.contains("Katch"))
        assertTrue(HealthMetabolismRules.basalMetabolicRate(bmr(80.0, 175.0, 30, BiologicalSex.UNKNOWN, 60.0)).formula.contains("Katch"))
        // 没有体脂率时不用 Katch
        assertTrue(HealthMetabolismRules.basalMetabolicRate(bmr(80.0, 175.0, 30, BiologicalSex.MALE, null)).formula.contains("Mifflin"))
    }

    @Test fun mifflinStJeorMatchesHandCalculatedFormulaForMaleAndFemale() {
        val male = HealthMetabolismRules.basalMetabolicRate(bmr(65.0, 175.0, 30, BiologicalSex.MALE))
        assertEquals(HealthMetabolismRules.BmrStatus.KNOWN, male.status)
        assertTrue(male.formula.contains("Mifflin"))
        // 10*65 + 6.25*175 - 5*30 + 5 = 1598.75 -> 1598.8
        assertEquals(1598.8, male.kcal!!, 0.05)
        val female = HealthMetabolismRules.basalMetabolicRate(bmr(55.0, 165.0, 28, BiologicalSex.FEMALE))
        assertEquals(HealthMetabolismRules.BmrStatus.KNOWN, female.status)
        // 10*55 + 6.25*165 - 5*28 - 161 = 1280.25 -> 1280.3
        assertEquals(1280.3, female.kcal!!, 0.05)
    }

    @Test fun missingSexAndBodyFatKeepsUnknownNotZero() {
        val r = HealthMetabolismRules.basalMetabolicRate(bmr(65.0, 175.0, 30, BiologicalSex.UNKNOWN, null))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, r.status)
        assertNull(r.kcal)
        assertTrue(r.reason.contains("未知"))
        assertTrue(r.reason.contains("性别"))
        // 全空输入也不得凭空补一个默认体重
        val empty = HealthMetabolismRules.basalMetabolicRate(bmr(null, null, null, BiologicalSex.UNKNOWN, null))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, empty.status)
        assertNull(empty.kcal)
    }

    @Test fun missingWeightHeightOrAgeKeepsUnknownWithoutValue() {
        val noWeight = HealthMetabolismRules.basalMetabolicRate(bmr(null, 175.0, 30, BiologicalSex.MALE, null))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, noWeight.status)
        assertNull(noWeight.kcal)
        val noHeight = HealthMetabolismRules.basalMetabolicRate(bmr(65.0, null, 30, BiologicalSex.MALE, null))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, noHeight.status)
        assertNull(noHeight.kcal)
        val noAge = HealthMetabolismRules.basalMetabolicRate(bmr(65.0, 175.0, null, BiologicalSex.MALE, null))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, noAge.status)
        assertNull(noAge.kcal)
        // 有体脂率但缺体重时同样保持未知
        val fatNoWeight = HealthMetabolismRules.basalMetabolicRate(bmr(null, 175.0, 30, BiologicalSex.MALE, 20.0))
        assertEquals(HealthMetabolismRules.BmrStatus.INSUFFICIENT_DATA, fatNoWeight.status)
        assertNull(fatNoWeight.kcal)
    }

    @Test fun illegalInputYieldsInvalidInputWithoutValue() {
        val bad = listOf(
            bmr(Double.NaN, 175.0, 30, BiologicalSex.MALE, null),
            bmr(Double.POSITIVE_INFINITY, 175.0, 30, BiologicalSex.MALE, null),
            bmr(Double.NEGATIVE_INFINITY, 175.0, 30, BiologicalSex.MALE, null),
            bmr(0.0, 175.0, 30, BiologicalSex.MALE, null),
            bmr(999.0, 175.0, 30, BiologicalSex.MALE, null),
            bmr(65.0, 50.0, 30, BiologicalSex.MALE, null),
            bmr(65.0, 175.0, 0, BiologicalSex.MALE, null),
            bmr(65.0, 175.0, 999, BiologicalSex.MALE, null),
            bmr(65.0, 175.0, 30, BiologicalSex.MALE, Double.NaN)
        ).map { HealthMetabolismRules.basalMetabolicRate(it) }
        for (r in bad) {
            assertEquals(HealthMetabolismRules.BmrStatus.INVALID_INPUT, r.status)
            assertNull(r.kcal)
            assertTrue(r.reason.contains("未知"))
        }
    }

    @Test fun tdeeScalesByActivityFactorAndUnknownBmrStaysNull() {
        assertNull(HealthMetabolismRules.tdeeKcal(null, ActivityLevel.SEDENTARY))
        assertNull(HealthMetabolismRules.tdeeKcal(Double.NaN, ActivityLevel.SEDENTARY))
        assertNull(HealthMetabolismRules.tdeeKcal(0.0, ActivityLevel.SEDENTARY))
        assertNull(HealthMetabolismRules.tdeeKcal(-100.0, ActivityLevel.SEDENTARY))
        assertEquals(1.2, ActivityLevel.SEDENTARY.factor, 0.0)
        assertEquals(1.375, ActivityLevel.LIGHT.factor, 0.0)
        assertEquals(1.55, ActivityLevel.MODERATE.factor, 0.0)
        assertEquals(1.725, ActivityLevel.ACTIVE.factor, 0.0)
        // 1598.8 * 1.2 = 1918.56 -> 1918.6
        assertEquals(1918.6, HealthMetabolismRules.tdeeKcal(1598.8, ActivityLevel.SEDENTARY)!!, 0.05)
        // 1598.8 * 1.725 = 2757.93 -> 2757.9
        assertEquals(2757.9, HealthMetabolismRules.tdeeKcal(1598.8, ActivityLevel.ACTIVE)!!, 0.05)
    }

    @Test fun dailyBalanceNeedsBothIntakeAndBmrAndComputesIntakeMinusTdee() {
        val noIntake = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(null, 1598.8, ActivityLevel.SEDENTARY, null)
        )
        assertEquals(HealthMetabolismRules.BalanceStatus.INSUFFICIENT_DATA, noIntake.status)
        assertNull(noIntake.netKcal)
        val noBmr = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(2000.0, null, ActivityLevel.SEDENTARY, null)
        )
        assertEquals(HealthMetabolismRules.BalanceStatus.INSUFFICIENT_DATA, noBmr.status)
        assertNull(noBmr.netKcal)
        val full = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(2000.0, 1598.8, ActivityLevel.SEDENTARY, null)
        )
        assertEquals(HealthMetabolismRules.BalanceStatus.KNOWN, full.status)
        assertEquals(1918.6, full.tdeeKcal!!, 0.05)
        // 2000.0 - 1918.6 = 81.4
        assertEquals(81.4, full.netKcal!!, 0.05)
        // 摄入低于消耗时差额为负
        val deficit = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(1500.0, 1598.8, ActivityLevel.SEDENTARY, null)
        )
        assertEquals(-418.6, deficit.netKcal!!, 0.05)
    }

    @Test fun recordedActivityKcalIsNotAddedIntoNetBalance() {
        val withActivity = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(2000.0, 1598.8, ActivityLevel.SEDENTARY, 999.0)
        )
        val withoutActivity = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(2000.0, 1598.8, ActivityLevel.SEDENTARY, null)
        )
        assertEquals(withoutActivity.netKcal, withActivity.netKcal)
        assertEquals(withoutActivity.tdeeKcal, withActivity.tdeeKcal)
        assertEquals(81.4, withActivity.netKcal!!, 0.05)
        assertTrue(withActivity.note.contains("不重复叠加"))
        assertTrue(withActivity.note.contains("每日能量卡"))
    }

    @Test fun explanationAndFormulaConstantsDescribeSourcesAndUnknownPolicy() {
        assertTrue(HealthMetabolismRules.EXPLANATION.contains("Mifflin"))
        assertTrue(HealthMetabolismRules.EXPLANATION.contains("Katch"))
        assertTrue(HealthMetabolismRules.EXPLANATION.contains("未知"))
        assertTrue(HealthMetabolismRules.EXPLANATION.contains("活动"))
        assertTrue(HealthMetabolismRules.EXPLANATION.contains("不诊断疾病"))
        assertTrue(HealthMetabolismRules.FORMULA_MIFFLIN.contains("Mifflin"))
        assertTrue(HealthMetabolismRules.FORMULA_MIFFLIN.contains("6.25"))
        assertTrue(HealthMetabolismRules.FORMULA_MIFFLIN.contains("161"))
        assertTrue(HealthMetabolismRules.FORMULA_KATCH.contains("Katch"))
        assertTrue(HealthMetabolismRules.FORMULA_KATCH.contains("370"))
        assertTrue(HealthMetabolismRules.FORMULA_KATCH.contains("21.6"))
        // 净平衡说明是估算口径，且缺数据保持未知
        val note = HealthMetabolismRules.dailyBalance(
            HealthMetabolismRules.BalanceInput(2000.0, 1598.8, ActivityLevel.SEDENTARY, null)
        ).note
        assertTrue(note.contains("估算"))
        assertTrue(note.contains("未知"))
    }
}
