package com.example.butler.health

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PublicNutritionLookupTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val body = """{"products":[{"code":"123","product_name":"Test Egg","brands":"Example","nutriments":{"energy-kj_100g":600}},{"code":"456","product_name_zh":"鸡蛋测试","brands":"通用样例","nutriments":{"energy-kcal_100g":150,"carbohydrates_100g":1.2,"proteins_100g":12.5,"fat_100g":10.0}}]}"""
    private class Fake(val reply: TransportReply) : PublicNutritionTransport { var url: String? = null; var calls = 0; override fun get(url: String): TransportReply { this.url = url; calls++; return reply } }

    @Test fun onlySingleGenericWhitelistedTermsLeaveDeviceMultipleDishesNeverGuess() {
        assertEquals("egg", PublicFoodCatalog.match("鸡蛋灌饼")!!.publicTerm)
        assertNull("多食材比例未知不任选其一", PublicFoodCatalog.match("牛肉鸡蛋饭"))
        assertNull(PublicFoodCatalog.match("老王秘制招牌双拼"))
        assertEquals("rice", PublicFoodCatalog.match("米饭")!!.publicTerm)
    }

    @Test fun parserSkipsIncompleteProductsAndNeverDefaultsMissingMacrosToZero() {
        val p = PublicNutritionLookup.parse(body)!!
        assertEquals("鸡蛋测试", p.name); assertEquals("456", p.code); assertEquals("通用样例", p.brand)
        assertEquals(NutritionFacts(1.2, 12.5, 10.0, 150.0), p.facts)
        assertNull(PublicNutritionLookup.parse("{}")); assertNull(PublicNutritionLookup.parse("not-json"))
        assertNull(PublicNutritionLookup.parse("""{"products":[{"product_name":"only kcal","nutriments":{"energy-kcal_100g":100}}]}"""))
    }

    @Test fun successfulPublicLookupSendsOnlyGenericTermScalesByConfirmedGramsAndMarksLowConfidence() {
        val fake = Fake(TransportReply(200, body))
        val r = PublicNutritionLookup.estimate("鸡蛋灌饼", 150.0, fake)
        assertEquals(1, fake.calls)
        assertTrue(fake.url!!.startsWith("https://world.openfoodfacts.org/")); assertTrue(fake.url!!.contains("search_terms=egg"))
        assertFalse("原始菜名/商户不得上传", fake.url!!.contains("鸡蛋") || fake.url!!.contains("灌饼"))
        assertEquals(1.8, r.facts!!.carbG, 1e-9); assertEquals(18.75, r.facts!!.proteinG, 1e-9)
        assertEquals(15.0, r.facts!!.fatG, 1e-9); assertEquals(225.0, r.facts!!.kcal, 1e-9)
        assertEquals(0.3f, r.confidence, 0.0001f)
        assertTrue(r.source.contains("generic=鸡蛋"))
        assertTrue(r.reason.contains("非该店铺/菜品实测"))
    }

    @Test fun missingWeightUnknownOrAmbiguousDishMakesNoRequestAndNoEstimate() {
        val fake = Fake(TransportReply(200, body))
        for ((dish, g) in listOf("鸡蛋" to null, "鸡蛋" to 0.0, "鸡蛋" to Double.NaN, "鸡蛋" to 10001.0, "牛肉鸡蛋饭" to 200.0, "未收录菜" to 200.0)) {
            val r = PublicNutritionLookup.estimate(dish, g, fake)
            assertNull(r.facts); assertEquals(0f, r.confidence, 0f); assertNotEquals("", r.reason)
        }
        assertEquals(0, fake.calls)
    }

    @Test fun offlineHttpErrorMalformedOrIncompleteSourceDegradesHonestlyWithoutInventedNumbers() {
        for (reply in listOf(TransportReply(0, ""), TransportReply(503, "{}"), TransportReply(200, "not json"), TransportReply(200, """{"products":[{"nutriments":{"energy-kcal_100g":100}}]}"""))) {
            val r = PublicNutritionLookup.estimate("鸡蛋", 50.0, Fake(reply))
            assertNull(r.facts); assertEquals(0f, r.confidence, 0f); assertEquals("OFF_PUBLIC", r.source); assertTrue(r.reason.isNotBlank())
        }
    }
}
