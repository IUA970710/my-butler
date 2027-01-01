package com.example.butler.health

/**
 * A378 P0 外卖整单自动估算补齐：未知复合菜的「白名单成分分解」估算（诚实、可核对）。
 *
 * 背景：v277 只覆盖 7 类常见做法模板（黄焖鸡米饭/螺蛳粉/牛肉面/番茄鸡蛋面/蛋炒饭/鸡肉汉堡/炸鸡），
 * 其余复合菜一律拒绝自动估算。本模块在不推翻既有「单菜不做子串猜测」契约的前提下补一层能力：
 * 只有当**整条菜名能被本地白名单食材词与载体词完全覆盖**（无未解释残余）时，才按每项的公开默认份量
 * 分解求和；任何残余成分（品牌酱料/隐藏配料/无法归类的主食）都直接拒绝，绝不猜。
 *
 * 诚实边界：
 * - 分解用的是「常见做法模板的默认份量」，不是商家实测；置信度低，保存前必须由用户核对。
 * - 只把**通用英文食物词**发给公开库（与既有 PublicFoodCatalog 同一隐私口径），不上传菜名原文/商户名。
 * - 品牌份量换算、隐藏配料、真实克重仍需人工精校；本模块不声称覆盖。
 */
object WholeMealDecomposer {
    /** 食材词 → 公开库通用词 + 本地默认份量（g）。份量是公开做法模板的常见值，不是商家实测。 */
    data class Ingredient(val token: String, val query: PublicFoodCatalog.Query, val defaultGrams: Double)

    /** 只做菜名拆解与残余校验，不联网、不猜数值。 */
    data class Decomposition(
        val canonicalLabel: String,
        val components: List<Pair<PublicFoodCatalog.Query, Double>>,
        val matchedTokens: List<String>
    )

    /** 载体词（主食本身）：饭/面/粉 这类字本身承载主食营养，必须计入而不是当结构字忽略。 */
    data class Carrier(val token: String, val query: PublicFoodCatalog.Query, val defaultGrams: Double)

    /** 白名单食材词：按 token 长度从长到短匹配，避免「西红柿/鸡蛋」被短词误拆。 */
    private val ingredients: List<Ingredient> = listOf(
        Ingredient("西红柿", PublicFoodCatalog.Query("tomato", "西红柿"), 100.0),
        Ingredient("鸡胸肉", PublicFoodCatalog.Query("chicken breast", "鸡胸肉"), 120.0),
        Ingredient("鸡胸", PublicFoodCatalog.Query("chicken breast", "鸡胸肉"), 120.0),
        Ingredient("西兰花", PublicFoodCatalog.Query("broccoli", "西兰花"), 100.0),
        Ingredient("生菜", PublicFoodCatalog.Query("lettuce", "生菜"), 80.0),
        Ingredient("豆芽", PublicFoodCatalog.Query("bean sprouts", "豆芽"), 80.0),
        Ingredient("胡萝卜", PublicFoodCatalog.Query("carrot", "胡萝卜"), 60.0),
        Ingredient("黄瓜", PublicFoodCatalog.Query("cucumber", "黄瓜"), 100.0),
        Ingredient("青椒", PublicFoodCatalog.Query("green pepper", "青椒"), 60.0),
        Ingredient("洋葱", PublicFoodCatalog.Query("onion", "洋葱"), 60.0),
        Ingredient("茄子", PublicFoodCatalog.Query("eggplant", "茄子"), 120.0),
        Ingredient("豆腐", PublicFoodCatalog.Query("tofu", "豆腐"), 150.0),
        Ingredient("花生", PublicFoodCatalog.Query("peanut", "花生"), 15.0),
        Ingredient("小麦粉", PublicFoodCatalog.Query("wheat flour", "小麦粉"), 45.0),
        Ingredient("植物油", PublicFoodCatalog.Query("vegetable oil", "植物油"), 10.0),
        Ingredient("鸡腿", PublicFoodCatalog.Query("chicken", "鸡腿"), 120.0),
        Ingredient("鸡肉", PublicFoodCatalog.Query("chicken", "鸡肉"), 120.0),
        Ingredient("鸡蛋", PublicFoodCatalog.Query("egg", "鸡蛋"), 60.0),
        Ingredient("牛肉", PublicFoodCatalog.Query("beef", "牛肉"), 90.0),
        Ingredient("猪肉", PublicFoodCatalog.Query("pork", "猪肉"), 80.0),
        Ingredient("排骨", PublicFoodCatalog.Query("pork", "排骨"), 120.0),
        Ingredient("米粉", PublicFoodCatalog.Query("rice noodles", "米粉"), 220.0),
        Ingredient("米线", PublicFoodCatalog.Query("rice noodles", "米线"), 220.0),
        Ingredient("面条", PublicFoodCatalog.Query("wheat noodles", "面条"), 220.0),
        Ingredient("米饭", PublicFoodCatalog.Query("rice", "米饭"), 200.0),
        Ingredient("土豆", PublicFoodCatalog.Query("potato", "土豆"), 80.0),
        Ingredient("番茄", PublicFoodCatalog.Query("tomato", "番茄"), 100.0),
        Ingredient("面包", PublicFoodCatalog.Query("bread", "面包"), 80.0),
        Ingredient("燕麦", PublicFoodCatalog.Query("oats", "燕麦"), 40.0),
        Ingredient("牛奶", PublicFoodCatalog.Query("milk", "牛奶"), 250.0),
        Ingredient("酸奶", PublicFoodCatalog.Query("yogurt", "酸奶"), 150.0),
        Ingredient("香蕉", PublicFoodCatalog.Query("banana", "香蕉"), 100.0),
        Ingredient("苹果", PublicFoodCatalog.Query("apple", "苹果"), 150.0)
    )

