package com.example.butler.ui

import com.example.butler.data.CloudTask
import org.junit.Assert.assertEquals
import org.junit.Test

class FlightReportSelectionTest {
    private fun task(id:String,enabled:Boolean,tags:List<String>,name:String="机票") = CloudTask(id=id,name=name,enabled=enabled,cron="30 21 * * *",tags=tags,windowStart=if("return" in tags)"2027-02-06" else null,windowEnd=if("return" in tags)"2027-02-28" else null)
    @Test fun newlyCreatedCustomReturnTaskShowsReturnReportEvenWithoutLegacyFlightReturnIdOrFlightUnderscoreId(){
        val onlyCustom=task("custom-mybctuux",true,listOf("flight","return","daily"),"返程机票")
        assertEquals("flight_return",flightReportKeyFor(listOf(onlyCustom)))
        assertEquals("旧固定id返程保持兼容", "flight_return",flightReportKeyFor(listOf(task("flight_return",true,listOf("flight","return")))))
    }
    @Test fun disabledReturnOrEnabledOutboundKeepsOldMutualExclusionAndDoesNotSelectStaleReturn(){
        val outbound=task("custom-out",true,listOf("flight","daily"),"机票监控2")
        val ret=task("custom-ret",true,listOf("flight","return"),"返程机票")
        assertEquals("flight",flightReportKeyFor(listOf(outbound,ret)))
        assertEquals("flight",flightReportKeyFor(listOf(ret.copy(enabled=false))))
        assertEquals("flight",flightReportKeyFor(emptyList()))
        assertEquals("flight_return",flightReportKeyFor(listOf(outbound.copy(enabled=false),ret)))
        assertEquals("非机票return标签不误选", "flight",flightReportKeyFor(listOf(task("custom-other",true,listOf("return")))))
    }
}
