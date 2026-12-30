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
        // 独立复审反例：普通实物单也可以只有商品总价+运费+支付有礼且没有包裹/快递字样；无外卖自选餐结构证据仍须拒绝整单。
        val genericPhysical = listOf(
            "自营旗舰店", "进店 >", "不锈钢保温杯", "到手¥99.00", "商品总价", "¥99.00", "运费", "¥6.00",
            "支付有礼", "-¥5.00", "合计", "¥104.00", "订单已完成"
        )
        assertNull("普通实物商品单不得因通用费用词被认成已完成外卖", AutoBookDeliveryEta.parseOrder(genericPhysical, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
        val probe = AutoBookMealProbe.inspect(genericPhysical, AutoBookDeliveryEta.JD_PKG, beijingNow(19, 25), "离线OCR")
        assertFalse("测试卡也不能把普通实物单识别成外卖", probe.recognized)
        // 词法命中也不能替代最终同店外卖套餐：普通实物标题偶含「3荤10素」且无物流词时，提取结果并非麻辣烫套餐，仍须拒绝。
        val physicalWithComboText = genericPhysical.map { if (it == "不锈钢保温杯") "不锈钢保温杯3荤10素礼盒" else it }
        assertNull("仅标题偶含N荤M素但没有同店麻辣烫套餐，不得整单放行", AutoBookDeliveryEta.parseOrder(physicalWithComboText, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG))
        assertFalse(AutoBookMealProbe.inspect(physicalWithComboText, AutoBookDeliveryEta.JD_PKG, beijingNow(19, 25), "离线OCR").recognized)
        // 对照正例：仅有自选餐计数标题可作无打包费已完成单的补强证据，不能依赖真实品牌或真实订单。
        val selfSelect = listOf("示例牌麻辣烫（测试店）", "进店 >", "【招牌】示例牌3荤10素…", "到手¥12.34", "数量×1", "商品总价", "¥13.00", "运费", "¥0.00", "支付有礼", "-¥1.00", "合计", "¥12.34", "订单已完成")
        val meal = AutoBookDeliveryEta.parseOrder(selfSelect, beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)
        assertNotNull("自选餐计数结构+商品费用锚点才放行", meal)
        assertEquals("示例牌麻辣烫", meal!!.shop)
        assertEquals("示例牌麻辣烫三荤十素", meal.dish)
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
        // 同一ETA且本屏只读到时间（无店菜身份冲突）才沿用已确认明细。
        val sameOrder = old.copy(etaAtMs = beijingNow(12, 25), etaText = "12:25预计送达", orderKey = "stable-old")
        val kept = AutoBookDeliveryEta.mergePartial(sameOrder, AutoBookDeliveryEta.MEITUAN_PKG, fresh, beijingNow(12, 14))
        assertEquals(old.shop, kept.shop)
        assertEquals("手抓饼+鸡蛋+鸡柳+烤冷面", kept.dish)
        assertEquals("stable-old", kept.orderKey)
        // 复审P1-6：同一分钟但明确写了另一家店是身份冲突的新单，不得沿用旧菜/旧稳定键。
        val otherShop = AutoBookDeliveryEta.mergePartial(sameOrder, AutoBookDeliveryEta.MEITUAN_PKG, fresh.copy(shop = "做不好渔粉就回成都", dish = ""), beijingNow(12, 14))
        assertEquals("做不好渔粉就回成都", otherShop.shop)
        assertEquals("", otherShop.dish)
        assertEquals("", otherShop.orderKey)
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
        for ((raw, expected) in listOf(
            "KFC炸鸡(示例店)" to "KFC炸鸡", "外婆家(示例店)" to "外婆家",
            "国际饭店(示例店)" to "国际饭店", "国贸餐厅(示例店)" to "国贸餐厅",
            "国华大饭店(中山路店)" to "国华大饭店", "国珍餐饮店（示例店）" to "国珍餐饮店", "国味轩饭店(分店)" to "国味轩饭店",
            "国缘饭店(分店)" to "国缘饭店", "羊内蒙涮肉馆(示例店)" to "羊内蒙涮肉馆", "猪内脏汤馆(示例店)" to "猪内脏汤馆", "A佳餐厅(示例店)" to "A佳餐厅", "E家餐厅(示例店)" to "E家餐厅", "到味餐厅(示例店)" to "到味餐厅",
            // 新外/肉长名角标清理的质量反例：真实词素开头+长连锁后缀必须保真，不能为修粘连冒删真品牌首字。
            "外婆家餐饮连锁店(示例店)" to "外婆家餐饮连锁店", "外滩壹号餐饮店(示例店)" to "外滩壹号餐饮店",
            "外贸餐厅连锁店(示例店)" to "外贸餐厅连锁店", "肉夹馍餐饮连锁店(示例店)" to "肉夹馍餐饮连锁店",
            "肉蟹煲餐饮连锁店(示例店)" to "肉蟹煲餐饮连锁店", "肉骨茶餐饮连锁店(示例店)" to "肉骨茶餐饮连锁店",
            "肉联帮餐饮管理店(示例店)" to "肉联帮餐饮管理店", "肉丸餐饮连锁店(示例店)" to "肉丸餐饮连锁店",
            // 独立复审反例：常见真实中文词素起头、长直营/口令后缀，以及到字短品牌含中点，都不得被长度启发式削首字。
            "到味·小炒店(示例店)" to "到味·小炒店", "到家餐饮连锁店(示例店)" to "到家餐饮连锁店",
            "肉食者炭火烤肉店(示例店)" to "肉食者炭火烤肉店", "外焦里嫩炭火烤肉店(示例店)" to "外焦里嫩炭火烤肉店",
            "外酥里嫩炸鸡店(示例店)" to "外酥里嫩炸鸡店"
        )) {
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
            "去使便用", "去使用", "今日下单奖励", "支付优惠", "已减", "微微辣", "合计", "查看详情",
            "店铺：幽灵示例店", "店辅:幽灵示例店", "菜品：幽灵示例菜", "莱品:幽灵示例菜"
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
        assertEquals("示例面馆", AutoBookMerchantQuality.cleanStoredMerchant("店铺：示例面馆"))
        assertEquals("示例面馆", AutoBookMerchantQuality.cleanStoredMerchant("店辅:示例面馆"))
        assertEquals("示例面馆", AutoBookMerchantQuality.cleanStoredMerchant("示例面馆 · 莱品:幽灵示例菜"))
        assertEquals("菜品标签不能被剥成商户", "", AutoBookMerchantQuality.cleanStoredMerchant("菜品：番茄牛肉面"))
        assertEquals("形近菜品标签不能被剥成商户", "", AutoBookMerchantQuality.cleanStoredMerchant("莱品:番茄牛肉面"))
        assertEquals("份量标签不是商户", "", AutoBookMerchantQuality.cleanStoredMerchant("份量：番茄牛肉面"))
        // 两个字段分别验证，防止一个坏字段拒绝另一路掩盖假绿。
        assertNull("原始商户标签必须单独拒绝", AutoBookMerchantQuality.trustedMealDetail("店辅:幽灵示例店", "番茄牛肉面"))
        assertNull("原始合法店铺名带自身标签也拒绝", AutoBookMerchantQuality.trustedMealDetail("店铺：示例面馆", "番茄牛肉面"))
        assertNull("带标签菜品必须单独拒绝", AutoBookMerchantQuality.trustedMealDetail("示例面馆", "菜品：幽灵示例菜"))
        assertNull("自身卡标签不得经可信闸写进商户", AutoBookMerchantQuality.trustedMealDetail("店辅:幽灵示例店", "菜品：幽灵示例菜"))
        assertEquals("正常真实店菜仍可信", "示例面馆" to "番茄牛肉面", AutoBookMerchantQuality.trustedMealDetail("示例面馆", "番茄牛肉面"))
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

        // 京东自绘页：用户最新口径测试卡只看店铺/菜品；底层结构化份量（数量/规格/克重）仍完整保留给既有营养链路。
        val jd = listOf("外卖", "示例粥铺·小笼包", "进店 >", "示例街道小吃第1名", "五香茶叶蛋", "到手¥3.00", "¥3.00", "30克（60克）", "数量×2", "前腿肉鲜肉小笼包（6个）", "到手¥8.00", "¥8.00", "200克", "数量×1", "商品总价", "¥11.00", "打包费", "¥1.00")
        val jdReport = AutoBookMealProbe.inspect(jd, AutoBookDeliveryEta.JD_PKG, beijingNow(19, 20), "离线OCR")
        assertTrue(jdReport.recognized)
        assertEquals("示例粥铺·小笼包", jdReport.shop)
        assertEquals("五香茶叶蛋、前腿肉小笼包", jdReport.dish)
        assertEquals(2, jdReport.portions.size)
        assertTrue(jdReport.portions.any { it.contains("五香茶叶蛋") && it.contains("×2") && it.contains("30克") })
        assertFalse("测试卡不再展示数量/规格份量行", jdReport.text().contains("份量："))
        assertFalse("测试卡不重复展示数量或克重", jdReport.text().contains("×2") || jdReport.text().contains("200克"))
        assertTrue("隐藏展示行不删结构化数据", jdReport.portions.any { it.contains("×2") && it.contains("30克") })
        assertTrue("原有结构化份量列表仍完整", jdReport.portions.isNotEmpty())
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
        // 真机 OCR 会把自身展开卡的店/菜标签读成形近字并把“还剩”读成“还利”；上下文来自真实渲染，不用页面硬编码词猜删。
        val garbledOwn = listOf("预计18:30送达", "还利 10分钟", "店辅:幽灵示例店", "莱品:幽灵示例菜")
        val filteredGarbled = AutoBookMealProbe.withoutOwnIslandUi(garbledOwn + real, ownUi)
        assertEquals("自身渲染行的形近OCR变体剔除，真实订单原样留下", real, filteredGarbled)
        // 独立复审误删反例：没有读到任何强自身标记，只有旧渲染上下文和下一分钟的真实新ETA；数字不同绝不能容错删除。
        assertEquals("下一分钟真实ETA不能因旧上下文而删", listOf("18:31送达"), AutoBookMealProbe.withoutOwnIslandUi(listOf("18:31送达"), listOf("18:30 送达", "识别明细")))
        assertEquals("真实新订单预计时间不能因旧倒计时而删", listOf("预计18:31送达"), AutoBookMealProbe.withoutOwnIslandUi(listOf("预计18:31送达"), listOf("预计18:30送达 · 还剩 24 分钟", "识别明细")))
        assertEquals("同值时间在无强自身标记时也不能仅凭上下文删", listOf("18:30 送达"), AutoBookMealProbe.withoutOwnIslandUi(listOf("18:30 送达"), listOf("18:30 送达", "识别明细")))
        // 独立复审反例：详情上下文有“菜品：”前缀，真实订单同名行无前缀；不能把少两个标签字的真实行当自身回读删掉。
        val longOwn = listOf("识别明细", "店铺：特制番茄牛肉面旗舰店", "菜品：特制番茄牛肉面加煎蛋")
        val realUnlabelledCore = listOf("特制番茄牛肉面旗舰店", "特制番茄牛肉面加煎蛋", "实付", "¥12.80")
        assertEquals("真实页面无标签的同值店菜必须保留", realUnlabelledCore, AutoBookMealProbe.withoutOwnIslandUi(longOwn + realUnlabelledCore, longOwn))
        assertEquals("带形近标签的自身回读仍剔除", realUnlabelledCore, AutoBookMealProbe.withoutOwnIslandUi(listOf("店辅:特制番茄牛肉面旗舰店", "莱品:特制番茄牛肉面加煎蛋") + realUnlabelledCore, longOwn))
        assertNull("自身店菜噪声不能单独凑出订单识别", AutoBookDeliveryEta.parseOrder(garbledOwn, beijingNow(11, 15), AutoBookDeliveryEta.MEITUAN_PKG, ownUiLines = ownUi))
        val newOrderClock = listOf("备餐", "预计11:24送达", "示例新单冒菜（测试店）", "示例单人份冒菜", "实付", "¥12.80")
        val nextOrder = AutoBookDeliveryEta.parseOrder(garbledOwn + newOrderClock, beijingNow(11, 15), AutoBookDeliveryEta.MEITUAN_PKG, ownUiLines = ownUi)
        assertNotNull("旧自身标题不能把新订单的真实预计送达行一并删掉", nextOrder)
        assertEquals("预计11:24送达", nextOrder!!.etaText)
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
    fun jdScreenshotDishMatrixStripsTasteTagsRepairsGlyphsAndNeverInventsEllipsizedTail() {
        // 仅保留用户反馈里可由本屏复核的店名/菜品形态；价格、地址、订单号全部用合成值，不保存真机截图。
        fun page(title: String, inlinePrice: Boolean = false, rawShop: String = "黄大妈超级木桶饭（示例店）"): List<String> {
            val item = if (inlinePrice) "$title 到手¥12.34" else title
            val price = if (inlinePrice) emptyList() else listOf("到手¥12.34")
            return listOf("外卖", rawShop, "进店 >", "示例街道快餐便当第1名", item) + price +
                listOf("¥12.34", "一人份，微辣", "数量×1", "商品总价", "¥13.00", "打包费", "¥1.00", "合计", "¥12.34")
        }

        // 图1/4：真实菜名 9 个汉字，旧 MAX_JD_DISH_LEN=8 在成对取价前就丢弃；合并到手价/独立价格两种滑位都须保留完整原文。
        for (inline in listOf(true, false)) {
            val p = AutoBookDeliveryEta.parseOrder(page("黄大妈土豆片炒肉饭", inline), beijingNow(13, 0), AutoBookDeliveryEta.JD_PKG)!!
            assertEquals("图1/4 店名", "黄大妈超级木桶饭", p.shop)
            assertEquals("图1/4 inline=$inline 菜品必须完整显示屏上真实 9 字，不能截成 8 字", "黄大妈土豆片炒肉饭", p.dish)
            assertEquals(listOf("黄大妈土豆片炒肉饭"), p.mealPortions.map { it.name })
            assertEquals(1, p.mealPortions.single().quantity)
        }

        // 图2：前缀【嫩滑爽口】是宣传标签，不是菜名；若本屏完整可读则只保留实质菜名。
        val fullTitle = "【嫩滑爽口】腐竹炒鲜切牛肉饭"
        val full = AutoBookDeliveryEta.parseOrder(page(fullTitle, rawShop = "大头家爆炒牛肉饭（示例店）"), beijingNow(12, 59), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("大头家爆炒牛肉饭", full.shop)
        assertEquals("去掉前缀味觉标签后的完整菜品", "腐竹炒鲜切牛肉饭", full.dish)
        assertEquals(listOf("腐竹炒鲜切牛肉饭"), full.mealPortions.map { it.name })
        // 用户截图本身标题被UI省略成「腐竹炒鲜切…」。最新口径：去掉宣传标签后保留可见截断，不猜隐藏尾部，但也必须诚实展示可见部分。
        val clipped = AutoBookDeliveryEta.parseOrder(page("【嫩滑爽口】腐竹炒鲜切...", rawShop = "大头家爆炒牛肉饭（示例店）"), beijingNow(12, 59), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("只保留可见截断并统一为单个省略号，不能输出嫩滑爽口或补出隐藏的牛肉饭", "腐竹炒鲜切…", clipped.dish)
        assertFalse(clipped.dish.contains("牛肉饭") || clipped.dish.contains("嫩滑爽口"))
        assertEquals("结构化份量名同一出口保留可见截断", listOf("腐竹炒鲜切…"), clipped.mealPortions.map { it.name })

        // 图5/7：末尾括号能完全由口味/宣传词素解释时才剥；真实店名用可复核的洁净输入，不用会误删国字品牌的盲规则。
        val beef = AutoBookDeliveryEta.parseOrder(page("牛腩土豆饭|（软糯鲜美）"), beijingNow(13, 1), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("图5 正常店名", "黄大妈超级木桶饭", beef.shop)
        assertEquals("图5 菜品去尾随口味标签", "牛腩土豆饭", beef.dish)
        assertEquals(listOf("牛腩土豆饭"), beef.mealPortions.map { it.name })
        val eggRice = AutoBookDeliveryEta.parseOrder(page("外婆菜炒蛋饭|(湘西经典)"), beijingNow(13, 1), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("图7 正常店名", "黄大妈超级木桶饭", eggRice.shop)
        assertEquals("图7 菜品去平台口味标签并保留实质六字", "外婆菜炒蛋饭", eggRice.dish)
        assertEquals(listOf("外婆菜炒蛋饭"), eggRice.mealPortions.map { it.name })

        // 图6：暗底「米」被读成「来」；仅明确烹饪/食材搭配的来粉/来线还原，展示与结构化份量同名。
        val noodle = AutoBookDeliveryEta.parseOrder(page("麻辣香锅炒来粉", rawShop = "花小小新疆炒米粉（示例店）"), beijingNow(13, 1), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("花小小新疆炒米粉", noodle.shop)
        assertEquals("麻辣香锅炒米粉", noodle.dish)
        assertEquals(listOf("麻辣香锅炒米粉"), noodle.mealPortions.map { it.name })
    }

    @Test
    fun jdDishNormalizationGeneralizesToUnseenLongNamesTagsAndContextualGlyphRepair() {
        fun parse(title: String, rawShop: String = "示例餐饮店（测试店）"): DeliveryEta {
            val lines = listOf(
                "外卖", rawShop, "进店 >", "示例街道快餐便当第1名", title, "到手¥12.34", "¥12.34", "大份", "数量×1",
                "商品总价", "¥13.00", "打包费", "¥1.00", "合计", "¥12.34"
            )
            return AutoBookDeliveryEta.parseOrder(lines, beijingNow(13, 5), AutoBookDeliveryEta.JD_PKG)!!
        }
        // 不包含上面七图里的店/菜专名：验证规则按长度语义、括号结构和餐饮搭配工作，而不是背样例。
        val cases = listOf(
            // 真实长菜名/品牌式营销修饰是合法菜名，不能因营销词数量或旧短上限误拒。
            "黑椒牛柳芝士焗番茄牛肉盖浇饭" to "黑椒牛柳芝士焗番茄牛肉盖浇饭",
            "黑椒牛柳芝士焗番茄牛肉盖浇饭套餐配卤蛋例汤时蔬米饭" to "黑椒牛柳芝士焗番茄牛肉盖浇饭套餐配卤蛋例汤时蔬米饭",
            "招牌秘制香辣牛肉盖浇饭" to "招牌秘制香辣牛肉盖浇饭",
            "正宗四川香辣红烧牛肉面" to "正宗四川香辣红烧牛肉面",
            "长沙现炒香辣肥肠盖浇饭" to "长沙现炒香辣肥肠盖浇饭",
            "现炒香辣牛肉双拼盖浇饭" to "现炒香辣牛肉双拼盖浇饭",
            "正宗现炒香辣牛肉盖浇饭" to "正宗现炒香辣牛肉盖浇饭",
            "正宗招牌秘制香辣牛肉盖浇饭" to "正宗招牌秘制香辣牛肉盖浇饭",
            "新鲜现炒招牌秘制香辣虾" to "新鲜现炒招牌秘制香辣虾",
            "香辣木耳" to "香辣木耳",
            "香辣海带丝" to "香辣海带丝",
            "现炒时蔬" to "现炒时蔬",
            "香辣芋头" to "香辣芋头",
            "香辣蛙" to "香辣蛙",
            "招牌鸽" to "招牌鸽",
            "现炒螺" to "现炒螺",
            // 括号身份由整段位置/剩余正文/纯营销词素决定，不能见食物字就当核心，也不能把加料当广告删。
            "【新品】酸汤肥牛米线" to "酸汤肥牛米线",
            "【招牌牛肉】酸汤肥牛面" to "酸汤肥牛面",
            "【现熬骨汤】酸汤肥牛面" to "酸汤肥牛面",
            "【现炒黄牛肉】小炒黄牛肉盖码饭" to "小炒黄牛肉盖码饭",
            "【秘制牛肉】石锅拌饭" to "石锅拌饭",
            "（配卤蛋）烤鸡腿饭" to "烤鸡腿饭",
            "（1人份）五香卤肉饭" to "五香卤肉饭",
            "黑椒牛柳焗饭｜（经典必点）" to "黑椒牛柳焗饭",
            "酸辣粉（加肥肠）" to "酸辣粉加肥肠",
            "米线（加木耳）" to "米线加木耳",
            "手抓饼（加烤肠）" to "手抓饼加烤肠",
            "肠粉（加叉烧）" to "肠粉加叉烧",
            "烤鸡腿饭（配卤蛋2个）" to "烤鸡腿饭配卤蛋",
            "红烧牛肉面【大份】" to "红烧牛肉面",
            "【大份】红烧牛肉面" to "红烧牛肉面",
            "黄焖鸡（微辣）米饭" to "黄焖鸡米饭",
            "酸汤肥牛面（招牌推荐）（配米饭）" to "酸汤肥牛面配米饭",
            "【麻辣牛肉面】大碗" to "麻辣牛肉面",
            "【牛肉面】超大份" to "牛肉面",
            "【牛肉面】汤面分开" to "牛肉面",
            "【牛肉面】加煎蛋" to "牛肉面加煎蛋",
            "牛肉面（加2片牛肉）" to "牛肉面加牛肉",
            "酸辣粉（加2勺辣椒油）" to "酸辣粉加辣椒油",
            "米线（加2块牛肉）" to "米线加牛肉",
            "【酸菜鱼】两人份" to "酸菜鱼",
            "【酸菜鱼】双人套餐" to "酸菜鱼",
            "【黑椒牛柳】铁板饭" to "黑椒牛柳铁板饭",
            "[佛跳墙]大份" to "佛跳墙",
            "[酸菜鱼]两人份" to "酸菜鱼",
            // 米/来只在强搭配下还原；不把真实词或未必误读的妙字全局改掉；鸡内金/鲜肉不得被肉字修复吞掉。
            "酸辣来粉" to "酸辣米粉",
            "虾仁未线" to "虾仁米线",
            "妙香牛肉粒" to "妙香牛肉粒",
            "鸡蛋妙手擀面" to "鸡蛋妙手擀面",
            "未来粉" to "未来粉",
            "木粉" to "木粉",
            "奇妙饭" to "奇妙饭",
            "妙米线" to "妙米线",
            "鸡内金炒饭" to "鸡内金炒饭",
            "鸡内金粉" to "鸡内金粉",
            "牛内脏汤" to "牛内脏汤",
            "猪内脏汤" to "猪内脏汤",
            "鸡内脏炒面" to "鸡内脏炒面",
            "鸭内脏汤" to "鸭内脏汤",
            "牛肉鲜肉包" to "牛肉鲜肉包"
        )
        for ((raw, expected) in cases) {
            val p = parse(raw)
            assertEquals("raw=$raw 展示菜品", expected, p.dish)
            assertEquals("raw=$raw 结构化份量同名，防营养记录绕过展示清洗", listOf(expected), p.mealPortions.map { it.name })
        }
        // 带真实配料的后缀不是营销噪声，不能被“去括号”误删吃法信息；展示去计数但原始rawName里的个数仍进结构化份量。
        assertEquals("烤鸡腿饭配卤蛋", parse("烤鸡腿饭（配卤蛋）").dish)
        val eggAddOn = parse("烤鸡腿饭（配卤蛋2个）")
        assertEquals("烤鸡腿饭配卤蛋", eggAddOn.dish)
        assertEquals("加料个数只从展示名拿掉，结构化营养不得丢失", 2, eggAddOn.mealPortions.single().pieces)
        for (option in listOf("加辣", "少辣", "多辣")) assertTrue("单独口味项仍拒收: $option", AutoBookMerchantQuality.isUiOrFeeNoise(option))
        assertFalse("真实配料名不能被口味子串误杀", AutoBookMerchantQuality.isUiOrFeeNoise("加辣椒油"))
        for ((raw, shown, count) in listOf(
            Triple("牛肉面（加2片牛肉）", "牛肉面加牛肉", 2),
            Triple("酸辣粉（加2勺辣椒油）", "酸辣粉加辣椒油", 2),
            Triple("米线（加2块牛肉）", "米线加牛肉", 2)
        )) {
            val addOn = parse(raw)
            assertEquals("raw=$raw 展示不夹计数", shown, addOn.dish)
            assertEquals("raw=$raw 片/块/勺计数进结构化份量", count, addOn.mealPortions.single().pieces)
        }
    }

    @Test
    fun jdPriceBoundNamePrefersRealDishOverCloserSloganWithMarketingWords() {
        // 广告行更靠近价格也不能顶掉真实菜名；选候选先看营销强度，同分才看最近行。
        val lines = listOf(
            "外卖", "示例餐饮店（测试店）", "进店 >", "示例街道快餐第1名",
            "麻辣香锅炒米粉", "新鲜现炒鲜嫩多汁鸡翅", "到手¥12.34", "¥12.34", "大份", "数量×1",
            "商品总价", "¥13.00", "打包费", "¥1.00", "合计", "¥12.34"
        )
        val p = AutoBookDeliveryEta.parseOrder(lines, beijingNow(13, 10), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("麻辣香锅炒米粉", p.dish)
        assertTrue(p.mealPortions.none { it.name.contains("鸡翅") })
        // 同理价格在菜名之前（排版重排）也只取真实菜名。
        val reordered = listOf(
            "外卖", "示例餐饮店（测试店）", "进店 >", "示例街道快餐第1名",
            "到手¥12.34", "新鲜现炒鲜嫩多汁鸡翅", "麻辣香锅炒米粉", "¥12.34", "大份", "数量×1",
            "商品总价", "¥13.00", "打包费", "¥1.00", "合计", "¥12.34"
        )
        assertEquals("麻辣香锅炒米粉", AutoBookDeliveryEta.parseOrder(reordered, beijingNow(13, 10), AutoBookDeliveryEta.JD_PKG)!!.dish)

        // R1：不再把营销词更少当“更真”。页面自上而下第一个合格标题才是菜名，后面的体验/口感宣传不能倒超。
        for (ad in listOf("鲜香舒心悦目", "锅气十足鲜香扑鼻")) {
            assertTrue("纯感官广告应先过滤: $ad", AutoBookOcrPost.isPromoSlogan(ad))
        }
        val chickenAd = "鲜美多汁鸡翅"
        assertFalse("含鸡翅两字不能仅凭词表硬删；由顺序保证不顶替", AutoBookOcrPost.isPromoSlogan(chickenAd))
        fun r1Page(withPrice: Boolean, ad: String = chickenAd, adAfterReal: Boolean = true): List<String> {
            val core = if (adAfterReal) listOf("招牌香辣鸡腿饭", ad) else listOf(ad, "招牌香辣鸡腿饭")
            return listOf("外卖", "示例餐饮店（测试店）", "进店 >", "示例街道快餐第1名") + core +
                (if (withPrice) listOf("到手¥12.34") else emptyList()) +
                listOf("¥12.34", "大份", "数量×1", "商品总价", "¥13.00", "打包费", "¥1.00", "合计", "¥12.34")
        }
        val withPrice = AutoBookDeliveryEta.parseOrder(r1Page(true), beijingNow(13, 10), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("更近价格的宣传鸡翅不能挤掉前面的真实招牌鸡腿饭", "招牌香辣鸡腿饭", withPrice.dish)
        assertTrue(withPrice.mealPortions.none { it.name.contains("鸡翅") })
        // 纯口号即使排在真实菜之前也会先被过滤。
        val pureBefore = AutoBookDeliveryEta.parseOrder(r1Page(true, ad = "锅气十足鲜香扑鼻", adAfterReal = false), beijingNow(13, 10), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("招牌香辣鸡腿饭", pureBefore.dish)
        val noPrice = AutoBookDeliveryEta.parseOrder(r1Page(false), beijingNow(13, 10), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("无价格时同样只取页面第一个真实菜名", "招牌香辣鸡腿饭", noPrice.dish)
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

    @Test
    fun jdDarkOcrCompletedOrderPatternsMatchCalibratedShopDishAndHidePortionsOnlyInTestCard() {
        // 8类用户真机形态的脱敏合成重放：保留暗底OCR误读/行序/标题结构，商户、价格、规格均为测试值；不存截图/原始OCR/真实账单。
        fun page(shopLines: List<String>, title: String, includePackFee: Boolean = true): List<String> = buildList {
            add("外卖")
            addAll(shopLines)
            add("进店 >")
            add("示例街道快餐便当第1名")
            addAll(listOf(title, "默认", "到手¥12.34", "¥12.34", "一人份,微辣", "数量×1", "商品总价", "¥13.00"))
            if (includePackFee) addAll(listOf("打包费", "¥1.00"))
            addAll(listOf("运费", "¥0.00", "支付有礼", "-¥1.00", "合计", "¥12.34", "订单已完成"))
        }
        fun check(name: String, lines: List<String>, shop: String, dish: String) {
            val report = AutoBookMealProbe.inspect(lines, AutoBookDeliveryEta.JD_PKG, beijingNow(13, 20), "离线OCR")
            assertTrue("$name 应识别为已完成外卖单", report.recognized)
            assertEquals("$name 店铺", shop, report.shop)
            assertEquals("$name 菜品", dish, report.dish)
            val shown = report.text()
            assertTrue("$name 测试卡显示店铺", shown.contains("店铺：$shop"))
            assertTrue("$name 测试卡显示菜品", shown.contains("菜品：$dish"))
            assertFalse("$name 测试卡不得再显示份量/数量/规格", shown.contains("份量：") || shown.contains("×1") || shown.contains("默认"))
            assertTrue("$name 结构化份量仍由底层解析保留", report.portions.isNotEmpty())
            assertFalse("$name 展示菜名不能夹数量/规格", report.dish.contains("默认") || report.dish.contains("×"))
        }

        // 1 卤蛋螺蛎粉：形近字在固定「螺X粉」内还原；店名正常。
        check("螺蛎→螺蛳", page(listOf("示例螺蛳粉（测试店）"), "卤蛋螺蛎粉"), "示例螺蛳粉", "卤蛋螺蛳粉")

        // 2 该单无打包费，旧jdFood整单拒收；修复后再验数字套餐标题按中文计数并补回同品牌已知品类，不保留UI省略号。
        check("无打包费自选套餐", page(listOf("示例牌麻辣烫（测试广场店）"), "【招牌】示例牌3荤10素…", includePackFee = false),
            "示例牌麻辣烫", "示例牌麻辣烫三荤十素")
        // 已识别成中文计数/已有品类主体时不重复补词，尾部UI省略号仍以该固定套餐结构还原为完整规范名。
        check("中文计数同结构", page(listOf("示例牌麻辣烫（测试广场店）"), "【招牌】示例牌麻辣烫三荤十素…", includePackFee = false),
            "示例牌麻辣烫", "示例牌麻辣烫三荤十素")
        // OCR对同一标题可能把品类读在数字之后；仍归一到同店规范的「品牌+麻辣烫+中文计数」，而不是拒收或重复品类。
        check("计数后置品类", page(listOf("示例牌麻辣烫（测试广场店）"), "【招牌】示例牌三荤十素麻辣烫…", includePackFee = false),
            "示例牌麻辣烫", "示例牌麻辣烫三荤十素")

        // 3/6 店名与按钮间夹着被OCR误认成短词的黄色角标；真实长候选在锚点窗口内必须胜过短碎片，不能取第一个合法串。
        check("角标外录不抢店名", page(listOf("示例面馆·羊肉烩面示范店", "外录"), "示例韭菜蛋饺子"),
            "示例面馆·羊肉烩面示范店", "示例韭菜蛋饺子")
        check("角标外支不抢店名", page(listOf("示例面馆·羊肉烩面示范店", "外支"), "鸡蛋炒手擀面"),
            "示例面馆·羊肉烩面示范店", "鸡蛋炒手擀面")

        // 4 与店名粘连的「到」只在后续是足够长的真实店名主体时剥离；不能把到味餐厅等短真品牌吃掉。
        check("到字粘连", page(listOf("到示例美食新疆炒米粉"), "麻辣香锅炒米粉"),
            "示例美食新疆炒米粉", "麻辣香锅炒米粉")

        // 5 截断标题必须保留可见截断；无实质的「默认」是规格，绝不再被倒序回填成菜名。ASCII三个点/单字形都归一为「…」。
        for (ellipsis in listOf("...", "…", "......")) {
            check("截断标题$ellipsis", page(listOf("外示例爆炒牛肉饭（测试店）"), "【嫩滑爽口】示例腐竹炒鲜切$ellipsis"),
                "示例爆炒牛肉饭", "示例腐竹炒鲜切…")
        }
        val onlyDefault = AutoBookMealProbe.inspect(page(listOf("示例快餐店（测试店）"), "默认"), AutoBookDeliveryEta.JD_PKG, beijingNow(13, 20), "离线OCR")
        assertFalse("默认规格永不作为菜品", onlyDefault.dish.contains("默认"))

        // 7 暗底黄角标「肉」与长店名粘连；菜品本身保留真实「肉」字，不因修店铺伤菜名。
        check("肉字粘连", page(listOf("肉示例超级木桶饭（测试店）"), "示例土豆片炒肉饭"),
            "示例超级木桶饭", "示例土豆片炒肉饭")

        // 8 正常店名+尾随口味营销括号：去括号，测试卡不再多出份量行。
        check("口味括号", page(listOf("示例超级木桶饭（测试店）"), "示例牛腩土豆饭(软糯鲜美)"),
            "示例超级木桶饭", "示例牛腩土豆饭")
    }
    @Test
    fun appConfirmedCompletionAndRevisedEtaUpdateSameOrderWithoutLosingTrustedDetails() {
        val portion = MealPortion("示例茶叶蛋", 1)
        val saved = DeliveryEta(pkg = AutoBookDeliveryEta.JD_PKG, shop = "示例面馆（测试店）", dish = "示例番茄牛肉面", etaText = "预计12:30送达",
            etaAtMs = beijingNow(12, 30), riderInfo = "骑手正在送货", capturedAtMs = beijingNow(12, 10), mealPortions = listOf(portion),
            phase = DeliveryPhase.SCHEDULED, orderKey = "stable-order-1")
        // 提前送达：新ETA与原店菜身份一致=>同单修正，不重置菜品/份量/会话键，也不冒充已送达。
        val earlier = DeliveryEta(AutoBookDeliveryEta.JD_PKG, "示例面馆（测试店）", "示例番茄牛肉面", "预计12:20送达", beijingNow(12, 20), "骑手距你600米", beijingNow(12, 14))
        val a = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, earlier, beijingNow(12, 14))
        assertEquals(beijingNow(12, 20), a.etaAtMs)
        assertEquals("预计12:20送达", a.etaText)
        assertEquals(DeliveryPhase.SCHEDULED, a.phase)
        assertEquals("stable-order-1", a.orderKey)
        assertEquals(saved.shop, a.shop); assertEquals(saved.dish, a.dish)
        assertEquals(listOf(portion), a.mealPortions); assertEquals("骑手距你600米", a.riderInfo)
        // 延后同理；时钟到预计时刻只进入预计时间已到，仍不是DELIVERED。
        val later = earlier.copy(etaAtMs = beijingNow(12, 40), etaText = "预计12:40送达")
        val b = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, later, beijingNow(12, 31))
        assertEquals(beijingNow(12, 40), b.etaAtMs); assertEquals(DeliveryPhase.SCHEDULED, b.phase)
        assertTrue(AutoBookDeliveryEta.isVisible(b, beijingNow(12, 31)))
        assertEquals("stable-order-1", b.orderKey)
        // 复审P1：旧ETA的10分钟展示窗已过期，但仍在跟踪窗时App把12:30延到12:55，必须接住同单而不是丢键丢菜。
        assertFalse(AutoBookDeliveryEta.isVisible(saved, beijingNow(12, 45)))
        assertTrue(AutoBookDeliveryEta.isTracking(saved, beijingNow(12, 45)))
        val delayedAfterDisplayWindow = DeliveryEta(AutoBookDeliveryEta.JD_PKG, "示例面馆（测试店）", "示例番茄牛肉面", "预计12:55送达", beijingNow(12, 55), "骑手正在送货", beijingNow(12, 45))
        val lateRevised = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, delayedAfterDisplayWindow, beijingNow(12, 45))
        assertEquals(beijingNow(12, 55), lateRevised.etaAtMs); assertEquals("stable-order-1", lateRevised.orderKey)
        assertEquals(saved.shop, lateRevised.shop); assertEquals(saved.dish, lateRevised.dish); assertEquals(listOf(portion), lateRevised.mealPortions)
        assertTrue("修正后的新ETA仍应可见", AutoBookDeliveryEta.isVisible(lateRevised, beijingNow(12, 45)))
        // 同店但明确换了菜/同名菜但明确换了店/没有身份字段=>不可当同单修订套用旧明细。
        val otherDish = later.copy(dish = "示例菌菇米线")
        val c = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, otherDish, beijingNow(12, 14))
        assertEquals("", c.orderKey); assertEquals("示例菌菇米线", c.dish); assertEquals("示例面馆（测试店）", c.shop)
        val otherShop = later.copy(shop = "示例粥铺（测试店）")
        val d = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, otherShop, beijingNow(12, 14))
        assertEquals("", d.orderKey); assertEquals("示例粥铺（测试店）", d.shop); assertEquals("示例番茄牛肉面", d.dish)
        val anonymous = later.copy(shop = "", dish = "")
        val e = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, anonymous, beijingNow(12, 14))
        assertEquals("", e.orderKey); assertEquals("", e.shop); assertEquals("", e.dish)
        // 复审P1-6三例：同一ETA也不能让身份冲突穿越；仅ETA无身份才可沿用旧单。
        val sameEtaDifferentDish = later.copy(etaAtMs = saved.etaAtMs, etaText = saved.etaText, dish = "示例菌菇米线")
        val f = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, sameEtaDifferentDish, beijingNow(12, 14))
        assertEquals("", f.orderKey); assertEquals("示例菌菇米线", f.dish); assertTrue(f.mealPortions.isEmpty()); assertEquals(saved.shop, f.shop)
        val sameEtaDifferentShop = later.copy(etaAtMs = saved.etaAtMs, etaText = saved.etaText, shop = "示例粥铺（测试店）")
        val g = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, sameEtaDifferentShop, beijingNow(12, 14))
        assertEquals("", g.orderKey); assertEquals("示例粥铺（测试店）", g.shop); assertEquals(saved.dish, g.dish); assertTrue(g.mealPortions.isEmpty())
        val sameEtaOnlyTime = later.copy(etaAtMs = saved.etaAtMs, etaText = saved.etaText, shop = "", dish = "")
        val h = AutoBookDeliveryEta.mergePartial(saved, AutoBookDeliveryEta.JD_PKG, sameEtaOnlyTime, beijingNow(12, 14))
        assertEquals("stable-order-1", h.orderKey); assertEquals(saved.shop, h.shop); assertEquals(saved.dish, h.dish); assertEquals(listOf(portion), h.mealPortions)
        // 不同订单号是更强的新单证据，即使同店同菜同ETA。
        val newOrderNo = later.copy(etaAtMs = saved.etaAtMs, etaText = saved.etaText, orderNo = "NEWORDER99")
        val withRefSaved = saved.copy(orderNo = "OLDORDER11")
        val byRef = AutoBookDeliveryEta.mergePartial(withRefSaved, AutoBookDeliveryEta.JD_PKG, newOrderNo, beijingNow(12, 14))
        assertEquals("", byRef.orderKey); assertEquals("NEWORDER99", byRef.orderNo); assertEquals(saved.dish, byRef.dish); assertTrue(byRef.mealPortions.isEmpty())
    }

    @Test
    fun explicitTerminalStatusOnlyEndsMatchingTrackedOrderAndNeverResurrectsFromClock() {
        val pkg = AutoBookDeliveryEta.MEITUAN_PKG
        val saved = DeliveryEta(pkg, "示例面馆（测试店）", "示例番茄牛肉面", "预计12:30送达", beijingNow(12, 30), "", beijingNow(12, 10), orderKey = "tracked-1")
        val complete = DeliveryEta(pkg, "示例面馆（测试店）", "示例番茄牛肉面", "", 0L, "", beijingNow(12, 18), phase = DeliveryPhase.COMPLETED, phaseText = "订单已完成")
        val ended = AutoBookDeliveryEta.mergePartial(saved, pkg, complete, beijingNow(12, 18))
        assertEquals(DeliveryPhase.COMPLETED, ended.phase); assertEquals("订单已完成", ended.phaseText)
        assertEquals(saved.etaAtMs, ended.etaAtMs); assertEquals("tracked-1", ended.orderKey)
        assertEquals(saved.shop, ended.shop); assertEquals(saved.dish, ended.dish)
        assertFalse("终态不参与计时可见，不应在重启后复活旧ETA倒计时", AutoBookDeliveryEta.isVisible(ended, beijingNow(12, 18)))
        assertFalse("终态不会被时钟变成倒计时", ended.phase == DeliveryPhase.SCHEDULED)
        val delivered = AutoBookDeliveryEta.mergePartial(saved, pkg, complete.copy(phase = DeliveryPhase.DELIVERED, phaseText = "已送达"), beijingNow(12, 16))
        assertEquals(DeliveryPhase.DELIVERED, delivered.phase); assertEquals("已送达", delivered.phaseText)
        val canceled = AutoBookDeliveryEta.mergePartial(saved, pkg, complete.copy(phase = DeliveryPhase.CANCELED, phaseText = "订单已取消"), beijingNow(12, 17))
        assertEquals(DeliveryPhase.CANCELED, canceled.phase); assertEquals("订单已取消", canceled.phaseText)
        // 历史完成页（同店名但另一菜/同菜但另一店/无可核对身份）不得与当前单匹配。
        val oldOtherDish = complete.copy(dish = "另一道示例菜", shop = "另一家示例店")
        assertFalse(AutoBookDeliveryEta.sameOrderContinuity(saved, oldOtherDish))
        val unmatched = AutoBookDeliveryEta.mergePartial(saved, pkg, oldOtherDish, beijingNow(12, 18))
        assertEquals("不匹配的终态不得继承当前单的ETA/键/明细", 0L, unmatched.etaAtMs)
        assertEquals("", unmatched.orderKey); assertEquals("另一家示例店", unmatched.shop)
        // 复审P1：原ETA已过10分钟显示窗，18:45 App才明确已送达，仍须在同单跟踪窗内收终态并保键。
        val afterOldDisplayWindow = saved.etaAtMs + AutoBookDeliveryEta.AFTER_ETA_KEEP_MS + 1L
        assertFalse(AutoBookDeliveryEta.isVisible(saved, afterOldDisplayWindow))
        val lateEnded = AutoBookDeliveryEta.mergePartial(saved, pkg, complete, afterOldDisplayWindow)
        assertEquals(DeliveryPhase.COMPLETED, lateEnded.phase); assertEquals("tracked-1", lateEnded.orderKey)
        assertEquals(saved.dish, lateEnded.dish); assertEquals(saved.etaAtMs, lateEnded.etaAtMs)
        // 超出有限跟踪窗的陈旧单才解除；窗口值有界，不是永久把旧单挂给任何新页面。
        val stale = AutoBookDeliveryEta.mergePartial(saved, pkg, complete, saved.etaAtMs + AutoBookDeliveryEta.ORDER_TRACKING_KEEP_MS + 1L)
        assertEquals(0L, stale.etaAtMs); assertEquals("", stale.orderKey)
        // 复审P1-8：有页面订单号时必须双方都有且相等；旧单/另一单的同店同菜完成态因订单号不同被拒。
        val trackedWithRef = saved.copy(orderNo = "ORDER-A1024")
        val sameRefComplete = complete.copy(orderNo = "ORDER-A1024")
        val endedByRef = AutoBookDeliveryEta.mergePartial(trackedWithRef, pkg, sameRefComplete, beijingNow(12, 18))
        assertEquals(DeliveryPhase.COMPLETED, endedByRef.phase); assertEquals("ORDER-A1024", endedByRef.orderNo)
        val oldRefComplete = complete.copy(orderNo = "ORDER-OLD999")
        val wrongRef = AutoBookDeliveryEta.mergePartial(trackedWithRef, pkg, oldRefComplete, beijingNow(12, 18))
        assertEquals("历史另一订单号绝不能关闭当前单", 0L, wrongRef.etaAtMs); assertEquals("", wrongRef.orderKey); assertEquals("ORDER-OLD999", wrongRef.orderNo)
        val missingRef = AutoBookDeliveryEta.mergePartial(trackedWithRef, pkg, complete, beijingNow(12, 18))
        assertEquals("当前单有强标识而终态页未读到时保守不关（单侧缺失）", 0L, missingRef.etaAtMs); assertEquals("", missingRef.orderKey)
        val onlyTerminalRef = AutoBookDeliveryEta.mergePartial(saved, pkg, sameRefComplete, beijingNow(12, 18))
        assertEquals("当前跟踪帧未读订单号但终态页读到，无法对号宁可漏终态也不猜", 0L, onlyTerminalRef.etaAtMs); assertEquals("", onlyTerminalRef.orderKey)
        // 双方无订单号旧缓存：仅单店名或单菜名一致不再足够，须双店菜一致；同店同菜历史页残余歧义见terminalIdentityMatches说明。
        val onlyShopComplete = complete.copy(dish = "")
        val weak = AutoBookDeliveryEta.mergePartial(saved, pkg, onlyShopComplete, beijingNow(12, 18))
        assertEquals("仅共享店名不足以关闭当前单", 0L, weak.etaAtMs); assertEquals("", weak.orderKey)
        val anonymousComplete = complete.copy(shop = "", dish = "")
        val noIdentity = AutoBookDeliveryEta.mergePartial(saved, pkg, anonymousComplete, beijingNow(12, 18))
        assertEquals("仅完成状态无身份绝不关闭当前单", 0L, noIdentity.etaAtMs); assertEquals("", noIdentity.orderKey)
    }

    @Test
    fun orderReferenceParsedFromSameLineOrNextLineAndDistinctFromHistoricalReference() {
        val base = listOf("示例牌麻辣烫（测试店）", "进店 >", "【招牌】示例牌3荤10素…", "到手¥12.34", "数量×1", "商品总价", "¥13.00", "打包费", "¥1.00")
        val inline = AutoBookDeliveryEta.parseOrder(base + "订单号：A1B2C3D4E5 | 订单已完成", beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(DeliveryPhase.COMPLETED, inline.phase); assertEquals("A1B2C3D4E5", inline.orderNo)
        val nextLine = AutoBookDeliveryEta.parseOrder(base + listOf("订单编号", "a1b2c3d4e5", "已送达"), beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals(DeliveryPhase.DELIVERED, nextLine.phase); assertEquals("A1B2C3D4E5", nextLine.orderNo)
        val otherRefKind = AutoBookDeliveryEta.parseOrder(base + listOf("交易单号：PAY99887766", "订单已完成"), beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("支付流水号不混作订单号", "", otherRefKind.orderNo)
        val noRef = AutoBookDeliveryEta.parseOrder(base + "订单已完成", beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)!!
        assertEquals("", noRef.orderNo)
    }

    @Test
    fun followGuardSuppressesSameOrderAfterStoreClearedButReleasesClearlyNewOrderAndExpires() {
        val pkg = AutoBookDeliveryEta.MEITUAN_PKG
        val t0 = beijingNow(12, 20)
        val dismissed = DeliveryEta(pkg, "示例面馆（测试店）", "示例番茄牛肉面", "预计12:30送达", beijingNow(12, 30), "骑手正在送货", beijingNow(12, 10), orderKey = "stable-dismissed-1")
        val guard = AutoBookDeliveryEta.FollowGuard()
        // 用户手动关闭/终态后Store.clearEta已清缓存；下一帧无saved，orderKey只能临时重算，不再与旧键相等。
        guard.suppress(dismissed, t0, 30 * 60_000L)
        val lateRevised = DeliveryEta(pkg, "", "", "预计12:45送达", beijingNow(12, 45), "骑手正在送货", t0 + 5_000L, orderNo = "")
        assertTrue("清缓存后同单仅ETA/骑手旧帧仍被墓碑抑制，不重弹", guard.shouldSuppress(lateRevised, t0 + 5_000L))
        assertTrue("同店菜进度帧也抑制", guard.shouldSuppress(dismissed.copy(etaText = "预计12:45送达", etaAtMs = beijingNow(12, 45)), t0 + 9_000L))
        assertTrue("TTL内一直有效，不因某次merge重新生成键而失效", guard.shouldSuppress(lateRevised, t0 + 30 * 60_000L))
        assertFalse("超过有限TTL才解除，避免同名复购永久被吞", guard.shouldSuppress(lateRevised, t0 + 30 * 60_000L + 1L))
        // 新单换菜/换订单号/明确进入新收银台提交旅程立即解除；同店同菜且无任何新旅程证据时只由缩短的有界TTL兜底。
        guard.suppress(dismissed, t0, 30 * 60_000L)
        val newDish = DeliveryEta(pkg, "示例面馆（测试店）", "示例菌菇米线", "预计12:25送达", beijingNow(12, 25), "", t0 + 800L)
        assertFalse("明确换了菜的新单立即解除墓碑", guard.shouldSuppress(newDish, t0 + 1_000L))
        guard.suppress(dismissed.copy(orderNo = "ORDER-OLD111"), t0, 5 * 60_000L)
        val newRepeatSameDish = DeliveryEta(pkg, "示例面馆（测试店）", "示例番茄牛肉面", "预计12:25送达", beijingNow(12, 25), "", t0 + 800L, orderNo = "ORDER-NEW222")
        assertFalse("同店同菜但页面订单号明确不同就是新单，立即解除墓碑", guard.shouldSuppress(newRepeatSameDish, t0 + 1_000L))
        guard.suppress(dismissed, t0, 5 * 60_000L)
        assertTrue("同店同菜没有新旅程证据时旧帧仍抑制", guard.shouldSuppress(newRepeatSameDish.copy(orderNo = ""), t0 + 1_000L))
        guard.onFreshJourney(AutoBookDeliveryEta.JD_PKG)
        assertTrue("复审P2-A：京东等别App提交订单/付款的新旅程不得解除美团手关墓碑", guard.shouldSuppress(newRepeatSameDish.copy(orderNo = ""), t0 + 1_200L))
        guard.onFreshJourney(pkg)
        assertFalse("复审P1-5：观察到同包新收银台/提交订单/确认支付的新旅程，立即解除同店同菜墓碑，不靠TTL吞复购", guard.shouldSuppress(newRepeatSameDish.copy(orderNo = ""), t0 + 1_500L))
        guard.suppress(dismissed, t0, 30 * 60_000L)
        val newShop = DeliveryEta(pkg, "示例粥铺（测试店）", "示例番茄牛肉面", "预计12:25送达", beijingNow(12, 25), "", t0 + 800L)
        assertFalse("明确换了店的新单立即解除墓碑", guard.shouldSuppress(newShop, t0 + 1_000L))
        guard.suppress(dismissed, t0, 30 * 60_000L)
        assertFalse("别的平台/别的包不受本包关闭影响并解除", guard.shouldSuppress(lateRevised.copy(pkg = AutoBookDeliveryEta.JD_PKG), t0 + 1_000L))
        // 终态墓碑同样跨清缓存拦迟到旧活动帧，直到新单/期限。
        guard.suppress(dismissed.copy(phase = DeliveryPhase.COMPLETED, phaseText = "订单已完成"), t0, 2 * 60_000L)
        assertTrue("终态自动收起后，迟到仅ETA旧帧不能重新点亮倒计时", guard.shouldSuppress(lateRevised, t0 + 60_000L))
        assertFalse(guard.shouldSuppress(lateRevised, t0 + 2 * 60_000L + 1L))
    }

    @Test
    fun parseCompletedDeliveredAndCanceledOrderPagesAsExplicitAppStatus() {
        val base = listOf("示例牌麻辣烫（测试店）", "进店 >", "【招牌】示例牌3荤10素…", "到手¥12.34", "数量×1", "商品总价", "¥13.00", "打包费", "¥1.00")
        val done = AutoBookDeliveryEta.parseOrder(base + "订单已完成", beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)
        assertNotNull(done); assertEquals(DeliveryPhase.COMPLETED, done!!.phase); assertEquals("订单已完成", done.phaseText)
        val arrived = AutoBookDeliveryEta.parseOrder(base + "已送达", beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)
        assertNotNull(arrived); assertEquals(DeliveryPhase.DELIVERED, arrived!!.phase); assertEquals("已送达", arrived.phaseText)
        val canceled = AutoBookDeliveryEta.parseOrder(base + "订单已取消", beijingNow(19, 25), AutoBookDeliveryEta.JD_PKG)
        assertNotNull(canceled); assertEquals(DeliveryPhase.CANCELED, canceled!!.phase); assertEquals("订单已取消", canceled.phaseText)
        val eta = AutoBookDeliveryEta.parseOrder(listOf("预计18:30送达", "示例面馆", "骑手正在送货", "示例番茄牛肉面", "准时送达保障", "到手¥20.00", "商品总价¥22.00", "打包费¥1.00"), beijingNow(18, 20), AutoBookDeliveryEta.JD_PKG)
        assertNotNull(eta)
        assertEquals("预计18:30送达等营销不是终态", DeliveryPhase.SCHEDULED, eta!!.phase)
    }
}


