# -*- coding: utf-8 -*-
"""A378 P3公开营养数据源底层守卫。行为主证：PublicNutritionLookupTest（Robolectric）。
本守卫只证明本地基础契约；尚不等于手机端联网实测/估算已上线/已接自动记账。"""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
HEALTH = ROOT / "app/app/src/main/java/com/example/butler/health"
TESTS = ROOT / "app/app/src/test/java/com/example/butler/health"

def _s(p): return p.read_text(encoding="utf-8")

def test_only_whitelisted_generic_queries_are_sent_over_https_without_credentials_or_redirects():
    src = _s(HEALTH / "PublicNutritionLookup.kt")
    for token in (
        "object PublicFoodCatalog", "fun match(dishName: String): Query?", "return rules.firstOrNull { (keyword, _) -> keyword == normalized }?.second",
        "if (bytes.size() + n > 1_500_000) return TransportReply(0, \"\")",
        "val buf = ByteArray(8192)",
        "val q = URLEncoder.encode(term, \"UTF-8\").replace(\"+\", \"%20\")",
        "https://world.openfoodfacts.org/cgi/search.pl?search_terms=",
        "val reply = transport.get(searchUrl(q.publicTerm))",
        "if (!url.startsWith(\"https://world.openfoodfacts.org/\")) return TransportReply(0, \"\")",
        "instanceFollowRedirects = false", "useCaches = false", "connectTimeout = 5000", "readTimeout = 8000",
    ):
        assert token in src, f"公开营养源缺隐私/网络边界：{token}"
    for forbidden in ("api_key", "apiKey", "DEMO_KEY", "token=", "setRequestProperty(\"Cookie", "setRequestProperty(\"Authorization", "http://", "MERCHANT", "txn.id", "SharedPreferences"):
        assert forbidden not in src, f"公开营养源不得硬编码凭据/明文/上传个人数据/写本机：{forbidden}"
    assert "readText" not in src, "不得先全量读入内存再限长"
    assert "contains(keyword)" not in src, "不得子串命中复合菜"
    assert "URLEncoder.encode(term" in src and "URLEncoder.encode(dishName" not in src
    assert "HealthHooks.nutritionEstimator =" not in src, "底层查询器不应偷自注入全局钩子"
    ui = (_s(ROOT / "app/app/src/main/java/com/example/butler/ui/HealthIntakeScreen.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeEditorController.kt") + _s(ROOT / "app/app/src/main/java/com/example/butler/presentation/health/HealthIntakeController.kt"))
    for token in (
        "PublicEstimateCacheService.query(ctx, existing.order.dishName, grams)", "withContext(Dispatchers.IO)",
        "if (canEstimate)", "PublicFoodCatalog.match(existing.order.dishName) != null && existing.entry?.precision != NutritionPrecision.CALIBRATED",
        "if (estimating) \"查询中…\" else \"按克重查询公开营养库\"", "请先输入本次食用的克重", "绝不上传店名", "不代表这份外卖实测", "低置信", "已预填四项，尚未保存", "本次查询未取得可用估算，未用查询结果预填或自动保存任何数值",
        "asEstimate = true", "checked.copy(precision = NutritionPrecision.ESTIMATED, calibratedAt = null)",
        "HealthStore.createEstimatedMeal(ctx, value)", "HealthStore.saveEstimatedMeal(ctx, value)", "HealthStore.removeEstimatedMeal(ctx, entry.id)",
        "if (asEstimate) \"保存估算\" else \"保存\"",
    ):
        assert token in ui, f"P3公开估算真实UI缺受控触发/低置信诚实性：{token}"
    assert "PublicNutritionLookup.estimate(existing.order.dishName" not in ui and "HealthHooks.nutritionEstimator =" not in ui, "UI不得绕过显式入口或自动注入全局估算"
    assert "AutoBookStore.commit" not in ui and "AutoBookStore.revoke" not in ui and "AutoBookStore.saveEta" not in ui, "公开估算不得改财务"
    ui_t = _s(ROOT / "app/app/src/test/java/com/example/butler/ui/HealthIntakeUiTest.kt")
    for name in ("publicEstimateOnlyOnUserRequestShowsLowConfidenceAndSavesSeparateEstimatedFactNotCalibration", "compositeDishOfflineOrBadGramsNeverQueryOrInventFacts", "badWeightOrOfflineShowsReasonNeverPrefillsOrSaves", "changingGramsDuringLookupDiscardsStalePrefillAndLaterQueryFailureNeverLeavesOldEstimateSaveable"):
        assert name in ui_t, f"缺少真实Compose公开估算验证：{name}"
    cache=_s(HEALTH/"PublicEstimateCacheService.kt")
    for token in ("FRESH_MS = 7L * 86_400_000L","MAX_STALE_MS = 30L * 86_400_000L","MAX_LOCAL_ROWS = 128","private const val PREFIX = \"off-public-v2:\"","key(q.publicTerm, q.label, grams)","if (q == null || grams == null || !grams.isFinite() || grams <= 0.0 || grams > 10_000.0) return PublicNutritionLookup.estimate(dishName, grams, transport)","age in 0..FRESH_MS","HealthStore.putEstimateCache(ctx, cacheKey, HealthStore.CachedEstimate(remote.facts, remote.confidence, remote.source, nowMs))","age in 0..MAX_STALE_MS","可能已过时","不会自动保存","HealthIntakeRules.isUsable(MealEntry(","c.confidence <= 0f || c.confidence > 1f"):
        assert token in cache, f"公开估算缓存缺成功才写/新鲜或过期明示/坏缓存拒绝：{token}"
    for forbidden in ("import android.util.Log","URLEncoder.encode(dishName","URL(","txnId","merchant","Cookie","Authorization"):
        assert forbidden not in cache, f"缓存不得含原文/个人标识或另发网络：{forbidden}"
    ct=_s(TESTS/"PublicEstimateCacheServiceTest.kt")
    for name in ("userRequestedSuccessCachesLocallyFreshHitOfflineAndExplicitOldFallbackOnlyAfterTtl","failuresInvalidTermsOrGramsDoNotCacheAndCorruptCacheCannotInventEstimate","aliasesSharingSameEnglishFoodTermKeepTheirOwnLabelAndDoNotBorrowAnotherAliasCache","publicCacheKeepsBoundedOwnRowsAndEvictsOnlyItsOldestNeverOtherEstimateRows","concurrentSuccessCachesForDistinctKeysDoNotLoseEachOthersRows"):
        assert name in ct
    # 审查确认的竞态/旧预填污染回归：请求代次、克重变化清旧估算、查询失败不冒称未预填。
    for token in ("private var estimateRequest = 0", "estimateRequest++; estimating = false; estimateSource = \"\"", "if (asEstimate) { draft = FoodDraft(); asEstimate = false; attempted = false }", "estimateRequest++; val token = estimateRequest", "if (token != estimateRequest) return@launch", "本次查询未取得可用估算，未用查询结果预填或自动保存任何数值。"):
        assert token in ui, f"公开估算缺在途结果失效/旧预填清理：{token}"
    store=_s(HEALTH/"HealthStore.kt")
    for token in ("fun putEstimateCache(ctx: Context, dishKey: String, v: CachedEstimate) = synchronized(LOCK) {", "it.firstOrNull()?.startsWith(\"off-public-v2:\") != true", "rows.filter { it.firstOrNull()?.startsWith(\"off-public-v2:\") == true }.takeLast(128)", "saveRows(ctx, KEY_ESTIMATE_CACHE, legacy + own)"):
        assert token in store, f"公开估算缓存缺并发保护/专属有界淘汰：{token}"


