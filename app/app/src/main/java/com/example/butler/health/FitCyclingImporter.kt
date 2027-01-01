package com.example.butler.health

import java.security.MessageDigest
import java.time.Instant
import java.time.ZoneId

/**
 * P4 设备文件降级：只解析用户通过系统文件选择器明确挑选的 FIT 骑行汇总，不联网、不读私有数据库、不自动扫描设备。
 * 只采信校验通过的原始二进制；缺值保持未知不猜，估算公式不用于设备上报。原始GPS/心率序列不写入健康存储。
 * 逐点新增速度(km/h)：由 FIT record 的 speed 字段换算（scale 1000，mm/s → km/h = raw/1000*3.6），越界丢弃、缺失保持未知。
 */
object FitCyclingImporter {
    const val MAX_BYTES = 4 * 1024 * 1024
    private const val FIT_EPOCH_UNIX_SECONDS = 631065600L
    data class RideSample(val offsetSec: Long, val distanceKm: Double?, val heartRateBpm: Int?, val cadenceRpm: Int?, val powerW: Int?, val speedKmh: Double? = null)
    data class ParsedRide(val startedAtMs: Long, val durationMin: Double, val distanceKm: Double?, val kcal: Double?, val contentHash: String, val samples: List<RideSample> = emptyList())
    data class Outcome(val ride: ParsedRide? = null, val error: String? = null)

    private fun u32(b: ByteArray, i: Int): Long = (b[i].toLong() and 0xffL) or ((b[i+1].toLong() and 0xffL) shl 8) or ((b[i+2].toLong() and 0xffL) shl 16) or ((b[i+3].toLong() and 0xffL) shl 24)
    private fun u16(b: ByteArray, i: Int): Int = (b[i].toInt() and 0xff) or ((b[i+1].toInt() and 0xff) shl 8)
    // FIT CRC-16：初值0，反射多项式0xA001，按字节逐位计算；只用于完整性校验，不用于安全认证。
    private fun crc16(b: ByteArray, from: Int, toExclusive: Int):Int { var crc=0; for(i in from until toExclusive){ crc = crc xor (b[i].toInt() and 0xff); for(k in 0 until 8){ crc = if((crc and 1)!=0) (crc ushr 1) xor 0xA001 else crc ushr 1 } }; return crc and 0xffff }
    private fun sha256(b: ByteArray):String = MessageDigest.getInstance("SHA-256").digest(b).take(8).joinToString("") { "%02x".format(it) }
    private fun invalid(raw:Long, size:Int):Boolean = when(size){1->raw==0xffL;2->raw==0xffffL;else->raw==0xffffffffL }
    private class Def(val g:Int, val little:Boolean, val fields:List<Triple<Int,Int,Int>>)

