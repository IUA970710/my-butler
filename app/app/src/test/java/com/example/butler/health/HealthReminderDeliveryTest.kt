package com.example.butler.health

import android.Manifest
import android.app.Application
import android.app.NotificationManager
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.util.Calendar

@RunWith(RobolectricTestRunner::class)
@Config(sdk=[35])
class HealthReminderDeliveryTest {
    private val app get()=ApplicationProvider.getApplicationContext<Application>()
    private val ctx:Context get()=app
    private val prefs get()=ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
    private val noon:Long get()=Calendar.getInstance().apply{set(2026,Calendar.JANUARY,5,12,0,0);set(Calendar.MILLISECOND,0)}.timeInMillis
    private fun allow(){shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)}
    private fun deny(){shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)}
    @Before fun reset(){prefs.edit().clear().commit();allow()}
    private fun enableOvereat():HealthReminderConfig {val c=HealthReminderConfig(overeatEnabled=true,quietEnabled=false);assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,c));assertEquals(HealthWriteResult.OK,HealthStore.saveNutritionTargets(ctx,DailyTargets(kcalMax=2200.0,enabled=true)));return c}
    private fun meal(kcal:Double)=HealthStore.addMeal(ctx,MealEntry("m-rule",noon,null,"manual|rice","米饭",NutritionFacts(50.0,15.0,10.0,kcal),NutritionPrecision.CALIBRATED,noon))

    @Test fun onlyUserEnabledCompleteDueRuleCommitsIntentAndPostsPrivateGenericTextThenCooldownDailyCapApply(){
        val c=enableOvereat()
        var posts=mutableListOf<Pair<ReminderType,String>>()
        val poster={_:Context,t:ReminderType,_:String,m:HealthRuleMessage,_:Long->posts.add(t to m.text);true}
        assertEquals("缺餐次不能因开启而发",0,HealthReminderDelivery.deliverDue(ctx,noon,poster)); assertTrue(posts.isEmpty());assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        HealthStore.saveHealthReminderConfig(ctx,c.copy(overeatEnabled=false)); meal(2300.0)
        assertEquals("关闭不投递",0,HealthReminderDelivery.deliverDue(ctx,noon,poster));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        HealthStore.saveHealthReminderConfig(ctx,c)
        assertEquals(1,HealthReminderDelivery.deliverDue(ctx,noon,poster)); assertEquals(listOf(ReminderType.OVEREAT),posts.map{it.first})
        assertFalse("通知正文不泄露热量等原始记录",posts.single().second.contains("2300"));assertTrue(posts.single().second.contains("不是医疗诊断"))
        val first=HealthStore.reminderStates(ctx).single();assertEquals(ReminderType.OVEREAT,first.type);assertEquals(noon,first.firedAt);assertEquals(noon,first.scheduledAt);assertNull(first.ackedAt)
        assertEquals("冷却内不重复",0,HealthReminderDelivery.deliverDue(ctx,noon+179*60_000L,poster));assertEquals(1,posts.size)
        assertEquals("冷却满且未到每日上限可第二次",1,HealthReminderDelivery.deliverDue(ctx,noon+180*60_000L,poster));assertEquals(2,HealthStore.reminderStates(ctx).size)
        assertEquals("达到用户每日2次后不再打扰",0,HealthReminderDelivery.deliverDue(ctx,noon+400*60_000L,poster));assertEquals(2,HealthStore.reminderStates(ctx).size)
    }

    @Test fun systemPosterPostsOneRealNotificationAndDeniedPermissionOrPostingFailureNeverLiesAboutRetries(){
        enableOvereat();meal(2300.0)
        assertEquals(1,HealthReminderDelivery.deliverDue(ctx,noon))
        val nm=ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val posted=shadowOf(nm).allNotifications;assertEquals(1,posted.size)
        assertTrue(posted.single().extras.getString("android.title").orEmpty().contains("饮食规则提醒"));assertTrue(posted.single().extras.getString("android.text").orEmpty().contains("不是医疗诊断"));assertFalse(posted.single().extras.getString("android.text").orEmpty().contains("2300"))
        val size=HealthStore.reminderStates(ctx).size
        deny();assertEquals("权限拒绝不发也不写已尝试",0,HealthReminderDelivery.deliverDue(ctx,noon+180*60_000L));assertEquals(size,HealthStore.reminderStates(ctx).size)
        allow()
        val next=noon+180*60_000L;var thrown=0
        val badPoster={_:Context,_:ReminderType,_:String,_:HealthRuleMessage,_:Long->thrown++;throw RuntimeException("post fail")}
        assertEquals("提交投递意图后异常不循环轰炸",1,HealthReminderDelivery.deliverDue(ctx,next,badPoster));assertEquals(1,thrown);assertEquals(size+1,HealthStore.reminderStates(ctx).size)
        assertEquals("失败也未重置冷却计数，不立即重发",0,HealthReminderDelivery.deliverDue(ctx,next,badPoster));assertEquals(1,thrown)
    }

    @Test fun storeCheckedRecordOnlyForHealthRulesAndDoesNotTouchSupplementEvidence(){
        assertEquals(HealthWriteResult.FAILED,HealthStore.recordHealthRuleFired(ctx,ReminderType.SUPPLEMENT,noon));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals(HealthWriteResult.FAILED,HealthStore.recordHealthRuleFired(ctx,ReminderType.OVEREAT,0L));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon));assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon))
        assertEquals("同毫秒重入幂等",1,HealthStore.reminderStates(ctx).size);assertEquals("health-rule:REST_DUE:"+HealthStore.dayKey(noon)+":"+noon,HealthStore.reminderStates(ctx).single().dedupKey)
        val supplement=ReminderState(ReminderType.SUPPLEMENT,noon+5000,null,null,"supplement:keep")
        HealthStore.saveReminderState(ctx,supplement)
        assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.OVEREAT,noon+1))
        assertTrue(HealthStore.reminderStates(ctx).any{it.dedupKey=="supplement:keep" && it.firedAt==null})
    }
}
