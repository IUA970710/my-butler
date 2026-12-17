package com.example.butler.data

import android.content.Context
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

// P1 资产快照本地存储（A6：明细只留本机，不上传云端）。
// 12/5 样例截图作为预填默认值；用户可增删改每组每项。
object AssetStore {
    private const val PREF = "butler_assets_v1"
    private const val KEY_ITEMS = "items"
    private const val KEY_AS_OF = "as_of"
    private const val KEY_COLLAPSED = "collapsed_groups"
    private const val SEP = "\u0001"

    // name|amount|group —— 用不可见分隔符，避免金额小数点和中文名冲突。
    data class Item(val name: String, val amount: Double, val group: String)

    val GROUPS = listOf("投资账户", "虚拟账户", "借贷（待收）", "现金 / 储蓄卡", "信用账户（负债）")

    /** 12/5 样例截图快照（预填默认；负数=负债）。 */
    val DEFAULTS = listOf(
        Item("东方财富", 231560.42, "投资账户"),
        Item("支付宝基金", 9530.15, "投资账户"),
        Item("外汇黄金", 2180.00, "投资账户"),
        Item("微信零钱通", 0.0, "投资账户"),
        Item("出租屋押金", 1800.00, "虚拟账户"),
        Item("示例甲欠", 48000.00, "借贷（待收）"),
        Item("示例乙欠", 12500.00, "借贷（待收）"),
        Item("示例丙欠", 2500.00, "借贷（待收）"),
        Item("现金", 76.00, "现金 / 储蓄卡"),
        Item("中国银行储蓄卡", 8214.36, "现金 / 储蓄卡"),
        Item("京东白条", -672.45, "信用账户（负债）"),
        Item("花呗", -158.50, "信用账户（负债）"),
        Item("抖音月付", -819.74, "信用账户（负债）"),
        Item("美团月付", -162.30, "信用账户（负债）"),
        Item("借呗", -12500.00, "信用账户（负债）"),
    )
    const val DEFAULT_AS_OF = "2026-12-05（手动更新）"

    // 数据一有改动就自动记为修改当天的日期（北京时间）；用户仍可手动覆盖输入框。
    fun today(): String {
        val fmt = SimpleDateFormat("yyyy-MM-dd", Locale.CHINA)
        fmt.timeZone = TimeZone.getTimeZone("Asia/Shanghai")
        return fmt.format(Date())
    }

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    fun load(ctx: Context): List<Item> = try {
        val raw = prefs(ctx).getString(KEY_ITEMS, null)
        if (raw.isNullOrBlank()) DEFAULTS
        else raw.split(SEP).mapNotNull { line ->
            val p = line.split("|")
            if (p.size == 3) Item(p[0], p[1].toDoubleOrNull() ?: 0.0, p[2]) else null
        }
    } catch (e: Exception) {
        DEFAULTS
    }

    fun save(ctx: Context, items: List<Item>) {
        val raw = items.joinToString(SEP) { "${it.name}|${it.amount}|${it.group}" }
        prefs(ctx).edit().putString(KEY_ITEMS, raw).apply()
    }

    fun asOf(ctx: Context): String =
        prefs(ctx).getString(KEY_AS_OF, DEFAULT_AS_OF) ?: DEFAULT_AS_OF

    fun saveAsOf(ctx: Context, value: String) {
        prefs(ctx).edit().putString(KEY_AS_OF, value).apply()
    }

    // A132：分组折叠状态只存本机（A6），再次进入仍保持上次的展开/折叠。
    fun loadCollapsed(ctx: Context): Set<String> = try {
        prefs(ctx).getString(KEY_COLLAPSED, "").orEmpty()
            .split(SEP).filter { it.isNotBlank() }.toSet()
    } catch (e: Exception) {
        emptySet()
    }

    fun saveCollapsed(ctx: Context, groups: Set<String>) {
        prefs(ctx).edit().putString(KEY_COLLAPSED, groups.joinToString(SEP)).apply()
    }

    fun reset(ctx: Context) {
        prefs(ctx).edit().remove(KEY_ITEMS).remove(KEY_AS_OF).remove(KEY_COLLAPSED).apply()
    }

    fun totals(items: List<Item>): Triple<Double, Double, Double> {
        val assets = items.filter { it.amount > 0 }.sumOf { it.amount }
        val debts = -items.filter { it.amount < 0 }.sumOf { it.amount }
        return Triple(assets - debts, assets, debts)
    }
}
