package com.example.butler.health
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
@RunWith(RobolectricTestRunner::class) @Config(sdk=[35])
class MiHealthUiReadCaptureTest {
 private val ctx get()=ApplicationProvider.getApplicationContext<Context>();private val p get()=ctx.getSharedPreferences("butler_health_v1",Context.MODE_PRIVATE)
 @Before fun reset(){p.edit().clear().commit();assertFalse(MiHealthUiReadCapture.isOptedIn(ctx))}
 private fun n(t:String,l:Int,top:Int,r:Int,b:Int)=MiHealthUiRules.TextNode(t,l,top,r,b)
 private fun top(src:String="小米手环10")=listOf(n("睡眠",485,118,595,192),n("2026年1月2日",372,192,669,248),n("日",210,308,249,360),n("周",521,308,560,360),n("月",831,308,870,360),n("全天睡眠",182,419,402,470),n("8",83,501,137,633),n("小时",148,534,226,633),n("15",237,501,338,633),n("分钟",349,534,427,633),n("数据来源：",83,633,248,677),n(src,248,633,500,677),n("深睡",130,710,202,754),n("浅睡",371,710,443,754),n("快速眼动",613,710,757,754),n("清醒",926,710,998,754))
 private fun detail()=listOf(n("2026年1月2日",372,192,669,248),n("清醒",83,419,193,481),n("3",210,419,237,481),n("次",237,420,273,481),n("25",891,419,926,481),n("分钟",926,420,998,481),n("快速眼动",83,701,303,775),n("20",320,701,383,775),n("%",383,714,413,775),n("1",759,701,786,775),n("小时",786,714,858,775),n("30",858,701,926,775),n("分钟",926,714,998,775),n("浅睡",83,995,193,1069),n("55",210,995,279,1069),n("%",279,1008,309,1069),n("7",749,995,784,1069),n("小时",784,1008,856,1069),n("45",856,995,926,1069),n("分钟",926,1008,998,1069),n("深睡",83,1289,193,1363),n("25",210,1289,280,1363),n("%",280,1302,310,1363),n("2",785,1289,819,1363),n("小时",819,1302,891,1363),n("0",891,1289,926,1363),n("分钟",926,1302,998,1363),n("睡眠效率",83,1633,283,1701),n("92.5",83,1712,202,1817),n("%",186,1742,221,1817))
 @Test fun captureDefaultsOffThenOnlyOptInBandOverviewAndMatchingDetailPersistLocally(){
  val now=System.currentTimeMillis();assertFalse(MiHealthUiReadCapture.ingest(ctx,top()+detail(),now));assertTrue(MiHealthUiReadCapture.heartRecords(ctx).isEmpty()&&MiHealthUiReadCapture.sleepRecords(ctx).isEmpty())
  assertTrue(MiHealthUiReadCapture.setOptedIn(ctx,true));assertFalse("没有顶部手环来源，详情不得单独入库",MiHealthUiReadCapture.ingest(ctx,detail(),now));assertTrue(MiHealthUiReadCapture.sleepRecords(ctx).isEmpty())
  assertFalse(MiHealthUiReadCapture.ingest(ctx,top("Redmi Note 12T Pro"),now+1));assertFalse(MiHealthUiReadCapture.ingest(ctx,detail(),now+2));assertTrue(MiHealthUiReadCapture.sleepRecords(ctx).isEmpty())
  assertTrue(MiHealthUiReadCapture.ingest(ctx,top(),now));assertTrue(MiHealthUiReadCapture.ingest(ctx,detail(),now));assertEquals(1,MiHealthUiReadCapture.sleepRecords(ctx).size);val s=MiHealthUiReadCapture.sleepRecords(ctx).single();assertEquals("2026年1月2日",s.dateLabel);assertEquals(495,s.totalMinutes);assertEquals(3,s.awakeCount);assertEquals(90,s.remMinutes);assertEquals(465,s.lightMinutes);assertEquals(120,s.deepMinutes);assertEquals("92.5",s.efficiencyPercent)
  assertFalse("同详情快照同时间重读幂等不重写",MiHealthUiReadCapture.ingest(ctx,detail(),now));assertEquals(1,MiHealthUiReadCapture.sleepRecords(ctx).size)
  assertTrue(MiHealthUiReadCapture.setOptedIn(ctx,false));assertFalse(MiHealthUiReadCapture.ingest(ctx,top(),now+5));assertFalse(MiHealthUiReadCapture.ingest(ctx,detail(),now+5));assertEquals(1,MiHealthUiReadCapture.sleepRecords(ctx).size)
 }
}