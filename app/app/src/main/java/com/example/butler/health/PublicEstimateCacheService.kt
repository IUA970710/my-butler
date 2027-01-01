package com.example.butler.health

import android.content.Context
import java.math.BigDecimal

/**
 * P3 公开估算的本机缓存门面：只缓存用户主动查询后成功拿到的四项通用基础食材估算。
 * 键含白名单通用词+用户确认的克重；整单键只由白名单成分拼成；绝不缓存原始菜名/商户/交易，访问失败不写。
 * 默认新鲜7天、最多保留可离线参考30天并明确标旧；超过不冒充当前。
 */
object PublicEstimateCacheService {
    const val FRESH_MS = 7L * 86_400_000L
    const val MAX_STALE_MS = 30L * 86_400_000L
    // 新鲜度和30天上限之外，只保留最多128个最近成功缓存键；超限由最旧淘汰，不承诺无限历史可离线。
    private const val PREFIX = "off-public-v2:"
    const val MAX_LOCAL_ROWS = 128

    // 键含本地白名单英文词、当前通用中文标签和确认克重：同一英文词的不同别名不互借来源标签。
    private fun key(publicTerm: String, label: String, grams: Double): String {
        val g = BigDecimal.valueOf(grams).stripTrailingZeros().toPlainString()
        return PREFIX + publicTerm + ":" + label + ":" + g
    }
    /** 整单缓存键只由白名单成分构成（通用英文词+本地标签+克重）：模板路径与白名单分解路径同口径，绝不含原始菜名/商户/交易。 */
    private fun wholeKey(components: List<Pair<PublicFoodCatalog.Query, Double>>): String {
        val body = components.joinToString("+") { c ->
            c.first.publicTerm + ":" + c.first.label + ":" + BigDecimal.valueOf(c.second).stripTrailingZeros().toPlainString()
        }
        return PREFIX + "whole:" + body
    }
    private fun validCache(c: HealthStore.CachedEstimate?): Boolean {
        if (c == null || !c.confidence.isFinite() || c.confidence <= 0f || c.confidence > 1f) return false
        if (!c.source.startsWith("OFF_PUBLIC:")) return false
        return HealthIntakeRules.isUsable(MealEntry("cache-probe", 1L, null, "probe", "cached", c.facts))
    }
    private fun ageText(ms: Long): String = when { ms < 3_600_000L -> (ms / 60_000L).coerceAtLeast(1L).toString() + "分钟前"; ms < 86_400_000L -> (ms / 3_600_000L).toString() + "小时前"; else -> (ms / 86_400_000L).toString() + "天前" }

    /** 自动整单：只按白名单成分缓存合计值，绝不缓存原始菜名/商户/交易；查询失败不造数。 */
    fun estimateWholeMeal(ctx: Context, names: List<String>, nowMs: Long = System.currentTimeMillis(), transport: PublicNutritionTransport = PublicNutritionLookup.transportForQueries ?: HttpsPublicNutritionTransport): EstimateResult {
        if (nowMs <= 0L) return PublicNutritionLookup.estimateWholeMeal(names, transport)
        // 模板命中走模板成分，模板未命中走白名单分解成分；两者都只用白名单成分拼键，与真实估算路径同优先级。
        val components = WholeMealCatalog.match(names)?.flatMap { it.components }
            ?: WholeMealDecomposer.match(names)?.flatMap { it.components }
        if (components == null) return PublicNutritionLookup.estimateWholeMeal(names, transport)
        val cacheKey = wholeKey(components)
        val cached = HealthStore.cachedEstimate(ctx, cacheKey).takeIf(::validCache)
        val age = cached?.let { nowMs - it.ts } ?: -1L
        if (cached != null && age in 0..FRESH_MS) return EstimateResult(cached.facts, cached.confidence, cached.source, "使用本机缓存（" + ageText(age) + "自动整单查询成功的公开库低置信估算，非本店实测）；保存前仍需核对。")
        val remote = PublicNutritionLookup.estimateWholeMeal(names, transport)
        if (remote.facts != null) { HealthStore.putEstimateCache(ctx, cacheKey, HealthStore.CachedEstimate(remote.facts, remote.confidence, remote.source, nowMs)); return remote }
        if (cached != null && age in 0..MAX_STALE_MS) return EstimateResult(cached.facts, cached.confidence, cached.source, "本次公开源不可用，使用本机上次成功整单缓存（" + ageText(age) + "，可能已过时；非本店实测）；不会自动保存。")
        return remote
    }

    /**
     * 仅由用户在摄入弹层点查询后调用。命中新鲜缓存时不联网；网络失败只可回退仍然有界的旧成功缓存并清楚说明；
     * 其它失败保持EstimateResult.facts=null，绝不从坏缓存造数。
     */
    fun query(ctx: Context, dishName: String, grams: Double?, nowMs: Long = System.currentTimeMillis(), transport: PublicNutritionTransport = PublicNutritionLookup.transportForQueries ?: HttpsPublicNutritionTransport): EstimateResult {
        val q = PublicFoodCatalog.match(dishName)
        if (q == null || grams == null || !grams.isFinite() || grams <= 0.0 || grams > 10_000.0) return PublicNutritionLookup.estimate(dishName, grams, transport)
        if (nowMs <= 0L) return PublicNutritionLookup.estimate(dishName, grams, transport)
        val cacheKey = key(q.publicTerm, q.label, grams)
        val cached = HealthStore.cachedEstimate(ctx, cacheKey).takeIf(::validCache)
        val age = cached?.let { nowMs - it.ts } ?: -1L
        if (cached != null && age in 0..FRESH_MS) return EstimateResult(cached.facts, cached.confidence, cached.source, "使用本机缓存（" + ageText(age) + "查询成功的公开库低置信估算，非本店实测）；保存前仍需你核对克重，不自动保存。")
        val remote = PublicNutritionLookup.estimate(dishName, grams, transport)
        if (remote.facts != null) {
            HealthStore.putEstimateCache(ctx, cacheKey, HealthStore.CachedEstimate(remote.facts, remote.confidence, remote.source, nowMs))
            return remote
        }
        if (cached != null && age in 0..MAX_STALE_MS) return EstimateResult(cached.facts, cached.confidence, cached.source, "本次公开源不可用，使用本机上次成功缓存（" + ageText(age) + "，可能已过时；非本店实测）。已知旧值仅供参考，不会自动保存；可稍后重试或手动精校。")
        return remote
    }
}
