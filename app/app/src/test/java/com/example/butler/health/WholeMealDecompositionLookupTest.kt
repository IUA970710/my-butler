package com.example.butler.health

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.net.URLDecoder

/**
 * A378 P0 未知复合菜「白名单分解」整单估算的行为主证。
 * 只允许整条菜名能被本地白名单基础食材完全解释时才估算；解释不了的一律拒绝，绝不猜残余配料。
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class WholeMealDecompositionLookupTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE)
    private val now = 1_000_000_000L
    /** 公开库样例：每100g 150kcal / 碳水1.2g / 蛋白12.5g / 脂肪10g。 */
    private val body = "{\"products\":[{\"code\":\"456\",\"product_name_zh\":\"通用样例\",\"brands\":\"样例\",\"nutriments\":{\"energy-kcal_100g\":150,\"carbohydrates_100g\":1.2,\"proteins_100g\":12.5,\"fat_100g\":10.0}}]}"
    private class Fake(val reply: TransportReply) : PublicNutritionTransport {
        val urls = mutableListOf<String>(); var calls = 0
        override fun get(url: String): TransportReply { urls += url; calls++; return reply }
    }
    @Before fun reset() { prefs.edit().clear().commit() }

    /** 本机缓存里真实落盘的键（持久化时逐字段 URL 编码，这里还原成明文再比对）。 */
    private fun cacheKeys(): List<String> = prefs.getString(HealthStore.KEY_ESTIMATE_CACHE, "").orEmpty()
        .split("\u0001").filter { it.isNotBlank() }
        .map { row -> URLDecoder.decode(row.split("\u0002")[0], "UTF-8") }

    @Test fun unknownCompositeDishIsEstimatedOnlyWhenEveryIngredientIsWhitelistedAndOtherwiseRefuses() {
        // (a) 菜名可完全分解：只发白名单通用词，四项按成分克重合计，低置信且来源标为整单分解。
        val dish = "西兰花炒鸡胸"
        val fake = Fake(TransportReply(200, body))
        val r = PublicNutritionLookup.estimateWholeMeal(listOf(dish), fake)
        assertNotNull(r.reason, r.facts)
        assertEquals(3, fake.calls)
        val allowed = setOf("broccoli", "chicken%20breast", "vegetable%20oil")
        for (u in fake.urls) {
            assertTrue(u.startsWith("https://world.openfoodfacts.org/cgi/search.pl?search_terms="))
            val term = u.substringAfter("search_terms=").substringBefore("&")
            assertTrue("只允许发白名单通用词：" + term, term in allowed)
            assertFalse("原始菜名不得上传", u.contains(dish))
        }
        // 西兰花100g + 鸡胸肉120g + 植物油12g
        assertEquals(348.0, r.facts!!.kcal, 1e-6)
        assertEquals(2.784, r.facts!!.carbG, 1e-6)
        assertEquals(29.0, r.facts!!.proteinG, 1e-6)
        assertEquals(23.2, r.facts!!.fatG, 1e-6)
        assertTrue("整单置信度必须低", r.confidence <= 0.25f)
        assertEquals(0.25f, r.confidence, 0.0001f)
        assertTrue("来源须能区分整单分解：" + r.source, r.source.startsWith("OFF_PUBLIC:whole-decomp:"))
        assertTrue(r.reason.contains("非商家实测"))

        // (b) 菜名含白名单解释不了的残余（品牌名/隐藏配料）：不产出估算，也不发请求。
        for (bad in listOf("老王秘制鸡腿饭", "神秘招牌菜")) {
            val f2 = Fake(TransportReply(200, body))
            val r2 = PublicNutritionLookup.estimateWholeMeal(listOf(bad), f2)
            assertNull("含残余不得估算：" + bad, r2.facts)
            assertEquals(0f, r2.confidence, 0f)
            assertEquals("OFF_PUBLIC", r2.source)
            assertEquals("残余菜不发请求：" + bad, 0, f2.calls)
            assertTrue(r2.reason.contains("无法完全按基础食材解释"))
            assertTrue(r2.reason.contains("手动精校"))
        }

        // (c) 缓存键只由白名单成分构成，绝不含原始菜名（可观测：本机 estimate_cache 真实落盘的键）。
        val names = listOf("套餐牛肉", "双拼米饭")
        val f3 = Fake(TransportReply(200, body))
        val c1 = PublicEstimateCacheService.estimateWholeMeal(ctx, names, now, f3)
        assertNotNull(c1.reason, c1.facts)
        assertTrue(c1.source.startsWith("OFF_PUBLIC:whole-decomp:"))
        assertEquals(2, f3.calls)
        val keys = cacheKeys()
        assertEquals(1, keys.size)
        val key = keys.single()
        assertTrue("缓存键必须只由白名单成分构成：" + key, key.startsWith("off-public-v2:whole:"))
        assertFalse("缓存键不得含原始菜名：" + key, key.contains("套餐牛肉") || key.contains("双拼米饭"))
        assertNotNull(HealthStore.cachedEstimate(ctx, "off-public-v2:whole:beef:牛肉:90+rice:米饭:200"))
        // 同成分、不同原始菜名共用同一缓存键：换名后离线命中缓存、不再联网。
        val offline = Fake(TransportReply(0, ""))
        val c2 = PublicEstimateCacheService.estimateWholeMeal(ctx, listOf("牛肉套餐", "米饭双拼"), now + 1000, offline)
        assertNotNull(c2.reason, c2.facts)
        assertEquals("同成分换名应命中同一缓存键，不联网", 0, offline.calls)
        assertTrue(c2.reason.contains("本机缓存"))
    }
}