    /** 载体：主食本体（饭=米饭、面=面条、粉=米粉），必须计入份量。 */
    private val carriers: List<Carrier> = listOf(
        Carrier("米饭", PublicFoodCatalog.Query("rice", "米饭"), 200.0),
        Carrier("面条", PublicFoodCatalog.Query("wheat noodles", "面条"), 220.0),
        Carrier("米粉", PublicFoodCatalog.Query("rice noodles", "米粉"), 220.0),
        Carrier("米线", PublicFoodCatalog.Query("rice noodles", "米线"), 220.0)
    )

    /**
     * 纯结构/修饰字：只描述做法、份量、拼盘方式，本身不承载营养，可出现在菜名里而不算「未解释残余」。
     * 注意：饭/面/粉/汤/粥/饼 这类承载主食或汤水的字**不在**此列——它们要么计入载体，要么直接导致拒绝。
     */
    private val structuralTokens: Set<String> = setOf(
        "套", "餐", "拼", "盘", "盖", "浇", "头", "加", "料", "做", "法", "份", "小", "大", "中", "常", "规", "双", "拼",
        "炒", "炸", "煎", "煮", "炖", "烤", "卤", "拌", "蒸", "焖", "烩", "煲", "鲜", "什", "锦", "丝", "丁", "块", "片", "串"
    )

    /** 做法词 → 需计入的用油份量（g）；只对明确用火烹制的做法补油。 */
    private val cookingOilGrams: Map<String, Double> = mapOf(
        "炒" to 12.0, "炸" to 25.0, "煎" to 10.0, "烤" to 8.0, "焖" to 10.0, "烩" to 8.0, "煮" to 5.0, "蒸" to 3.0
    )

    private fun normalize(raw: String): String = raw.trim().lowercase().replace(" ", "").replace("　", "")

    /**
     * 拆解一条菜名；无法完全解释时返回 null（拒绝估算，绝不猜残余配料）。
     * 返回的 canonicalLabel 只由白名单食材/载体标签拼成，不含原始菜名，可安全用于本机缓存键。
     */
    fun decompose(dishName: String): Decomposition? {
        val n = normalize(dishName)
        if (n.isEmpty()) return null
        val matched = mutableListOf<Ingredient>()
        val used = BooleanArray(n.length)
        for (ing in ingredients.sortedByDescending { it.token.length }) {
            var from = 0
            while (true) {
                val at = n.indexOf(ing.token, from)
                if (at < 0) break
                var free = true
                for (k in at until at + ing.token.length) if (used[k]) { free = false; break }
                if (free) {
                    for (k in at until at + ing.token.length) used[k] = true
                    matched += ing
                }
                from = at + 1
            }
        }
        if (matched.isEmpty()) return null
        // 残余字符：未被食材覆盖的字符，必须是结构/修饰字，否则拒绝（不猜隐藏配料）。
        var residual = ""
        for (k in n.indices) {
            if (used[k]) continue
            if (structuralTokens.contains(n[k].toString())) continue
            residual += n[k]
        }
        if (residual.isNotEmpty()) return null
        val components = mutableListOf<Pair<PublicFoodCatalog.Query, Double>>()
        for (ing in matched) components += ing.query to ing.defaultGrams
        // 载体：菜名里的 饭/面/粉 若未被更长的食材词覆盖，按主食计入。
        for (c in carriers) {
            val hit = n.contains(c.token)
            if (hit && components.none { it.first.label == c.query.label }) components += c.query to c.defaultGrams
        }
        if (components.isEmpty()) return null
        // 做法补油：只有菜名里确实出现该做法字时才补。
        var oil = 0.0
        for ((token, grams) in cookingOilGrams) if (n.contains(token)) oil = grams
        if (oil > 0.0) components += PublicFoodCatalog.Query("vegetable oil", "植物油") to oil
        val label = components.joinToString("+") { it.first.label }
        return Decomposition(label, components, matched.map { it.token })
    }

    /**
     * 整单拆解：任一条菜无法完全解释则整单拒绝（不产出一半估算）。
     * 返回与 WholeMealCatalog 同构的 MealRecipe 列表，便于既有整单估算流程复用。
     */
    fun match(names: List<String>): List<MealRecipe>? {
        if (names.isEmpty()) return null
        val out = names.map { raw -> decompose(raw) ?: return null }
        return out.map { MealRecipe(it.canonicalLabel, it.components) }
    }
}
