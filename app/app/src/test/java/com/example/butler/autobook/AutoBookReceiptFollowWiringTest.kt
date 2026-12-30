package com.example.butler.autobook

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.example.butler.data.AssetStore
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * 2026-12-30 复审接线级回归：不只测稳定键纯函数，实际走Service的失败重试、树/OCR共用重访闸、同包新旅程解除与真实第二次落账。
 * 全部合成脱敏交易，仅Robolectric本地Store，不接触真实账本。
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookReceiptFollowWiringTest {
    private lateinit var ctx: Context
    private lateinit var controller: org.robolectric.android.controller.ServiceController<AutoBookService>
    private lateinit var svc: AutoBookService
    private val jd = AutoBookDeliveryEta.JD_PKG
    private val account = "京东白条"

    @Before fun setUp() {
        ctx = ApplicationProvider.getApplicationContext()
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_assets_v1", Context.MODE_PRIVATE).edit().clear().commit()
        AssetStore.save(ctx, listOf(AssetStore.Item(account, 100.0, "信用账户（负债）")))
        AutoBookStore.setManualAccounts(ctx, emptySet())
        AutoBookStore.setEnabled(ctx, true)
        controller = Robolectric.buildService(AutoBookService::class.java).create()
        svc = controller.get()
    }

    @After fun tearDown() {
        controller.destroy()
        ctx.getSharedPreferences("butler_autobook_v1", Context.MODE_PRIVATE).edit().clear().commit()
        ctx.getSharedPreferences("butler_assets_v1", Context.MODE_PRIVATE).edit().clear().commit()
    }

    private fun paid(id: String, ts: Long, promo: String) = AutoTxn(
        id = id, ts = ts, packageName = jd, appName = "京东", screen = "支付成功", kind = TxKind.EXPENSE, amount = 19.50,
        merchant = "京东", category = "餐饮外卖", fromAccount = account, toAccount = "",
        deltas = listOf(BalanceDelta(account, -19.50)), confidence = 95, dedupKey = "dedup-$id",
        evidence = listOf("返回", "支付成功", "回首页", "白条付款¥19.50", "查看订单", "示例活动", promo).joinToString(" | ")
    )

    @Suppress("UNCHECKED_CAST")
    private fun holds(): MutableMap<String, Long> {
        val f = AutoBookService::class.java.getDeclaredField("ocrReceiptHolds"); f.isAccessible = true
        return f.get(svc) as MutableMap<String, Long>
    }

    private fun commitNow(txn: AutoTxn) {
        val m = AutoBookService::class.java.getDeclaredMethod("commitNow", AutoTxn::class.java, String::class.java, Boolean::class.javaPrimitiveType, String::class.java)
        m.isAccessible = true; m.invoke(svc, txn, "接线测试", false, null)
    }

    private fun blocked(txn: AutoTxn): Boolean {
        val m = AutoBookService::class.java.getDeclaredMethod("blockReceiptReplay", AutoTxn::class.java)
        m.isAccessible = true; return m.invoke(svc, txn) as Boolean
    }

    private fun freshJourney(pkg: String) {
        val m = AutoBookService::class.java.getDeclaredMethod("forgetOcrReceiptsOnFreshCheckout", String::class.java, List::class.java)
        m.isAccessible = true; m.invoke(svc, pkg, listOf("收银台", "应付金额 ¥19.50", "确认支付", "付款方式：$account"))
    }

    @Test fun transientFailureDoesNotRememberReceiptAndSamePageRetryActuallyCommits() {
        AutoBookStore.setEnabled(ctx, false)
        val t = paid("retry-same", System.currentTimeMillis() - 300_000L, "原活动")
        commitNow(t)
        assertTrue("未启用时Store拒绝，不应落账", AutoBookStore.loadTxns(ctx).isEmpty())
        assertTrue("未启用/暂存/恢复失败不是已记账，不得登记2h重访凭据后吞掉重试: ${holds()}", holds().isEmpty())
        AutoBookStore.setEnabled(ctx, true)
        commitNow(t)
        assertEquals("同页合法重试必须真正落账", 1, AutoBookStore.loadTxns(ctx).size)
        assertNotNullStableKey(t)
        assertTrue("只有真正提交成功后才有重访凭据", holds().isNotEmpty())
    }

    private fun assertNotNullStableKey(t: AutoTxn) {
        val key = AutoBookRules.stablePaymentReceiptKey(t)
        assertTrue("完整京东白条结果页应有稳定键", key != null)
        assertTrue("新键必须自带包名，按包清且不能和别App串: $key", key!!.startsWith("$jd|jd-ocr-result-v1|"))
        assertEquals(key, holds().keys.single())
    }

    @Test fun treeFirstThenRevisitIsBlockedButObservedNewCheckoutAllowsRealSecondSameAmountCharge() {
        val now = System.currentTimeMillis()
        val first = paid("first", now - 300_000L, "原活动")
        commitNow(first)
        assertEquals(1, AutoBookStore.loadTxns(ctx).size)
        val revisit = paid("revisit", now - 120_000L, "恭喜抽中奖励新促销尾巴")
        assertTrue("树路径重访同一完整结果页也必须被共享闸拦截，不能只在OCR路径查", blocked(revisit))
        assertEquals("重访闸拦截本身不写账", 1, AutoBookStore.loadTxns(ctx).size)
        // 别的App正常提交/支付不解除京东结果页防重；否则回京东旧结果会重复记。
        freshJourney(AutoBookDeliveryEta.MEITUAN_PKG)
        assertTrue("别包新旅程不得清京东重访键", holds().keys.any { it.startsWith("$jd|") })
        assertTrue(blocked(revisit))
        // 真正观察到同包的收银台/应付金额/确认支付新旅程，旧结果凭据立即解除，同额同渠道新支付应重新落账（>60s普通窗）。
        freshJourney(jd)
        assertFalse("同包新收银台必须解除旧结果页会话", holds().keys.any { it.startsWith("$jd|") })
        assertFalse(blocked(revisit))
        commitNow(revisit)
        assertEquals("真实同额同渠道复购不得被写成重复而吞掉：旧付款+新收银台后的新付款应有两笔", 2, AutoBookStore.loadTxns(ctx).size)
        assertTrue(holds().keys.any { it.startsWith("$jd|") })
    }
}
