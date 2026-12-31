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
class ManualCyclingLogTest {
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val prefs get() = ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
    @Before fun reset(){prefs.edit().clear().commit()}
    private fun ride(id:String="manual-ride1",kcal:Double?=548.0,distance:Double?=15.18)=WorkoutLog(id,1000L,WorkoutType.CYCLING,0,0,null,33.9,distance,kcal,"MANUAL")

    @Test fun manualRideRulesAcceptUnknownKcalAndRejectFakeSourcesOrImpossibleBounds(){
        val v=ManualWorkoutRules.normalizeCycling(ride(kcal=null,distance=null))!!
        assertEquals("MANUAL",v.source); assertNull(v.kcal); assertNull(v.distanceKm); assertEquals(33.9,v.durationMin!!,0.0); assertEquals(WorkoutType.CYCLING,v.type)
        assertTrue(ManualWorkoutRules.validateCycling(ride(id="bad")).containsKey("id"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(source="IGPSPORT")).containsKey("source"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(source="PLAN_ESTIMATED")).containsKey("source"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(type=WorkoutType.BODYWEIGHT)).containsKey("type"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(sets=3)).containsKey("strength"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(weightKg=10.0)).containsKey("strength"))
        for (d in listOf<Double?>(null,0.0,-1.0,Double.NaN,1440.1)) assertTrue(ManualWorkoutRules.validateCycling(ride().copy(durationMin=d)).containsKey("duration"))
        for (d in listOf(0.0,-1.0,Double.NaN,1000.1)) assertTrue(ManualWorkoutRules.validateCycling(ride(distance=d)).containsKey("distance"))
        for (k in listOf(0.0,-1.0,Double.NaN,100000.1)) assertTrue(ManualWorkoutRules.validateCycling(ride(kcal=k)).containsKey("kcal"))
        assertTrue(ManualWorkoutRules.validateCycling(ride().copy(ts=0L)).containsKey("ts"))
        assertTrue("只记录已发生，不接受未来时间",ManualWorkoutRules.validateCycling(ride().copy(ts=System.currentTimeMillis()+60_000L)).containsKey("ts"))
        assertTrue("过去真实时间有效",ManualWorkoutRules.validateCycling(ride()).isEmpty())
    }

    @Test fun checkedManualRideNeverOverwritesOtherLogsAndOnlyRemovesItself(){
        val planned=WorkoutLog("plan:p1:1970-01-01",500L,WorkoutType.BODYWEIGHT,3,10,null,kcal=null,source="PLAN")
        HealthStore.addWorkoutLog(ctx,planned)
        val rawBefore=prefs.getString(HealthStore.KEY_WORKOUT_LOGS,"")
        assertEquals(HealthWriteResult.FAILED,HealthStore.createManualCyclingLogChecked(ctx,ride().copy(source="IGPSPORT")))
        assertEquals(HealthWriteResult.FAILED,HealthStore.createManualCyclingLogChecked(ctx,ride(kcal=-5.0)))
        assertEquals("检查式写入也必须拒绝未来骑行",HealthWriteResult.FAILED,HealthStore.createManualCyclingLogChecked(ctx,ride(id="manual-future").copy(ts=System.currentTimeMillis()+60_000L)))
        assertEquals(rawBefore,prefs.getString(HealthStore.KEY_WORKOUT_LOGS,""))
        assertEquals(HealthWriteResult.OK,HealthStore.createManualCyclingLogChecked(ctx,ride()))
        val saved=HealthStore.workoutLogs(ctx).single{it.id=="manual-ride1"}
        assertEquals("MANUAL",saved.source); assertEquals(548.0,saved.kcal!!,0.0); assertEquals(15.18,saved.distanceKm!!,0.0); assertEquals(33.9,saved.durationMin!!,0.0)
        assertEquals(planned,HealthStore.workoutLogs(ctx).single{it.id==planned.id})
        assertEquals(WorkoutEnergySourceKind.USER_REPORTED,DailyEnergyRules.sourceKind(saved.source))
        assertEquals(HealthWriteResult.FAILED,HealthStore.createManualCyclingLogChecked(ctx,ride(kcal=200.0)))
        assertEquals(548.0,HealthStore.workoutLogs(ctx).single{it.id=="manual-ride1"}.kcal!!,0.0)
        assertEquals(HealthWriteResult.FAILED,HealthStore.removeManualCyclingLogChecked(ctx,planned.id))
        assertEquals(HealthWriteResult.OK,HealthStore.removeManualCyclingLogChecked(ctx,"manual-ride1"))
        assertEquals(listOf(planned),HealthStore.workoutLogs(ctx))
        assertEquals(HealthWriteResult.FAILED,HealthStore.removeManualCyclingLogChecked(ctx,"manual-ride1"))
    }

