package com.example.butler.presentation.finance

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.autobook.AutoBookStore
import com.example.butler.data.AssetStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** 财务统计：资产快照、自动记账余额修订追踪、账户编辑/改名/删除/新增、折叠组与自动/手动范围。 */
internal class FinanceController(private val context: Context, private val scope: CoroutineScope) {
    private val ctx = context
    var assetItems by mutableStateOf(AssetStore.load(ctx)); private set
    var assetAsOf by mutableStateOf(AssetStore.asOf(ctx)); private set
    var autoBookRevision by mutableIntStateOf(AutoBookStore.revision(ctx)); private set
    var editingAmount by mutableStateOf<AssetStore.Item?>(null)
    var addingAccount by mutableStateOf(false)
    val groups: List<String> get() = AssetStore.GROUPS
    // A132：折叠组从本机读回（A6 不上云），再次进入仍折叠。
    val collapsed = mutableStateMapOf<String, Boolean>().apply { AssetStore.loadCollapsed(ctx).forEach { this[it] = true } }
    /** 手动账户名单随 revision 重算；读取 autoBookRevision 让 Compose 在切自动/手动后立即重组。 */
    val manualNames: Set<String> get() { autoBookRevision; return AutoBookStore.manualAccounts(ctx) }
    val totals: Triple<Double, Double, Double> get() = AssetStore.totals(assetItems)

    /** 自动记账在后台修正余额后，回到财务页即按 revision 变化读回最新快照；单次实例内只在真正变化时重载，避免丢掉正在编辑的金额。 */
    fun onResume() {
        val rev = AutoBookStore.revision(ctx)
        if (rev != autoBookRevision) {
            autoBookRevision = rev
            assetItems = AssetStore.load(ctx)
            assetAsOf = AssetStore.asOf(ctx)
        }
    }

    fun updateAsOf(v: String) {
        assetAsOf = v
        scope.launch { kotlinx.coroutines.withContext(Dispatchers.IO) { AssetStore.saveAsOf(ctx, v) } }
    }

    fun toggleCollapsed(group: String, currentlyCollapsed: Boolean) {
        val next = !currentlyCollapsed
        collapsed[group] = next
        // A132：即时写回本机；只存折叠组名，展开组不写。
        AssetStore.saveCollapsed(ctx, collapsed.filter { it.value }.keys.toSet())
    }

    // 同步写 SharedPreferences.apply()（几十字节，主线程无感），杜绝异步 IO 期间回页读到旧值或手动改值丢失。
    private fun persist(next: List<AssetStore.Item>, nextAsOf: String = assetAsOf) {
        AssetStore.save(ctx, next); AssetStore.saveAsOf(ctx, nextAsOf)
        assetItems = next; assetAsOf = nextAsOf
    }

    fun toggleManual(item: AssetStore.Item) {
        val names = AutoBookStore.manualAccounts(ctx)
        val next = if (item.name in names) names - item.name else names + item.name
        AutoBookStore.setManualAccounts(ctx, next)
        autoBookRevision = AutoBookStore.revision(ctx)
    }

    fun confirmAmount(item: AssetStore.Item, value: Double) {
        // A130：数值没变就不写本机、不刷截止日（避免"只点确定"也改数据截至）；按账户名匹配。
        if (value != item.amount) persist(assetItems.map { if (it.name == item.name) it.copy(amount = value) else it }, AssetStore.today())
        editingAmount = null
    }
    fun rename(item: AssetStore.Item, name: String) { persist(assetItems.map { if (it.name == item.name) it.copy(name = name) else it }, AssetStore.today()); editingAmount = null }
    fun delete(item: AssetStore.Item) { persist(assetItems.filterNot { it.name == item.name }, AssetStore.today()); editingAmount = null }
    fun addAccount(name: String, group: String, amount: Double) { persist(assetItems + AssetStore.Item(name, amount, group), AssetStore.today()); addingAccount = false }
}
