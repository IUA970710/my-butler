package com.example.butler.health

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class PublicEstimateCacheServiceTest {
    private val ctx get()=ApplicationProvider.getApplicationContext<Context>()
    private val prefs get()=ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
    private val now=1_000_000_000L
    private val body="{\"products\":[{\"code\":\"456\",\"product_name_zh\":\"通用鸡蛋样例\",\"nutriments\":{\"energy-kcal_100g\":150,\"carbohydrates_100g\":1.2,\"proteins_100g\":12.5,\"fat_100g\":10}}]}"
    private class Fake(val reply: TransportReply):PublicNutritionTransport{var calls=0;override fun get(url:String):TransportReply{calls++;return reply}}
    @Before fun reset(){prefs.edit().clear().commit()}

    @Test fun userRequestedSuccessCachesLocallyFreshHitOfflineAndExplicitOldFallbackOnlyAfterTtl(){
        val remote=Fake(TransportReply(200,body))
        val first=PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now,remote)
        assertEquals(1,remote.calls); assertEquals(225.0,first.facts!!.kcal!!,1e-9); assertEquals(18.75,first.facts!!.proteinG,1e-9); assertEquals(0.3f,first.confidence)
        val offline=Fake(TransportReply(0,""))
        val fresh=PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now+PublicEstimateCacheService.FRESH_MS,offline)
        assertEquals("7天整仍新鲜，不联网",0,offline.calls); assertEquals(first.facts,fresh.facts); assertEquals(first.source,fresh.source); assertTrue(fresh.reason.contains("本机缓存")); assertTrue(fresh.reason.contains("非本店实测"))
        val stale=PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now+PublicEstimateCacheService.FRESH_MS+1,offline)
        assertEquals(1,offline.calls); assertEquals(first.facts,stale.facts); assertTrue(stale.reason.contains("上次成功缓存")); assertTrue(stale.reason.contains("可能已过时")); assertTrue(stale.reason.contains("不会自动保存"))
        val tooOld=PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now+PublicEstimateCacheService.MAX_STALE_MS+1,offline)
        assertNull(tooOld.facts); assertEquals(2,offline.calls); assertTrue(tooOld.reason.contains("暂不可用"))
        // 不同克重不能套用另一份缓存，需自己联网。
        val otherGrams=Fake(TransportReply(0,"")); assertNull(PublicEstimateCacheService.query(ctx,"鸡蛋",100.0,now+10,otherGrams).facts); assertEquals(1,otherGrams.calls)
    }

    @Test fun failuresInvalidTermsOrGramsDoNotCacheAndCorruptCacheCannotInventEstimate(){
        val offline=Fake(TransportReply(0,"")); assertNull(PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now,offline).facts)
        assertEquals(1,offline.calls); assertNull(HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:150"))
        val remote=Fake(TransportReply(200,body))
        val composite=PublicEstimateCacheService.query(ctx,"鸡蛋灌饼",150.0,now,remote); assertNull(composite.facts); assertEquals("复合菜不发请求",0,remote.calls)
        for (g in listOf<Double?>(null,0.0,-1.0,Double.NaN,10000.1)) { assertNull(PublicEstimateCacheService.query(ctx,"鸡蛋",g,now,remote).facts) }
        assertEquals("无效/缺克重不发请求",0,remote.calls)
        HealthStore.putEstimateCache(ctx,"off-public-v2:egg:鸡蛋:150",HealthStore.CachedEstimate(NutritionFacts(0.0,0.0,0.0,0.0),0.3f,"OFF_PUBLIC:bad:generic=鸡蛋",now))
        val repaired=PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now+1,remote)
        assertEquals("坏的全0缓存不能当成命中，回源成功",1,remote.calls); assertEquals(225.0,repaired.facts!!.kcal!!,1e-9)
        val badConfidence=HealthStore.CachedEstimate(NutritionFacts(1.0,1.0,1.0,10.0),0.0f,"OFF_PUBLIC:bad:generic=鸡蛋",now+2)
        HealthStore.putEstimateCache(ctx,"off-public-v2:egg:鸡蛋:150",badConfidence)
        assertNull(PublicEstimateCacheService.query(ctx,"鸡蛋",150.0,now+3,offline).facts)
    }

    @Test fun aliasesSharingSameEnglishFoodTermKeepTheirOwnLabelAndDoNotBorrowAnotherAliasCache(){
        val remote=Fake(TransportReply(200,body));val offline=Fake(TransportReply(0,""))
        val a=PublicEstimateCacheService.query(ctx,"鸡肉",100.0,now,remote);val b=PublicEstimateCacheService.query(ctx,"鸡腿",100.0,now+1,remote)
        assertEquals(2,remote.calls);assertEquals(150.0,a.facts!!.kcal,1e-9);assertEquals(a.facts,b.facts)
        assertEquals("OFF_PUBLIC:456:generic=鸡肉",a.source);assertEquals("OFF_PUBLIC:456:generic=鸡腿",b.source)
        val c=PublicEstimateCacheService.query(ctx,"鸡肉",100.0,now+2,offline)
        assertEquals(0,offline.calls);assertEquals("OFF_PUBLIC:456:generic=鸡肉",c.source);assertTrue(c.reason.contains("本机缓存"))
        val d=PublicEstimateCacheService.query(ctx,"鸡腿",100.0,now+3,offline)
        assertEquals(0,offline.calls);assertEquals("OFF_PUBLIC:456:generic=鸡腿",d.source)
    }

    @Test fun publicCacheKeepsBoundedOwnRowsAndEvictsOnlyItsOldestNeverOtherEstimateRows(){
        val legacyKey="legacy-calibrated-or-p1-estimate-key"
        HealthStore.putEstimateCache(ctx,legacyKey,HealthStore.CachedEstimate(NutritionFacts(10.0,5.0,2.0,80.0),0.8f,"LEGACY",now))
        for(i in 0 until PublicEstimateCacheService.MAX_LOCAL_ROWS){
            HealthStore.putEstimateCache(ctx,"off-public-v2:egg:鸡蛋:"+i,HealthStore.CachedEstimate(NutritionFacts(1.0,1.0,1.0,10.0),0.3f,"OFF_PUBLIC:456:generic=鸡蛋",now+i))
        }
        assertNotNull(HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:0"));assertNotNull(HealthStore.cachedEstimate(ctx,legacyKey))
        HealthStore.putEstimateCache(ctx,"off-public-v2:egg:鸡蛋:extra",HealthStore.CachedEstimate(NutritionFacts(1.0,1.0,1.0,10.0),0.3f,"OFF_PUBLIC:456:generic=鸡蛋",now+999))
        assertNull("超过128个只淘汰本功能最旧公开缓存",HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:0"))
        assertNotNull(HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:1"));assertNotNull(HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:extra"));assertNotNull("不得误删其它同表缓存",HealthStore.cachedEstimate(ctx,legacyKey))
        assertEquals(80.0,HealthStore.cachedEstimate(ctx,legacyKey)!!.facts.kcal,0.0)
    }

    @Test fun concurrentSuccessCachesForDistinctKeysDoNotLoseEachOthersRows(){
        val pool=java.util.concurrent.Executors.newFixedThreadPool(8);val start=java.util.concurrent.CountDownLatch(1)
        try {
            val futures=(0 until 32).map{i->pool.submit{start.await();HealthStore.putEstimateCache(ctx,"off-public-v2:egg:鸡蛋:"+i,HealthStore.CachedEstimate(NutritionFacts(1.0,1.0,1.0,10.0+i),0.3f,"OFF_PUBLIC:456:generic=鸡蛋",now+i))}}
            start.countDown();futures.forEach{it.get(10,java.util.concurrent.TimeUnit.SECONDS)}
            for(i in 0 until 32) assertNotNull("并发写不得丢失键"+i,HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:"+i))
        } finally { pool.shutdownNow() }
    }
}
