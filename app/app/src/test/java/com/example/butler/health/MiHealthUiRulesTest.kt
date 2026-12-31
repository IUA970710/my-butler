package com.example.butler.health

import org.junit.Assert.*
import org.junit.Test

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
}
