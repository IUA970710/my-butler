package com.example.butler.autobook

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.example.butler.data.AssetStore
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookPersistenceTest {
    private lateinit var ctx: Context
    private val account = "微信钱包"

    private fun txn(
        id: String, amount: Double, dedup: String,
        evidence: String = "evidence-$id", ts: Long = System.currentTimeMillis()
    ) = AutoTxn(
        id = id, ts = ts, packageName = "com.tencent.mm",
        appName = "微信", screen = "支付成功", kind = TxKind.EXPENSE, amount = amount,
        merchant = "测试商户", category = "餐饮外卖", fromAccount = account, toAccount = "",
        deltas = listOf(BalanceDelta(account, -amount)), confidence = 90,
        dedupKey = dedup, evidence = evidence
    )

    /** 合成脱敏的绝对余额校准：amount 是观察到的目标余额，delta 是当时相对账户余额的实际变动。 */
    private fun balanceTxn(id: String, target: Double, delta: Double) = AutoTxn(
        id = id, ts = System.currentTimeMillis(), packageName = "com.tencent.mm",
        appName = "示例资产App", screen = "总资产抓屏", kind = TxKind.BALANCE_SYNC, amount = target,
        merchant = "示例资产App", category = "资产校准", fromAccount = account, toAccount = account,
        deltas = listOf(BalanceDelta(account, delta)), confidence = 95,
        dedupKey = "proof-$id", evidence = "合成夹具-$id"
    )

    private fun reset() {
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_assets_v1", Context.MODE_PRIVATE).edit().clear().commit()
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 100.0, "虚拟账户")))
        AutoBookStore.setManualAccounts(ctx, emptySet())
        AutoBookStore.setEnabled(ctx, true)
    }

    @Before fun setUp() {
        ctx = ApplicationProvider.getApplicationContext()
        reset()
    }

    @After fun tearDown() { /* Robolectric sandbox isolates per test */ }

    @Test fun commitAndRevokeKeepBalanceAndLedgerConsistent() {
        val c = AutoBookStore.commit(ctx, txn("t1", 12.34, "d1"))
        assertTrue(c.reason, c.committed)
        assertEquals(87.66, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(1, AutoBookStore.loadTxns(ctx).size)

        assertTrue(AutoBookStore.revoke(ctx, "t1"))
        assertEquals(100.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue(AutoBookStore.loadTxns(ctx).single().revoked)
        assertFalse(AutoBookStore.revoke(ctx, "t1"))
        assertEquals(100.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun pendingJournalRollsForwardOnceAfterSimulatedCrash() {
        val c = AutoBookStore.commit(ctx, txn("t1", 12.34, "d1"))
        assertTrue(c.reason, c.committed)
        val p = ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE)
        val targetItems = AssetStore.serialize(AssetStore.load(ctx))
        val targetAsOf = AssetStore.asOf(ctx)
        val targetTxns = p.getString("txns", "")!!
        // 模拟“日志已写下、第二个文件还未落完就崩溃”：把余额与流水都退回旧态，只保留 pending 目标。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 100.0, "虚拟账户")))
        AssetStore.saveAsOf(ctx, "")
        p.edit().remove("txns").commit()
        p.edit().putString("pending_atomic_items_v1", targetItems)
            .putString("pending_atomic_asof_v1", targetAsOf)
            .putString("pending_atomic_txns_v1", targetTxns)
            .putString("pending_atomic_sig_v1", "sig").commit()
        // 首次访问即恢复；再次访问/重复恢复不重复扣款。
        assertEquals(1, AutoBookStore.loadTxns(ctx).size)
        assertEquals(87.66, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue(AutoBookStore.recoverPending(ctx))
        assertEquals(87.66, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(1, AutoBookStore.loadTxns(ctx).size)
        assertFalse(p.contains("pending_atomic_items_v1"))
    }

    @Test fun ocrTokenReorderAndSameHighEntropyReceiptRefNeverCommitTwice() {
        // 真机同单11分钟三连的脱敏模型：优惠/奖励节点顺序漂移，但支付凭证中的长十六进制引用相同。
        val ref = "0123456789abcdef0123456789abcdef"
        val evidenceA = "支付成功 | 交易成功 | ¥28.80 | 已计入【美团月付】账单，点击查看详情 | 支付优惠 | -¥0.01 | 支付方式 | $ref | 美团月付 | 今日下单奖励 | 领取 | 完成"
        val evidenceB = "支付成功 | 交易成功 | ¥28.80 | 已计入【美团月付】账单，点击查看详情 | -¥0.01 | 支付优惠 | 支付方式 | $ref | 美团月付 | 今日下单奖励 | 完成 | 领取"
        val now = System.currentTimeMillis()
        val first = txn("lunch", 28.80, "legacy-order-sensitive-a", evidenceA, now - 240_000L)
        assertTrue(AutoBookStore.commit(ctx, first).committed)
        // 沿用旧版有序证据算出的另一个 dedupKey；超过用户配置60秒、不同OCR顺序，仍必须认作同一凭证。
        val retry = txn("retry", 28.80, "legacy-order-sensitive-b", evidenceB, now - 10_000L)
        val blocked = AutoBookStore.commit(ctx, retry)
        assertFalse("同单OCR顺序漂移后再次扣款", blocked.committed)
        assertEquals("证据去重命中", blocked.reason)
        assertEquals(71.20, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(1, AutoBookStore.loadTxns(ctx).size)
        // 新真实订单即使同额同账户，只要支付凭证引用不同且已离开旧时间窗，仍允许各记一笔。
        val fresh = txn("dinner", 28.80, "fresh-ref", evidenceA.replace(ref, "fedcba9876543210fedcba9876543210"), now - 120_000L)
        val freshResult = AutoBookStore.commit(ctx, fresh)
        assertTrue("真实复购不得被误杀: ${freshResult.reason}", freshResult.committed)
        assertEquals(42.40, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(2, AutoBookStore.loadTxns(ctx).size)
    }

    @Test fun sameAmountWithoutStableReceiptReferenceStillAllowedAfterConfiguredWindow() {
        val now = System.currentTimeMillis()
        val proof = "支付成功 | ¥12.00 | 付款方式：零钱"
        val first = txn("old-order", 12.0, "different-a", proof, now - 180_000L)
        assertTrue(AutoBookStore.commit(ctx, first).committed)
        val second = txn("new-order", 12.0, "different-b", proof, now - 10_000L)
        // 没有可证明同单的高熵引用时，不把普通同额页面永久封锁；仍走配置时间窗和规范化证据去重。
        val again = AutoBookStore.commit(ctx, second)
        assertTrue("reason=${again.reason}", again.committed)
        assertEquals(76.0, AssetStore.load(ctx).single().amount, 0.001)
        // 但同一凭证在同窗内即使去重键不同也不能再扣。
        val dup = txn("dup", 12.0, "different-c", proof, now - 5_000L)
        assertEquals("证据去重命中", AutoBookStore.commit(ctx, dup).reason)
        assertEquals(76.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun legacyDirtyDishTextIsCleanedOnLoadWithoutTouchingMoneyOrProof() {
        val now = System.currentTimeMillis()
        val evidence = "支付成功 | ¥28.80 | 示例面馆"
        val c = AutoBookStore.commit(ctx, txn("latest", 28.80, "legacy-key-original", evidence, now - 120_000L)
            .copy(merchant = "示例面馆 · 应付总额"))
        assertTrue(c.reason, c.committed)
        val loaded = AutoBookStore.loadTxns(ctx).single()
        assertEquals("示例面馆", loaded.merchant)
        assertEquals(28.80, loaded.amount, 0.001)
        assertEquals(account, loaded.fromAccount)
        assertEquals(evidence, loaded.evidence)
        assertEquals("legacy-key-original", loaded.dedupKey)
        assertEquals(71.20, AssetStore.load(ctx).single().amount, 0.001)
        // 二次读取幂等，不重复清洗/扣款。
        assertEquals(loaded, AutoBookStore.loadTxns(ctx).single())
        assertEquals(71.20, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun retainedRealPaymentRecoversOnlyValidShopFromSameProofAndRevokedGarbageIsCleaned() {
        val now = System.currentTimeMillis()
        val proof = "支付成功 | 示例支付凭证 | ¥10.00 | 示例汤包"
        val foodPkg = "com.sankuai.meituan.takeoutnew"
        // 先落一笔带垃圾菜品的旧解读供撤销留痕；同凭证另一帧只认到平台提示，作为保留的真实付款。
        val sibling = txn("revoked-duplicate", 10.0, "legacy-ordered-a", proof, now - 240_000L)
            .copy(packageName = foodPkg, appName = "美团外卖", merchant = "示例汤包 · 收录6年")
        assertTrue(AutoBookStore.commit(ctx, sibling).committed)
        assertTrue(AutoBookStore.revoke(ctx, sibling.id))
        assertEquals(100.0, AssetStore.load(ctx).single().amount, 0.001)
        val retained = txn("real-lunch", 10.0, "legacy-ordered-b", proof, now - 120_000L)
            .copy(packageName = foodPkg, appName = "美团外卖", merchant = "已计入【美团月付】账单，点击查看详情")
        val kept = AutoBookStore.commit(ctx, retained)
        assertTrue(kept.reason, kept.committed)
        assertEquals(90.0, AssetStore.load(ctx).single().amount, 0.001)
        val loaded = AutoBookStore.loadTxns(ctx)
        val real = loaded.single { it.id == "real-lunch" }
        assertEquals("示例汤包", real.merchant)
        assertEquals("餐饮外卖", real.category)
        assertEquals(10.0, real.amount, 0.001)
        assertEquals("legacy-ordered-b", real.dedupKey)
        assertEquals(proof, real.evidence)
        assertEquals("示例汤包", loaded.single { it.id == "revoked-duplicate" }.merchant)
        assertEquals(90.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun manualDetailOverwriteNeedsExplicitClickRejectsJunkAndNeverChangesMoneyOrProof() {
        val now = System.currentTimeMillis()
        val evidence = "支付成功 | ¥28.80 | 示例外卖"
        val original = txn("meal", 28.80, "proof-key", evidence).copy(merchant = "示例面馆 · 旧菜品")
        assertTrue(AutoBookStore.commit(ctx, original).committed)
        assertFalse("自动轮询不得越过用户已有有效明细", AutoBookStore.attachMerchantToRecentTxn(ctx, "com.tencent.mm", "示例面馆", "番茄鸡蛋炒面", now + 1_000L, manual = false))
        assertEquals("示例面馆 · 旧菜品", AutoBookStore.loadTxns(ctx).single().merchant)
        assertFalse("费用标签仍必须被质量闸门拒绝", AutoBookStore.attachMerchantToRecentTxn(ctx, "com.tencent.mm", "示例面馆", "应付总额", now + 1_000L, manual = true))
        assertEquals("示例面馆 · 旧菜品", AutoBookStore.loadTxns(ctx).single().merchant)
        assertFalse("超30分钟旧单不得被手滑覆盖", AutoBookStore.attachMerchantToRecentTxn(ctx, "com.tencent.mm", "示例面馆", "番茄鸡蛋炒面", now + 31 * 60_000L, manual = true))
        assertTrue("用户点击后可信明细允许纠正", AutoBookStore.attachMerchantToRecentTxn(ctx, "com.tencent.mm", "示例面馆", "番茄鸡蛋炒面", now + 2_000L, manual = true))
        val updated = AutoBookStore.loadTxns(ctx).single()
        assertEquals("示例面馆 · 番茄鸡蛋炒面", updated.merchant)
        assertEquals(28.80, updated.amount, 0.001)
        assertEquals(account, updated.fromAccount)
        assertEquals("proof-key", updated.dedupKey)
        assertEquals(evidence, updated.evidence)
        assertEquals(71.20, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun manualBracketedComboDishIsTrustedDisplayedAndBackfilledWithoutChangingMoneyOrProof() {
        val now = System.currentTimeMillis()
        val evidence = "支付成功 | ¥10.50 | 示例外卖"
        val foodPkg = "com.sankuai.meituan.takeoutnew"
        val original = txn("meal-combo", 10.50, "proof-combo", evidence).copy(
            packageName = foodPkg, appName = "美团外卖", merchant = "示例汤粉店 · 应付总额"
        )
        assertTrue(AutoBookStore.commit(ctx, original).committed)
        val dish = "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）"
        val trusted = AutoBookMerchantQuality.trustedMealDetail("示例汤粉店", dish)
        assertEquals("示例汤粉店" to dish, trusted)
        assertTrue("与正式灵动岛展示同口径的可信套餐菜名必须实际回填", AutoBookStore.attachMerchantToRecentTxn(ctx, foodPkg, "示例汤粉店", dish, now + 2_000L, manual = true))
        val updated = AutoBookStore.loadTxns(ctx).single()
        assertEquals("示例汤粉店 · $dish", updated.merchant)
        assertEquals("餐饮外卖", updated.category)
        assertEquals(10.50, updated.amount, 0.001)
        assertEquals(account, updated.fromAccount)
        assertEquals("proof-combo", updated.dedupKey)
        assertEquals(evidence, updated.evidence)
        assertEquals(89.50, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun mealTestModeDefaultsOffPersistsLocallyAndNeverTouchesLedgerAssetsOrEta() {
        assertFalse("测试模式默认关闭，普通用户不会看到测试胶囊", AutoBookStore.mealTestMode(ctx))
        val txn = txn("real", 12.30, "receipt-manual-test")
        assertTrue(AutoBookStore.commit(ctx, txn).committed)
        val before = AutoBookStore.loadTxns(ctx)
        val balance = AssetStore.load(ctx).single().amount
        AutoBookStore.setMealTestMode(ctx, true)
        assertTrue(AutoBookStore.mealTestMode(ctx))
        assertEquals(before, AutoBookStore.loadTxns(ctx))
        assertEquals(balance, AssetStore.load(ctx).single().amount, 0.001)
        assertNull(AutoBookStore.loadEta(ctx))
        AutoBookStore.setMealTestMode(ctx, false)
        assertFalse(AutoBookStore.mealTestMode(ctx))
        assertEquals(before, AutoBookStore.loadTxns(ctx))
    }
    @Test fun etaPersistsPhaseTextAndStableOrderKeyAndReadsLegacySevenFieldsSafely() {
        val now = 1_800_000_000_000L
        val eta = DeliveryEta("com.sankuai.meituan.takeoutnew", "示例面馆", "示例番茄牛肉面", "预计12:30送达", now,
            "骑手正在送货", now - 60_000L, phase = DeliveryPhase.COMPLETED, phaseText = "订单已完成", orderKey = "stable-local-order", orderNo = "ORDER-LOCAL-A1024")
        AutoBookStore.saveEta(ctx, eta)
        assertEquals("完整阶段/文案/会话键仅本机持久", eta, AutoBookStore.loadEta(ctx))
        AutoBookStore.clearEta(ctx)
        assertNull(AutoBookStore.loadEta(ctx))
        // 升级前版本只存七字段：仍须可读回预计时间/店菜，不能因新字段缺失丢旧有效ETA或误读终态。
        val legacy = listOf("com.sankuai.meituan.takeoutnew", "DemoShop", "DemoDish", "eta-1830", now.toString(), "rider", (now - 60_000L).toString()).joinToString("\u0002")
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().putString("delivery_eta", legacy).commit()
        val old = AutoBookStore.loadEta(ctx)!!
        assertEquals("DemoShop", old.shop); assertEquals("DemoDish", old.dish); assertEquals(now, old.etaAtMs)
        assertEquals(DeliveryPhase.SCHEDULED, old.phase); assertEquals("", old.phaseText); assertEquals("", old.orderKey); assertEquals("", old.orderNo)
        // 已发v269十字段缓存（新状态但还没有orderNo）：必须保留稳定键与店菜，orderNo缺省空，不损坏旧有效跟踪。
        val legacy10 = listOf("com.sankuai.meituan.takeoutnew", "DemoShop", "DemoDish", "eta-1830", now.toString(), "rider", (now - 60_000L).toString(), "SCHEDULED", "eta-1830", "stable-ten-field").joinToString("\u0002")
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().putString("delivery_eta", legacy10).commit()
        val old10 = AutoBookStore.loadEta(ctx)!!
        assertEquals("stable-ten-field", old10.orderKey); assertEquals("DemoDish", old10.dish); assertEquals("", old10.orderNo)
        assertNull("旧缓存损坏不能凭空生成ETA", ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().putString("delivery_eta", "bad").commit().let { AutoBookStore.loadEta(ctx) })
    }

    @Test fun revokingSupersededOldAssetCalibrationKeepsNewerCorrectBalanceAndNeverTriggersSameAmountAgain() {
        // 脱敏重现：先误校准1000→700；随后正确校准回1000；用户再手动撤销旧误记。
        // 旧逻辑把旧delta(-300)加回当前1000→1300，下一次真实总资产1000只能再记一笔-300，即截图里的同额第三笔。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-wrong", 700.0, -300.0)).committed)
        assertEquals(700.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-right", 1000.0, 300.0)).committed)
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)

        assertTrue(AutoBookStore.revoke(ctx, "cal-wrong"))
        assertEquals("撤销旧误校准后应仍由较新的正确校准决定余额", 1000.0, AssetStore.load(ctx).single().amount, 0.001)
        val saved = AutoBookStore.loadTxns(ctx)
        assertEquals(2, saved.size)
        assertTrue(saved.single { it.id == "cal-wrong" }.revoked)
        val right = saved.single { it.id == "cal-right" }
        assertFalse(right.revoked)
        assertEquals("保留原流水原delta与证据，不改写财务历史", listOf(BalanceDelta(account, 300.0)), right.deltas)
        assertEquals(-300.0, saved.single { it.id == "cal-wrong" }.deltas.single().delta, 0.001)
        // 参考余额已是正确1000，后续同页校准 delta=0，不再生成相同金额流水。
        val refs = listOf(AccountRef("东方财富", AssetStore.load(ctx).single().amount, "虚拟账户"))
        val probe = listOf("总资产", "1,000.00", "证券市值", "800.00").mapIndexed { i, s -> CaptureLine(s, 20, 100 + i * 60) }
        assertTrue(AutoBookSnapshot.analyzeCapture(probe, "com.eastmoney.android.berlin", refs)
            .mapNotNull { it.txn }.none { it.kind == TxKind.BALANCE_SYNC })
    }

    @Test fun revokingNewestAssetCalibrationStillRollsBackWhenNoLegacyCorrectionDependsOnIt() {
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-wrong", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-right", 1000.0, 300.0)).committed)
        // 用户若撤销最新正确校准，且旧误校准仍有效，应正常回退到旧校准定义的700；不能把撤销一律禁成只读标记。
        assertTrue(AutoBookStore.revoke(ctx, "cal-right"))
        assertEquals(700.0, AssetStore.load(ctx).single().amount, 0.001)
        assertFalse(AutoBookStore.loadTxns(ctx).single { it.id == "cal-wrong" }.revoked)
        assertTrue(AutoBookStore.loadTxns(ctx).single { it.id == "cal-right" }.revoked)
        // 再撤销最后一条原误校准，回到首次自动校准前的真实起点1000。
        assertTrue(AutoBookStore.revoke(ctx, "cal-wrong"))
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun calibrationRevocationDoesNotWipeManualBalanceAdjustment() {
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-old", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-new", 1000.0, 300.0)).committed)
        // 用户在最新校准后手工把余额从1000调成1100；撤销旧校准不得重算/覆盖这100元人工修正。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1100.0, "虚拟账户")))
        assertEquals(0.0, AutoBookStore.calibrationRollbackPreview(AutoBookStore.loadTxns(ctx), "cal-old", account, 1100.0), 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-old"))
        assertEquals(1100.0, AssetStore.load(ctx).single().amount, 0.001)
        // 旧误校准已撤回后，新校准的+300仅是把700恢复为1000；结转-300抵消后其实际应回滚额为0。
        // 再撤新校准应回到起点1000+人工修正100=1100，既不留旧校准残值，也不抹掉人工调账。
        assertEquals(0.0, AutoBookStore.calibrationRollbackPreview(AutoBookStore.loadTxns(ctx), "cal-new", account, 1100.0), 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-new"))
        assertEquals(1100.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun revokingOldCalibrationThenNewerOneLandsOnBaselineNotSupersededTarget() {
        // 复审反例A：1000→旧误校准700→新校准900；先撤旧(余额应仍900)，再撤新必须回1000，不能停在被撤销的700。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-old", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-new", 900.0, 200.0)).committed)
        assertTrue(AutoBookStore.revoke(ctx, "cal-old"))
        assertEquals(900.0, AssetStore.load(ctx).single().amount, 0.001)
        val carried = AutoBookStore.loadTxns(ctx).single { it.id == "cal-new" }
        assertEquals("旧校准未回滚的-300结转到下一条新校准：+200+(-300)=-100", -100.0, carried.rollbackOverride!!, 0.001)
        assertEquals("原始delta/证据永不被改写", listOf(BalanceDelta(account, 200.0)), carried.deltas)
        assertEquals(0.0, AutoBookStore.loadTxns(ctx).single { it.id == "cal-old" }.rollbackOverride!!, 0.001)
        // 重读已持久化的结转字段后仍按实际应回滚额-100执行：900-(-100)=1000，不留旧校准残值。
        assertTrue(AutoBookStore.revoke(ctx, "cal-new"))
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(-100.0, AutoBookStore.loadTxns(ctx).single { it.id == "cal-new" }.rollbackOverride!!, 0.001)
    }

    @Test fun revokingSupersededMiddleOfThreeCalibrationsTransfersCarryWithoutDoubleCountingLatest() {
        // 复审反例B：1000→O余1200→M误校准900→T950。先撤被T取代的M，再撤T应回O的1200，再撤O回起点1000。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-O", 1200.0, 200.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-M", 900.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-T", 950.0, 50.0)).committed)
        assertTrue(AutoBookStore.revoke(ctx, "cal-M"))
        assertEquals(950.0, AssetStore.load(ctx).single().amount, 0.001)
        val t = AutoBookStore.loadTxns(ctx).single { it.id == "cal-T" }
        assertEquals("M的-300只结转到下一条T：+50-300=-250", -250.0, t.rollbackOverride!!, 0.001)
        assertEquals("更早的O仍有效，不提前吸收M的结转", null, AutoBookStore.loadTxns(ctx).single { it.id == "cal-O" }.rollbackOverride)
        assertTrue(AutoBookStore.revoke(ctx, "cal-T"))
        assertEquals(1200.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-O"))
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue("不新增第四笔，原三条仅撤销", AutoBookStore.loadTxns(ctx).size == 3 && AutoBookStore.loadTxns(ctx).all { it.revoked })
    }

    @Test fun revokingOldCalibrationAcrossRealExpenseThenNewerCalibrationPreservesExpense() {
        // 复审相对流水变体：1000→误校准700→真实支出50→新校准900(+250)；先撤旧，再撤新应回到950(=1000-50)。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-old", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, txn("real-spend", 50.0, "real-spend-proof")).committed)
        assertEquals(650.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-new", 900.0, 250.0)).committed)
        assertTrue(AutoBookStore.revoke(ctx, "cal-old"))
        assertEquals(900.0, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals("+250-300=-50，支出delta/原值不改", -50.0, AutoBookStore.loadTxns(ctx).single { it.id == "cal-new" }.rollbackOverride!!, 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-new"))
        assertEquals("撤销两组校准后退回被校准覆盖的真实消费余额", 950.0, AssetStore.load(ctx).single().amount, 0.001)
        assertFalse("真实有效消费必须仍在账", AutoBookStore.loadTxns(ctx).single { it.id == "real-spend" }.revoked)
    }

    @Test fun revokingSupersededCalibrationKeepsCarryAcrossManualAdjustmentAndThenNewestRollback() {
        // 结转取记录时实际delta，含用户人工修正；先撤旧不动当前，最新校准时连同人工修正一起正确回退。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-old", 700.0, -300.0)).committed)
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 750.0, "虚拟账户"))) // 人工+50
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-new", 900.0, 150.0)).committed)
        assertTrue(AutoBookStore.revoke(ctx, "cal-old"))
        assertEquals(900.0, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals("+150-300=-150", -150.0, AutoBookStore.loadTxns(ctx).single { it.id == "cal-new" }.rollbackOverride!!, 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-new"))
        assertEquals("回退后保留人工+50：1000+50", 1050.0, AssetStore.load(ctx).single().amount, 0.001)
    }

    @Test fun revokingLegacyCompensatingLatestAlsoCarriesDeltaSoEarlierCalibrationReturnsToBaseline() {
        // 复审残余等额巧合：1000→t1误700(-300)→t2 900(+200)→t3 600(-300)；旧版无条件撤t1使余额900。
        // 新版先撤最新补偿t3只标撤回，必须把其未反加的-300交给仍有效的t2；再撤t2应到起点1000，不能停700。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-t1", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-t2", 900.0, 200.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-t3", 600.0, -300.0)).committed)
        val p = ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE)
        val legacy = p.getString("txns", "")!!.split('\u0001').joinToString("\u0001") { record ->
            val f = record.split('\u0002').toMutableList()
            if (f.size > 16) f.removeAt(16) // v270旧16字段
            if (f[0] == "cal-t1") f[15] = "1"  // 旧版已撤回但无结转
            f.joinToString("\u0002")
        }
        p.edit().putString("txns", legacy).commit()
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 900.0, "虚拟账户"))) // 旧版回加+300后的污染余额
        assertTrue(AutoBookStore.revoke(ctx, "cal-t3"))
        assertEquals(900.0, AssetStore.load(ctx).single().amount, 0.001)
        val t2 = AutoBookStore.loadTxns(ctx).single { it.id == "cal-t2" }
        assertEquals("原+200结转t3的-300=-100", -100.0, t2.rollbackOverride!!, 0.001)
        assertTrue(AutoBookStore.revoke(ctx, "cal-t2"))
        assertEquals("全撤回回到初始1000，不留+200或-300残差", 1000.0, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(3, AutoBookStore.loadTxns(ctx).size)
        assertTrue(AutoBookStore.loadTxns(ctx).all { it.revoked })
    }

    @Test fun revokingLegacyCompensationDuplicateNeverRecreatesDistortionAndCanCleanAllSnapshots() {
        // 仅合成脱敏旧账：模拟已装v270曾在旧误校准之后生成同额补偿第三笔的既成事实，不改任何真机账本。
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-wrong", 700.0, -300.0)).committed)
        assertTrue(AutoBookStore.commit(ctx, balanceTxn("cal-right", 1000.0, 300.0)).committed)
        // 还原旧版本无条件回滚后的本机持久态：旧记录标已撤销、余额被加回成1300；正确记录时间已过防重窗。
        val p = ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE)
        val oldTs = (System.currentTimeMillis() - 600_000L).toString()
        val legacy = p.getString("txns", "")!!.split('\u0001').joinToString("\u0001") { record ->
            val fields = record.split('\u0002').toMutableList()
            // v270只持久化16字段（第16字段是revoked）；剥离新追加的可选结转列以真实模拟旧账。
            if (fields.size > 16) fields.removeAt(16)
            when (fields[0]) {
                "cal-wrong" -> { fields[1] = oldTs; fields[15] = "1" }
                "cal-right" -> fields[1] = oldTs
            }
            fields.joinToString("\u0002")
        }
        p.edit().putString("txns", legacy).commit()
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 1300.0, "虚拟账户")))
        assertTrue("旧版会因1300与真实1000不同再记一笔补偿", AutoBookStore.commit(ctx, balanceTxn("cal-legacy-compensation", 1000.0, -300.0)).committed)
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
        // 新代码加载旧脏账：用户撤销这笔补偿重复时，只标撤回，不再反加到1300，也不新生成流水。
        assertTrue(AutoBookStore.revoke(ctx, "cal-legacy-compensation"))
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
        assertEquals(3, AutoBookStore.loadTxns(ctx).size)
        assertFalse(AutoBookStore.loadTxns(ctx).single { it.id == "cal-right" }.revoked)
        // 即使继续把最后的正确校准也撤掉，应恢复这组校准前的1000，而不是旧版链条里的中间错值或1300。
        assertTrue(AutoBookStore.revoke(ctx, "cal-right"))
        assertEquals(1000.0, AssetStore.load(ctx).single().amount, 0.001)
        assertTrue("终态只撤回历史留痕，不自动增删任何合成历史", AutoBookStore.loadTxns(ctx).all { it.revoked })
        assertEquals(3, AutoBookStore.loadTxns(ctx).size)
    }

    @Test fun existingInstallGainsElemeOnceWithoutOverwritingUserChoicesOrLedger() {
        val p = ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE)
        val ed=p.edit().clear().putString("packages","com.tencent.mm\u0001com.example.custom").putBoolean("enabled",true).putInt("min_conf",82).putBoolean("toast_enabled",false).putBoolean("overlay_enabled",false).putBoolean("eta_island_enabled",false).putBoolean("confirm_before_commit",true)
        for (k in listOf("snapshot_migrated_v2","snapshot_migrated_v3","snapshot_migrated_v4","snapshot_migrated_v5")) ed.putBoolean(k,true)
        ed.commit()
        AutoBookStore.setManualAccounts(ctx, emptySet())
        AssetStore.save(ctx, listOf(AssetStore.Item("支付宝余额",100.0,"虚拟账户")))
        val before=AssetStore.load(ctx)
        val cfg=AutoBookStore.config(ctx)
        assertEquals(setOf("com.tencent.mm","com.example.custom","me.ele"),cfg.packages)
        assertEquals(cfg.packages,AutoBookStore.config(ctx).packages)
        assertTrue(cfg.enabled); assertEquals(82,cfg.minConfidence); assertFalse(AutoBookStore.toastEnabled(ctx)); assertFalse(AutoBookStore.overlayEnabled(ctx)); assertFalse(AutoBookStore.etaIslandEnabled(ctx)); assertTrue(AutoBookStore.confirmBeforeCommit(ctx))
        assertEquals(before,AssetStore.load(ctx)); assertTrue(AutoBookStore.loadTxns(ctx).isEmpty())
        AutoBookStore.setPackages(ctx,setOf("com.tencent.mm")); assertFalse("me.ele" in AutoBookStore.config(ctx).packages)
    }
}


