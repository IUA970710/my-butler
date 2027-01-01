package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

/** 骑行逐点摘要 + 分页规则（纯规则合成测试，不依赖 Android）。 */
class RideSampleCurveTest {
    private fun s(offset:Long,distance:Double?=null,hr:Int?=null,cad:Int?=null,pw:Int?=null,spd:Double?=null)=
        FitCyclingImporter.RideSample(offset,distance,hr,cad,pw,spd)

    @Test fun emptySamplesGiveZeroTotalAllUnknownSummaryAndNoPages(){
        val sum=RideSampleCurve.summary(emptyList<FitCyclingImporter.RideSample>(),null)
        assertEquals(0,sum.total)
        assertNull(sum.distanceKm); assertNull(sum.avgSpeedKmh); assertNull(sum.maxSpeedKmh)
        assertNull(sum.avgHeartRate); assertNull(sum.maxHeartRate)
        assertNull(sum.avgPowerW); assertNull(sum.maxPowerW)
        assertNull(sum.avgCadenceRpm); assertNull(sum.maxCadenceRpm)
        assertEquals(0,sum.speedPointCount)
        assertEquals(0,RideSampleCurve.pageCount(0))
        assertTrue(RideSampleCurve.page(emptyList<FitCyclingImporter.RideSample>(),0).isEmpty())
    }

    @Test fun missingDistanceOrDurationKeepsAverageSpeedUnknownNotZero(){
        val withDistance=listOf(s(0,distance=10.0))
        assertNull("缺时长",RideSampleCurve.summary(withDistance,null).avgSpeedKmh)
        assertNull("时长为零",RideSampleCurve.summary(withDistance,0.0).avgSpeedKmh)
        assertNull("时长为负",RideSampleCurve.summary(withDistance,-5.0).avgSpeedKmh)
        assertNull("缺距离",RideSampleCurve.summary(emptyList<FitCyclingImporter.RideSample>(),30.0).avgSpeedKmh)
        assertNull("该点无距离字段",RideSampleCurve.summary(listOf(s(0,hr=100)),30.0).avgSpeedKmh)
        assertNull("距离未知",RideSampleCurve.summary(listOf(s(0)),30.0).distanceKm)
    }

    @Test fun distanceAndDurationProduceCorrectAverageSpeed(){
        val list=listOf(s(0,distance=15.0),s(600,distance=15.0))
        val sum=RideSampleCurve.summary(list,30.0)
        assertEquals(2,sum.total)
        assertEquals(15.0,sum.distanceKm!!,1e-9)
        assertEquals(30.0,sum.avgSpeedKmh!!,1e-6) // 15km / 0.5h
        val hour=RideSampleCurve.summary(listOf(s(0,distance=20.0)),60.0)
        assertEquals(20.0,hour.avgSpeedKmh!!,1e-6)
    }

    @Test fun maxAndAverageMetricsUseOnlyPointsThatHaveTheField(){
        val list=listOf(
            s(0,distance=1.0,hr=100,cad=60,pw=150,spd=10.0),
            s(60,distance=2.0,hr=140,cad=90,pw=250,spd=20.0),
            s(120,distance=3.0,spd=15.0)
        )
        val sum=RideSampleCurve.summary(list,60.0)
        assertEquals(3,sum.total)
        assertEquals(3.0,sum.distanceKm!!,1e-9) // 末条非空距离
        assertEquals(20.0,sum.maxSpeedKmh!!,1e-9)
        assertEquals(120.0,sum.avgHeartRate!!,1e-9)
        assertEquals(140,sum.maxHeartRate)
        assertEquals(200.0,sum.avgPowerW!!,1e-9)
        assertEquals(250,sum.maxPowerW)
        assertEquals(75.0,sum.avgCadenceRpm!!,1e-9)
        assertEquals(90,sum.maxCadenceRpm)
        assertEquals(3,sum.speedPointCount)
        val bare=RideSampleCurve.summary(listOf(s(0)),30.0)
        assertNull(bare.maxSpeedKmh); assertNull(bare.avgHeartRate); assertNull(bare.maxHeartRate)
        assertNull(bare.avgPowerW); assertNull(bare.maxPowerW); assertNull(bare.avgCadenceRpm); assertNull(bare.maxCadenceRpm)
        assertEquals(0,bare.speedPointCount)
    }

    @Test fun pagingIsBoundedNonOverlappingAndKeepsOriginalOrder(){
        assertEquals(120,RideSampleCurve.PAGE_SIZE)
        val list=(0 until 250).map{ s(it.toLong(),distance=it.toDouble()) }
        assertEquals(3,RideSampleCurve.pageCount(250))
        assertEquals(1,RideSampleCurve.pageCount(120))
        assertEquals(2,RideSampleCurve.pageCount(121))
        assertEquals(0,RideSampleCurve.pageCount(0))
        assertEquals(0,RideSampleCurve.pageCount(-5))
        assertTrue("负页号",RideSampleCurve.page(list,-1).isEmpty())
        assertTrue("越界页",RideSampleCurve.page(list,3).isEmpty())
        assertTrue("极大页号",RideSampleCurve.page(list,9999).isEmpty())
        val p0=RideSampleCurve.page(list,0); val p1=RideSampleCurve.page(list,1); val p2=RideSampleCurve.page(list,2)
        assertEquals(120,p0.size); assertEquals(120,p1.size); assertEquals(10,p2.size)
        assertEquals(list.map{it.offsetSec},(p0+p1+p2).map{it.offsetSec})
        assertEquals(list,p0+p1+p2)
        assertTrue("相邻页不得重叠",p0.none{it in p1})
        assertTrue("相邻页不得重叠",p1.none{it in p2})
    }

    @Test fun noteExplainsDeviceReportedLocalStatsAreNotMeasuredPhysiology(){
        val note=RideSampleCurve.summary(listOf(s(0,hr=100)),10.0).note
        assertTrue("说明为空",note.isNotBlank())
        assertTrue("缺少中文诚实说明："+note,note.contains("未知")||note.contains("不是实测"))
        assertTrue("缺少来源说明："+note,note.contains("设备"))
        assertTrue("缺少GPS说明："+note,note.contains("GPS"))
    }
}
