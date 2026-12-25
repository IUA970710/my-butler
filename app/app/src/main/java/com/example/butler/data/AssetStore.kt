package com.example.butler.data

import android.content.Context
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

// P1 资产快照本地存储（A6：明细只留本机，不上传云端）。
// A313（2026-12-21）：新安装默认为空账本，不再内置任何真实/样例财务数据。
object AssetStore {
    private const val PREF = "butler_assets_v1"
    private const val KEY_ITEMS = "items"
    private const val KEY_AS_OF = "as_of"
    private const val KEY_COLLAPSED = "collapsed_groups"
    private const val SEP = "\u0001"

    // name|amount|group —— 用不可见分隔符，避免金额小数点和中文名冲突。
    data class Item(val name: String, val amount: Double, val group: String)

    val GROUPS = listOf("投资账户", "虚拟账户", "借贷（待收）", "现金 / 储蓄卡", "信用账户（负债）")

    /** A313：新安装空账本；金额由用户自行录入，保存后才覆盖默认值。 */
    val DEFAULTS: List<Item> = emptyList()
    const val DEFAULT_AS_OF = ""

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

    /** 与既有落盘格式逐字一致；仅抽出供自动记账事务先暂存目标状态。 */
    fun serialize(items: List<Item>): String =
        items.joinToString(SEP) { "${it.name}|${it.amount}|${it.group}" }

    fun save(ctx: Context, items: List<Item>) {
        prefs(ctx).edit().putString(KEY_ITEMS, serialize(items)).apply()
    }

    /** 自动记账事务专用：同步提交「余额+数据截止日」到同一个 SharedPreferences 文件。
     *  普通 UI 保存沿用 save()/apply() 不变；此函数不改变既有数据格式。 */
    fun saveRawSync(ctx: Context, rawItems: String, asOf: String): Boolean = try {
        prefs(ctx).edit()
            .putString(KEY_ITEMS, rawItems)
            .putString(KEY_AS_OF, asOf)
            .commit()
    } catch (_: Exception) {
        false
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
