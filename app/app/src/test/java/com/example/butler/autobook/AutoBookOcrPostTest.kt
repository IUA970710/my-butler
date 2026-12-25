package com.example.butler.autobook

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoBookOcrPostTest {

    @Test
    fun fixesSystematicConfusableChineseInOcrLines() {
        val fixed = AutoBookOcrPost.fix(listOf(
            "支付或功", "抗州深度求素", "预讨送达", "预计迭达", "全融理财", "帐单详情"
        ))
        assertEquals(listOf("支付成功", "杭州深度求索", "预计送达", "金融理财", "账单详情"), fixed)
    }

    @Test
    fun normalizesLookalikeDigitsOnlyInAmountContext() {
        val fixed = AutoBookOcrPost.fix(listOf("¥10.O0", "¥5S.00", "白条付款¥l2.20", "收款方: Ocean"))
        assertTrue(fixed.contains("¥10.00"))
        assertTrue(fixed.contains("¥55.00"))
        assertTrue(fixed.contains("白条付款¥12.20"))
        assertTrue(fixed.contains("收款方: Ocean"))
    }

    @Test
    fun dropsStatusAndNavigationUiBands() {
        val lines = listOf(
            AutoBookOcrPost.BoxedLine("18:12", 0, 60),
            AutoBookOcrPost.BoxedLine("支付成功", 400, 460),
            AutoBookOcrPost.BoxedLine("790", 2340, 2400)
        )
        assertEquals(listOf("支付成功"), AutoBookOcrPost.dropUiBands(lines, 2400))
        assertFalse(AutoBookOcrPost.dropUiBands(lines, 2400).contains("790"))
    }

    @Test
    fun imageTextInsidePictureNeverEntersOcrEvidence() {
        val img = AutoBookOcrPost.Rect(100, 500, 900, 1200)
        val lines = listOf(
            AutoBookOcrPost.BoxedLine("支付成功", 60, 120, 40, 300),
            AutoBookOcrPost.BoxedLine("白条付款¥16.08", 200, 260, 40, 420),
            // 落在菜品/商品宣传图内的文字，必须整行剔除
            AutoBookOcrPost.BoxedLine("新鲜现炒 到手价¥244", 620, 700, 140, 700),
            AutoBookOcrPost.BoxedLine("买贵双倍赔 包邮", 760, 820, 140, 620)
        )
        val kept = AutoBookOcrPost.dropInsideImages(lines, listOf(img))
        assertEquals(listOf("支付成功", "白条付款¥16.08"), kept.map { it.text })
        // 树未暴露 ImageView 时，营销图内嵌文案仍有通用兜底
        assertEquals(
            listOf("支付成功", "白条付款¥16.08"),
            AutoBookOcrPost.dropImagePromo(listOf("支付成功", "白条付款¥16.08", "到手价¥244", "买贵双倍赔包邮"))
        )
        assertEquals(
            "示例米粉 · 麻辣香锅炒米粉",
            AutoBookOcrPost.stripImageSlogansFromMerchant(
                "示例炒米粉(示例广场店) · 麻辣香锅炒米粉、鹽得香、鮮香庭辣"
            )
        )
        // OCR 常把店名后括号截断为未闭合形式；店名尾部粘上菜名尾段时也要折叠回纯店名。
        assertEquals(
            "示例米粉 · 麻辣香锅炒米粉",
            AutoBookOcrPost.stripImageSlogansFromMerchant(
                "示例炒米粉(示例广场... · 麻辣香锅炒米粉、鹽得香、鮮香庭辣"
            )
        )
    }
}
