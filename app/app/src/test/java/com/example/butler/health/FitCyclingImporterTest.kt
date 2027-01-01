package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.time.Instant
import java.time.ZoneId

class FitCyclingImporterTest {
    private val zone=ZoneId.of("Asia/Shanghai");private val start=Instant.parse("2026-01-05T04:00:00Z").toEpochMilli()
    private fun crc(b:ByteArray,from:Int,to:Int):Int{var c=0;for(i in from until to){c=c xor (b[i].toInt() and 255);repeat(8){c=if((c and 1)!=0)(c ushr 1) xor 0xA001 else c ushr 1}};return c and 0xffff}
    private fun le(v:Long,n:Int)=ByteArray(n){((v ushr (8*it)) and 255).toByte()}
    // 一条合成 record：kmRaw/hr/cad/pw 用无效哨兵（0xffffffff/0xff/0xffff）表示该字段缺失。
    private data class Rec(val sec:Long,val kmRaw:Long,val hr:Int,val cad:Int,val pw:Int,val spd:Long)
    private fun synthetic(startSec:Long=start/1000-631065600L,sport:Long=2,timer:Long=2_700_000L,dist:Long=1_518_000L,kcal:Long=420L,extraSession:Boolean=false,withRecords:Boolean=false,withSpeed:Boolean=true,speedFieldSize:Int=2,records:List<Rec>?=null):ByteArray{
        val d=ByteArrayOutputStream();d.write(0x40);d.write(byteArrayOf(0,0,18,0,5,2,4,6,5,1,0,8,4,6,9,4,6,11,2,4))
        fun session(){d.write(0);d.write(le(startSec,4));d.write(sport.toInt());d.write(le(timer,4));d.write(le(dist,4));d.write(le(kcal,2))};session();if(extraSession)session()
        if(withRecords){
            d.write(0x41)
            val def=ByteArrayOutputStream();def.write(byteArrayOf(0,0,20,0,if(withSpeed)6 else 5,253.toByte(),4,134.toByte(),5,4,134.toByte(),3,1,2,4,1,2,7,2,132.toByte()))
            if(withSpeed)def.write(if(speedFieldSize==4)byteArrayOf(6,4,134.toByte())else byteArrayOf(6,2,132.toByte()))
            d.write(def.toByteArray())
            val recs=records?:listOf(Rec(10,1_520_000L,120,80,200,5_000L),Rec(20,1_530_000L,130,82,210,6_000L))
            fun rec(r:Rec){d.write(1);d.write(le(startSec+r.sec,4));d.write(le(r.kmRaw,4));d.write(r.hr);d.write(r.cad);d.write(le(r.pw.toLong(),2));if(withSpeed)d.write(le(r.spd,speedFieldSize))}
            recs.forEach{rec(it)}
        };val data=d.toByteArray()
        val h=ByteArrayOutputStream();h.write(14);h.write(byteArrayOf(0x10,0x54.toByte(),0x08));h.write(le(data.size.toLong(),4));h.write(".FIT".toByteArray());h.write(le(crc(h.toByteArray(),0,12).toLong(),2))
        val all=ByteArrayOutputStream();all.write(h.toByteArray());all.write(data);all.write(le(crc(all.toByteArray(),0,h.size()+data.size).toLong(),2));return all.toByteArray()
    }
    @Test fun validCyclingSummaryExtractsStableHashUnitsAndLocalDateWithoutRawSamples(){
        val bytes=synthetic();val a=FitCyclingImporter.inspect(bytes,start+3_600_000L,zone);assertNull(a.error);val r=a.ride!!
        assertEquals(start,r.startedAtMs);assertEquals(45.0,r.durationMin,0.0);assertEquals(15.18,r.distanceKm!!,1e-9);assertEquals(420.0,r.kcal!!,0.0);assertEquals(16,r.contentHash.length)
        val log=FitCyclingImporter.logFor(r,zone);assertTrue("actual id="+log.id,log.id.matches(Regex("igpsport-fit-2026-01-05-[0-9a-f]{16}")));assertEquals(start,log.ts);assertEquals(WorkoutType.CYCLING,log.type);assertEquals("IGPSPORT_FIT",log.source);assertEquals(0,log.sets);assertEquals(0,log.reps);assertNull(log.weightKg);assertEquals("2026-01-05",WorkoutPlanRules.storedLocalDate(log))
        assertEquals("同字节重导出ID稳定",log.id,FitCyclingImporter.logFor(FitCyclingImporter.inspect(bytes,start+7_200_000L,zone).ride!!,zone).id)
        assertEquals("依赖前，未知热量/距离保留null",null,FitCyclingImporter.inspect(synthetic(kcal=0xffffL,dist=0xffffffffL),start+3_600_000L,zone).ride!!.kcal)
    }
    @Test fun recordSamplesKeepOnlyBoundedNumericTelemetryWithoutGpsFields() {
        val outcome=FitCyclingImporter.inspect(synthetic(withRecords=true),start+3_600_000L,zone); assertNull(outcome.error); val r=outcome.ride!!
        assertEquals(2,r.samples.size); assertEquals(10L,r.samples[0].offsetSec); assertEquals(15.2,r.samples[0].distanceKm!!,1e-9)
        assertEquals(120,r.samples[0].heartRateBpm); assertEquals(80,r.samples[0].cadenceRpm); assertEquals(200,r.samples[0].powerW)
        assertEquals(130,r.samples[1].heartRateBpm); assertEquals(82,r.samples[1].cadenceRpm); assertEquals(210,r.samples[1].powerW)
        assertEquals(18.0,r.samples[0].speedKmh!!,1e-6); assertEquals(21.6,r.samples[1].speedKmh!!,1e-6)
        val plain=FitCyclingImporter.inspect(synthetic(),start+3_600_000L,zone).ride!!; assertTrue(plain.samples.isEmpty())
    }
    @Test fun recordSpeedUsesFitScale1000AndOutOfRangeSpeedStaysUnknownWithoutZeroFilling(){
        val ok=FitCyclingImporter.inspect(synthetic(withRecords=true),start+3_600_000L,zone); assertNull(ok.error)
        assertEquals(18.0,ok.ride!!.samples[0].speedKmh!!,1e-6)
        // uint16 越界换算：raw=60000 → 216 km/h，超出 0..120 → 该点速度保持未知(null)，不补 0
        val fast=FitCyclingImporter.inspect(synthetic(withRecords=true,records=listOf(Rec(10,1_520_000L,120,80,200,60_000L))),start+3_600_000L,zone); assertNull(fast.error)
        assertEquals(1,fast.ride!!.samples.size); assertNull(fast.ride!!.samples[0].speedKmh)
        // raw=999999 超出 0..200000 → 未知；该点其它字段也无效 → 整点不保留
        val wild=FitCyclingImporter.inspect(synthetic(withRecords=true,speedFieldSize=4,records=listOf(Rec(10,0xffffffffL,0xff,0xff,0xffff,999_999L))),start+3_600_000L,zone); assertNull(wild.error)
        assertTrue(wild.ride!!.samples.isEmpty())
        // 只有速度有效时该点保留，其余字段保持未知(null)，不补 0
        val only=FitCyclingImporter.inspect(synthetic(withRecords=true,records=listOf(Rec(10,0xffffffffL,0xff,0xff,0xffff,5_000L))),start+3_600_000L,zone); assertNull(only.error)
        val s=only.ride!!.samples; assertEquals(1,s.size); assertEquals(18.0,s[0].speedKmh!!,1e-6)
        assertNull(s[0].distanceKm); assertNull(s[0].heartRateBpm); assertNull(s[0].cadenceRpm); assertNull(s[0].powerW)
    }
    @Test fun recordWithoutSpeedFieldKeepsSpeedUnknownInsteadOfZero(){
        val o=FitCyclingImporter.inspect(synthetic(withRecords=true,withSpeed=false),start+3_600_000L,zone); assertNull(o.error)
        val s=o.ride!!.samples; assertEquals(2,s.size); assertNull(s[0].speedKmh); assertNull(s[1].speedKmh)
        assertEquals(120,s[0].heartRateBpm); assertEquals(200,s[0].powerW)
    }
    @Test fun corruptCrcTruncationOrTrailingBytesNeverImport(){
        val good=synthetic();val badTail=good.copyOf();badTail[badTail.lastIndex]=0;assertTrue(FitCyclingImporter.inspect(badTail,start+3_600_000L,zone).error!!.contains("CRC"))
        val badHead=good.copyOf();badHead[12]=0;assertTrue(FitCyclingImporter.inspect(badHead,start+3_600_000L,zone).error!!.contains("头CRC"))
        val truncated=good.copyOf(good.size-1);assertTrue(FitCyclingImporter.inspect(truncated,start+3_600_000L,zone).error!!.contains("长度"))
        assertNotNull(FitCyclingImporter.inspect(good+byteArrayOf(0),start+3_600_000L,zone).error)
        assertNotNull(FitCyclingImporter.inspect(ByteArray(0),start+3_600_000L,zone).error)
        assertNotNull(FitCyclingImporter.inspect(ByteArray(FitCyclingImporter.MAX_BYTES+1),start+3_600_000L,zone).error)
    }
    @Test fun nonCyclingFutureZeroDurationOrMultipleSessionsAreRejectedNotLabelledAsRides(){
        val now=start+3_600_000L
        assertTrue(FitCyclingImporter.inspect(synthetic(sport=1),now,zone).error!!.contains("骑行session"))
        assertTrue(FitCyclingImporter.inspect(synthetic(),start-1,zone).error!!.contains("晚于当前时间"))
        assertTrue(FitCyclingImporter.inspect(synthetic(timer=0),now,zone).error!!.contains("为零"))
        assertTrue(FitCyclingImporter.inspect(synthetic(timer=86_400_001L),now,zone).error!!.contains("超1440"))
        assertTrue(FitCyclingImporter.inspect(synthetic(extraSession=true),now,zone).error!!.contains("多个session"))
        assertTrue(FitCyclingImporter.inspect(synthetic(dist=100_000_001L),now,zone).error!!.contains("超1000"))
    }
}
