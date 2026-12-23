package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar
import java.util.Locale
import java.util.TimeZone

class AutoBookDeliveryEtaTest {

    private fun beijingNow(hour: Int, minute: Int): Long =
        Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"), Locale.CHINA).apply {
            set(2026, Calendar.DECEMBER, 23, hour, minute, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis

    @Test
    fun parseRealMeituanOrderPageForEtaShopAndDish() {
        val lines = listOf(
            "备餐", "骑手配送中", "收餐", "预计11:24送达", "1笔返利", "联系骑手", "联系商家", "申请退款",
            "骑手正在送货", "距你", "316m", "|", "3分钟",
            "示例汤粉店（测试店）",
            "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）",
            "拼单价", "¥10.2", "默认+河粉+猪肉丸+卤蛋", "x", "1", "实付", "¥10.2"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(11, 15))!!
        assertEquals("示例汤粉店（测试店）", e.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", e.dish)
        assertEquals("预计11:24送达", e.etaText)
        assertEquals("骑手距你 316m · 3分钟", e.riderInfo)
        assertTrue(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 15)))
        assertTrue(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 34)))
        assertFalse(AutoBookDeliveryEta.isVisible(e, beijingNow(11, 35)))
    }

    @Test
    fun recommendationCardWithoutOrderStateIsIgnored() {
        val lines = listOf("约25分钟送达", "1.8km", "白姐·隆江猪脚饭·原味汤粉（新澳大道店）", "热销600+")
        assertNull(AutoBookDeliveryEta.parse(lines, beijingNow(11, 15)))
    }

    @Test
    fun relativeMinutesEtaAndCrossMidnightClock() {
        val rel = AutoBookDeliveryEta.parse(listOf("预计10分钟后送达", "骑手正在送货"), beijingNow(11, 15))!!
        assertEquals(beijingNow(11, 25), rel.etaAtMs)
        val cross = AutoBookDeliveryEta.parse(listOf("预计00:10送达", "骑手正在送货"), beijingNow(23, 50))!!
        val nextDay = Calendar.getInstance(TimeZone.getTimeZone("Asia/Shanghai"), Locale.CHINA).apply {
            timeInMillis = cross.etaAtMs
        }
        assertEquals(24, nextDay.get(Calendar.DAY_OF_MONTH))
        assertEquals(0, nextDay.get(Calendar.HOUR_OF_DAY))
        assertEquals(10, nextDay.get(Calendar.MINUTE))
    }

    @Test
    fun parseJdOcrOrderDetailLineAndIgnoreLateDeadline() {
        // 真机 2026-12-23 京东订单详情页（Taro 自绘，无障碍树全空）截图文本；18:59 是准时宝最晚时限，不是预计送达。
        val lines = listOf(
            "18:38", "今天 18:49 预计送达", "全职骑手 备餐完成，全职骑手取餐中",
            "准时宝 保障中，送达时间晚于18:59，可获4元优惠券", "更多", "催单", "申请退款", "联系商家", "联系骑手",
            "超级月卡 本单省¥0.81", "累计已省225.67元，剩余26张可用"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(18, 38), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("今天 18:49 预计送达", e.etaText)
        assertEquals(beijingNow(18, 49), e.etaAtMs)
        assertEquals(AutoBookDeliveryEta.JD_PKG, e.pkg)
        assertEquals("", e.shop)
        assertTrue(AutoBookDeliveryEta.supports(AutoBookDeliveryEta.JD_PKG))
        assertTrue(AutoBookDeliveryEta.supports(AutoBookDeliveryEta.MEITUAN_PKG))
        assertFalse(AutoBookDeliveryEta.supports("com.tencent.mm"))
    }

    @Test
    fun parseJdOcrSplitTimeAndLabelOrLabelFirst() {
        val split = AutoBookDeliveryEta.parse(
            listOf("今天 18:49", "预计送达", "备餐完成", "联系骑手"),
            beijingNow(18, 38), AutoBookDeliveryEta.JD_PKG
        )!!
        assertEquals("今天 18:49 预计送达", split.etaText)
        assertEquals(beijingNow(18, 49), split.etaAtMs)

        val after = AutoBookDeliveryEta.parse(
            listOf("预计送达", "今天18:49", "全职骑手取餐中"),
            beijingNow(18, 38), AutoBookDeliveryEta.JD_PKG
        )!!
        assertEquals(beijingNow(18, 49), after.etaAtMs)

        assertNull(
            AutoBookDeliveryEta.parse(
                listOf("送达时间晚于18:59，可获4元优惠券", "备餐完成"),
                beijingNow(18, 38), AutoBookDeliveryEta.JD_PKG
            )
        )
    }

    @Test
    fun parseJdOcrScrolledPageGetsShopAndDishes() {
        // 真机 2026-12-23 下滑后的京东订单详情页 OCR 文本（导航栏吸顶给出预计送达，页面主体是店名+菜品+金额）。
        val lines = listOf(
            "18:44", "今天18:49 预计送达", "备注信息 放门口就好了，不用敲门，谢谢。", "配送骑手/支付方式等 v",
            "外卖", "示例面馆·招牌烩面示例店", "进店 >", "周边晚餐粉面第6名",
            "麻油", "到手¥0.24", "¥0.5", "3克（3克）", "数量×1",
            "鸡蛋炒手擀面", "到手¥12.25", "¥24.8", "小份（1人份）", "数量×1",
            "商品总价", "¥25.3", "打包费", "¥1", "运费", "¥2.5",
            "超级月卡", "- ¥0.81", "优惠券", "- ¥12", "合计 共减¥12.81(超级月卡省0.81元) ¥15.99", "点击收起"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(18, 44), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("今天18:49 预计送达", e.etaText)
        assertEquals(beijingNow(18, 49), e.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", e.shop)
        assertEquals("麻油、鸡蛋炒手擀面", e.dish)
    }

    @Test
    fun parseJdOcrShopTagMergedAndDishWithPriceOnOneLine() {
        val lines = listOf(
            "预计送达 今天 19:05", "备餐完成",
            "外卖 兰州拉面（万达店） 进店", "周边晚餐粉面第2名",
            "牛肉拉面 到手¥15.8", "¥20", "数量×1", "商品总价 ¥15.8"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("预计送达 今天 19:05", e.etaText)
        assertEquals("兰州拉面（万达店）", e.shop)
        assertEquals("牛肉拉面", e.dish)
    }

    @Test
    fun parseScrolledJdPageWithoutEtaReturnsPartialOrderInfo() {
        // 用户滑到菜品区后首屏不再含预计送达：仍能取店名/菜品用于流水回填。
        val lines = listOf(
            "外卖", "示例面馆·招牌烩面示例店", "进店 >", "周边晚餐粉面第6名",
            "麻油", "到手¥0.24", "3克（3克）", "数量×1",
            "鸡蛋炒手擀面", "到手¥12.25", "小份（1人份）", "数量×1",
            "商品总价", "¥25.3", "打包费", "¥1", "合计 ¥15.99"
        )
        assertNull(AutoBookDeliveryEta.parse(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG))
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertEquals("麻油、鸡蛋炒手擀面", p.dish)
        assertNull(AutoBookDeliveryEta.parseOrder(listOf("麻辣烫", "¥12", "立即购买"), beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun parseJdOcrNoisyTagBordersPickCleanShopName() {
        // 真机 OCR 行序：店名行首多出「]」，外卖标签行首多出「|」且紧挨「进店>」，不能把标签当店名。
        val lines = listOf(
            "く订单已完成", "配送骑手/支付方式等v", "]示例面馆 · 招牌烩面示例店", "|外卖", "进店>",
            "周边晚餐粉面第6名", "到手¥0,24", "麻油", "¥0.5", "3克（3克）", "数量×1",
            "到手¥12.25", "鸡蛋炒手擀面", "商品总价", "¥25.3", "合计 ¥15.99"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertTrue(p.dish.contains("麻油"))
        assertTrue(p.dish.contains("鸡蛋炒手擀面"))
    }

    @Test
    fun parseJdRealFrameWithoutTakeoutTagAndWithLeadingArtifact() {
        // 真机 OCR 有时漏掉「外卖」小标签，店名行首多读出一个「到」；靠打包费仍判定为外卖单并还原店名。
        val lines = listOf(
            "く订单已完成", "订单信息", "准时保 已按时送达。保障已结束。", "配送地址 示例市示例区示例路1号", "复制", "查看",
            "配送骑手/支付方式等v", "到示例面馆·招牌烩面示例店", "进店>", "周边晚餐粉面第6名",
            "到手¥0.24", "麻油", "¥0.5", "3克（3克）", "数量 x1", "到手¥12.25", "鸡蛋炒手擀面", "个",
            "商品总价", "¥25.3", "打包费", "¥1", "运费", "¥2.5", "超级月卡", "-¥0.81", "优惠券", "-¥12",
            "台计", "共减¥12.81(超级月卡省0.81元)¥15.99"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertEquals("麻油、鸡蛋炒手擀面", p.dish)
    }

    @Test
    fun parseJdTailOnlyWithoutShopDoesNotGuessDish() {
        // 只滑到页尾（金额/收起）时没看到店名：不能把「订单已完成」这类状态文案当菜名。
        val lines = listOf("く订单已完成", "外卖", "商品总价", "¥25.3", "打包费", "¥1", "合计 ¥15.99", "点击收起>", "快速解决问题")
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun parseJdNonFoodOrderIsIgnored() {
        // 京东商超/快递单也走同一自绘页：有「订单已完成/进店/到手/商品总价」，但没有外卖信号，不能误认成外卖。
        val lines = listOf(
            "订单已完成", "骑手已将包裹送至家门口 查看送达照片", "配送地址 某某小区 3 栋",
            "示例滤芯专营店", "进店 >", "超级补贴券", "到手¥99", "商品总价", "合计 ¥99"
        )
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun mergePartialKeepsSavedEtaAndFillsDish() {
        val saved = DeliveryEta(
            AutoBookDeliveryEta.JD_PKG, "示例面馆·招牌烩面示例店", "",
            "今天 18:49 预计送达", beijingNow(18, 49), "", beijingNow(18, 40)
        )
        val partial = DeliveryEta(AutoBookDeliveryEta.JD_PKG, "示例面馆·招牌烩面示例店", "麻油、鸡蛋炒手擀面", "", 0L, "", beijingNow(18, 50))
        val merged = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, partial, beijingNow(18, 50))
        assertEquals(saved.etaAtMs, merged.etaAtMs)
        assertEquals("今天 18:49 预计送达", merged.etaText)
        assertEquals("麻油、鸡蛋炒手擀面", merged.dish)
        // 无有效已保存送达时保持偏量结果，不臆造时间。
        val alone = AutoBookDeliveryEta.mergePartial(null, AutoBookDeliveryEta.JD_PKG, partial, beijingNow(18, 50))
        assertEquals(0L, alone.etaAtMs)
        assertEquals("麻油、鸡蛋炒手擀面", alone.dish)
    }

    @Test
    fun evidenceSignatureStableForSamePage() {
        val a = listOf("支付成功", "交易成功", "¥10.19", "美团月付")
        assertEquals(AutoBookRules.evidenceOf(a), AutoBookRules.evidenceOf(a + "支付成功"))
        assertNotNull(AutoBookRules.evidenceOf(a))
    }
}
