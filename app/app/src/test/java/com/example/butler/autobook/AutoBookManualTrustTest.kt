package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** 正式手动识别展示前与Store手动回填同口径：只放可信规范化结果，垃圾/歧义绝不展示也不写。 */
class AutoBookManualTrustTest {
    @Test fun validTrustedPairIsNormalizedForBothDisplayAndStore() {
        assertEquals("示例面馆" to "番茄牛肉面", AutoBookMerchantQuality.trustedMealDetail("  示例面馆 ", " 番茄牛肉面 "))
        assertEquals(
            "示例汤粉店（测试店）" to "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）",
            AutoBookMerchantQuality.trustedMealDetail("示例汤粉店（测试店）", "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）")
        )
        assertEquals("示例面馆" to "「招牌」番茄牛肉面", AutoBookMerchantQuality.trustedMealDetail("示例面馆", "「招牌」番茄牛肉面"))
    }

    @Test fun feeMarketingDigitSpecSameWordOrCleanShopRejectedTreatsAsUnrecognizedNotSuccess() {
        assertNull("含费用/口味词被Store清洗为空，不能在界面冒充可信已识别", AutoBookMerchantQuality.trustedMealDetail("口味实验室", "招牌牛肉面"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", "应付总额"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", "优惠已减"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", "招牌套餐2份"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", "示例面馆"))
        assertNull("装饰括号不能洗白内容垃圾", AutoBookMerchantQuality.trustedMealDetail("示例面馆", "【应付总额】"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", "【优惠】已减"))
        assertNull("数字规格仍不走菜品展示/回填", AutoBookMerchantQuality.trustedMealDetail("示例面馆", "【招牌】套餐2份"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("", "番茄牛肉面"))
        assertNull(AutoBookMerchantQuality.trustedMealDetail("示例面馆", ""))
    }
}