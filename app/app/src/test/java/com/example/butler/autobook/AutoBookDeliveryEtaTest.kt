package com.example.butler.autobook

import com.example.butler.health.MealPortion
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
            "拼单价", "¥10.5", "默认+河粉+猪肉丸+卤蛋", "x", "1", "实付", "¥10.5"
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
        val lines = listOf("约25分钟送达", "1.8km", "示例餐馆（示例路店）", "热销600+")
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
        // 自绘订单详情页（无障碍树全空）OCR 文本；19:30 是准时宝最晚时限，不是预计送达。
        val lines = listOf(
            "19:05", "今天 19:20 预计送达", "全职骑手 备餐完成，全职骑手取餐中",
            "准时宝 保障中，送达时间晚于19:30，可获4元优惠券", "更多", "催单", "申请退款", "联系商家", "联系骑手",
            "超级月卡 本单省¥1.00", "累计已省示例金额，剩余26张可用"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(19, 5), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("今天 19:20 预计送达", e.etaText)
        assertEquals(beijingNow(19, 20), e.etaAtMs)
        assertEquals(AutoBookDeliveryEta.JD_PKG, e.pkg)
        assertEquals("", e.shop)
        assertTrue(AutoBookDeliveryEta.supports(AutoBookDeliveryEta.JD_PKG))
        assertTrue(AutoBookDeliveryEta.supports(AutoBookDeliveryEta.MEITUAN_PKG))
        assertFalse(AutoBookDeliveryEta.supports("com.tencent.mm"))
    }

    @Test
    fun parseJdOcrSplitTimeAndLabelOrLabelFirst() {
        val split = AutoBookDeliveryEta.parse(
            listOf("今天 19:20", "预计送达", "备餐完成", "联系骑手"),
            beijingNow(19, 5), AutoBookDeliveryEta.JD_PKG
        )!!
        assertEquals("今天 19:20 预计送达", split.etaText)
        assertEquals(beijingNow(19, 20), split.etaAtMs)

        val after = AutoBookDeliveryEta.parse(
            listOf("预计送达", "今天19:20", "全职骑手取餐中"),
            beijingNow(19, 5), AutoBookDeliveryEta.JD_PKG
        )!!
        assertEquals(beijingNow(19, 20), after.etaAtMs)

        assertNull(
            AutoBookDeliveryEta.parse(
                listOf("送达时间晚于19:30，可获4元优惠券", "备餐完成"),
                beijingNow(19, 5), AutoBookDeliveryEta.JD_PKG
            )
        )
    }

    @Test
    fun parseJdOcrScrolledPageGetsShopAndDishes() {
        // 下滑后的自绘订单详情页 OCR 文本（导航栏吸顶给出预计送达，页面主体是店名+菜品+金额）。
        val lines = listOf(
            "19:10", "今天19:20 预计送达", "备注信息 示例备注", "配送骑手/支付方式等 v",
            "外卖", "示例面馆·招牌烩面示例店", "进店 >", "周边晚餐粉面第6名",
            "示例配料", "到手¥0.50", "¥0.6", "3克（3克）", "数量×1",
            "示例炒面", "到手¥12.00", "¥24.00", "小份（1人份）", "数量×1",
            "商品总价", "¥25.00", "打包费", "¥1", "运费", "¥2.5",
            "超级月卡", "- ¥1.00", "优惠券", "- ¥13", "合计 共减¥14.00(超级月卡省1.00元) ¥18.80", "点击收起"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(19, 10), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("今天19:20 预计送达", e.etaText)
        assertEquals(beijingNow(19, 20), e.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", e.shop)
        assertEquals("示例配料、示例炒面", e.dish)
    }

    @Test
    fun parseJdOcrShopTagMergedAndDishWithPriceOnOneLine() {
        val lines = listOf(
            "预计送达 今天 19:40", "备餐完成",
            "外卖 兰州拉面（示例店） 进店", "周边晚餐粉面第2名",
            "牛肉拉面 到手¥15.5", "¥20", "数量×1", "商品总价 ¥15.5"
        )
        val e = AutoBookDeliveryEta.parse(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("预计送达 今天 19:40", e.etaText)
        assertEquals("兰州拉面", e.shop)
        assertEquals("牛肉拉面", e.dish)
    }

    @Test
    fun parseScrolledJdPageWithoutEtaReturnsPartialOrderInfo() {
        // 用户滑到菜品区后首屏不再含预计送达：仍能取店名/菜品用于流水回填。
        val lines = listOf(
            "外卖", "示例面馆·招牌烩面示例店", "进店 >", "周边晚餐粉面第6名",
            "示例配料", "到手¥0.50", "3克（3克）", "数量×1",
            "示例炒面", "到手¥12.00", "小份（1人份）", "数量×1",
            "商品总价", "¥25.00", "打包费", "¥1", "合计 ¥18.80"
        )
        assertNull(AutoBookDeliveryEta.parse(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertEquals("示例配料、示例炒面", p.dish)
        assertNull(AutoBookDeliveryEta.parseOrder(listOf("麻辣烫", "¥12", "立即购买"), beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun parseJdOcrNoisyTagBordersPickCleanShopName() {
        // OCR 行序：店名行首多出「]」，外卖标签行首多出「|」且紧挨「进店>」，不能把标签当店名。
        val lines = listOf(
            "く订单已完成", "配送骑手/支付方式等v", "]示例面馆 · 招牌烩面示例店", "|外卖", "进店>",
            "周边晚餐粉面第6名", "到手¥0,50", "示例配料", "¥0.6", "3克（3克）", "数量×1",
            "到手¥12.00", "示例炒面", "商品总价", "¥25.00", "合计 ¥18.80"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertTrue(p.dish.contains("示例配料"))
        assertTrue(p.dish.contains("示例炒面"))
    }

    @Test
    fun parseJdRealFrameWithoutTakeoutTagAndWithLeadingArtifact() {
        // OCR 有时漏掉「外卖」小标签，店名行首多读出一个「到」；靠打包费仍判定为外卖单并还原店名。
        val lines = listOf(
            "く订单已完成", "订单信息", "准时保 已按时送达。保障已结束。", "配送地址 示例市示例区示例路1号", "复制", "查看",
            "配送骑手/支付方式等v", "到示例面馆·招牌烩面示例店", "进店>", "周边晚餐粉面第6名",
            "到手¥0.50", "示例配料", "¥0.6", "3克（3克）", "数量 x1", "到手¥12.00", "示例炒面", "个",
            "商品总价", "¥25.00", "打包费", "¥1", "运费", "¥2.5", "超级月卡", "-¥1.00", "优惠券", "-¥13",
            "台计", "共减¥14.00(超级月卡省1.00元)¥18.80"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(0L, p.etaAtMs)
        assertEquals("示例面馆·招牌烩面示例店", p.shop)
        assertEquals("示例配料、示例炒面", p.dish)
    }

    @Test
    fun parseJdTailOnlyWithoutShopDoesNotGuessDish() {
        // 只滑到页尾（金额/收起）时没看到店名：不能把「订单已完成」这类状态文案当菜名。
        val lines = listOf("く订单已完成", "外卖", "商品总价", "¥25.00", "打包费", "¥1", "合计 ¥18.80", "点击收起>", "快速解决问题")
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun parseJdNonFoodOrderIsIgnored() {
        // 京东商超/快递单也走同一自绘页：有「订单已完成/进店/到手/商品总价」，但没有外卖信号，不能误认成外卖。
        val lines = listOf(
            "订单已完成", "骑手已将包裹送至家门口 查看送达照片", "配送地址 某某小区 3 栋",
            "示例滤芯专营店", "进店 >", "超级补贴券", "到手¥99", "商品总价", "合计 ¥99"
        )
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun mergePartialKeepsSavedEtaAndFillsDish() {
        val saved = DeliveryEta(
            AutoBookDeliveryEta.JD_PKG, "示例面馆·招牌烩面示例店", "",
            "今天 19:20 预计送达", beijingNow(19, 20), "", beijingNow(19, 15)
        )
        val partial = DeliveryEta(AutoBookDeliveryEta.JD_PKG, "示例面馆·招牌烩面示例店", "示例配料、示例炒面", "", 0L, "", beijingNow(19, 25))
        val merged = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, partial, beijingNow(19, 25))
        assertEquals(saved.etaAtMs, merged.etaAtMs)
        assertEquals("今天 19:20 预计送达", merged.etaText)
        assertEquals("示例配料、示例炒面", merged.dish)
        // 无有效已保存送达时保持偏量结果，不臆造时间。
        val alone = AutoBookDeliveryEta.mergePartial(null, AutoBookDeliveryEta.JD_PKG, partial, beijingNow(19, 25))
        assertEquals(0L, alone.etaAtMs)
        assertEquals("示例配料、示例炒面", alone.dish)
    }

    @Test
    fun desktopOcrWithIslandReadbackNeverPollutesDish() {
        // 退回桌面后全屏 OCR 读到灵动岛自身卡片 + 桌面图标：不是订单页，不能把图标名当菜品。
        val lines = listOf(
            "18:12", "今天18:45预计迭达·还剩32分钟", "今天18:45 预计送达·还剩32分钟",
            "骑手正在送货", "店铺:A示例面馆·羊内烩面示例店", "菜品:示例饺子", "X",
            "相册", "计算器", "系统应用", "手机管家", "全融理财", "嘿呼哩", "京东", "微信", "美团外卖"
        )
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 12), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun jdHomepageTakeoutEntranceWithShopRecommendationNeverBackfills() {
        // 京东首页「秒送外卖」入口 + 推荐商家「进店」按钮不是订单页，绝不能解析出店名回填历史流水。
        val lines = listOf(
            "客戶服务", "地址", "设置", "钻石会员", "PLUS会员", "秒送外卖", "京豆", "优惠券",
            "推荐商家", "示例麻辣烫(示例广场店)", "进店 >", "周边晚餐粉面第6名"
        )
        assertNull(AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 30), AutoBookDeliveryEta.JD_PKG))
    }

    @Test
    fun meituanRiderStatusNeverBecomesDishName() {
        val lines = listOf(
            "预计23:01送达", "骑手正赶往商家", "金牌手抓饼·烤冷面·小吃（示例店）",
            "骑手正赶往商家", "联系骑手", "申请退款",
            "手抓饼+鸡蛋+鸡柳+烤冷面+...", "默认+不加酱+冷面酱", "x1", "实付", "¥11.34"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(22, 45), AutoBookDeliveryEta.MEITUAN_PKG)!!
        assertEquals("金牌手抓饼·烤冷面·小吃（示例店）", p.shop)
        assertEquals("手抓饼+鸡蛋+鸡柳+烤冷面+...", p.dish)
    }

    @Test
    fun imagePromoSlogansNeverBecomeJdDishNames() {
        // 商品宣传图内的味觉口号（「鹽得香」「鮮香庭辣」）不得进菜品/商户字段。
        val lines = listOf(
            "今天12:30预计送达", "示例炒米粉(示例店)", "进店 >",
            "麻辣香锅炒米粉", "鹽得香", "鮮香庭辣", "新鲜现炒秘制招牌香辣炒米粉",
            "商品总价", "¥16.08", "打包费", "¥1.00"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(12, 19), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("示例炒米粉", p.shop)
        assertEquals("麻辣香锅炒米粉", p.dish)
        assertFalse(p.dish.contains("得香"))
        assertFalse(p.dish.contains("庭辣"))
    }

    @Test
    fun navigationCardTextNeverBecomesJdShopOrDish() {
        // 系统导航/地图卡片的文字（-新店、高速、腾讯地图、去使用）不是订单店名或菜品。
        val noise = listOf(
            "今天18:55预计送达", "-新店", "惠深沿海高速", "腾讯地图", "去使用",
            "商品总价", "¥18.43"
        )
        val p = AutoBookDeliveryEta.parseOrder(noise, beijingNow(18, 20), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("", p.shop)
        assertEquals("", p.dish)
        assertTrue(AutoBookDeliveryEta.isOcrNoiseMerchant("-新店 · 惠深沿海高速、腾讯地图、去使用"))
        assertFalse(AutoBookDeliveryEta.isOcrNoiseMerchant("黄大妈超级木桶饭 · 牛腩土豆饭"))
        val real = listOf(
            "今天18:55预计送达", "黄大妈超级木桶饭", "进店 >", "牛腩土豆饭",
            "商品总价", "¥18.43", "打包费", "¥1.00"
        )
        val q = AutoBookDeliveryEta.parseOrder(real, beijingNow(18, 20), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("黄大妈超级木桶饭", q.shop)
        assertEquals("牛腩土豆饭", q.dish)
    }

    @Test
    fun evidenceSignatureStableForSamePage() {
        val a = listOf("支付成功", "交易成功", "¥10.50", "美团月付")
        assertEquals(AutoBookRules.evidenceOf(a), AutoBookRules.evidenceOf(a + "支付成功"))
        assertNotNull(AutoBookRules.evidenceOf(a))
    }

    @Test
    fun meituanBareShopNameAfterGoodsHeadingAndPaidDishesOnly() {
        // 真机 12-26 午间订单页树：真实店名紧跟「商品费用」且无（分店）后缀；¥0 赠品/规格/数量/推荐广告都不算菜品。
        val lines = listOf(
            "12:10-12:25预计送达", "骑手正在送货", "12:10-12:25 预计送达", "放心吃", ":",
            "食品安全、撒漏错送等商品问题保障中", "申请", "更多", "申请售后", "联系骑手", "联系商家", "再来一单",
            "订单信息", "期望时间", "立即配送", "配送地址", "示例小区 (二单元)",
            "备注信息", "放门口就好了，不用敲门，谢谢", "商品费用",
            "做不好渔粉就回成都", "收藏",
            "汤粉不分离", "¥", "0", "1人份", "x", "1",
            "五谷麻辣鱼粉", "¥", "28.38", "1人份，煎蛋，巴沙鱼（无刺），中辣", "x", "1",
            "煎蛋🍳", "¥", "3.5", "1人份", "x", "1",
            "打包费", "¥", "1", "放心吃", "商家赠送", "已用1张美团红包", "- ", "¥", "14", "合计", "已优惠16.6元", "¥", "18.88",
            "点击收起", "更多推荐", "配送¥3", "39分钟", "松鼠便利（示例店）", "4.8", "分", "月售9999+",
            "金牌手抓饼·烤冷面·小吃（示例店）", "月售9999+", "¥", "28"
        )
        val e = AutoBookDeliveryEta.parseOrder(lines, beijingNow(12, 14), AutoBookDeliveryEta.MEITUAN_PKG)!!
        assertEquals("做不好渔粉就回成都", e.shop)
        assertEquals("五谷麻辣鱼粉、煎蛋", e.dish)
        assertEquals("12:25预计送达", e.etaText)
        assertEquals(beijingNow(12, 25), e.etaAtMs)
        assertFalse(e.shop.contains("松鼠") || e.dish.contains("月售") || e.shop.contains("金牌"))
    }

    @Test
    fun meituanRecommendationCardsAfterMoreRecommendNeverBecomeShopOrDish() {
        val lines = listOf(
            "预计12:25送达", "骑手正在送货", "更多推荐", "松鼠便利（示例店）", "4.8", "分", "月售9999+",
            "金牌手抓饼·烤冷面·小吃（示例店）", "金牌手抓饼·烤冷面·小吃（示例店）", "月售9999+"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(12, 14), AutoBookDeliveryEta.MEITUAN_PKG)!!
        assertEquals(beijingNow(12, 25), p.etaAtMs)
        assertEquals("", p.shop)
        assertEquals("", p.dish)
    }

    @Test
    fun changedEtaIsANewOrderAndNeverInheritsOldShopOrDish() {
        val old = DeliveryEta(
            AutoBookDeliveryEta.MEITUAN_PKG, "金牌手抓饼·烤冷面·小吃（示例店）", "手抓饼+鸡蛋+鸡柳+烤冷面",
            "预计12:30送达", beijingNow(12, 30), "", beijingNow(12, 10)
        )
        val fresh = DeliveryEta(AutoBookDeliveryEta.MEITUAN_PKG, "", "", "12:25预计送达", beijingNow(12, 25), "", beijingNow(12, 14))
        val merged = AutoBookDeliveryEta.mergePartial(old, AutoBookDeliveryEta.MEITUAN_PKG, fresh, beijingNow(12, 14))
        assertEquals("", merged.shop)
        assertEquals("", merged.dish)
        assertEquals(beijingNow(12, 25), merged.etaAtMs)
        // 同一单（预计送达时刻相同）本屏只读到时间时，仍保留已确认的店名/菜品。
        val sameOrder = old.copy(etaAtMs = beijingNow(12, 25), etaText = "12:25预计送达")
        val kept = AutoBookDeliveryEta.mergePartial(sameOrder, AutoBookDeliveryEta.MEITUAN_PKG, fresh.copy(shop = "做不好渔粉就回成都", dish = ""), beijingNow(12, 14))
        assertEquals("做不好渔粉就回成都", kept.shop)
        assertEquals("手抓饼+鸡蛋+鸡柳+烤冷面", kept.dish)
    }

    @Test
    fun promoCompositeMerchantIsRecognizedAsNoiseAndCorrectMerchantIsNot() {
        assertTrue(AutoBookDeliveryEta.isOcrNoiseMerchant("松鼠便利 · 月售9999+"))
        assertTrue(AutoBookDeliveryEta.isOcrNoiseMerchant("金牌手抓饼·烤冷面·小吃（示例店） · 月售9999+"))
        assertFalse(AutoBookDeliveryEta.isOcrNoiseMerchant("做不好渔粉就回成都 · 五谷麻辣鱼粉、煎蛋"))
        assertFalse(AutoBookDeliveryEta.isOcrNoiseMerchant("花小小新疆米粉 · 麻辣香锅炒米粉"))
        // 已落库的同店名作菜品/含月售商户均视为污染，启动恢复与合并都不再继承。
        val polluted = DeliveryEta(
            AutoBookDeliveryEta.MEITUAN_PKG, "金牌手抓饼·烤冷面·小吃（示例店）", "金牌手抓饼·烤冷面·小吃（示例店）",
            "12:25预计送达", beijingNow(12, 25), "", beijingNow(12, 14)
        )
        assertTrue(AutoBookDeliveryEta.isPollutedEta(polluted))
        val fresh = DeliveryEta(AutoBookDeliveryEta.MEITUAN_PKG, "", "", "12:25预计送达", beijingNow(12, 25), "", beijingNow(12, 14))
        val cleared = AutoBookDeliveryEta.mergePartial(polluted, AutoBookDeliveryEta.MEITUAN_PKG, fresh, beijingNow(12, 14))
        assertEquals("", cleared.shop)
        assertEquals("", cleared.dish)
        val good = DeliveryEta(
            AutoBookDeliveryEta.MEITUAN_PKG, "做不好渔粉就回成都", "五谷麻辣鱼粉、煎蛋",
            "12:25预计送达", beijingNow(12, 25), "", beijingNow(12, 14)
        )
        assertFalse(AutoBookDeliveryEta.isPollutedEta(good))
    }

    @Test
    fun jdRealOcrBadgeNoiseAndBracketedDishWithSoupSeparateOption() {
        // 真机 12-27 订单页：树零文本走 OCR；黄色「外卖」角标被读成前导 e；菜品带方括号与「汤面分离」，随后才是规格大份。
        val lines = listOf(
            "今天11:35预计送达",
            "订单编号 0000000000000000", "备注信息 示例备注", "发票信息/配送骑手等 v",
            "e兰州牛肉拉面(中海店)", "进店 >", "示例街道拉面第3名",
            "[麻辣牛肉面<]汤面分离", "到手¥12.68", "¥24.5", "大份", "数量 x1",
            "商品总价", "¥24.5", "打包费", "¥1", "运费", "¥2.5", "超级月卡", "-¥0.82", "优惠券", "-¥11",
            "合计", "共减¥11.82(超级月卡省0.82元)", "¥16.18", "点击收起", "快速解决问题", "你可能还喜欢"
        )
        val e = AutoBookDeliveryEta.parseOrder(lines, beijingNow(11, 23), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("兰州牛肉拉面", e.shop)
        assertEquals("麻辣牛肉面", e.dish)
        assertEquals("今天11:35预计送达", e.etaText)
        assertEquals(beijingNow(11, 35), e.etaAtMs)
        // OCR 把菜名与到手价并成一行时同样只保留核心菜名；角标/规格/包装选项一律不进最终字段。
        val merged = lines.map { if (it == "[麻辣牛肉面<]汤面分离") "[麻辣牛肉面<]汤面分离 到手¥12.68" else it }
        val m = AutoBookDeliveryEta.parseOrder(merged, beijingNow(11, 23), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("兰州牛肉拉面", m.shop)
        assertEquals("麻辣牛肉面", m.dish)
    }

    @Test
    fun jdDishSizeTokensNeverBecomeDishWhenNoRealDishIsVisible() {
        val lines = listOf(
            "今天11:35预计送达", "e兰州牛肉拉面(中海店)", "进店 >", "示例街道拉面第3名",
            "大份", "中份", "小份", "标准份", "商品总价", "¥24.5"
        )
        val e = AutoBookDeliveryEta.parseOrder(lines, beijingNow(11, 23), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("兰州牛肉拉面", e.shop)
        assertEquals("", e.dish)
    }

    @Test
    fun jdV253RealOcrBadgeNoiseAndMeatGlyphVariantsAllEndAtExactFinalFields() {
        // v253 真机新抓原文：同一订单的离线 OCR 对黄标签和肉字有多种误读；无论哪种形态，最终字段必须精确。
        val shopVariants = listOf(
            "e兰州牛肉拉面(中海店)",             // v252 旧现场：小写 e 前导
            "外到兰州牛肉拉面(中海店)",           // v253 主对话实测：中文前缀噪声
            "a兰州牛肉内拉面(中海店)",           // v253 原文：小写 a 前导 + 多读一个内
            "A兰州牛內拉面(中海店)",             // v253 原文：大写 A 前导 + 肉误作內
            "兰州牛内拉面(中海)",                // v253 原文：无前缀；肉误作内，且括号分店名不完整
            "外卖 兰州牛肉拉面（中海店）",         // 正常：标签识别正确
            "|外卖 |兰州牛内拉面(中海)"            // v253 原文：标签与店名同行，残留竖线/空格且肉误作内、分店缺字
        )
        val dishVariants = listOf("[麻辣牛肉面<]汤面分离", "[麻辣牛内面<]汤面分离", "[麻辣牛內面<]汤面分离")
        for (rawShop in shopVariants) for (rawDish in dishVariants) {
            // 模拟下滑后的订单中段：无预计送达，仍有配送态/打包费与菜品价格；不含真实订单号/地址。
            val lines = listOf(
                "发票信息个人〉", "配送骑手/支付方式等v", rawShop, "进店>", "到手¥12.68",
                rawDish, "24.5", "大份", "数量x1", "商品总价", "424.5", "打包费", "运费", "¥2."
            )
            val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(12, 0), AutoBookDeliveryEta.JD_PKG)!!
            assertEquals("raw shop=$rawShop", "兰州牛肉拉面", p.shop)
            assertEquals("raw dish=$rawDish", "麻辣牛肉面", p.dish)
            assertEquals(0L, p.etaAtMs)
        }
    }

    @Test
    fun jdRealBrandNamesAreNotMangledByBadgeNoiseCleanup() {
        for ((raw, expected) in listOf("KFC炸鸡(示例店)" to "KFC炸鸡", "外婆家(示例店)" to "外婆家")) {
            val lines = listOf("今天12:10预计送达", raw, "进店 >", "示例配料", "到手¥12.00", "商品总价", "¥12")
            val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(12, 0), AutoBookDeliveryEta.JD_PKG)!!
            assertEquals("raw shop=$raw", expected, p.shop)
            assertEquals("示例配料", p.dish)
        }
    }

    @Test
    fun jdStructuredPortionsKeepCountsSpecsGramsWhileDisplayNamesStayClean() {
        // 用户逐项校准的蒸鲜香小笼包订单形态（脱敏合成行）：三菜、名称含（6个）、数量与克重拆行。
        val lines = listOf(
            "外卖", "示例粥铺·小笼包", "进店 >", "示例街道小吃第1名",
            "五香茶叶蛋", "到手¥3.00", "¥3.00", "30克（60克）", "数量×2",
            "前腿肉鲜肉小笼包（6个）", "到手¥8.00", "¥8.00", "200克", "数量×1",
            "川味牛肉小笼包（6个）", "到手¥8.00", "¥8.00", "200克", "数量×1",
            // 调料即便作为独立行出现也不计主菜品/营养份量（用户校准口径）。
            "醋", "到手¥0.00", "¥0.00", "数量×1",
            "麻油", "到手¥0.00", "¥0.00", "数量×1",
            "蘸料", "到手¥0.00", "¥0.00", "数量×1",
            "商品总价", "¥19.00", "打包费", "¥1.00"
        )
        val eta = AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 20), AutoBookDeliveryEta.JD_PKG)!!
        // 灵动岛/流水仍只拿规范菜名：不带（6个）、克重、数量或冗余「鲜肉」。
        assertEquals("五香茶叶蛋、前腿肉小笼包、川味牛肉小笼包", eta.dish)
        assertEquals(3, eta.mealPortions.size)
        assertFalse(eta.mealPortions.any { it.name in listOf("醋", "麻油", "蘸料") })
        val egg = eta.mealPortions[0]
        assertEquals(MealPortion("五香茶叶蛋", quantity = 2, specText = "30克（60克）", pieces = 2, unitWeightG = 30.0, totalWeightG = 60.0), egg)
        for ((i, name) in listOf("前腿肉小笼包", "川味牛肉小笼包").withIndex()) {
            val bun = eta.mealPortions[i + 1]
            assertEquals(name, bun.name)
            assertEquals(1, bun.quantity)
            assertEquals("6个 / 200克", bun.specText)
            assertEquals(6, bun.pieces)
            assertEquals(200.0, bun.unitWeightG!!, 0.001)
            assertEquals(200.0, bun.totalWeightG!!, 0.001)
        }
        assertFalse(eta.dish.contains("6个") || eta.dish.contains("克") || eta.dish.contains("数量") || eta.dish.contains("鲜肉"))
    }

    @Test
    fun jdPortionsAlsoParseWhenNameFollowsPriceLineAndPreserveSizeSpec() {
        val lines = listOf(
            "今天19:20预计送达", "外卖", "示例面馆·招牌烩面示例店", "进店 >",
            "到手¥0.50", "示例配料", "¥0.6", "3克（3克）", "数量 x1",
            "到手¥12.00", "示例炒面", "小份（1人份）", "数量x1", "商品总价", "¥25.00"
        )
        val eta = AutoBookDeliveryEta.parseOrder(lines, beijingNow(19, 20), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("示例配料、示例炒面", eta.dish)
        assertEquals(2, eta.mealPortions.size)
        val topping = eta.mealPortions[0]
        assertEquals("示例配料", topping.name)
        assertEquals(1, topping.quantity)
        assertEquals("3克（3克）", topping.specText)
        assertNull(topping.pieces)
        assertEquals(3.0, topping.unitWeightG!!, 0.001)
        assertEquals(3.0, topping.totalWeightG!!, 0.001)
        val noodle = eta.mealPortions[1]
        assertEquals("示例炒面", noodle.name)
        assertEquals(1, noodle.quantity)
        assertEquals("小份（1人份）", noodle.specText)
        assertNull(noodle.pieces)
        assertNull(noodle.unitWeightG)
        assertNull(noodle.totalWeightG)
    }

    @Test
    fun jdPortionFieldsMergeAcrossFramesWithoutLosingRichValues() {
        val rich = MealPortion("五香茶叶蛋", 2, "30克（60克）", 2, 30.0, 60.0)
        val saved = DeliveryEta(AutoBookDeliveryEta.JD_PKG, "示例粥铺", "五香茶叶蛋", "预计19:40送达", 1000L, "", 1L, listOf(rich))
        val weak = saved.copy(dish = "", etaAtMs = 0L, mealPortions = listOf(MealPortion("五香茶叶蛋")))
        val merged = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, weak, 2L)
        assertEquals(rich, merged.mealPortions.single())
    }

    @Test
    fun feeLabelsPlatformPromptsAndModifierStringsNeverBecomeDishes() {
        for (bad in listOf(
            "应付总额", "收录6年", "已计入【美团月付】账单，点击查看详情", "一人份,微微辣、已减",
            "去使便用", "去使用", "今日下单奖励", "支付优惠", "已减", "微微辣", "合计", "查看详情"
        )) assertFalse("垃圾文案误当菜品: $bad", AutoBookMerchantQuality.isPlausibleDishName(bad))
        for (good in listOf("香煎鸡排饭", "肥西老母鸡汤、米饭", "五谷麻辣鱼粉、煎蛋", "重庆小面", "麻辣香锅")) {
            assertTrue("真实菜名被误杀: $good", AutoBookMerchantQuality.isPlausibleDishName(good))
        }
        for (good in listOf("三津汤包", "示例面馆·招牌烩面示例店", "做不好渔粉就回成都")) {
            assertFalse("合法店名被误杀: $good", AutoBookMerchantQuality.isUiOrFeeNoise(good))
        }
        assertEquals("示例面馆", AutoBookMerchantQuality.cleanStoredMerchant("示例面馆 · 应付总额"))
        assertEquals("示例汤包", AutoBookMerchantQuality.cleanStoredMerchant("示例汤包 · 收录6年"))
        assertEquals("", AutoBookMerchantQuality.cleanStoredMerchant("已计入【美团月付】账单，点击查看详情"))
        assertEquals("示例餐厅 · 招牌炒饭", AutoBookMerchantQuality.cleanStoredMerchant("示例餐厅 · 招牌炒饭"))
    }

    @Test
    fun jdOrderPageFeeAndNavigationLinesAreNeverAcceptedAsDishes() {
        val lines = listOf(
            "今天18:55预计送达", "示例面馆(示例店)", "进店 >",
            "应付总额", "收录6年", "一人份,微微辣、已减", "去使便用", "已计入【美团月付】账单，点击查看详情",
            "商品总价", "¥28.80", "打包费", "¥1.00"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 20), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("示例面馆", p.shop)
        assertEquals("", p.dish)
        assertTrue(p.mealPortions.isEmpty())
        for (bad in listOf("应付总额", "收录6年", "一人份,微微辣、已减")) {
            assertTrue(AutoBookDeliveryEta.isOcrNoiseMerchant("示例面馆 · $bad"))
        }
        assertFalse(AutoBookDeliveryEta.isOcrNoiseMerchant("示例面馆 · 香煎鸡排饭"))
    }

    @Test
    fun manualMealCaptureIsOneShotAndExpiresWithoutArmingItself() {
        AutoBookMealCapture.clear()
        try {
            assertEquals(MealCaptureState.IDLE, AutoBookMealCapture.state(1000L))
            val until = AutoBookMealCapture.arm(1000L)
            assertEquals(1000L + AutoBookMealCapture.WINDOW_MS, until)
            assertEquals(MealCaptureState.ARMED, AutoBookMealCapture.state(1001L))
            assertTrue(AutoBookMealCapture.isArmed(1001L))
            // 普通自动读屏只观察；没有用户点击时绝不消费成功。
            assertFalse(AutoBookMealCapture.finish(1000L + AutoBookMealCapture.WINDOW_MS + 1))
            assertEquals(MealCaptureState.EXPIRED, AutoBookMealCapture.state(1000L + AutoBookMealCapture.WINDOW_MS + 1))
            AutoBookMealCapture.arm(2000L)
            assertTrue(AutoBookMealCapture.finish(2500L))
            assertEquals(MealCaptureState.COMPLETED, AutoBookMealCapture.state(2501L))
            assertFalse("一次点击只能成功识别一次", AutoBookMealCapture.isArmed(2501L))
            assertFalse(AutoBookMealCapture.finish(2600L))
            AutoBookMealCapture.clear()
            assertEquals(MealCaptureState.IDLE, AutoBookMealCapture.state(3000L))
        } finally { AutoBookMealCapture.clear() }
    }

    @Test
    fun jdPriceLabelReadAs剁手NeverBecomesDishWhenLayoutShiftsBelowDish() {
        // 真机18:52下滑后：价格前缀「到手」形近误读成「剁手」；真实菜名「番茄鸡蛋炒面」在上一行。
        assertFalse("剁手/到手是价格前缀，绝不是菜名", AutoBookMerchantQuality.isPlausibleDishName("剁手"))
        val lines = listOf(
            "今天18:56预计送达", "外卖", "示例羊内烩面馆(示例店)", "进店 >", "示例街道米粉汤面第8名",
            "番茄鸡蛋炒面", "剁手¥19.80", "小份（1人份）", "数量×1",
            "麻油", "到手¥0.60", "3克（3克）", "数量×1",
            "商品总价", "¥31.00", "打包费", "¥1.00", "运费", "¥2.00", "合计", "¥23.40"
        )
        val a = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("羊内→羊肉确定性字形修复", "示例羊肉烩面馆", a.shop)
        assertEquals("只保留主菜品，误读价格标签/调味麻油不进展示", "番茄鸡蛋炒面", a.dish)
        assertEquals("麻油按用户校准不作为主菜品份量", 1, a.mealPortions.size)
        assertFalse(a.dish.contains("剁手") || a.dish.contains("到手") || a.dish.contains("麻油"))
    }

    @Test
    fun jdPriceLabelMisreadRemainsSafeWhenDishLineComesAfterPrice() {
        // 同一屏轻微滑动后OCR按y/x重排，可能出现价格行在前；仍只取真实菜名而非误读标签。
        val lines = listOf(
            "今天18:56预计送达", "示例羊内烩面馆(示例店)", "进店 >",
            "剁手¥19.80", "番茄鸡蛋炒面", "小份（1人份）", "数量×1",
            "剃手¥0.60", "麻油", "3克（3克）", "数量×1",
            "商品总价", "¥31.00", "打包费", "¥1.00", "合计", "¥23.40"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("示例羊肉烩面馆", p.shop)
        assertEquals("番茄鸡蛋炒面", p.dish)
        assertTrue(p.mealPortions.none { it.name in listOf("剁手", "到手", "剃手", "麻油") })
    }

    @Test
    fun obviousMeatGlyphVariantsRepairAcrossCommonMeatsOnlyInFoodContext() {
        val cases = mapOf(
            "示例羊内烩面店" to "示例羊肉烩面店",
            "猪内炒饭示例馆" to "猪肉炒饭示例馆",
            "鸡内米线示例店" to "鸡肉米线示例店",
            "鸭肉粉示例店" to "鸭肉粉示例店",
            "牛肉拉面示例馆" to "牛肉拉面示例馆",
            "示例文具内胆店" to "示例文具内胆店"
        )
        for ((raw, expected) in cases) {
            val p = AutoBookDeliveryEta.parseOrder(
                listOf("今天18:56预计送达", raw, "进店 >", "番茄鸡蛋炒面", "到手¥19.80", "商品总价", "¥31.00", "打包费", "¥1.00"),
                beijingNow(18, 50), AutoBookDeliveryEta.JD_PKG
            )!!
            assertEquals("店名字形不应明显误读: $raw", expected, p.shop)
        }
    }

    @Test
    fun manualTestReportShowsCurrentTrustedShopDishPortionsWithoutRawOcrAndIgnoresOwnTestPill() {
        val lines = listOf("备餐", "骑手配送中", "收餐", "预计11:24送达", "1笔返利", "联系骑手", "联系商家", "申请退款",
            "骑手正在送货", "距你", "316m", "|", "3分钟", "示例汤粉店（测试店）", "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）",
            "拼单价", "¥10.5", "默认+河粉+猪肉丸+卤蛋", "x", "1", "实付", "¥10.5")
        val report = AutoBookMealProbe.inspect(listOf("识别测试 · 外卖点我") + lines, "com.sankuai.meituan.takeoutnew", beijingNow(11, 15), "无障碍树")
        assertTrue(report.recognized)
        assertEquals("示例汤粉店（测试店）", report.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", report.dish)
        assertTrue("美团旧版式未提取结构化份量时不臆造", report.portions.isEmpty())
        val text = report.text()
        assertTrue(text.contains("识别测试（不记账）"))
        assertTrue(text.contains("店铺：示例汤粉店（测试店）"))
        assertTrue(text.contains("菜品：【招牌双拼】示例汤粉（猪肉丸｜卤蛋）"))
        assertFalse("没有结构化份量时不显示份量行", text.contains("份量："))
        assertFalse("只展示结构化字段，不回传完整OCR/金额行", text.contains("实付"))
        assertFalse("不得把测试胶囊自身当菜品或店铺", text.contains("识别测试 · 外卖点我"))

        // 京东自绘页：测试胶囊显示解析出的份量、数量与规格，不只给一个菜名。
        val jd = listOf("外卖", "示例粥铺·小笼包", "进店 >", "示例街道小吃第1名", "五香茶叶蛋", "到手¥3.00", "¥3.00", "30克（60克）", "数量×2", "前腿肉鲜肉小笼包（6个）", "到手¥8.00", "¥8.00", "200克", "数量×1", "商品总价", "¥11.00", "打包费", "¥1.00")
        val jdReport = AutoBookMealProbe.inspect(jd, AutoBookDeliveryEta.JD_PKG, beijingNow(19, 20), "离线OCR")
        assertTrue(jdReport.recognized)
        assertEquals("示例粥铺·小笼包", jdReport.shop)
        assertEquals("五香茶叶蛋、前腿肉小笼包", jdReport.dish)
        assertEquals(2, jdReport.portions.size)
        assertTrue(jdReport.portions.any { it.contains("五香茶叶蛋") && it.contains("×2") && it.contains("30克") })
        assertTrue(jdReport.text().contains("份量：五香茶叶蛋×2（30克（60克））；前腿肉小笼包×1（6个 / 200克）"))
    }

    @Test
    fun formalIslandOwnButtonCardAndSuccessFeedbackNeverFeedRecognitionBackAsOrderData() {
        val ownUi = listOf(
            "18:30 送达", "识别明细", "识别中…", "未识别", "请重试", "未开启", "已识别，明细已更新",
            "已识别，本次未更新流水", "点上方「识别明细」查看店铺与菜品",
            "预计18:30送达 · 还剩 10 分钟", "骑手正在送货",
            "店铺：幽灵示例店", "菜品：幽灵示例菜"
        )
        assertEquals("自身悬浮UI行全部剔除，不能由旧卡文字续命", emptyList<String>(), AutoBookMealProbe.withoutOwnIslandUi(ownUi))
        val real = listOf("示例汤粉店（测试店）", "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", "实付", "¥10.5")
        assertEquals(real, AutoBookMealProbe.withoutOwnIslandUi(ownUi + real))
        val report = AutoBookMealProbe.inspect(ownUi + listOf("备餐", "预计11:24送达", "示例汤粉店（测试店）", "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", "实付", "¥10.5"), "com.sankuai.meituan.takeoutnew", beijingNow(11, 15), "离线OCR")
        assertTrue(report.recognized)
        assertEquals("示例汤粉店（测试店）", report.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", report.dish)
        assertFalse("不能把图标浮层的旧店铺/菜品当成当前屏结果", report.shop.contains("幽灵") || report.dish.contains("幽灵"))
    }

    @Test
    fun formalExpandedIslandWithJdRecommendationsOrDesktopIconsNeverFeedsBackAsTrustedMeal() {
        // 按 AutoBookEtaIsland.render 真实输出合成：胶囊时间、标题/倒计时、骑手行、店菜行、状态与按钮都在场。
        val ownUi = listOf(
            "18:30 送达", "识别明细", "预计18:30送达 · 还剩 10 分钟", "骑手正在送货", "骑手距你300米",
            "店铺：幽灵示例店", "菜品：幽灵示例菜", "已识别，明细已更新"
        )
        val jdRecs = listOf("秒送外卖", "推荐商家", "示例麻辣烫(示例广场店)", "进店 >", "周边晚餐粉面第6名")
        assertNull("悬浮卡自身不能作订单锚点/状态从而把京东首页推荐写回", AutoBookDeliveryEta.parseOrder(ownUi + jdRecs, beijingNow(18, 30), AutoBookDeliveryEta.JD_PKG))
        val report = AutoBookMealProbe.inspect(ownUi + jdRecs, AutoBookDeliveryEta.JD_PKG, beijingNow(18, 30), "离线OCR")
        assertFalse("有按钮/成功反馈也不能把自身卡+推荐页当真订单", report.recognized)
        assertFalse(report.shop.contains("幽灵") || report.shop.contains("示例麻辣烫") || report.dish.contains("幽灵"))

        // 即使按钮文字根本未被OCR读到，页面渲染上下文明确标记的标题/骑手行也必须剔除。
        val dynamicOwn = listOf("预计18:30送达 · 还剩 10 分钟", "骑手距你300米")
        val contextReport = AutoBookMealProbe.inspect(dynamicOwn + jdRecs, AutoBookDeliveryEta.JD_PKG, beijingNow(18, 30), "离线OCR", ownUiLines = dynamicOwn)
        assertFalse(contextReport.recognized)
        assertNull(AutoBookDeliveryEta.parseOrder(dynamicOwn + jdRecs, beijingNow(18, 30), AutoBookDeliveryEta.JD_PKG, ownUiLines = dynamicOwn))

        val desktop = listOf("相册", "计算器", "系统应用", "手机管家", "京东", "微信", "美团外卖")
        assertNull("自身新文案+桌面图标不是订单", AutoBookDeliveryEta.parseOrder(ownUi + desktop, beijingNow(18, 30), AutoBookDeliveryEta.JD_PKG))
        val realOrder = listOf("备餐", "预计11:24送达", "示例汤粉店（测试店）", "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", "拼单价", "¥10.5", "实付", "¥10.5")
        val real = AutoBookDeliveryEta.parseOrder(ownUi + realOrder, beijingNow(11, 15), AutoBookDeliveryEta.MEITUAN_PKG)
        assertNotNull("真实订单与悬浮层同帧时仍应取真实行", real)
        assertEquals("示例汤粉店（测试店）", real!!.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", real.dish)
        assertFalse("悬浮层旧倒计时不得抢作真实订单的预计时间", real.etaText.contains("18:30"))
        val realReport = AutoBookMealProbe.inspect(ownUi + realOrder, AutoBookDeliveryEta.MEITUAN_PKG, beijingNow(11, 15), "离线OCR")
        assertTrue(realReport.recognized)
        assertEquals("示例汤粉店（测试店）", realReport.shop)
        assertEquals("【招牌双拼】示例汤粉（猪肉丸｜卤蛋）", realReport.dish)
    }

    @Test
    fun manualTestReportRejectsNonOrderAndDoesNotEchoAnythingLedgerLike() {
        val report = AutoBookMealProbe.inspect(listOf("微信支付", "应付总额", "去使用"), "com.tencent.mm", beijingNow(12, 0), "离线OCR")
        assertFalse(report.recognized)
        assertEquals(3, report.rawLineCount)
        assertTrue(report.text().contains("未识别到店铺/菜品"))
        assertTrue(report.text().contains("不记账"))
        assertFalse(report.text().contains("应付总额"))
    }
}