    fun inspect(bytes:ByteArray, nowMs:Long, zone:ZoneId=ZoneId.systemDefault()):Outcome {
        if(bytes.isEmpty()||bytes.size>MAX_BYTES) return Outcome(error="文件为空或超过4 MiB上限，本次不读取其它数据")
        if(bytes.size<14||bytes[8]!='.'.code.toByte()||bytes[9]!='F'.code.toByte()||bytes[10]!='I'.code.toByte()||bytes[11]!='T'.code.toByte()) return Outcome(error="不是有效的FIT文件（缺.FIT文件头），未导入")
        val hs=bytes[0].toInt() and 0xff
        if(hs!=12&&hs!=14) return Outcome(error="不支持的FIT头长度，未导入")
        val rawDs=u32(bytes,4)
        if(rawDs<=0L||rawDs>MAX_BYTES||hs.toLong()+rawDs+2L!=bytes.size.toLong()) return Outcome(error="FIT数据长度或尾校验不符，可能文件不完整，未导入")
        val ds=rawDs.toInt()
        if(hs==14 && crc16(bytes,0,12)!=u16(bytes,12)) return Outcome(error="FIT头CRC校验失败，文件可能损坏，未导入")
        if(crc16(bytes,0,hs+ds)!=u16(bytes,hs+ds)) return Outcome(error="FIT内容CRC校验失败，文件可能损坏，未导入")
        val defs=HashMap<Int,Def>();var pos=hs;val end=hs+ds
        var session:Map<Int,Long>?=null
        val rawRecords = ArrayList<Map<Int, Long>>()
        var hasStart=false
        while(pos<end){
            val h=bytes[pos++].toInt() and 0xff;var g:Int;var fields:List<Triple<Int,Int,Int>>
            if((h and 0x80)!=0){val d=defs[h and 0x03]?:return Outcome(error="FIT压缩时间戳引用了未定义消息，未导入");g=d.g;fields=d.fields }
            else if((h and 0x40)!=0){
                val local=h and 0x0f;if(pos+5>end) return Outcome(error="FIT定义消息截断，未导入")
                val little=bytes[pos+1].toInt()==0;if(!little) return Outcome(error="该FIT使用本版尚未支持的大端字段架构，未导入，不猜测数值")
                val gnum=(bytes[pos+2].toInt() and 0xff) or ((bytes[pos+3].toInt() and 0xff) shl 8);val n=bytes[pos+4].toInt() and 0xff;pos+=5;val list=ArrayList<Triple<Int,Int,Int>>();var total=0
                for(i in 0 until n){if(pos+3>end) return Outcome(error="FIT字段定义截断，未导入");val fn=bytes[pos].toInt() and 0xff;val sz=bytes[pos+1].toInt() and 0xff;val bt=bytes[pos+2].toInt() and 0x1f;pos+=3;if(sz<=0||total+sz>65535) return Outcome(error="FIT字段尺寸无效，未导入");list.add(Triple(fn,sz,bt));total+=sz}
                if((h and 0x20)!=0){if(pos>=end) return Outcome(error="FIT开发字段定义截断，未导入");val dn=bytes[pos++].toInt() and 0xff;for(i in 0 until dn){if(pos+3>end) return Outcome(error="FIT开发字段定义截断，未导入");val sz=bytes[pos+1].toInt() and 0xff;if(sz<=0||total+sz>65535) return Outcome(error="FIT开发字段尺寸无效，未导入");pos+=3;list.add(Triple(-1,sz,0));total+=sz}}
                defs[local]=Def(gnum,true,list);continue
            } else {val d=defs[h and 0x0f]?:return Outcome(error="FIT数据引用了未定义消息，未导入");g=d.g;fields=d.fields}
            val d=defs[(if((h and 0x80)!=0) h and 0x03 else h and 0x0f)]!!;val total=fields.sumOf{it.second};if(pos+total>end) return Outcome(error="FIT数据消息截断，未导入")
            if(g==18){if(session!=null) return Outcome(error="FIT含多个session，本版只导入单次骑行文件，未导入");val m=LinkedHashMap<Int,Long>();var off=pos
                for(f in fields){val fn=f.first;val sz=f.second;if(fn>=0&&sz in 1..4){val raw=when{sz==1->bytes[off].toLong() and 0xff;sz==2->bytes[off].toLong() and 0xff or ((bytes[off+1].toLong() and 0xff) shl 8);sz==3->bytes[off].toLong() and 0xff or ((bytes[off+1].toLong() and 0xff) shl 8) or ((bytes[off+2].toLong() and 0xff) shl 16);else->u32(bytes,off)};if(!invalid(raw,sz)||fn==5)m[fn]=raw};off+=sz};if(m.containsKey(2))hasStart=true;session=m}
            if (g == 20) {
                if (rawRecords.size >= 50_000) return Outcome(error="FIT逐点记录超过50000条上限，本次不导入")
                val m = LinkedHashMap<Int, Long>(); var off = pos
                for (f in fields) { val fn=f.first; val sz=f.second; if(fn>=0&&sz in 1..4){ val raw=when{sz==1->bytes[off].toLong() and 0xff;sz==2->bytes[off].toLong() and 0xff or ((bytes[off+1].toLong() and 0xff) shl 8);sz==3->bytes[off].toLong() and 0xff or ((bytes[off+1].toLong() and 0xff) shl 8) or ((bytes[off+2].toLong() and 0xff) shl 16);else->u32(bytes,off)}; if(!invalid(raw,sz)) m[fn]=raw }; off+=sz }
                rawRecords.add(m)
            }
            pos+=total
        }
        if(pos!=end||!hasStart||session==null) return Outcome(error="未找到带开始时间和骑行汇总的单一session，本次不导入（不支持多session/无时间文件）")
        val sport=session[5];if(sport==null||sport!=2L) return Outcome(error="该FIT不是可识别的骑行session，未导入")
        val rawStart=session[2]?:return Outcome(error="缺失骑行开始时间，未导入")
        val start=(rawStart+FIT_EPOCH_UNIX_SECONDS)*1000L
        if(start<=0L||start>nowMs) return Outcome(error="骑行开始时间无效或晚于当前时间，未导入")
        val rawTimer=session[8]?:return Outcome(error="缺失运动计时时长，未导入");val duration=rawTimer/1000.0/60.0
        if(!duration.isFinite()||duration<=0.0||duration>1440.0) return Outcome(error="运动计时时长缺失、为零或超1440分钟，未导入")
        val rawKm=session[9];val km=if(rawKm!=null&&rawKm>0)rawKm/100000.0 else null
        if(km!=null&&( !km.isFinite()||km>1000.0)) return Outcome(error="设备上报距离超1000公里上限，未导入")
        val cal=session[11]?.takeIf{it in 1..100000}?.toDouble()
        val ts=Instant.ofEpochMilli(start).atZone(zone).toLocalDate()
        val hash=sha256(bytes)
        // 只保留逐点时间偏移/距离/心率/踏频/功率/速度；绝不读取经纬度字段0/1，也不保存原始设备名。
        val samples = rawRecords.mapNotNull { m ->
            val stamp = m[253] ?: return@mapNotNull null
            val offset = stamp - rawStart
            if (offset < 0L || offset > rawTimer) return@mapNotNull null
            val d = m[5]?.let { it / 100000.0 }?.takeIf { it.isFinite() && it >= 0.0 && it <= 1000.0 }
            val hr = m[3]?.toInt()?.takeIf { it in 20..300 }
            val cad = m[4]?.toInt()?.takeIf { it in 0..300 }
            val pw = m[7]?.toInt()?.takeIf { it in 0..5000 }
            // 速度：FIT record 字段6，scale 1000（mm/s）→ km/h = raw/1000.0*3.6；越界不采用，缺失保持未知(null)，不补 0。
            val spd = m[6]?.takeIf { it in 0L..200_000L }?.let { it / 1000.0 * 3.6 }?.takeIf { it.isFinite() && it >= 0.0 && it <= 120.0 }
            if (d == null && hr == null && cad == null && pw == null && spd == null) null else RideSample(offset, d, hr, cad, pw, spd)
        }.sortedBy { it.offsetSec }
        return Outcome(ParsedRide(start,Math.round(duration*10000.0)/10000.0,km,cal,hash,samples))
    }
    fun logFor(r: ParsedRide, zone:ZoneId=ZoneId.systemDefault()):WorkoutLog {
        val day=Instant.ofEpochMilli(r.startedAtMs).atZone(zone).toLocalDate().toString()
        return WorkoutLog("igpsport-fit-$day-${r.contentHash}",r.startedAtMs,WorkoutType.CYCLING,0,0,null,r.durationMin,r.distanceKm,r.kcal,"IGPSPORT_FIT")
    }
}
