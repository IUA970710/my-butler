package com.example.butler.ui

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.core.app.ApplicationProvider
import com.example.butler.DarkColors
import com.example.butler.LocalAppDark
import com.example.butler.autobook.*
import com.example.butler.data.AssetStore
import com.example.butler.health.*
import org.junit.Assert.*
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** P2真实Compose：真实财务种子→点外卖明细→四输入精校→同位修改→总账/目标差距；不改财务。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class HealthIntakeUiTest {
    @get:Rule val composeRule = createComposeRule()
    private val ctx get() = ApplicationProvider.getApplicationContext<Context>()
    private val account = "微信钱包"
    private val now = System.currentTimeMillis()

    @Before fun reset() {
        ctx.getSharedPreferences("butler_health_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_assets_v1", Context.MODE_PRIVATE).edit().clear().commit()
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 100.0, "虚拟账户")))
        AutoBookStore.setManualAccounts(ctx, emptySet())
        AutoBookStore.setEnabled(ctx, true)
    }

    @After fun resetTransport() { PublicNutritionLookup.transportForQueries = null }
    private class FakePublicTransport(val reply: TransportReply) : PublicNutritionTransport {
        var calls = 0; var url = ""
        override fun get(url: String): TransportReply { calls++; this.url = url; return reply }
    }
    private fun linkSingleDish(id: String, dish: String) {
        HealthStore.upsertMealPortions(ctx, listOf(MealPortionRecord("cap-$id", "com.sankuai.meituan", "老王黄焖鸡", 0L, now, id, MealPortion(name = dish))))
    }

    private fun txn(id: String = "meal-t1", merchant: String = "老王黄焖鸡") = AutoTxn(
        id, now, "com.sankuai.meituan", "美团", "支付结果", TxKind.EXPENSE, 32.5, merchant, "餐饮外卖",
        account, "", listOf(BalanceDelta(account, -32.5)), 90, "dedup-" + id, "支付成功 ¥32.50"
    )

    private fun seed(txn: AutoTxn = txn()) { assertTrue("测试种子必须真实落账", AutoBookStore.commit(ctx, txn).committed) }

    private fun setScreen(context: Context = ctx) {
        composeRule.setContent {
            CompositionLocalProvider(LocalAppDark provides true, LocalContext provides context) {
                MaterialTheme(colorScheme = DarkColors) { HealthIntakeScreen(onBack = {}) }
            }
        }
    }

    @Test fun emptyLedgerSaysUnknownNotZeroAndDayNavigationKeepsMissingDayHonest() {
        setScreen()
        composeRule.onNodeWithText("每日摄入总账").assertIsDisplayed()
        composeRule.onNodeWithTag("intake_unknown").assertTextContains("摄入未知", substring = true)
        composeRule.onNodeWithText("这一天没有可精校的餐饮外卖支出。可切换其它日期；这里没有绑定财务单的外卖餐次，可用上方“记录一份自有食物”，或在其它日期的餐次弹层中手动发起公开库估算。").performScrollTo().assertIsDisplayed()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        // 页面下方已滚到底部；先把内容滚回顶部，日期导航按钮才在可见区可点（新增净平衡卡后页面更长）。
        composeRule.onNodeWithTag("intake_unknown").performScrollTo()
        composeRule.onNodeWithTag("intake_prev_day").performClick()
        composeRule.onNodeWithTag("intake_day").assertTextContains("-", substring = true)
        composeRule.onNodeWithTag("intake_unknown").performScrollTo().assertIsDisplayed()
    }

    @Test fun pendingDiningExpenseCalibrateEditInPlaceAndNeverTouchAutobook() {
        val real = txn(); seed(real)
        val beforeTxn = AutoBookStore.loadTxns(ctx)
        setScreen()
        composeRule.onNodeWithTag("intake_order_meal-t1").performScrollTo().assertTextContains("待精校", substring = true).performClick()
        composeRule.onNodeWithText("精校这单营养").assertIsDisplayed()
        // 未填写前不当0、不新增；保存空表单必须报明确字段错误并保留弹层。
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick()
        composeRule.onNodeWithText("请填写碳水").assertIsDisplayed()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        composeRule.onNodeWithTag("intake_carb").performTextInput("50")
        composeRule.onNodeWithTag("intake_protein").performTextInput("20")
        composeRule.onNodeWithTag("intake_fat").performTextInput("10")
        composeRule.onNodeWithTag("intake_kcal").performTextInput("350")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val saved = HealthStore.mealEntries(ctx).single()
        assertEquals("meal-t1", saved.txnId); assertEquals(NutritionPrecision.CALIBRATED, saved.precision)
        assertEquals(NutritionFacts(50.0, 20.0, 10.0, 350.0), saved.facts)
        composeRule.onNodeWithTag("intake_order_meal-t1").assertTextContains("已精校", substring = true)
        composeRule.onNodeWithTag("intake_total_kcal").assertTextContains("350 kcal", substring = true).assertTextContains("达标线未开启", substring = true)

        // 再点同位修改：自动回填原值，不改ID/交易/时间，不新增第二条。
        composeRule.onNodeWithTag("intake_order_meal-t1").performScrollTo().performClick()
        composeRule.onNodeWithText("修改精校值").assertIsDisplayed()
        composeRule.onNodeWithTag("intake_carb").assertTextContains("50")
        composeRule.onNodeWithTag("intake_kcal").performTextReplacement("360")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val edited = HealthStore.mealEntries(ctx).single()
        assertEquals(saved.id, edited.id); assertEquals(saved.ts, edited.ts); assertEquals(saved.txnId, edited.txnId)
        assertEquals(360.0, edited.facts.kcal, 0.0); assertEquals(50.0, edited.facts.carbG, 0.0)
        assertTrue(edited.calibratedAt!! >= saved.calibratedAt!!)
        // 只读财务证据/金额/账户均原样；只扣过真实种子那一笔。
        assertEquals(beforeTxn, AutoBookStore.loadTxns(ctx))
        assertEquals(67.5, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun summaryComparesToUserConfiguredTargetsAndShowsGapWithoutDiagnosis() {
        seed()
        val pending = HealthMealSources.pendingEntry(HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), emptyList()).single())
        val calibrated = HealthIntakeRules.calibrate(pending, FoodDraft("x", "100", "40", "15", "700"), now).value!!
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, calibrated))
        assertEquals(HealthWriteResult.OK, HealthStore.saveNutritionTargets(ctx, DailyTargets(kcalMin = 1800.0, kcalMax = 2200.0, proteinMin = 100.0, fatMax = 10.0, enabled = true)))
        setScreen()
        composeRule.onNodeWithTag("intake_total_kcal").assertTextContains("700 kcal", substring = true).assertTextContains("低于自设下限", substring = true)
        composeRule.onNodeWithText("距自设下限还差 1100").assertIsDisplayed()
        composeRule.onNodeWithTag("intake_total_protein").assertTextContains("低于自设下限", substring = true)
        composeRule.onNodeWithTag("intake_total_fat").assertTextContains("高于自设上限", substring = true)
        composeRule.onNodeWithText("高于自设上限 5").assertIsDisplayed()
        composeRule.onNodeWithText("以上仅对照你自设的目标区间，不是医疗诊断；数据来自已保存的估算/精校餐次。").assertIsDisplayed()
    }

    @Test fun diskFailureKeepsSheetOpenAndShowsHonestErrorWithoutAddingFact() {
        seed(); setScreen(FailingWriteContext(ctx))
        composeRule.onNodeWithTag("intake_order_meal-t1").performScrollTo().performClick()
        composeRule.onNodeWithTag("intake_carb").performTextInput("50")
        composeRule.onNodeWithTag("intake_protein").performTextInput("20")
        composeRule.onNodeWithTag("intake_fat").performTextInput("10")
        composeRule.onNodeWithTag("intake_kcal").performTextInput("350")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        composeRule.onNodeWithText("保存失败，本机数据未改动，请重试").assertIsDisplayed()
        composeRule.onNodeWithText("精校这单营养").assertIsDisplayed()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        assertEquals(HealthIntakeRules.mealIdForTxn("meal-t1"), HealthIntakeRules.mealIdForTxn("meal-t1"))
    }

    @Test fun undoCalibrationNeedsConfirmationKeepsFinanceAndAllowsCleanReentry() {
        seed()
        val pending = HealthMealSources.pendingEntry(HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), emptyList()).single())
        val original = HealthIntakeRules.calibrate(pending, FoodDraft("x", "50", "20", "10", "350"), now).value!!
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, original))
        val financeBefore = AutoBookStore.loadTxns(ctx)
        setScreen()
        composeRule.onNodeWithTag("intake_order_meal-t1").performScrollTo().performClick()
        composeRule.onNodeWithTag("delete_intake_button").performScrollTo().performClick()
        composeRule.onNodeWithText("撤销这次精校？").assertIsDisplayed()
        composeRule.onNodeWithText("原财务支出保留，不会删除或退款", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("cancel_delete_intake").performClick()
        composeRule.onNodeWithText("修改精校值").assertIsDisplayed()
        assertEquals(listOf(original), HealthStore.mealEntries(ctx))
        // 真正确认后才删营养事实；财务流水/资产原样。
        composeRule.onNodeWithTag("delete_intake_button").performScrollTo().performClick()
        composeRule.onNodeWithTag("confirm_delete_intake").performClick()
        composeRule.waitForIdle()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        assertEquals(financeBefore, AutoBookStore.loadTxns(ctx))
        assertEquals(67.5, AssetStore.load(ctx).single().amount, 0.001)
        composeRule.onNodeWithTag("intake_order_meal-t1").performScrollTo().assertTextContains("待精校", substring = true).performClick()
        composeRule.onNodeWithText("精校这单营养").assertIsDisplayed()
        composeRule.onNodeWithTag("intake_carb").performTextInput("60")
        composeRule.onNodeWithTag("intake_protein").performTextInput("25")
        composeRule.onNodeWithTag("intake_fat").performTextInput("12")
        composeRule.onNodeWithTag("intake_kcal").performTextInput("420")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick()
        composeRule.waitForIdle()
        val again = HealthStore.mealEntries(ctx).single()
        assertEquals(original.id, again.id); assertEquals("meal-t1", again.txnId)
        assertEquals(NutritionFacts(60.0, 25.0, 12.0, 420.0), again.facts)
        assertEquals(NutritionPrecision.CALIBRATED, again.precision)
        assertEquals(financeBefore, AutoBookStore.loadTxns(ctx))
        composeRule.onNodeWithTag("intake_order_meal-t1").assertTextContains("已精校", substring = true)
        composeRule.onNodeWithTag("intake_total_kcal").assertTextContains("420 kcal", substring = true)
    }

    @Test fun sameKnownDishOffersPreviousCalibrationAsReferenceButStillSavesSeparateConfirmedMeal() {
        // 取今天零点后1分钟与「当前-1小时」中较晚者：既保证是当天总账，又绝不触发未来时间戳拒绝。
        val todayStart = java.util.Calendar.getInstance().apply { set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0); set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0) }.timeInMillis
        val noon = maxOf(todayStart + 60_000L, System.currentTimeMillis() - 3_600_000L)
        val first = txn().copy(ts = noon, evidence = "午餐第一单 支付成功 ¥32.50 凭证A", dedupKey = "proof-first-lunch")
        val second = txn(id = "meal-t2").copy(ts = noon + 120_000L, evidence = "午餐第二单 支付成功 ¥32.50 凭证B", dedupKey = "proof-second-lunch")
        seed(first); seed(second)
        assertEquals(2, HealthStore.upsertMealPortions(ctx, listOf(
            MealPortionRecord("c1", first.packageName, first.merchant, 0L, first.ts, first.id, MealPortion("黄焖鸡米饭")),
            MealPortionRecord("c2", second.packageName, second.merchant, 0L, second.ts, second.id, MealPortion("黄焖鸡米饭"))
        )))
        // 第一单按实际份量精校；第二单未填之前不计入、不自动继承为已精校。
        setScreen()
        composeRule.onNodeWithTag("intake_order_" + first.id).performScrollTo().performClick()
        composeRule.onNodeWithTag("intake_carb").performTextInput("55")
        composeRule.onNodeWithTag("intake_protein").performTextInput("22")
        composeRule.onNodeWithTag("intake_fat").performTextInput("11")
        composeRule.onNodeWithTag("intake_kcal").performTextInput("380")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick(); composeRule.waitForIdle()
        val savedFirst = HealthStore.mealEntries(ctx).single()
        assertEquals(first.id, savedFirst.txnId)
        composeRule.onNodeWithTag("intake_order_" + second.id).performScrollTo().assertTextContains("待精校", substring = true).performClick()
        composeRule.onNodeWithTag("intake_reuse_hint", useUnmergedTree = true).assertExists().performScrollTo().assertIsDisplayed().assertTextContains("上次热量 380 kcal", substring = true).assertTextContains("也不会计入", substring = true)
        composeRule.onNodeWithTag("intake_carb").assertTextContains("55"); composeRule.onNodeWithTag("intake_kcal").assertTextContains("380")
        // 打开参考表单尚未保存：仍只有第一条事实，总账不提前累加第二次。
        assertEquals(listOf(savedFirst), HealthStore.mealEntries(ctx))
        composeRule.onNodeWithTag("intake_kcal").performTextReplacement("400")
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick(); composeRule.waitForIdle()
        val all = HealthStore.mealEntries(ctx)
        assertEquals(2, all.size); assertTrue(all.all { it.precision == NutritionPrecision.CALIBRATED })
        assertEquals(savedFirst.facts, all.single { it.txnId == first.id }.facts)
        assertEquals(400.0, all.single { it.txnId == second.id }.facts.kcal, 0.0)
        assertNotEquals(all[0].id, all[1].id)
        // 两单都真实扣款，营养写入不再次扣款。
        assertEquals(35.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun financiallyRevokedExpenseMakesNutritionOrphanVisibleExcludedAndUndoable() {
        seed()
        val pending = HealthMealSources.pendingEntry(HealthMealSources.fromOrders(AutoBookStore.loadTxns(ctx), emptyList()).single())
        val original = HealthIntakeRules.calibrate(pending, FoodDraft("x", "50", "20", "10", "350"), now).value!!
        assertEquals(HealthWriteResult.OK, HealthStore.createCalibratedMeal(ctx, original))
        assertTrue(AutoBookStore.revoke(ctx, "meal-t1"))
        setScreen()
        // 财务撤销后：原精校不再计入、不显示有效餐饮单，但孤儿记录可见并可单独撤销；不自动删营养/改财务。
        composeRule.onNodeWithTag("intake_order_meal-t1").assertDoesNotExist()
        composeRule.onNodeWithTag("intake_unknown").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("intake_orphan_" + original.id).performScrollTo().assertIsDisplayed().assertTextContains("不计入总账", substring = true).performClick()
        composeRule.onNodeWithText("失效来源精校").assertIsDisplayed()
        composeRule.onNodeWithTag("save_intake_button").assertDoesNotExist()
        composeRule.onNodeWithTag("delete_intake_button").performScrollTo().performClick()
        composeRule.onNodeWithTag("confirm_delete_intake").performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        assertTrue(AutoBookStore.loadTxns(ctx).single().revoked)
        assertEquals(100.0, AssetStore.load(ctx).single().amount, 0.001)
        composeRule.onNodeWithTag("intake_orphan_" + original.id).assertDoesNotExist()
    }

    @Test fun publicEstimateOnlyOnUserRequestShowsLowConfidenceAndSavesSeparateEstimatedFactNotCalibration() {
        val real = txn(id = "meal-egg"); seed(real); linkSingleDish("meal-egg", "鸡蛋")
        val fake = FakePublicTransport(TransportReply(200, "{\"products\":[{\"code\":\"456\",\"product_name_zh\":\"通用鸡蛋样例\",\"brands\":\"样例\",\"nutriments\":{\"energy-kcal_100g\":150,\"carbohydrates_100g\":1.2,\"proteins_100g\":12.5,\"fat_100g\":10}}]}"))
        PublicNutritionLookup.transportForQueries = fake
        setScreen()
        composeRule.onNodeWithTag("intake_order_meal-egg").performScrollTo().performClick()
        composeRule.onNodeWithText("公开库估算（可选）").assertIsDisplayed()
        assertEquals("打开弹层不得自动联网", 0, fake.calls)
        composeRule.onNodeWithTag("intake_est_grams").performTextInput("150")
        composeRule.onNodeWithTag("intake_est_lookup").performScrollTo().performClick()
        composeRule.waitUntil(5000) { composeRule.onAllNodesWithTag("intake_est_notice", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
        assertEquals(1, fake.calls)
        assertTrue(fake.url.startsWith("https://world.openfoodfacts.org/cgi/search.pl?"))
        assertTrue(fake.url.contains("search_terms=egg")); assertFalse("不得上传原始菜名/商户/交易", fake.url.contains("鸡蛋") || fake.url.contains("老王") || fake.url.contains("meal-egg"))
        assertTrue(HealthStore.mealEntries(ctx).isEmpty()) // 查询成功只预填，尚未保存
        composeRule.onNodeWithTag("intake_carb").assertTextContains("1.8", substring = true)
        composeRule.onNodeWithTag("intake_protein").assertTextContains("18.75", substring = true)
        composeRule.onNodeWithTag("intake_fat").assertTextContains("15", substring = true)
        composeRule.onNodeWithTag("intake_kcal").assertTextContains("225", substring = true)
        composeRule.onNodeWithTag("intake_est_source", useUnmergedTree = true).assertTextContains("OFF_PUBLIC:456:generic=鸡蛋", substring = true)
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().assertTextContains("保存估算").performClick()
        composeRule.waitForIdle()
        val saved = HealthStore.mealEntries(ctx).single()
        assertEquals(NutritionPrecision.ESTIMATED, saved.precision); assertNull(saved.calibratedAt)
        assertEquals(1.8, saved.facts.carbG, 1e-9); assertEquals(18.75, saved.facts.proteinG, 1e-9); assertEquals(15.0, saved.facts.fatG, 1e-9); assertEquals(225.0, saved.facts.kcal, 1e-9)
        assertTrue(HealthStore.calibratedMealFor(ctx, saved.dishKey) == null)
        assertEquals(listOf(real), AutoBookStore.loadTxns(ctx))
        // 重新打开估算记录：保持估算身份、撤销后回到待填写，不误标精校。
        composeRule.onNodeWithTag("intake_order_meal-egg").performScrollTo().performClick()
        composeRule.onNodeWithText("修改已保存的估算").assertIsDisplayed()
        composeRule.onNodeWithTag("delete_intake_button").performScrollTo().performClick()
        composeRule.onNodeWithText("撤销这次估算？").assertIsDisplayed()
        composeRule.onNodeWithTag("confirm_delete_intake").performClick(); composeRule.waitForIdle()
        assertTrue(HealthStore.mealEntries(ctx).isEmpty()); assertEquals(listOf(real), AutoBookStore.loadTxns(ctx))
    }

    @Test fun compositeDishOfflineOrBadGramsNeverQueryOrInventFacts() {
        val real = txn(id = "meal-pancake"); seed(real); linkSingleDish("meal-pancake", "鸡蛋灌饼")
        val fake = FakePublicTransport(TransportReply(200, "{\"products\":[{\"code\":\"456\",\"product_name_zh\":\"通用鸡蛋样例\",\"brands\":\"样例\",\"nutriments\":{\"energy-kcal_100g\":150,\"carbohydrates_100g\":1.2,\"proteins_100g\":12.5,\"fat_100g\":10}}]}"))
        PublicNutritionLookup.transportForQueries = fake
        setScreen()
        composeRule.onNodeWithTag("intake_order_meal-pancake").performScrollTo().performClick()
        composeRule.onNodeWithTag("intake_est_lookup").assertDoesNotExist()
        composeRule.onNodeWithText("这单是复合菜或未收录为单一基础食材，不按菜名猜公开库估算；请按实际配料和份量手动填写。").assertIsDisplayed()
        assertEquals(0, fake.calls); assertTrue(HealthStore.mealEntries(ctx).isEmpty())
    }

    @Test fun badWeightOrOfflineShowsReasonNeverPrefillsOrSaves() {
        seed(txn(id = "meal-rice")); linkSingleDish("meal-rice", "米饭")
        val offline = FakePublicTransport(TransportReply(0, ""))
        PublicNutritionLookup.transportForQueries = offline
        setScreen()
        composeRule.onNodeWithTag("intake_order_meal-rice").performScrollTo().performClick()
        composeRule.onNodeWithTag("intake_est_lookup").performScrollTo().performClick()
        composeRule.waitForIdle()
        assertEquals("空克重不得发请求", 0, offline.calls)
        composeRule.onNodeWithTag("intake_est_notice", useUnmergedTree = true).assertTextContains("请先输入本次食用的克重", substring = true)
        composeRule.onNodeWithTag("intake_est_grams").performTextInput("abc"); composeRule.onNodeWithTag("intake_est_lookup").performClick(); composeRule.waitForIdle()
        assertEquals("非法克重不得发请求", 0, offline.calls)
        composeRule.onNodeWithTag("intake_est_grams").performTextClearance(); composeRule.onNodeWithTag("intake_est_grams").performTextInput("150")
        composeRule.onNodeWithTag("intake_est_lookup").performClick()
        composeRule.waitUntil(5000) { offline.calls == 1 && composeRule.onAllNodesWithText("暂不可用", substring = true).fetchSemanticsNodes().isNotEmpty() }
        assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick(); composeRule.waitForIdle()
        assertTrue("失败后空草稿不能保存为营养", HealthStore.mealEntries(ctx).isEmpty())
    }

    @Test fun dailyRecordedEnergyCardSeparatesEstimatedActivityAndShowsOnlyRecordedDifference() {
        val day = HealthStore.dayKey(now)
        HealthStore.addMeal(ctx, MealEntry("m-energy", now, null, "manual|rice", "米饭", NutritionFacts(60.0, 15.0, 8.0, 500.0), NutritionPrecision.CALIBRATED, now))
        HealthStore.addWorkoutLog(ctx, WorkoutLog("ride-real", now, WorkoutType.CYCLING, kcal=300.25, source="IGPSPORT"))
        HealthStore.addWorkoutLog(ctx, WorkoutLog("body-est", now, WorkoutType.BODYWEIGHT, 3, 10, null, 30.0, null, 139.7, "PLAN_ESTIMATED"))
        setScreen()
        composeRule.onNodeWithTag("daily_energy_intake", useUnmergedTree=true).performScrollTo().assertTextContains("已记录摄入：500 kcal", substring=true)
        composeRule.onNodeWithTag("daily_energy_activity", useUnmergedTree=true).assertTextContains("440", substring=true).assertTextContains("其中公式估算 139.7 kcal、1 条", substring=true).assertTextContains("不是全天消耗", substring=true)
        composeRule.onNodeWithTag("daily_energy_diff", useUnmergedTree=true).assertTextContains("= 60 kcal", substring=true)
        composeRule.onNodeWithText("未计算基础代谢或全天总消耗", substring=true).assertExists()
        assertEquals(day, HealthStore.dayKey(now)); assertTrue(HealthStore.workoutLogs(ctx).size==2)
    }

    @Test fun dailyEnergyCardNeverTreatsMissingMealOrActivityRecordsAsZero() {
        setScreen()
        composeRule.onNodeWithTag("daily_energy_intake", useUnmergedTree=true).performScrollTo().assertTextContains("未知，不当作 0 摄入", substring=true)
        composeRule.onNodeWithTag("daily_energy_activity", useUnmergedTree=true).assertTextContains("未知，不当作 0 消耗", substring=true)
        composeRule.onNodeWithTag("daily_energy_diff", useUnmergedTree=true).assertTextContains("记录尚不完整，不计算摄入与活动差值", substring=true)
        assertTrue(HealthStore.mealEntries(ctx).isEmpty()); assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }

    private class FailingWriteContext(base: Context) : ContextWrapper(base) {
        private val realBase: Context = base
        override fun getSharedPreferences(name: String?, mode: Int): SharedPreferences = FailingPrefs(realBase.getSharedPreferences(name, mode))
    }
    private class FailingPrefs(private val base: SharedPreferences) : SharedPreferences by base {
        override fun edit(): SharedPreferences.Editor {
            val real = base.edit()
            return object : SharedPreferences.Editor by real {
                override fun putString(key: String?, value: String?): SharedPreferences.Editor { real.putString(key, value); return this }
                override fun commit(): Boolean { real.commit(); return false }
            }
        }
    }

    @Test fun changingGramsDuringLookupDiscardsStalePrefillAndLaterQueryFailureNeverLeavesOldEstimateSaveable(){
        seed(txn(id="meal-egg-race"));linkSingleDish("meal-egg-race","鸡蛋")
        val entered=CountDownLatch(1);val release=CountDownLatch(1)
        val body="{\"products\":[{\"code\":\"456\",\"product_name_zh\":\"通用鸡蛋样例\",\"nutriments\":{\"energy-kcal_100g\":150,\"carbohydrates_100g\":1.2,\"proteins_100g\":12.5,\"fat_100g\":10}}]}"
        PublicNutritionLookup.transportForQueries=object:PublicNutritionTransport{
            override fun get(url:String):TransportReply{entered.countDown();release.await(10,TimeUnit.SECONDS);return TransportReply(200,body)}
        }
        try {
            setScreen();composeRule.onNodeWithTag("intake_order_meal-egg-race").performScrollTo().performClick()
            composeRule.onNodeWithTag("intake_est_grams").performTextInput("150")
            composeRule.onNodeWithTag("intake_est_lookup").performScrollTo().performClick()
            assertTrue("请求应真实进入后台传输",entered.await(5,TimeUnit.SECONDS))
            // 150g查询在途时用户改成200g：旧结果即使从IO返回也不得填成200g的数值。
            composeRule.onNodeWithTag("intake_est_grams").performTextClearance();composeRule.onNodeWithTag("intake_est_grams").performTextInput("200")
            release.countDown()
            composeRule.waitUntil(5000){HealthStore.cachedEstimate(ctx,"off-public-v2:egg:鸡蛋:150")!=null};composeRule.waitForIdle()
            composeRule.onNodeWithTag("intake_est_notice",useUnmergedTree=true).assertDoesNotExist()
            composeRule.onNodeWithTag("intake_est_source",useUnmergedTree=true).assertDoesNotExist()
            composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick();composeRule.waitForIdle()
            assertTrue("废弃的150g结果不得被保存成200g估算",HealthStore.mealEntries(ctx).isEmpty())
            // 仍保留的旧预填已被清掉：现在200g真离线失败，界面/草稿都不得再留150g的225kcal。
            PublicNutritionLookup.transportForQueries=FakePublicTransport(TransportReply(0,""))
            composeRule.onNodeWithTag("intake_est_lookup").performScrollTo().performClick()
            composeRule.waitUntil(5000){composeRule.onAllNodesWithText("本次查询未取得可用估算",substring=true).fetchSemanticsNodes().isNotEmpty()}
            composeRule.onNodeWithTag("intake_est_source",useUnmergedTree=true).assertDoesNotExist()
            assertFalse("旧225预填不能留在当前草稿",composeRule.onNodeWithTag("intake_kcal").fetchSemanticsNode().config.toString().contains("225"))
            composeRule.onNodeWithTag("save_intake_button").performScrollTo().performClick();composeRule.waitForIdle()
            assertTrue("失败后旧估算仍不得保存",HealthStore.mealEntries(ctx).isEmpty());assertTrue(HealthStore.mealEntries(ctx).isEmpty())
        } finally { release.countDown() }
    }

    /** A378 P2 每日净平衡卡：缺身体档案时基础代谢/净差保持未知（不显示 0）；档案齐全时给出基础代谢、总消耗与净差。 */
    @Test fun balanceCardShowsUnknownWhenBodyProfileMissingAndKnownNetBalanceOtherwise() {
        // 当天先有一份完整餐次：摄入已知；身体档案此时留空（缺体重/身高/年龄/性别）。
        HealthStore.addMeal(ctx, MealEntry("m-balance", now, null, "manual|rice", "米饭", NutritionFacts(60.0, 15.0, 8.0, 2000.0), NutritionPrecision.CALIBRATED, now))
        setScreen()
        // 阶段一：关键数据缺失 → 基础代谢未知，缺项保持未知，绝不显示 0。
        composeRule.onNodeWithTag("intake_balance_card", useUnmergedTree = true).performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithTag("intake_balance_bmr", useUnmergedTree = true).assertTextContains("基础代谢未知", substring = true).assertTextContains("缺少体重", substring = true)
        composeRule.onNodeWithTag("intake_balance_tdee", useUnmergedTree = true).assertTextContains("未知", substring = true)
        composeRule.onNodeWithTag("intake_balance_net", useUnmergedTree = true).assertTextContains("未知（缺当天摄入或基础代谢数据）", substring = true)
        composeRule.onNodeWithTag("intake_balance_intake", useUnmergedTree = true).assertTextContains("2000.0 kcal", substring = true)
        for (zeroText in listOf("基础代谢：0", "每日总消耗估算：0", "净平衡：0")) {
            assertTrue("缺体重时不得把估算值当 0 展示：" + zeroText, composeRule.onAllNodesWithText(zeroText, substring = true).fetchSemanticsNodes().isEmpty())
        }

        // 阶段二：写入完整身体档案（男 / 175cm / 70kg / 轻度活动；年龄按出生日期实时派生）。
        val birth = birthDateForAge(30)
        assertEquals("年龄必须按出生日期实时派生，不读缓存字段", 30, BodyMetrics.ageAt(birth) ?: -1)
        HealthStore.saveBodyProfile(ctx, BodyProfile(heightCm = 175.0, weightKg = 70.0, birthDate = birth, sex = "男", activityLevel = "轻度活动", updatedAt = now))
        // 触发重算：翻到前一天再翻回当天（不改当天的摄入事实）。
        composeRule.onNodeWithTag("intake_prev_day").performClick()
        composeRule.onNodeWithTag("intake_next_day").performClick()
        composeRule.waitForIdle()
        // Mifflin-St Jeor：10×70 + 6.25×175 - 5×30 + 5 = 1648.8 kcal；轻度活动 1.375 → 2267.1 kcal；净差 2000 - 2267.1 = -267.1 kcal。
        composeRule.onNodeWithTag("intake_balance_bmr", useUnmergedTree = true).assertTextContains("1648.8 kcal", substring = true).assertTextContains("Mifflin-St Jeor", substring = true)
        composeRule.onNodeWithTag("intake_balance_level", useUnmergedTree = true).assertTextContains("轻度活动", substring = true).assertTextContains("1.375", substring = true)
        composeRule.onNodeWithTag("intake_balance_tdee", useUnmergedTree = true).assertTextContains("2267.1 kcal", substring = true)
        composeRule.onNodeWithTag("intake_balance_net", useUnmergedTree = true).assertTextContains("-267.1 kcal", substring = true)
        composeRule.onNodeWithTag("intake_balance_net_formula", useUnmergedTree = true).assertTextContains("净平衡 = 已记录摄入", substring = true).assertTextContains("已单独记录的训练消耗见每日能量卡，不重复叠加", substring = true)
        composeRule.onNodeWithTag("intake_balance_formula", useUnmergedTree = true).assertTextContains("Mifflin-St Jeor", substring = true).assertTextContains("Katch-McArdle", substring = true)
        composeRule.onNodeWithTag("intake_balance_disclaimer", useUnmergedTree = true).assertTextContains("不是医疗诊断", substring = true).assertTextContains("不是热量缺口处方", substring = true)
        composeRule.onNodeWithTag("intake_balance_explanation", useUnmergedTree = true).assertTextContains("不诊断疾病", substring = true)
        // 只读：净平衡卡不写财务、训练或目标任何数据。
        assertTrue(AutoBookStore.loadTxns(ctx).isEmpty())
        assertTrue(HealthStore.workoutLogs(ctx).isEmpty())
    }

    /**
     * 真机 v277–v280 崩溃回归：食物库非空时点「＋ 记录一份自有食物」会闪退。
     * 根因是 HealthBottomSheet 外层 Column 已自带 verticalScroll，弹层内列表又套了一层 verticalScroll，
     * 内层在测量时拿到无限最大高度约束，Compose 直接抛 IllegalStateException。
     * 本测试真实走「库里已有食物 → 点开弹层 → 点选一份」：必须能打开、能记入一份、不崩。
     */
    @Test fun quickLogFoodSheetWithNonEmptyLibraryOpensWithoutNestedScrollCrashAndLogsOneServing() {
        val bread = FoodItem("f-bread", "自制全麦面包", NutritionFacts(carbG = 35.0, proteinG = 12.0, fatG = 3.0, kcal = 250.0), updatedAt = now)
        assertEquals("食物库种子必须真实落盘", HealthWriteResult.OK, HealthStore.saveFood(ctx, bread))
        setScreen()
        composeRule.onNodeWithTag("intake_quick_food_open").performScrollTo().performClick()
        composeRule.waitForIdle()
        // 弹层标题与食物按钮都要真实出现（闪退时根本走不到这一步）。
        composeRule.onNodeWithText("记录一份自有食物").assertExists()
        composeRule.onNodeWithTag("intake_quick_food_f-bread").assertExists().performScrollTo().performClick()
        composeRule.waitForIdle()
        val entries = HealthStore.mealEntries(ctx)
        assertEquals("点选后应真实记一份自有食物", 1, entries.size)
        assertEquals("自制全麦面包", entries.single().name)
        assertEquals(250.0, entries.single().facts.kcal, 0.001)
        assertEquals("自有食物快速记录必须仍为精校事实", NutritionPrecision.CALIBRATED, entries.single().precision)
        assertTrue("不应写任何财务流水", AutoBookStore.loadTxns(ctx).isEmpty())
        assertEquals("食物库本身不被改写", 1, HealthStore.foodLibrary(ctx).size)
    }

    /** 生成「今天正好 age 周岁」的出生日期：生日已过一天，避免 2/29 之类边界把年龄算小一岁。 */
    private fun birthDateForAge(age: Int): String {
        val cal = java.util.Calendar.getInstance()
        cal.add(java.util.Calendar.YEAR, -age)
        cal.add(java.util.Calendar.DAY_OF_MONTH, -1)
        return java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.CHINA).format(cal.time)
    }
}
