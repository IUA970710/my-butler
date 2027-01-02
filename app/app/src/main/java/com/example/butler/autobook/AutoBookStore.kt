package com.example.butler.autobook

import android.content.Context
import com.example.butler.data.AssetStore
import java.net.URLDecoder
import java.net.URLEncoder
import java.util.Locale
import kotlin.math.round

/**
 * 自动记账本机存储（A6：明细只留本机，不上云）。
 *
 * 与 AssetStore 严格分层：
 * - AssetStore 仍是唯一余额真值，任何既有页面/报告无需改动；
 * - 本模块 (`butler_autobook_v1`) 只存流水、证据、配置与去重索引；
 * - 落账 = 校验后把 delta 直接写进 AssetStore，撤销 = 写回反向 delta。
 */
object AutoBookStore {
    private const val PREF = "butler_autobook_v1"
    private const val KEY_ENABLED = "enabled"
    private const val KEY_TXNS = "txns"
    private const val KEY_SKIPPED = "skipped"
    private const val KEY_PACKAGES = "packages"
    private const val KEY_MIN_CONF = "min_conf"
    private const val KEY_DEDUP_MS = "dedup_ms"
    private const val KEY_SMS = "sms_enabled"
    private const val KEY_MANUAL_ACCOUNTS = "manual_accounts"
    private const val KEY_TOAST = "toast_enabled"
    private const val KEY_OVERLAY = "overlay_enabled"
    private const val KEY_CONFIRM = "confirm_before_commit"
    private const val KEY_SNAPSHOT_MIGRATED = "snapshot_migrated_v2"
    private const val KEY_SNAPSHOT_MIGRATED_V3 = "snapshot_migrated_v3"
    private const val KEY_SNAPSHOT_MIGRATED_V4 = "snapshot_migrated_v4"
    private const val KEY_SNAPSHOT_MIGRATED_V5 = "snapshot_migrated_v5"
    private const val KEY_ELEME_PAY_MIGRATED_V6 = "eleme_pay_migrated_v6"
    private const val KEY_REVISION = "revision"
    private const val KEY_SERVICE_UP = "service_up"
    private const val KEY_TRACE = "trace"
    private const val KEY_LAST_COMMIT_SIG = "last_commit_sig"
    private const val KEY_ETA = "delivery_eta"
    private const val KEY_ETA_ISLAND = "eta_island_enabled"
    private const val KEY_MEAL_TEST_MODE = "meal_detail_test_mode"
    // 跨两个 SharedPreferences 的事务日志：先同步写下目标状态，再依次应用到
    // 资产库与流水库；任何一步崩溃，下次访问时幂等前滚。
    private const val KEY_PENDING_ITEMS = "pending_atomic_items_v1"
    private const val KEY_PENDING_ASOF = "pending_atomic_asof_v1"
    private const val KEY_PENDING_TXNS = "pending_atomic_txns_v1"
    private const val KEY_PENDING_SIG = "pending_atomic_sig_v1"
    private const val RS = "\u0001"
    private const val FS = "\u0002"
    private const val DS = "\u0003"
    private const val MAX_TXNS = 500
    /** 同一高熵支付引用在短时重访/多帧重解读内只能对应一笔真实扣款；普通同额复购没有引用不走此窗。 */
    private const val SAME_RECEIPT_REF_HOLD_MS = 30 * 60_000L
    /** 手动识别可纠正最近一笔外卖的展示明细；付款金额、账户、时间永远不改。 */
    private const val MANUAL_MERCHANT_LOOKBACK_MS = 30 * 60_000L
    private const val MAX_SKIPPED = 60
    private const val MAX_TRACE = 40
    private val LOCK = Any()

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE)

    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8")
    private fun dec(s: String): String = try { URLDecoder.decode(s, "UTF-8") } catch (_: Exception) { s }
    private fun round2(v: Double): Double = round(v * 100.0) / 100.0

    private fun clearPending(p: android.content.SharedPreferences): Boolean = try {
        p.edit().remove(KEY_PENDING_ITEMS).remove(KEY_PENDING_ASOF)
            .remove(KEY_PENDING_TXNS).remove(KEY_PENDING_SIG).commit()
    } catch (_: Exception) { false }

    /**
     * 将未完成的“余额 + 流水”事务前滚到终态（幂等）。
     * 目标状态已完整写在 butler_autobook_v1，不依赖原操作是否仍在内存；可放心重复调用。
     */
    fun recoverPending(ctx: Context): Boolean = synchronized(LOCK) {
        val p = prefs(ctx)
        val itemsRaw = p.getString(KEY_PENDING_ITEMS, null) ?: return@synchronized true
        val asof = p.getString(KEY_PENDING_ASOF, AssetStore.DEFAULT_AS_OF).orEmpty()
        val txnsRaw = p.getString(KEY_PENDING_TXNS, null) ?: run {
            return@synchronized clearPending(p)
        }
        if (!AssetStore.saveRawSync(ctx, itemsRaw, asof)) return@synchronized false
        val e = p.edit().putString(KEY_TXNS, txnsRaw)
        p.getString(KEY_PENDING_SIG, null)?.let { e.putString(KEY_LAST_COMMIT_SIG, it) }
        if (!e.commit()) return@synchronized false
        clearPending(p)
    }

    private fun stagePending(
        ctx: Context, itemsRaw: String, asof: String, txnsRaw: String, sig: String?
    ): Boolean {
        val e = prefs(ctx).edit()
            .putString(KEY_PENDING_ITEMS, itemsRaw)
            .putString(KEY_PENDING_ASOF, asof)
            .putString(KEY_PENDING_TXNS, txnsRaw)
        if (sig != null) e.putString(KEY_PENDING_SIG, sig) else e.remove(KEY_PENDING_SIG)
        return try { e.commit() } catch (_: Exception) { false }
    }

    fun config(ctx: Context): AutoBookConfig {
        val p = prefs(ctx)
        var pkgs = p.getString(KEY_PACKAGES, null).orEmpty()
            .split(RS).filter { it.isNotBlank() }.map { dec(it) }.toSet()
            .ifEmpty { AutoBookRules.DEFAULT_PROFILES.map { it.packageName }.toSet() }
        // 升级迁移：老白名单补入六类资产快照 App（东方财富 / 支付宝基金 / 中行 / 美团 / 京东 / 抖音），
        // 只做一次，用户仍可自行移除；v2 迁移标志已存在的用户也补一次，避免白名单被清窄后静默。
        val needV3 = !p.getBoolean(KEY_SNAPSHOT_MIGRATED_V3, false)
        val needV4 = !p.getBoolean(KEY_SNAPSHOT_MIGRATED_V4, false)
        val needV5 = !p.getBoolean(KEY_SNAPSHOT_MIGRATED_V5, false)
        if (!p.getBoolean(KEY_SNAPSHOT_MIGRATED, false) || needV3 || needV4 || needV5) {
            pkgs = pkgs + AutoBookSnapshot.RULES.map { it.packageName } + "com.boc" + "com.larus.nova"
            prefs(ctx).edit()
                .putString(KEY_PACKAGES, pkgs.joinToString(RS) { enc(it) })
                .putBoolean(KEY_SNAPSHOT_MIGRATED, true)
                .putBoolean(KEY_SNAPSHOT_MIGRATED_V3, true)
                .putBoolean(KEY_SNAPSHOT_MIGRATED_V4, true)
                .putBoolean(KEY_SNAPSHOT_MIGRATED_V5, true).apply()
        }
        // 已安装用户持久化了旧默认集合，仅加 DEFAULT_PROFILES 不会放行事件；一次性并入 me.ele。
        // 不覆盖其它包或任何用户开关；标志写入后用户仍可自行移除，后续配置读取不得再加回。
        val needElemePay = !p.getBoolean(KEY_ELEME_PAY_MIGRATED_V6, false)
        if (needElemePay) {
            pkgs = pkgs + "me.ele"
            p.edit()
                .putString(KEY_PACKAGES, pkgs.joinToString(RS) { enc(it) })
                .putBoolean(KEY_ELEME_PAY_MIGRATED_V6, true).apply()
        }
        return AutoBookConfig(
            enabled = p.getBoolean(KEY_ENABLED, false),
            packages = pkgs,
            minConfidence = p.getInt(KEY_MIN_CONF, 75),
            dedupWindowMs = p.getLong(KEY_DEDUP_MS, 60_000L),
            smsEnabled = p.getBoolean(KEY_SMS, false)
        )
    }

    fun isEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_ENABLED, false)
    fun setEnabled(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_ENABLED, v).apply(); bumpRevision(ctx) }

    fun setPackages(ctx: Context, pkgs: Set<String>) {
        prefs(ctx).edit().putString(KEY_PACKAGES, pkgs.filter { it.isNotBlank() }.joinToString(RS) { enc(it) }).apply()
        bumpRevision(ctx)
    }

    fun setMinConfidence(ctx: Context, v: Int) {
        prefs(ctx).edit().putInt(KEY_MIN_CONF, v.coerceIn(50, 100)).apply()
        bumpRevision(ctx)
    }

    fun setDedupWindowMs(ctx: Context, v: Long) {
        prefs(ctx).edit().putLong(KEY_DEDUP_MS, v.coerceIn(10_000L, 600_000L)).apply()
        bumpRevision(ctx)
    }

    fun setSmsEnabled(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_SMS, v).apply()
        bumpRevision(ctx)
    }

    fun toastEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_TOAST, true)
    fun setToastEnabled(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_TOAST, v).apply()
        bumpRevision(ctx)
    }

    /** 悬浮回执 / 确认弹窗开关（无障碍专属窗口，不额外申请悬浮窗权限）。 */
    fun overlayEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_OVERLAY, true)
    fun setOverlayEnabled(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_OVERLAY, v).apply()
        bumpRevision(ctx)
    }

    /** 测试模式：先点「记一笔」再落账；默认关，保持全程自动无感。 */
    fun confirmBeforeCommit(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_CONFIRM, false)
    fun setConfirmBeforeCommit(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_CONFIRM, v).apply()
        bumpRevision(ctx)
    }

    /** 手动账户名单：默认脱敏匹配本机账本，用户可在设置页调整；自动记账绝不产生这些账户的 delta。 */
    fun manualAccounts(ctx: Context): Set<String> {
        val raw = prefs(ctx).getString(KEY_MANUAL_ACCOUNTS, null)
            ?: return defaultManualAccounts(AssetStore.load(ctx).map { it.name })
        return raw.split(RS).filter { it.isNotBlank() }.map { dec(it) }.toSet()
    }

    fun setManualAccounts(ctx: Context, names: Set<String>) {
        prefs(ctx).edit().putString(KEY_MANUAL_ACCOUNTS, names.joinToString(RS) { enc(it) }).apply()
        bumpRevision(ctx)
    }

    /** 当前账本中参与自动记账的账户名（双重过滤的权威来源）。 */
    fun autoAccountNames(ctx: Context): Set<String> =
        autoAccountNames(AssetStore.load(ctx).map { AccountRef(it.name, it.amount, it.group) }, manualAccounts(ctx))

    /** 纯 JVM 版本，供规则引擎与单测共用。 */
    fun autoAccountNames(accounts: List<AccountRef>, manual: Set<String> = DEFAULT_MANUAL_ACCOUNTS): Set<String> =
        accounts.map { it.name }.filter { it !in manual }.toSet()

    /** 纯 JVM：消费支出统计，只含有效 EXPENSE 流水，排除撤销/转账/资产校准。 */
    fun expenseStats(
        txns: List<AutoTxn>,
        now: Long = System.currentTimeMillis(),
        monthOnly: Boolean = false
    ): ExpenseStats {
        val cal = java.util.Calendar.getInstance(java.util.Locale.CHINA).apply { timeInMillis = now }
        val y = cal.get(java.util.Calendar.YEAR)
        val m = cal.get(java.util.Calendar.MONTH)
        val active = txns.filter { t ->
            if (t.revoked || t.kind != TxKind.EXPENSE) return@filter false
            if (!monthOnly) return@filter true
            val c = java.util.Calendar.getInstance(java.util.Locale.CHINA).apply { timeInMillis = t.ts }
            c.get(java.util.Calendar.YEAR) == y && c.get(java.util.Calendar.MONTH) == m
        }
        val cat = mutableMapOf<String, Double>()
        val acc = mutableMapOf<String, Double>()
        var total = 0.0
        for (t in active) {
            total = round2(total + t.amount)
            cat[t.category] = round2((cat[t.category] ?: 0.0) + t.amount)
            val key = t.deltas.firstOrNull()?.account ?: t.fromAccount
            if (key.isNotBlank()) acc[key] = round2((acc[key] ?: 0.0) + t.amount)
        }
        return ExpenseStats(total, active.size,
            cat.toList().sortedByDescending { it.second }.toMap(),
            acc.toList().sortedByDescending { it.second }.toMap(),
            active.sortedByDescending { it.ts })
    }

    fun isServiceConnected(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_SERVICE_UP, false)
    fun setServiceConnected(ctx: Context, v: Boolean) { prefs(ctx).edit().putBoolean(KEY_SERVICE_UP, v).apply(); bumpRevision(ctx) }

    /** 每次落账/撤销/配置变更递增，供 UI 感知刷新。 */
    fun revision(ctx: Context): Int = prefs(ctx).getInt(KEY_REVISION, 0)
    private fun bumpRevision(ctx: Context) {
        prefs(ctx).edit().putInt(KEY_REVISION, revision(ctx) + 1).apply()
    }

    fun loadTxns(ctx: Context): List<AutoTxn> = synchronized(LOCK) {
        recoverPending(ctx)
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        // 历史流水迁移：OCR 补回商户后才暴露餐饮属性时，一次性纠正分类（幂等，仅写入变化的账本）。
        // 历史 OCR 垃圾后缀（费用标签/支付提示/规格/导航）从展示备注中确定性清除，只动 merchant，不动钱。
        val cleaned = txns.map { t ->
            if (t.kind == TxKind.EXPENSE) {
                val raw = AutoBookOcrPost.stripImageSlogansFromMerchant(t.merchant)
                t.copy(merchant = AutoBookMerchantQuality.cleanStoredMerchant(raw))
            } else t
        }
        val fixed = cleaned.map { t ->
            if (t.kind == TxKind.EXPENSE && !t.revoked) {
                // 同一凭证的另一次解读若保留合法店名，仅用它补回被整段清空的店名；不复制菜品、不改金额/账户。
                val merchant = if (t.merchant.isBlank() && t.evidence.isNotBlank()) {
                    val proof = AutoBookRules.canonicalEvidenceOf(t.evidence)
                    cleaned.firstOrNull { sib ->
                        sib.merchant.isNotBlank() && sib.packageName == t.packageName &&
                            kotlin.math.abs(sib.amount - t.amount) < 0.005 &&
                            AutoBookRules.canonicalEvidenceOf(sib.evidence) == proof
                    }?.merchant.orEmpty()
                } else t.merchant
                val cat = AutoBookRules.reclassifyWithMerchant(t, merchant)
                if (cat != t.category || merchant != t.merchant) t.copy(merchant = merchant, category = cat) else t
            } else t
        }
        if (fixed != txns) {
            prefs(ctx).edit().putString(KEY_TXNS, serializeTxns(fixed)).apply()
            bumpRevision(ctx)
            fixed
        } else txns
    }

    fun loadSkipped(ctx: Context): List<SkippedEvent> = synchronized(LOCK) {
        parseSkipped(prefs(ctx).getString(KEY_SKIPPED, null).orEmpty())
    }

    fun clearSkipped(ctx: Context) {
        prefs(ctx).edit().remove(KEY_SKIPPED).apply(); bumpRevision(ctx)
    }

    /** 服务运行轨迹：只记事件包名/窗口 ID/阶段，不含金额或账户文本，便于静默时定位链路断点。 */
    fun recordTrace(ctx: Context, stage: String, detail: String = "") {
        synchronized(LOCK) {
            val cur = parseSkipped(prefs(ctx).getString(KEY_TRACE, null).orEmpty())
            val next = (listOf(SkippedEvent(System.currentTimeMillis(), stage, detail.take(120), "")) + cur)
                .take(MAX_TRACE)
            prefs(ctx).edit().putString(KEY_TRACE, next.joinToString(RS) {
                listOf(it.ts.toString(), enc(it.packageName), enc(it.reason), enc(it.evidence)).joinToString(FS)
            }).apply()
        }
    }

    fun loadTrace(ctx: Context): List<SkippedEvent> = synchronized(LOCK) {
        parseSkipped(prefs(ctx).getString(KEY_TRACE, null).orEmpty())
    }

    fun clearTrace(ctx: Context) {
        prefs(ctx).edit().remove(KEY_TRACE).apply(); bumpRevision(ctx)
    }

    /** 最近一次落账所在页面的文本签名；null 表示页面已离开，允许同金额新订单再记。 */
    fun lastCommitSig(ctx: Context): String? = prefs(ctx).getString(KEY_LAST_COMMIT_SIG, null)?.takeIf { it.isNotEmpty() }

    fun setLastCommitSig(ctx: Context, sig: String?) {
        prefs(ctx).edit().putString(KEY_LAST_COMMIT_SIG, sig.orEmpty()).apply()
    }

    /** 手动明细识别测试模式：默认关，仅本机调试；不存截图/OCR/解析结果。 */
    fun mealTestMode(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_MEAL_TEST_MODE, false)

    fun setMealTestMode(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_MEAL_TEST_MODE, v).apply()
        bumpRevision(ctx)
    }

    /** 送达时间灵动岛：仅本机存储，服务重启后恢复展示。 */
    fun etaIslandEnabled(ctx: Context): Boolean = prefs(ctx).getBoolean(KEY_ETA_ISLAND, true)

    fun setEtaIslandEnabled(ctx: Context, v: Boolean) {
        prefs(ctx).edit().putBoolean(KEY_ETA_ISLAND, v).apply()
        bumpRevision(ctx)
    }

    fun saveEta(ctx: Context, eta: DeliveryEta) = synchronized(LOCK) {
        val raw = listOf(
            enc(eta.pkg), enc(eta.shop), enc(eta.dish), enc(eta.etaText),
            eta.etaAtMs.toString(), enc(eta.riderInfo), eta.capturedAtMs.toString(),
            enc(eta.phase.name), enc(eta.phaseText), enc(eta.orderKey), enc(eta.orderNo)
        ).joinToString(FS)
        prefs(ctx).edit().putString(KEY_ETA, raw).apply()
        bumpRevision(ctx)
    }

    fun loadEta(ctx: Context): DeliveryEta? = synchronized(LOCK) {
        val raw = prefs(ctx).getString(KEY_ETA, null)?.takeIf { it.isNotBlank() } ?: return@synchronized null
        val f = raw.split(FS)
        if (f.size < 7) return@synchronized null
        DeliveryEta(
            pkg = dec(f[0]), shop = dec(f[1]), dish = dec(f[2]), etaText = dec(f[3]),
            etaAtMs = f[4].toLongOrNull() ?: 0L, riderInfo = dec(f[5]),
            capturedAtMs = f[6].toLongOrNull() ?: 0L,
            // 旧七字段缓存按预计中读取；新增字段独立解码，异常值退回安全默认，不让历史缓存损坏或误亮终态。
            phase = if (f.size > 7) runCatching { DeliveryPhase.valueOf(dec(f[7])) }.getOrDefault(DeliveryPhase.SCHEDULED) else DeliveryPhase.SCHEDULED,
            phaseText = if (f.size > 8) dec(f[8]) else "",
            orderKey = if (f.size > 9) dec(f[9]) else "",
            // 旧七/十字段无订单号时默认空（只用双店菜保守终态）；订单号仅本机缓存用于辨别同单，不进财务/日志/云。
            orderNo = if (f.size > 10) dec(f[10]) else ""
        )
    }

    fun clearEta(ctx: Context) {
        prefs(ctx).edit().remove(KEY_ETA).apply()
        bumpRevision(ctx)
    }

    /** 订单页识别到营养份量时，只读查找刚支付且尚未被历史回填污染的同来源消费交易 ID。 */
    fun recentExpenseTxnId(ctx: Context, pkg: String, now: Long = System.currentTimeMillis()): String? = synchronized(LOCK) {
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        txns.firstOrNull {
            !it.revoked && it.packageName == pkg && it.kind == TxKind.EXPENSE &&
                now - it.ts in 0..120_000L
        }?.id
    }

    /**
     * 用户点「识别菜品明细」后，把外卖菜品明细页本屏校验通过的店名/菜品写到最近一笔同来源消费流水。
     * 只改 merchant 展示字段，绝不动 evidence / dedupKey，避免影响防重签名；普通自动读屏不再直接改流水明细。
     */
    fun attachMerchantToRecentTxn(
        ctx: Context, pkg: String, shop: String, dish: String,
        now: Long = System.currentTimeMillis(), manual: Boolean = false
    ): Boolean = synchronized(LOCK) {
        // 推荐流/广告元信息（月售、起送…）、费用标签/规格/支付控件文案绝不进流水；合法套餐【】前导装饰不误杀。
        // 与正式灵动岛展示共用同一纯可信规范化，避免界面显示已识别而Store因两套判定拒绝。
        val trusted = AutoBookMerchantQuality.trustedMealDetail(shop, dish) ?: return@synchronized false
        val (cleanShop, cleanDish) = trusted
        val merged = "$cleanShop · $cleanDish"
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        val idx = txns.indexOfFirst { !it.revoked && it.packageName == pkg && it.kind == TxKind.EXPENSE }
        if (idx < 0) return@synchronized false
        val target = txns[idx]
        // 手动点击只允许更新最近一笔同来源外卖（30分钟内）；自动旧路径保留短窗但服务已不再调用。
        val hold = if (manual) MANUAL_MERCHANT_LOOKBACK_MS else 120_000L
        if (now - target.ts > hold || target.ts > now + 5_000L) return@synchronized false
        if (target.merchant == merged) return@synchronized manual
        val polluted = AutoBookDeliveryEta.isOcrNoiseMerchant(target.merchant)
        // 普通自动回填仍不得覆盖看似合法的旧值；只有用户在明细页主动点击触发时才允许用可信新读覆盖历史脏值。
        if (!manual && (target.merchant.contains(" · ") && !polluted)) return@synchronized false
        val next = txns.mapIndexed { i, t ->
            if (i == idx) t.copy(merchant = merged, category = AutoBookRules.reclassifyWithMerchant(t, merged, fromDeliveryOrder = true)) else t
        }
        prefs(ctx).edit().putString(KEY_TXNS, serializeTxns(next)).apply()
        bumpRevision(ctx)
        true
    }

    /**
     * 购物阶段2回填：把「查看订单」页读到的具体商品名补到刚落账的同包消费上。
     * 只改 merchant，金额/账户/类目/证据/去重键不动；限支付后 10 分钟内，不污染历史流水。
     */
    fun attachOrderDetailToRecentTxn(
        ctx: Context, pkg: String, item: String,
        now: Long = System.currentTimeMillis()
    ): Boolean = synchronized(LOCK) {
        val clean = item.trim().take(60)
        if (clean.length < 4) return@synchronized false
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        val idx = txns.indexOfFirst { !it.revoked && it.packageName == pkg && it.kind == TxKind.EXPENSE }
        if (idx < 0) return@synchronized false
        val target = txns[idx]
        if (now - target.ts > 600_000L || target.ts > now + 5_000L) return@synchronized false
        if (target.merchant == clean || target.merchant.contains(" · ")) return@synchronized false
        val next = txns.mapIndexed { i, t -> if (i == idx) t.copy(merchant = clean) else t }
        prefs(ctx).edit().putString(KEY_TXNS, serializeTxns(next)).apply()
        bumpRevision(ctx)
        true
    }

    /** 仅清自动流水记录，不动 AssetStore 余额（调试用）。 */
    fun clearLedger(ctx: Context) {
        synchronized(LOCK) { prefs(ctx).edit().remove(KEY_TXNS).apply(); bumpRevision(ctx) }
    }

    fun recordSkipped(ctx: Context, packageName: String, reason: String, evidence: String) {
        synchronized(LOCK) {
            val cur = parseSkipped(prefs(ctx).getString(KEY_SKIPPED, null).orEmpty())
            val next = (listOf(SkippedEvent(System.currentTimeMillis(), packageName, reason.take(120), evidence.take(240))) + cur)
                .take(MAX_SKIPPED)
            prefs(ctx).edit().putString(KEY_SKIPPED, next.joinToString(RS) {
                listOf(it.ts.toString(), enc(it.packageName), enc(it.reason), enc(it.evidence)).joinToString(FS)
            }).apply()
        }
    }

    /**
     * 落账：去重 + 账户存在性校验 + 直接修正 AssetStore + 存证。
     */
    fun commit(ctx: Context, txn: AutoTxn): CommitResult = synchronized(LOCK) {
        if (!recoverPending(ctx)) return CommitResult(false, "上一笔落账尚未恢复完成")
        if (!isEnabled(ctx)) return CommitResult(false, "自动记账未启用")
        val cfg = config(ctx)
        if (txn.packageName != AutoBookRules.SMS_PACKAGE && txn.packageName !in cfg.packages) {
            return CommitResult(false, "来源不在白名单")
        }
        val now = System.currentTimeMillis()
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        val window = cfg.dedupWindowMs
        // 旧流水 dedupKey 由有序 evidence 计算；新键用顺序无关 canonical，二者都认，升级后能拦住历史重解读。
        if (txns.any { !it.revoked && it.dedupKey == txn.dedupKey && now - it.ts <= window }) {
            return CommitResult(false, "证据去重命中")
        }
        // OCR 行序漂移：同来源、同方向、同金额、同账户、同凭证多重集合即同一笔；无需等待用户重新支付。
        val proof = AutoBookRules.canonicalEvidenceOf(txn.evidence)
        if (txns.any { old ->
                !old.revoked && old.packageName == txn.packageName && old.kind == txn.kind &&
                    kotlin.math.abs(old.amount - txn.amount) < 0.005 &&
                    old.fromAccount == txn.fromAccount && old.toAccount == txn.toAccount &&
                    now - old.ts <= window && AutoBookRules.canonicalEvidenceOf(old.evidence) == proof
            }) {
            return CommitResult(false, "证据去重命中")
        }
        // 真机美团支付结果页多次重访：OCR 抖动会改变部分促销节点，但同一支付引用不变。
        // 只有在回执携带高熵支付引用且同源/同额/同账户时才延长到 30 分钟；无引用的普通同额复购仍按用户时间窗放行。
        val receiptRefs = AutoBookRules.receiptReferences(txn.evidence)
        if (receiptRefs.isNotEmpty() && txns.any { old ->
                !old.revoked && old.packageName == txn.packageName && old.kind == txn.kind &&
                    kotlin.math.abs(old.amount - txn.amount) < 0.005 &&
                    old.fromAccount == txn.fromAccount && old.toAccount == txn.toAccount &&
                    now - old.ts <= SAME_RECEIPT_REF_HOLD_MS &&
                    AutoBookRules.receiptReferences(old.evidence).any { it in receiptRefs }
            }) {
            return CommitResult(false, "证据去重命中")
        }
        if (txns.any { !it.revoked && it.packageName == txn.packageName &&
                kotlin.math.abs(it.amount - txn.amount) < 0.005 && now - it.ts <= window }) {
            return CommitResult(false, "同来源同金额时间窗去重")
        }
        // 收益值不变时不重复记流水（同一日收益会长时间保持不变）。
        if (txn.kind == TxKind.PROFIT_SNAPSHOT && txns.any { !it.revoked &&
                it.packageName == txn.packageName && it.kind == TxKind.PROFIT_SNAPSHOT &&
                kotlin.math.abs(it.amount - txn.amount) < 0.005 }) {
            return CommitResult(false, "收益无变化")
        }
        val items = AssetStore.load(ctx)
        val refs = items.map { AccountRef(it.name, it.amount, it.group) }
        val autoNames = autoAccountNames(refs, manualAccounts(ctx))
        // 收益快照只存证、不改余额，因此没有 deltas；仅校验来源账户存在且在自动范围。
        if (txn.kind == TxKind.PROFIT_SNAPSHOT) {
            if (txn.fromAccount !in autoNames) return CommitResult(false, "目标账户不在自动记账范围")
        } else {
            if (!AutoBookRules.deltasApplyCleanly(txn.deltas, refs)) {
                return CommitResult(false, "目标账户已不存在，拒绝落账")
            }
            if (txn.deltas.any { it.account !in autoNames }) {
                return CommitResult(false, "目标账户不在自动记账范围")
            }
        }
        val updatedItems = if (txn.kind != TxKind.PROFIT_SNAPSHOT) {
            items.map { item ->
                val d = txn.deltas.firstOrNull { it.account == item.name }?.delta ?: 0.0
                item.copy(amount = round2(item.amount + d))
            }
        } else items
        val next = (listOf(txn) + txns).take(MAX_TXNS)
        // 先同步写下目标状态（余额+流水），再统一前滚；不在中途用异步 apply 拆成两步。
        // 收益快照不动余额/截止日，但仍与流水一起走同一可恢复路径。
        val targetAsOf = if (txn.kind != TxKind.PROFIT_SNAPSHOT) AssetStore.today() else AssetStore.asOf(ctx)
        if (!stagePending(ctx, AssetStore.serialize(updatedItems), targetAsOf,
                serializeTxns(next), AutoBookRules.canonicalEvidenceOf(txn.evidence).hashCode().toString())) {
            return CommitResult(false, "落账暂存失败")
        }
        if (!recoverPending(ctx)) return CommitResult(false, "落账写入未完成，已保留恢复日志")
        bumpRevision(ctx)
        CommitResult(true, "ok", txn)
    }

    private fun balanceDeltaOf(txn: AutoTxn, account: String): Double =
        txn.deltas.firstOrNull { it.account == account }?.delta ?: 0.0

    private fun isCalibrationFor(txn: AutoTxn, account: String): Boolean =
        txn.kind == TxKind.BALANCE_SYNC && txn.deltas.any { it.account == account }

    /** 某条绝对校准之后仍未撤销的收支/转账（校准和收益自身不是新的相对余额变动）。 */
    private fun activeRelativeDeltaNewerThan(txns: List<AutoTxn>, account: String, newerThanIndex: Int): Double =
        txns.take(newerThanIndex).filter {
            !it.revoked && it.kind != TxKind.BALANCE_SYNC && it.kind != TxKind.PROFIT_SNAPSHOT
        }.sumOf { balanceDeltaOf(it, account) }

    private fun anchoredBalance(txns: List<AutoTxn>, account: String, calibrationIndex: Int): Double =
        round2(txns[calibrationIndex].amount + activeRelativeDeltaNewerThan(txns, account, calibrationIndex))

    /**
     * 绝对余额校准的撤销额不等于“无条件把旧 delta 加回去”，也不能在旧校准已撤回后继续用它的残值。
     * 校准记录当时观察到的绝对余额；旧版 revoke 对旧校准也无条件反向 delta：误校准后正确校准，
     * 再撤旧误校准会把余额抬到偏离值，下一次真实总览又落一笔相反校准，即同额第三笔假校准。
     *
     * 1) 目标之后仍有有效校准：本次余额不动(返回0)；但目标的原始/已结转撤销额必须转到下一条较新校准，
     *    因为那条新校准的delta是在目标仍生效的旧余额上算的。rollbackOverride把这份结转随流水本机持久化。
     * 2) 目标是当前最新有效校准：按自己的 rollbackOverride（无则原始delta）回滚；元数据缺失的旧版本账本
     *    才用剩余有效锚点/最早历史反推兼容，当前余额已与剩余账一致时不盲加旧补偿delta。
     * 人工调账体现在记录时的实际delta/override里，正常回滚会保留，不靠整笔重算覆盖真实余额。
     */
    private fun effectiveCalibrationRollback(
        remainingNewestFirst: List<AutoTxn>, targetIndex: Int, target: AutoTxn, account: String, delta: Double, current: Double
    ): Double {
        if (target.kind != TxKind.BALANCE_SYNC || target.deltas.size != 1) return delta
        val newerActive = remainingNewestFirst.withIndex().any {
            it.index < targetIndex && !it.value.revoked && isCalibrationFor(it.value, account)
        }
        if (newerActive) return 0.0
        val recorded = target.rollbackOverride ?: delta
        if (target.rollbackOverride != null) return recorded
        // 仅兼容已装旧版留下的无结转元数据账本：有新式结转的记录不进入下面猜测。
        val legacyOlderRevoked = remainingNewestFirst.withIndex().any {
            it.index > targetIndex && it.value.revoked && isCalibrationFor(it.value, account) && it.value.rollbackOverride == null
        }
        if (!legacyOlderRevoked) return recorded
        val proposed = round2(current - recorded)
        val olderActive = remainingNewestFirst.withIndex().firstOrNull {
            it.index > targetIndex && !it.value.revoked && isCalibrationFor(it.value, account)
        }
        val expected = if (olderActive != null) {
            anchoredBalance(remainingNewestFirst, account, olderActive.index)
        } else {
            val earliestIndex = remainingNewestFirst.indices.lastOrNull { i ->
                isCalibrationFor(remainingNewestFirst[i], account)
            } ?: return recorded
            val earliest = remainingNewestFirst[earliestIndex]
            round2(earliest.amount - balanceDeltaOf(earliest, account) +
                activeRelativeDeltaNewerThan(remainingNewestFirst, account, earliestIndex))
        }
        return if (kotlin.math.abs(current - expected) <= 0.005 && kotlin.math.abs(proposed - expected) > 0.005) 0.0 else recorded
    }

    internal fun calibrationRollbackPreview(txnsNewestFirst: List<AutoTxn>, txnId: String, account: String, current: Double): Double {
        val index = txnsNewestFirst.indexOfFirst { it.id == txnId }
        if (index < 0) return 0.0
        val target = txnsNewestFirst[index]
        val remaining = txnsNewestFirst.map { if (it.id == txnId) it.copy(revoked = true) else it }
        return effectiveCalibrationRollback(remaining, index, target, account, balanceDeltaOf(target, account), current)
    }

    /** 撤销一条自动流水并回滚余额增量；已撤销的不会重复回滚。 */
    fun revoke(ctx: Context, txnId: String): Boolean = synchronized(LOCK) {
        if (!recoverPending(ctx)) return false
        val txns = parseTxns(prefs(ctx).getString(KEY_TXNS, null).orEmpty())
        val target = txns.firstOrNull { it.id == txnId && !it.revoked } ?: return false
        val items = AssetStore.load(ctx)
        val targetIndex = txns.indexOfFirst { it.id == txnId }
        val next = txns.map { if (it.id == txnId) it.copy(revoked = true) else it }.toMutableList()
        val currentAmounts = items.associate { it.name to it.amount }
        val rollback = target.deltas.associate { d ->
            val current = currentAmounts[d.account]
            val applied = if (current != null) {
                effectiveCalibrationRollback(next, targetIndex, target, d.account, d.delta, current)
            } else d.delta
            d.account to applied
        }
        if (target.kind == TxKind.BALANCE_SYNC && target.deltas.size == 1) {
            val account = target.deltas.single().account
            val applied = rollback[account] ?: target.deltas.single().delta
            next[targetIndex] = next[targetIndex].copy(rollbackOverride = round2(applied))
            // 被取代的旧校准只标撤回；它未回滚的实际delta结转到时间上最近的新有效校准，供以后正确回退。
            // 列表最新在前：时间上更新的是更小索引，从targetIndex-1向0找最近一条仍有效校准。
            val newerActiveIndex = (targetIndex - 1 downTo 0).firstOrNull { i ->
                !next[i].revoked && isCalibrationFor(next[i], account)
            }
            if (newerActiveIndex != null && applied == 0.0) {
                val carry = target.rollbackOverride ?: target.deltas.single().delta
                val carrier = next[newerActiveIndex]
                val oldOverride = carrier.rollbackOverride ?: balanceDeltaOf(carrier, account)
                next[newerActiveIndex] = carrier.copy(rollbackOverride = round2(oldOverride + carry))
            } else if (newerActiveIndex == null && applied == 0.0 && target.rollbackOverride == null &&
                kotlin.math.abs(target.deltas.single().delta) > 0.004) {
                // 旧版既成补偿重复：这次只标撤回，未反加的原始delta也要交给上一笔仍有效校准，
                // 否则以后再撤它仍会把旧污染的中间值当起点（金额等额巧合链）。
                val olderActiveIndex = ((targetIndex + 1) until next.size).firstOrNull { i ->
                    !next[i].revoked && isCalibrationFor(next[i], account)
                }
                if (olderActiveIndex != null) {
                    val carrier = next[olderActiveIndex]
                    val oldOverride = carrier.rollbackOverride ?: balanceDeltaOf(carrier, account)
                    next[olderActiveIndex] = carrier.copy(rollbackOverride = round2(oldOverride + target.deltas.single().delta))
                }
            }
        }
        val updated = items.map { item ->
            val d = rollback[item.name] ?: 0.0
            item.copy(amount = round2(item.amount - d))
        }
        if (!stagePending(ctx, AssetStore.serialize(updated), AssetStore.today(),
                serializeTxns(next), null)) return false
        if (!recoverPending(ctx)) return false
        bumpRevision(ctx)
        true
    }

    private fun serializeTxns(list: List<AutoTxn>): String = list.joinToString(RS) { t ->
        val d = t.deltas.joinToString(DS) { "${enc(it.account)}:${String.format(Locale.US, "%.2f", it.delta)}" }
        listOf(
            enc(t.id), t.ts.toString(), enc(t.packageName), enc(t.appName), enc(t.screen),
            t.kind.name, String.format(Locale.US, "%.2f", t.amount), enc(t.merchant), enc(t.category),
            enc(t.fromAccount), enc(t.toAccount), enc(d), t.confidence.toString(),
            enc(t.dedupKey), enc(t.evidence), if (t.revoked) "1" else "0",
            // 必须留非空哨兵：Kotlin split 会丢尾部空字段，否则第17列永远读不回。
            t.rollbackOverride?.let { String.format(Locale.US, "%.2f", it) } ?: "n"
        ).joinToString(FS)
    }

    private fun parseTxns(raw: String): List<AutoTxn> = try {
        if (raw.isBlank()) emptyList()
        else raw.split(RS).mapNotNull { rec ->
            val f = rec.split(FS)
            if (f.size < 16) return@mapNotNull null
            val deltas = f[11].let { dec(it) }.split(DS).filter { it.isNotBlank() }.mapNotNull { pair ->
                val p = pair.split(":")
                if (p.size == 2) BalanceDelta(dec(p[0]), p[1].toDoubleOrNull() ?: 0.0) else null
            }
            AutoTxn(
                id = dec(f[0]), ts = f[1].toLongOrNull() ?: 0L, packageName = dec(f[2]),
                appName = dec(f[3]), screen = dec(f[4]),
                kind = runCatching { TxKind.valueOf(f[5]) }.getOrDefault(TxKind.EXPENSE),
                amount = f[6].toDoubleOrNull() ?: 0.0, merchant = dec(f[7]), category = dec(f[8]),
                fromAccount = dec(f[9]), toAccount = dec(f[10]), deltas = deltas,
                confidence = f[12].toIntOrNull() ?: 0, dedupKey = dec(f[13]),
                evidence = dec(f[14]), revoked = f[15] == "1",
                rollbackOverride = if (f.size > 16 && f[16].isNotBlank() && f[16] != "n") f[16].toDoubleOrNull() else null
            )
        }
    } catch (_: Exception) { emptyList() }

    private fun parseSkipped(raw: String): List<SkippedEvent> = try {
        if (raw.isBlank()) emptyList()
        else raw.split(RS).mapNotNull { rec ->
            val f = rec.split(FS)
            if (f.size < 4) return@mapNotNull null
            SkippedEvent(f[0].toLongOrNull() ?: 0L, dec(f[1]), dec(f[2]), dec(f[3]))
        }
    } catch (_: Exception) { emptyList() }
}
