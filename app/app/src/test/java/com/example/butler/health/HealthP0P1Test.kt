package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HealthP0P1Test {
    @Test fun supplementOneCheckInCountsEveryComponentAgainstOwnTarget() {
        val item = SupplementItem("m","镁+B6",100.0,"mg",300.0,1L,listOf(SupplementComponent("镁",100.0,"mg",300.0),SupplementComponent("B6",2.0,"mg",4.0)))
        assertTrue(SupplementIntakeRules.validItem(item))
        val one = SupplementIntakeRules.checkIn(item, "2026-12-31", 1000L)!!
        val two = one.copy(takenAt = 2000L); val three = one.copy(takenAt = 3000L)
        val row = SupplementIntakeRules.summarize("2026-12-31", listOf(item), listOf(one, two, three)).rows.single()
        assertEquals(SupplementCheckState.ACHIEVED, row.state); assertNull(row.totalDose)
        assertEquals(listOf(300.0, 6.0), row.components.map { it.total })
        assertTrue(row.components.all { it.state == SupplementCheckState.ACHIEVED })
        val low = SupplementIntakeRules.summarize("2026-12-31", listOf(item.copy(components = listOf(SupplementComponent("镁",100.0,"mg",500.0),SupplementComponent("B6",2.0,"mg",4.0)))), listOf(one)).rows.single()
        assertEquals(SupplementCheckState.BELOW, low.state)
    }
    @Test fun wholeMealEstimatorSumsTemplateAndNeverFabricatesOnUnknownOrPartialFailure() {
        val ok = object : PublicNutritionTransport { override fun get(url: String) = TransportReply(200, "{\"products\":[{\"code\":\"x\",\"product_name\":\"food\",\"nutriments\":{\"energy-kcal_100g\":100,\"carbohydrates_100g\":10,\"proteins_100g\":5,\"fat_100g\":3}}]}") }
        val r = PublicNutritionLookup.estimateWholeMeal(listOf("蛋炒饭"), ok)
        assertNotNull(r.reason, r.facts)
        assertEquals(395.0, r.facts!!.kcal, 0.0001); assertEquals(0.25f, r.confidence); assertTrue(r.source.startsWith("OFF_PUBLIC:whole:"))
        assertNull(PublicNutritionLookup.estimateWholeMeal(listOf("神秘招牌菜"), ok).facts)
        val partial = object : PublicNutritionTransport { override fun get(url: String) = if (url.contains("egg")) TransportReply(0, "") else TransportReply(200, "") }
        assertNull(PublicNutritionLookup.estimateWholeMeal(listOf("蛋炒饭"), partial).facts)
    }
    @Test fun weightedEnergyUsesVolumeWhileBodyweightKeepsMetBaseline() {
        val w = WorkoutCalorieRules.estimate(WorkoutDraft(type=WorkoutType.WEIGHTED,sets=3,reps=10,weightKg=20.0,durationMin=45.0),70.0)
        assertEquals(193.2,w.kcal!!,0.0); assertEquals(600.0,w.volumeLoadKg!!,0.0); assertTrue(w.extraWorkKcal!! > 0.0)
        assertTrue(w.reason.contains("0.5m")); assertEquals("COMPENDIUM_2024:02054",w.source)
        val bw = WorkoutCalorieRules.estimate(WorkoutDraft(type=WorkoutType.BODYWEIGHT,sets=3,reps=10,durationMin=45.0),70.0)
        assertEquals(209.5,bw.kcal!!,0.0); assertEquals(0.0,bw.volumeLoadKg!!,0.0)
    }
}