    @Test fun checkedFitImportIsDeviceReportedIdempotentNeverOverwritesAndNotManualUndo(){
        val planned=WorkoutLog("plan:p-fit:1970-01-01",500L,WorkoutType.BODYWEIGHT,3,10,null,kcal=null,source="PLAN");HealthStore.addWorkoutLog(ctx,planned)
        val ts=System.currentTimeMillis()-60_000L;val day=HealthStore.dayKey(ts)
        fun device(idSuffix:String="0123456789abcdef",k:Double?=548.0)=WorkoutLog("igpsport-fit-"+day+"-"+idSuffix,ts,WorkoutType.CYCLING,0,0,null,33.9,15.18,k,"IGPSPORT_FIT")
        val raw=prefs.getString(HealthStore.KEY_WORKOUT_LOGS,"")
        assertEquals(HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device().copy(source="IGPSPORT")))
        assertEquals(HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device().copy(id="manual-"+day+"-0123456789abcdef")))
        assertEquals(HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device(idSuffix="XYZ")))
        assertEquals("ID日期和时刻不一致",HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device().copy(ts=ts-86_400_000L)))
        assertEquals(HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device().copy(sets=1)))
        assertEquals(HealthWriteResult.FAILED,HealthStore.importDeviceCyclingLogChecked(ctx,device().copy(ts=System.currentTimeMillis()+60_000L)))
        assertEquals("任何拒绝都不写坏值或动旧日志",raw,prefs.getString(HealthStore.KEY_WORKOUT_LOGS,""))
        assertEquals(HealthWriteResult.OK,HealthStore.importDeviceCyclingLogChecked(ctx,device()))
        val saved=HealthStore.workoutLogs(ctx).single{it.source=="IGPSPORT_FIT"};assertEquals(548.0,saved.kcal!!,0.0);assertEquals(15.18,saved.distanceKm!!,0.0);assertEquals(33.9,saved.durationMin!!,0.0)
        assertEquals("设备文件上报是已记录能量而非估算/手动",WorkoutEnergySourceKind.REPORTED_DEVICE,DailyEnergyRules.sourceKind(saved.source))
        assertEquals("同ID不同值也不覆盖",HealthWriteResult.OK,HealthStore.importDeviceCyclingLogChecked(ctx,device(k=1.0)))
        assertEquals(548.0,HealthStore.workoutLogs(ctx).single{it.id==saved.id}.kcal!!,0.0);assertEquals(planned,HealthStore.workoutLogs(ctx).single{it.id==planned.id});assertEquals(2,HealthStore.workoutLogs(ctx).size)
        assertEquals(HealthWriteResult.FAILED,HealthStore.removeManualCyclingLogChecked(ctx,saved.id));assertEquals(2,HealthStore.workoutLogs(ctx).size)
        val unknown=HealthStore.importDeviceCyclingLogChecked(ctx,device(idSuffix="fedcba9876543210",k=null));assertEquals(HealthWriteResult.OK,unknown);assertNull(HealthStore.workoutLogs(ctx).single{it.id.endsWith("fedcba9876543210")}.kcal)
        val manual=ride(id="manual-keep").copy(ts=System.currentTimeMillis()-120_000L);assertEquals(HealthWriteResult.OK,HealthStore.createManualCyclingLogChecked(ctx,manual))
        val rawBeforeRemove=prefs.getString(HealthStore.KEY_WORKOUT_LOGS,"")
        for(id in listOf(planned.id,manual.id,"igpsport-fit-bad",device(idSuffix="aaaaaaaaaaaaaaaa").id)) assertEquals("导入专用撤销不得删计划/手动/无效/不存在ID",HealthWriteResult.FAILED,HealthStore.removeImportedCyclingLogChecked(ctx,id))
        assertEquals(rawBeforeRemove,prefs.getString(HealthStore.KEY_WORKOUT_LOGS,""))
        assertEquals(HealthWriteResult.OK,HealthStore.removeImportedCyclingLogChecked(ctx,saved.id));assertTrue(HealthStore.workoutLogs(ctx).none{it.id==saved.id})
        assertEquals("删一条不得动计划/其它导入/手动",setOf(planned.id,device(idSuffix="fedcba9876543210").id,manual.id),HealthStore.workoutLogs(ctx).map{it.id}.toSet())
        assertEquals("已删除但合法的ID再删不重复成功",HealthWriteResult.FAILED,HealthStore.removeImportedCyclingLogChecked(ctx,saved.id))
        assertEquals("移除后同文件可再次主动导入",HealthWriteResult.OK,HealthStore.importDeviceCyclingLogChecked(ctx,device()));assertEquals(548.0,HealthStore.workoutLogs(ctx).single{it.id==saved.id}.kcal!!,0.0)
        assertEquals(HealthWriteResult.OK,HealthStore.removeImportedCyclingLogChecked(ctx,device(idSuffix="fedcba9876543210").id));assertNull(HealthStore.workoutLogs(ctx).firstOrNull{it.id.endsWith("fedcba9876543210")});assertEquals(manual,HealthStore.workoutLogs(ctx).single{it.id==manual.id})
    }
}