def test_missing_macros_never_default_zero_and_failures_never_invent_estimates():
    src = _s(HEALTH / "PublicNutritionLookup.kt")
    for token in (
        "if (!n.has(k) || n.isNull(k)) return null",
        "val kcal = required(\"energy-kcal_100g\") ?: continue",
        "val carb = required(\"carbohydrates_100g\") ?: continue",
        "val protein = required(\"proteins_100g\") ?: continue",
        "val fat = required(\"fat_100g\") ?: continue",
        "if (listOf(kcal, carb, protein, fat).all { it == 0.0 }) continue",
        "if (grams == null || !grams.isFinite() || grams <= 0.0 || grams > 10_000.0)",
        "if (reply.code == 0) return EstimateResult(null, 0f, \"OFF_PUBLIC\"",
        "if (reply.code !in 200..299) return EstimateResult(null, 0f, \"OFF_PUBLIC\"",
        "val p = parse(reply.body) ?: return EstimateResult(null, 0f, \"OFF_PUBLIC\"",
        "return EstimateResult(scaled, 0.3f, \"OFF_PUBLIC:\" + p.code + \":generic=\" + q.label",
        "非该店铺/菜品实测",
    ):
        assert token in src, f"公开营养源诚实性缺契约：{token}"


def test_lookup_matrix_tests_exist_and_guard_wired_to_preflight_with_p3_still_planned():
    t = _s(TESTS / "PublicNutritionLookupTest.kt")
    for name in ("onlySingleGenericWhitelistedTermsLeaveDeviceMultipleDishesNeverGuess", "parserSkipsIncompleteProductsAndNeverDefaultsMissingMacrosToZero",
                 "successfulPublicLookupSendsOnlyGenericTermScalesByConfirmedGramsAndMarksLowConfidence", "missingWeightUnknownOrAmbiguousDishMakesNoRequestAndNoEstimate",
                 "offlineHttpErrorMalformedOrIncompleteSourceDegradesHonestlyWithoutInventedNumbers"):
        assert name in t, f"公开源行为测试缺：{name}"
    pre = _s(ROOT / "tools/preflight_ci.py")
    assert "tests/test_health_public_nutrition_guard.py" in pre, "公开源守卫未挂preflight"
    hub = _s(ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensCategory.kt")
    for label in ('"骑行自动接入 · 手环"',):
        row = next(line for line in hub.splitlines() if label in line and line.strip().startswith("HubItem("))
        assert 'badge = "规划中", enabled = false' in row, f"P3/P4未完成仍须灰显：{label}"
