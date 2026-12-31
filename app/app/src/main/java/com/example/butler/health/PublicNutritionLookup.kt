package com.example.butler.health

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** 只允许发送经过本地白名单映射的通用食物词；商户名、菜名原文、备注、账户、交易号都不上传。 */
object PublicFoodCatalog {
    data class Query(val publicTerm: String, val label: String)
    private val rules: List<Pair<String, Query>> = listOf(
        "鸡蛋" to Query("egg", "鸡蛋"), "鸡胸" to Query("chicken breast", "鸡胸肉"), "鸡肉" to Query("chicken", "鸡肉"), "鸡腿" to Query("chicken", "鸡腿"),
        "牛肉" to Query("beef", "牛肉"), "猪肉" to Query("pork", "猪肉"), "排骨" to Query("pork", "排骨"), "豆腐" to Query("tofu", "豆腐"),
        "牛奶" to Query("milk", "牛奶"), "酸奶" to Query("yogurt", "酸奶"), "米饭" to Query("rice", "米饭"), "米粉" to Query("rice noodles", "米粉"),
        "米线" to Query("rice noodles", "米线"), "面包" to Query("bread", "面包"), "燕麦" to Query("oats", "燕麦"), "香蕉" to Query("banana", "香蕉"),
        "苹果" to Query("apple", "苹果"), "土豆" to Query("potato", "土豆"), "番茄" to Query("tomato", "番茄"), "西红柿" to Query("tomato", "西红柿")
    )
    /**
     * 只认“整条名称就是通用基础食材”（忽略首尾空白/大小写），不做子串猜测。
     * 鸡蛋灌饼、牛肉面、苹果醋、鸡腿堡等复合/加工食品即使含关键词也拒绝自动估算，避免把面粉/油/酱汁漏掉后冒算。
     */
    fun match(dishName: String): Query? {
        val normalized = dishName.trim().lowercase()
        return rules.firstOrNull { (keyword, _) -> keyword == normalized }?.second
    }
}

interface PublicNutritionTransport { fun get(url: String): TransportReply }
data class TransportReply(val code: Int, val body: String)

/** 仅HTTPS、超时、无Cookie、无重定向跳转；用户主动查询时才发请求。 */
object HttpsPublicNutritionTransport : PublicNutritionTransport {
    override fun get(url: String): TransportReply {
        if (!url.startsWith("https://world.openfoodfacts.org/")) return TransportReply(0, "")
        var c: HttpURLConnection? = null
        return try {
            c = (URL(url).openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"; connectTimeout = 5000; readTimeout = 8000
                instanceFollowRedirects = false; useCaches = false
                setRequestProperty("Accept", "application/json")
                setRequestProperty("User-Agent", "HengxuLocalNutrition/1 (com.example.butler)")
            }
            val code = c.responseCode
            if (code !in 200..299) return TransportReply(code, "")
            val input = c.inputStream ?: return TransportReply(0, "")
            val bytes = java.io.ByteArrayOutputStream()
            val buf = ByteArray(8192)
            input.use { stream ->
                while (true) {
                    val n = stream.read(buf); if (n < 0) break
                    if (bytes.size() + n > 1_500_000) return TransportReply(0, "") // 实际有界读取，不先把超大正文全部入内存
                    bytes.write(buf, 0, n)
                }
            }
            TransportReply(code, String(bytes.toByteArray(), Charsets.UTF_8))
        } catch (_: Exception) { TransportReply(0, "") } finally { c?.disconnect() }
    }
}

/** USDA/商业API的key不能硬编码进安装包；当前只用无需登录、允许公开读取的Open Food Facts产品库。 */
object PublicNutritionLookup {
    /** 仅用于显式用户查询的可替换传输；默认仍为固定主机HTTPS无凭据传输。测试不得借此变为默认联网。 */
    @Volatile internal var transportForQueries: PublicNutritionTransport? = null
    fun queryByUser(dishName: String, grams: Double?): EstimateResult = estimate(dishName, grams, transportForQueries ?: HttpsPublicNutritionTransport)
    data class Per100g(val name: String, val code: String, val facts: NutritionFacts, val brand: String)
    fun searchUrl(term: String): String {
        val q = URLEncoder.encode(term, "UTF-8").replace("+", "%20")
        return "https://world.openfoodfacts.org/cgi/search.pl?search_terms=" + q + "&search_simple=1&action=process&json=1&page_size=8&fields=code,product_name,product_name_zh,brands,nutriments"
    }

