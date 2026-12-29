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

    @Test
    fun promoClassifierOnlyDropsPureSlogansNotNamedDishes() {
        // 只删「去掉营销词/语气词后几乎没有实质汉字」的纯口号；长度、营销词个数、有限食材表都不再直接判死刑。
        assertTrue(AutoBookOcrPost.isPromoSlogan("鲜香扑鼻回味无穷超好吃"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("鲜香扑鼻回味无穷好吃到停不下来"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("鲜香每一份"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("鹽得香"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("鲜香四溢满嘴流油"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("锅气十足鲜香扑鼻"))
        assertTrue(AutoBookOcrPost.isPromoSlogan("鲜香舒心悦目"))
        for (pure in listOf("入口即化", "唇齿留香", "飘香四溢", "香脆可口", "香气扑鼻", "軟糯香甜", "鲜美多汁")) {
            assertTrue("纯口号必须过滤: $pure", AutoBookOcrPost.isPromoSlogan(pure))
        }
        assertFalse("含菜名残字，保留为候选，由页面顺序防广告顶替", AutoBookOcrPost.isPromoSlogan("新鲜现炒秘制招牌香辣炒米粉"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("新鲜现炒鲜嫩多汁鸡翅"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣鸡腿堡"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("现炒黄牛肉"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("秘制香辣牛肉面"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("秘制羊蝎子"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("现炒西兰花"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣蟹"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣木耳"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣海带丝"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("现炒时蔬"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣芋头"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("香辣蛙"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("招牌鸽"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("现炒螺"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("黑椒牛柳芝士焗番茄牛肉盖浇饭"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("招牌秘制香辣牛肉盖浇饭"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("正宗招牌秘制香辣牛肉盖浇饭"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("新鲜现炒招牌秘制香辣虾"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("现炒香辣牛肉双拼盖浇饭"))
        assertFalse(AutoBookOcrPost.isPromoSlogan("正宗现炒香辣牛肉盖浇饭"))
        assertEquals(
            listOf("麻辣香锅炒米粉", "招牌秘制香辣红烧牛肉盖浇饭", "香辣木耳", "香辣蛙"),
            AutoBookOcrPost.dropImagePromo(listOf("鲜香扑鼻回味无穷好吃到停不下来", "锅气十足鲜香扑鼻", "入口即化", "麻辣香锅炒米粉", "招牌秘制香辣红烧牛肉盖浇饭", "香辣木耳", "香辣蛙"))
        )
    }
}
