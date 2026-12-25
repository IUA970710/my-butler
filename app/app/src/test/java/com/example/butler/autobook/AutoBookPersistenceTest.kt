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
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [33])
class AutoBookPersistenceTest {
    private lateinit var ctx: Context
    private val account = "微信钱包"

    private fun txn(id: String, amount: Double, dedup: String) = AutoTxn(
        id = id, ts = System.currentTimeMillis(), packageName = "com.tencent.mm",
        appName = "微信", screen = "支付成功", kind = TxKind.EXPENSE, amount = amount,
        merchant = "测试商户", category = "餐饮外卖", fromAccount = account, toAccount = "",
        deltas = listOf(BalanceDelta(account, -amount)), confidence = 90,
        dedupKey = dedup, evidence = "evidence-$id"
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
}
