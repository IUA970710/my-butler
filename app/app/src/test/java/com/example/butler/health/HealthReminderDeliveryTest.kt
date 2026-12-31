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
        assertEquals("缺餐次不能因开启而发",0,HealthReminderDelivery.deliverDue(ctx,noon,poster=poster)); assertTrue(posts.isEmpty());assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        HealthStore.saveHealthReminderConfig(ctx,c.copy(overeatEnabled=false)); meal(2300.0)
        assertEquals("关闭不投递",0,HealthReminderDelivery.deliverDue(ctx,noon,poster=poster));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        HealthStore.saveHealthReminderConfig(ctx,c)
        assertEquals(1,HealthReminderDelivery.deliverDue(ctx,noon,poster=poster)); assertEquals(listOf(ReminderType.OVEREAT),posts.map{it.first})
        assertFalse("通知正文不泄露热量等原始记录",posts.single().second.contains("2300"));assertTrue(posts.single().second.contains("不是医疗诊断"))
        val first=HealthStore.reminderStates(ctx).single();assertEquals(ReminderType.OVEREAT,first.type);assertEquals(noon,first.firedAt);assertEquals(noon,first.scheduledAt);assertNull(first.ackedAt)
        assertEquals("冷却内不重复",0,HealthReminderDelivery.deliverDue(ctx,noon+179*60_000L,poster=poster));assertEquals(1,posts.size)
        assertEquals("冷却满且未到每日上限可第二次",1,HealthReminderDelivery.deliverDue(ctx,noon+180*60_000L,poster=poster));assertEquals(2,HealthStore.reminderStates(ctx).size)
        assertEquals("达到用户每日2次后不再打扰",0,HealthReminderDelivery.deliverDue(ctx,noon+400*60_000L,poster=poster));assertEquals(2,HealthStore.reminderStates(ctx).size)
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
        assertEquals("提交投递意图后异常不循环轰炸",1,HealthReminderDelivery.deliverDue(ctx,next,poster=badPoster));assertEquals(1,thrown);assertEquals(size+1,HealthStore.reminderStates(ctx).size)
        assertEquals("失败也未重置冷却计数，不立即重发",0,HealthReminderDelivery.deliverDue(ctx,next,poster=badPoster));assertEquals(1,thrown)
    }

    @Test fun storeCheckedRecordOnlyForHealthRulesAndDoesNotTouchSupplementEvidence(){
        assertEquals(HealthWriteResult.FAILED,HealthStore.recordHealthRuleFired(ctx,ReminderType.SUPPLEMENT,noon));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals("用户未开启不得直接落已触发证据",HealthWriteResult.FAILED,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,HealthReminderConfig(recoveryEnabled=true)))
        assertEquals(HealthWriteResult.FAILED,HealthStore.recordHealthRuleFired(ctx,ReminderType.OVEREAT,0L));assertTrue(HealthStore.reminderStates(ctx).isEmpty())
        assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon));assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon))
        assertEquals("同毫秒重入幂等",1,HealthStore.reminderStates(ctx).size);assertEquals("health-rule:REST_DUE:"+HealthStore.dayKey(noon)+":"+noon,HealthStore.reminderStates(ctx).single().dedupKey)
        val supplement=ReminderState(ReminderType.SUPPLEMENT,noon+5000,null,null,"supplement:keep")
        HealthStore.saveReminderState(ctx,supplement)
        assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,HealthReminderConfig(overeatEnabled=true)))
        assertEquals(HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.OVEREAT,noon+1))
        assertTrue(HealthStore.reminderStates(ctx).any{it.dedupKey=="supplement:keep" && it.firedAt==null})
    }

    @Test fun closedHealthChannelIsUnavailableAndDoesNotConsumeCooldownOrClearExistingSupplements(){
        enableOvereat();meal(2300.0)
        val nm=ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(android.app.NotificationChannel("butler_health_rule_checks","健康规则提醒",NotificationManager.IMPORTANCE_NONE))
        var posts=0
        assertEquals("应用权限虽开但健康渠道被单独关闭：不判定可用",0,HealthReminderDelivery.deliverDue(ctx,noon,poster={_,_,_,_,_->posts++;true}))
        assertTrue(HealthStore.reminderStates(ctx).isEmpty());assertEquals(0,posts);assertTrue(HealthReminderDelivery.progressText(ctx).contains("健康规则通知渠道被关闭"))
    }

    @Test fun configClosedOrWorkerStoppedRetainsNoFalseNotification(){
        val c=enableOvereat();meal(2300.0)
        var gate=0
        val changedOnCheck={gate++;if(gate==2)HealthStore.saveHealthReminderConfig(ctx,c.copy(overeatEnabled=false));true}
        var posts=0
        assertEquals("上下文组装后用户全关，提交前重读最新规则，不再发",0,HealthReminderDelivery.deliverDue(ctx,noon,shouldContinue=changedOnCheck,poster={_,_,_,_,_->posts++;true}))
        assertTrue(HealthStore.reminderStates(ctx).isEmpty());assertEquals(0,posts)
        HealthStore.saveHealthReminderConfig(ctx,c)
        gate=0;val stopAfterCommit={gate++;gate<3}
        assertEquals("提交意图后Worker被停止：至多意图保留不通知",1,HealthReminderDelivery.deliverDue(ctx,noon,shouldContinue=stopAfterCommit,poster={_,_,_,_,_->posts++;true}))
        assertEquals(1,HealthStore.reminderStates(ctx).size);assertEquals(0,posts)
    }

    @Test fun healthEvidencePrunesOnlyOwnOldDaysToLatestForCooldownAndNeverHitsSharedLimitOrDropsSupplements(){
        assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,HealthReminderConfig(recoveryEnabled=true)))
        val day=86_400_000L
        val supplement=ReminderState(ReminderType.SUPPLEMENT,noon+5000,null,null,"supplement:keep-forever")
        HealthStore.saveReminderState(ctx,supplement)
        for(i in 0 until 150){val at=noon-(149-i)*day;assertEquals("第"+i+"天不应因旧健康行占满共享上限失败",HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,at))}
        val rest=HealthStore.reminderStates(ctx).filter{it.type==ReminderType.REST_DUE}
        assertEquals("只保留今天+历史最近一次，旧历史不能无限堆积",2,rest.size)
        assertEquals(setOf(noon-1*day),rest.filter{HealthStore.dayKey(it.firedAt!!)!=HealthStore.dayKey(noon)}.map{it.firedAt}.toSet())
        assertTrue(HealthStore.reminderStates(ctx).any{it.dedupKey=="supplement:keep-forever" && it.firedAt==null})
        assertEquals("新一天开始仍保留跨午夜最近一次",HealthWriteResult.OK,HealthStore.recordHealthRuleFired(ctx,ReminderType.REST_DUE,noon+day))
        val next=HealthStore.reminderStates(ctx).filter{it.type==ReminderType.REST_DUE}
        assertEquals("新一天仍只保留新当天+前一日最近一次",2,next.size);assertEquals(setOf(noon,noon+day),next.map{it.firedAt}.toSet())
    }

    @Test fun recoveryClearedBeforeSubmitIsRecheckedAndNeverPostsOnOldSelfReport(){
        val cfg=HealthReminderConfig(recoveryEnabled=true,quietEnabled=false)
        assertEquals(HealthWriteResult.OK,HealthStore.saveHealthReminderConfig(ctx,cfg))
        assertEquals(HealthWriteResult.OK,HealthStore.saveRecoveryCheckInChecked(ctx,RecoveryCheckIn(HealthStore.dayKey(noon),5,8,"",noon)))
        var gate=0;var posts=0
        val clearBeforeSubmit={gate++;if(gate==2){HealthStore.removeRecoveryCheckInChecked(ctx,HealthStore.dayKey(noon))};true}
        assertEquals("读旧达标自述后、提交前被用户清除：必须重读并阻止恢复提醒",0,HealthReminderDelivery.deliverDue(ctx,noon,shouldContinue=clearBeforeSubmit,poster={_,_,_,_,_->posts++;true}))
        assertTrue(HealthStore.reminderStates(ctx).isEmpty());assertEquals(0,posts);assertNull(HealthStore.recoveryCheckInFor(ctx,HealthStore.dayKey(noon)))
        // 未发生清除时同一条真实达标自述仍可正常按用户规则投递一次。
        assertEquals(HealthWriteResult.OK,HealthStore.saveRecoveryCheckInChecked(ctx,RecoveryCheckIn(HealthStore.dayKey(noon),5,8,"",noon)))
        assertEquals(1,HealthReminderDelivery.deliverDue(ctx,noon,poster={_,t,_,_,_->posts++;assertEquals(ReminderType.REST_DUE,t);true}));assertEquals(1,posts);assertEquals(1,HealthStore.reminderStates(ctx).size)
    }
}