    /** 缺任一项四项营养即跳过，不以0补；取公开库第一条完整记录，不把它说成该店铺的实测值。 */
    fun parse(body: String): Per100g? {
        return try {
            val arr = JSONObject(body).optJSONArray("products") ?: return null
            for (i in 0 until arr.length()) {
                val o = arr.optJSONObject(i) ?: continue
                val n = o.optJSONObject("nutriments") ?: continue
                fun required(k: String): Double? { if (!n.has(k) || n.isNull(k)) return null; val v = n.optDouble(k, Double.NaN); return v.takeIf { it.isFinite() && it >= 0.0 } }
                val kcal = required("energy-kcal_100g") ?: continue
                val carb = required("carbohydrates_100g") ?: continue
                val protein = required("proteins_100g") ?: continue
                val fat = required("fat_100g") ?: continue
                if (listOf(kcal, carb, protein, fat).all { it == 0.0 }) continue
                val name = (o.optString("product_name_zh").ifBlank { o.optString("product_name") }).trim().take(80).ifBlank { "公开食物记录" }
                val code = o.optString("code").trim().filter { it.isLetterOrDigit() }.take(32)
                val brand = o.optString("brands").trim().take(60)
                return Per100g(name, code, NutritionFacts(carb, protein, fat, kcal), brand)
            }
            null
        } catch (_: Exception) { null }
    }

    /** 用户确认的通用词+克重才查询；返回按克重折算的估算，confidence低且来源公开透明。 */
    fun estimate(dishName: String, grams: Double?, transport: PublicNutritionTransport = HttpsPublicNutritionTransport): EstimateResult {
        val q = PublicFoodCatalog.match(dishName) ?: return EstimateResult(null, 0f, "OFF_PUBLIC", "菜品含多种食材或未收录为单一基础食物，不能凭名字猜四项，请手动精校")
        if (grams == null || !grams.isFinite() || grams <= 0.0 || grams > 10_000.0) return EstimateResult(null, 0f, "OFF_PUBLIC", "缺少有效克重，不能把每100克数值冒充本餐份量")
        val reply = transport.get(searchUrl(q.publicTerm))
        if (reply.code == 0) return EstimateResult(null, 0f, "OFF_PUBLIC", "公开营养源暂不可用（离线/超时），不回退编造估算；可稍后重试或手动精校")
        if (reply.code !in 200..299) return EstimateResult(null, 0f, "OFF_PUBLIC", "公开营养源返回异常，本次不产生估算，请稍后重试或手动精校")
        val p = parse(reply.body) ?: return EstimateResult(null, 0f, "OFF_PUBLIC", "公开库未找到四项完整的基础食物记录，本次不产生估算")
        if (!HealthIntakeRules.isUsable(MealEntry("probe", 0L, null, "probe", p.name, p.facts))) return EstimateResult(null, 0f, "OFF_PUBLIC", "公开记录数值异常，不采用")
        val ratio = grams / 100.0
        val scaled = NutritionFacts(p.facts.carbG * ratio, p.facts.proteinG * ratio, p.facts.fatG * ratio, p.facts.kcal * ratio)
        if (!HealthIntakeRules.isUsable(MealEntry("probe", 0L, null, "probe", p.name, scaled))) return EstimateResult(null, 0f, "OFF_PUBLIC", "折算结果异常，不采用")
        return EstimateResult(scaled, 0.3f, "OFF_PUBLIC:" + p.code + ":generic=" + q.label, "公开包装食品库按通用词匹配并折算，仅供低置信度估算参考，非该店铺/菜品实测；保存前请核对克重与实际份量")
    }
}
