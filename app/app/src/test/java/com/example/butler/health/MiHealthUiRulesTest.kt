package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test
import java.math.BigDecimal

class MiHealthUiRulesTest {
    private fun n(text:String,left:Int,top:Int,right:Int,bottom:Int)=MiHealthUiRules.TextNode(text,left,top,right,bottom)
    // 全部为明显合成的界面定位夹具，不是从真机复制的测量值。
    private fun screen(top:String="72 次/分",range:String="58-126 次/分",avg:String="82 次/分",resting:String="61 次/分",stamp:String="1月2日 03:04"):List<MiHealthUiRules.TextNode> = listOf(
        n("心率",485,118,595,192),n("日",210,308,249,360),n("周",521,308,560,360),n("月",831,308,870,360),n(top,66,419,1014,550),n(stamp,66,561,1014,610),
        n("今日概览",187,1561,363,1620),n(range,88,1709,540,1797),n(avg,540,1709,992,1797),n("心率范围",88,1808,220,1853),n("平均心率",540,1808,672,1853),n(resting,88,1886,540,1974),n("静息心率",88,1992,220,2037),n("心率区间",187,2207,363,2266)
    )
    @Test fun completeVisibleHeartDayFieldsAreParsedFromTextAndBoundsWithoutRawSamples(){
        val o=MiHealthUiRules.parseHeartDay(screen());assertNull(o.error);val s=o.summary!!
        assertEquals("1月2日 03:04",s.measuredAtLabel);assertEquals(72,s.topBpm);assertEquals(58,s.rangeMinBpm);assertEquals(126,s.rangeMaxBpm);assertEquals(82,s.avgBpm);assertEquals(61,s.restingBpm);assertEquals("MI_HEALTH_UI_HEART_DAY",s.source)
        assertEquals("支持长横线和无空格单位，不把区间当单个读数",77,MiHealthUiRules.parseHeartDay(screen(top="77次/分",range="60—130次/分")).summary!!.topBpm)
    }
    @Test fun incompleteAmbiguousOrWrongPageNeverReturnsPartialSummary(){
        val base=screen()
        for(removed in listOf("今日概览","心率范围","平均心率","静息心率","日","82 次/分","58-126 次/分","1月2日 03:04")){val bad=base.filterNot{it.text==removed};val o=MiHealthUiRules.parseHeartDay(bad);assertNull("缺 "+removed+" 不应返回部分摘要",o.summary);assertNotNull(o.error)}
        assertNull("顶部两个读数歧义",MiHealthUiRules.parseHeartDay(base+n("73 次/分",66,419,1014,550)).summary)
        assertNull("平均读数两个等距候选歧义",MiHealthUiRules.parseHeartDay(base+n("83 次/分",540,1709,992,1797)).summary)
        assertNull(MiHealthUiRules.parseHeartDay(base.filterNot{it.text=="心率"}).summary)
    }
    @Test fun malformedImpossibleOrInconsistentDisplayedValuesAreRejectedNotCoerced(){
        for(s in listOf(screen(top="0 次/分"),screen(top="301 次/分"),screen(top="72.5 次/分"),screen(range="130-60 次/分"),screen(range="58-301 次/分"),screen(avg="50 次/分"),screen(avg="200 次/分"),screen(resting="0 次/分"),screen(stamp="13月2日 03:04"),screen(stamp="1月2日 25:00"))){val o=MiHealthUiRules.parseHeartDay(s);assertNull(o.summary);assertNotNull(o.error)}
    }
    // 下列数值/布局全部为合成的睡眠详情夹具（非真机测量值），位置仅模拟无障碍文本边界。
    private fun sleepDetail(awakeCount:String="3",awakeMin:String="25",remPct:String="20",remH:String="1",remM:String="30",lightPct:String="55",lightH:String="7",lightM:String="45",deepPct:String="25",deepH:String="2",deepM:String="0",eff:String="92.5"):List<MiHealthUiRules.TextNode> = listOf(
        n("清醒",83,419,193,481),n(awakeCount,210,419,237,481),n("次",237,420,273,481),n(awakeMin,891,419,926,481),n("分钟",926,420,998,481),
        n("快速眼动",83,701,303,775),n(remPct,320,701,383,775),n("%",383,714,413,775),n(remH,759,701,786,775),n("小时",786,714,858,775),n(remM,858,701,926,775),n("分钟",926,714,998,775),
        n("浅睡",83,995,193,1069),n(lightPct,210,995,279,1069),n("%",279,1008,309,1069),n(lightH,749,995,784,1069),n("小时",784,1008,856,1069),n(lightM,856,995,926,1069),n("分钟",926,1008,998,1069),
        n("深睡",83,1289,193,1363),n(deepPct,210,1289,280,1363),n("%",280,1302,310,1363),n(deepH,785,1289,819,1363),n("小时",819,1302,891,1363),n(deepM,891,1289,926,1363),n("分钟",926,1302,998,1363),
        n("睡眠效率",83,1633,283,1701),n(eff,83,1712,202,1817),n("%",186,1742,221,1817)
    )
    @Test fun wornSleepDetailParsesStagePercentagesDurationsAndEfficiencyOnlyFromVisibleText(){
        val o=MiHealthUiRules.parseSleepDetail(sleepDetail());assertNull(o.error);val d=o.detail!!
        assertEquals(3,d.awakeCount);assertEquals(25,d.awakeMinutes);assertEquals("MI_HEALTH_UI_SLEEP_DETAIL",d.source)
        assertEquals(0,BigDecimal("20").compareTo(d.rem.percent));assertEquals(90,d.rem.totalMinutes);assertEquals(0,BigDecimal("55").compareTo(d.light.percent));assertEquals(465,d.light.totalMinutes);assertEquals(0,BigDecimal("25").compareTo(d.deep.percent));assertEquals(120,d.deep.totalMinutes)
        assertEquals(0,BigDecimal("92.5").compareTo(d.efficiencyPercent))
    }
    @Test fun sleepDetailMissingAmbiguousOrWrongUnitsNeverReturnsPartialData(){
        val base=sleepDetail()
        for(label in listOf("清醒","快速眼动","浅睡","深睡","睡眠效率")){val o=MiHealthUiRules.parseSleepDetail(base+n(label,40,380,180,405));assertNull("重复标签 "+label+" 应歧义拒绝",o.detail);assertNotNull(o.error)}
        for(text in listOf("3","25","20","%","小时","92.5","睡眠效率")){val o=MiHealthUiRules.parseSleepDetail(base.filterNot{it.text==text});assertNull("缺 "+text+" 不得部分返回",o.detail);assertNotNull(o.error)}
        val swapped=base.map{if(it.text=="次"&&it.top==420)it.copy(text="分钟")else it};assertNull("错误单位不得宽松接受",MiHealthUiRules.parseSleepDetail(swapped).detail)
    }
    @Test fun sleepDetailInvalidNumericsOutOfRangeOrOverOneDayAreRejected(){
        for(s in listOf(sleepDetail(awakeCount="1.5"),sleepDetail(awakeMin="-1"),sleepDetail(remPct="101"),sleepDetail(lightH="1.5"),sleepDetail(deepM="60"),sleepDetail(deepH="25"),sleepDetail(eff="101")) ){val o=MiHealthUiRules.parseSleepDetail(s);assertNull(o.detail);assertNotNull(o.error)}
        assertNull("分项总时长超一天拒绝",MiHealthUiRules.parseSleepDetail(sleepDetail(remH="24",remM="1",lightH="1",lightM="0",deepH="0",deepM="0")).detail)
        assertNull("所有分期为0拒绝",MiHealthUiRules.parseSleepDetail(sleepDetail(remPct="0",remH="0",remM="0",lightPct="0",lightH="0",lightM="0",deepPct="0",deepH="0",deepM="0",eff="0")).detail)
    }
    // 合成顶部夹具：来源字面仅测归类，时长/日期不是任何一晚的真实测量值。
    private fun sleepTop(h:String="8",m:String="15",source:String="小米手环10"):List<MiHealthUiRules.TextNode> = listOf(
        n("睡眠",485,118,595,192),n("2026年1月2日",372,192,669,248),n("日",210,308,249,360),n("周",521,308,560,360),n("月",831,308,870,360),n("全天睡眠",182,419,402,470),
        n(h,83,501,137,633),n("小时",148,534,226,633),n(m,237,501,338,633),n("分钟",349,534,427,633),n("数据来源：",83,633,248,677),n(source,248,633,500,677),
        n("深睡",130,710,202,754),n("浅睡",371,710,443,754),n("快速眼动",613,710,757,754),n("清醒",926,710,998,754)
    )
    @Test fun wearableSleepOverviewParsesVisibleDateTotalDurationAndSourceClassOnly(){
        val o=MiHealthUiRules.parseSleepDayOverview(sleepTop());assertNull(o.error);val v=o.overview!!
        assertEquals("2026年1月2日",v.dateLabel);assertEquals(495,v.totalMinutes);assertEquals(MiHealthUiRules.SleepSourceKind.XIAOMI_BAND,v.sourceKind);assertEquals("MI_HEALTH_UI_SLEEP_OVERVIEW",v.source)
        assertEquals("仅归类不存原始来源",MiHealthUiRules.SleepSourceKind.XIAOMI_BAND,MiHealthUiRules.parseSleepDayOverview(sleepTop(source="小米手环 10")).overview!!.sourceKind)
    }
    @Test fun phoneSourceMissingStageOrInvalidDurationNeverPromotedToWearableSleep(){
        val base=sleepTop()
        for(src in listOf("Redmi Note 12T Pro","未知设备","","小米手环")){val o=MiHealthUiRules.parseSleepDayOverview(sleepTop(source=src));assertNull(o.overview);assertNotNull(o.error)}
        for(text in listOf("小米手环10","全天睡眠","数据来源：","小时","分钟","深睡","快速眼动")){val o=MiHealthUiRules.parseSleepDayOverview(base.filterNot{it.text==text});assertNull(o.overview);assertNotNull(o.error)}
        for(pair in listOf("0" to "0","25" to "0","8" to "60","8.5" to "15","-1" to "15")){val o=MiHealthUiRules.parseSleepDayOverview(sleepTop(h=pair.first,m=pair.second));assertNull(o.overview);assertNotNull(o.error)}
        assertNull("重复小时读数歧义",MiHealthUiRules.parseSleepDayOverview(base+n("9",83,501,137,633)).overview)
    }
}