package com.example.butler.presentation.autobook

import android.content.Context
import android.content.Intent
import android.os.Build
import android.provider.Settings
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.autobook.AutoBookKeepAlive
import com.example.butler.autobook.AutoBookMealCapture
import com.example.butler.autobook.AutoBookRules
import com.example.butler.autobook.AutoBookService
import com.example.butler.autobook.AutoBookStore
import com.example.butler.autobook.MealCaptureState
import com.example.butler.autobook.TxKind
import com.example.butler.data.AssetStore
import kotlin.math.abs

/** 自动记账设置/流水页：授权跳转、开关持久化、账户自动/手动范围、统计、流水撤销、诊断轨迹全部在此。 */
internal class AutoBookSettingsController(context: Context) {
    private val ctx = context
    var revision by mutableIntStateOf(-1); private set
    var enabledOn by mutableStateOf(false); private set
    var toastOn by mutableStateOf(true); private set
    var smsOn by mutableStateOf(false); private set
    var overlayOn by mutableStateOf(true); private set
    var confirmOn by mutableStateOf(false); private set
    var etaIslandOn by mutableStateOf(true); private set
    var mealTestOn by mutableStateOf(false); private set
    var batteryFree by mutableStateOf(false); private set
    var manualTick by mutableIntStateOf(0); private set
    var newPkg by mutableStateOf("")
    var showEvidence by mutableStateOf<String?>(null)
    var showDiagnostics by mutableStateOf(false)
    var showTrace by mutableStateOf(true)
    var statMonth by mutableStateOf(true)
    var expandedCats by mutableStateOf(setOf<String>())
    var manualUnavailable by mutableStateOf(false); private set

    fun refresh() {
        revision = AutoBookStore.revision(ctx)
        val c = AutoBookStore.config(ctx)
        enabledOn = c.enabled
        toastOn = AutoBookStore.toastEnabled(ctx)
        smsOn = c.smsEnabled
        overlayOn = AutoBookStore.overlayEnabled(ctx)
        confirmOn = AutoBookStore.confirmBeforeCommit(ctx)
        etaIslandOn = AutoBookStore.etaIslandEnabled(ctx)
        mealTestOn = AutoBookStore.mealTestMode(ctx)
        batteryFree = AutoBookKeepAlive.ignoringBattery(ctx)
    }
    fun onResume() { refresh(); manualTick++ }
    fun toggleService() { try { ctx.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Exception) { } }
    fun toggleOverlayPermission() { try { ctx.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) } catch (_: Exception) { } }
    fun requestBatteryWhitelist() { AutoBookKeepAlive.requestBatteryWhitelist(ctx); refresh() }
    fun openAutoStart() { AutoBookKeepAlive.openAutoStart(ctx) }
    val overlayGranted: Boolean get() = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) Settings.canDrawOverlays(ctx) else true
    val cfg get() = AutoBookStore.config(ctx)
    val accounts get() = AssetStore.load(ctx)
    val txns get() = AutoBookStore.loadTxns(ctx)
    val skipped get() = AutoBookStore.loadSkipped(ctx)
    val trace get() = AutoBookStore.loadTrace(ctx)
    val serviceOn: Boolean get() = AutoBookService.isEnabled(ctx)
    val connected: Boolean get() = AutoBookStore.isServiceConnected(ctx)
    val mealState get() = AutoBookMealCapture.state(System.currentTimeMillis())
    val manualNames: Set<String> get() = AutoBookStore.manualAccounts(ctx)
    val autoCount: Int get() = accounts.count { it.name !in manualNames }
    val stats get() = AutoBookStore.expenseStats(txns, System.currentTimeMillis(), statMonth)
    fun appLabel(pkg: String): String = AutoBookRules.profileFor(pkg)?.label ?: "自定义"

    fun setEnabled(it: Boolean) {
        enabledOn = it; AutoBookStore.setEnabled(ctx, it); refresh()
        // 小米/OPPO 等系统会立刻冻结后台进程；打开总开关时顺手拉起电池优化白名单授权。
        if (it && !AutoBookKeepAlive.ignoringBattery(ctx)) AutoBookKeepAlive.requestBatteryWhitelist(ctx)
    }
    fun setToast(it: Boolean) { toastOn = it; AutoBookStore.setToastEnabled(ctx, it); refresh() }
    fun setSms(it: Boolean) { smsOn = it; AutoBookStore.setSmsEnabled(ctx, it); refresh() }
    fun setOverlay(it: Boolean) { overlayOn = it; AutoBookStore.setOverlayEnabled(ctx, it); refresh() }
    fun setConfirm(it: Boolean) { confirmOn = it; AutoBookStore.setConfirmBeforeCommit(ctx, it); refresh() }
    fun setEtaIsland(it: Boolean) { etaIslandOn = it; AutoBookStore.setEtaIslandEnabled(ctx, it); refresh() }
    fun setMealTest(it: Boolean) { mealTestOn = it; AutoBookStore.setMealTestMode(ctx, it); AutoBookService.refreshMealTestOverlay(); refresh() }
    fun toggleManualAccount(name: String, isAuto: Boolean) { val next = if (isAuto) manualNames + name else manualNames - name; AutoBookStore.setManualAccounts(ctx, next); refresh() }
    fun selectMonth(month: Boolean) { statMonth = month; refresh() }
    fun toggleCategory(cat: String) { expandedCats = if (cat in expandedCats) expandedCats - cat else expandedCats + cat }
    fun armManualMealDetail() { manualUnavailable = !AutoBookService.armManualMealDetail(); manualTick++ }
    fun removePackage(pkg: String) { AutoBookStore.setPackages(ctx, cfg.packages - pkg); refresh() }
    fun addPackage() { val p = newPkg.trim(); if (p.contains('.')) { AutoBookStore.setPackages(ctx, cfg.packages + p); newPkg = ""; refresh() } }
    fun setMinConfidence(v: Int) { AutoBookStore.setMinConfidence(ctx, v); refresh() }
    fun revoke(id: String) { AutoBookStore.revoke(ctx, id); refresh() }
    fun clearTrace() { AutoBookStore.clearTrace(ctx); refresh() }
    fun clearSkipped() { AutoBookStore.clearSkipped(ctx); refresh() }
    fun toggleEvidence(id: String) { showEvidence = if (showEvidence == id) null else id }
    fun toggleTrace() { showTrace = !showTrace }
    fun toggleDiagnostics() { showDiagnostics = !showDiagnostics }
    fun txSign(tx: com.example.butler.autobook.AutoTxn): String = when (tx.kind) { TxKind.EXPENSE, TxKind.TRANSFER -> "-"; TxKind.BALANCE_SYNC -> "="; else -> "+" }
    fun isOutgoing(tx: com.example.butler.autobook.AutoTxn): Boolean = tx.kind == TxKind.EXPENSE || tx.kind == TxKind.TRANSFER
    /** 绝对校准只能按有效锚点回滚；被较新校准取代时如实告知只撤记录，不冒充回滚。 */
    fun rollbackLabel(tx: com.example.butler.autobook.AutoTxn): String {
        val effectiveRollback = effectiveRollback(tx)
        return if (tx.kind == TxKind.BALANCE_SYNC && abs(effectiveRollback) < 0.005) "撤销此记录（余额不回滚）" else "撤销并回滚余额"
    }
    private fun effectiveRollback(tx: com.example.butler.autobook.AutoTxn): Double {
        val single = tx.deltas.singleOrNull()
        return if (tx.kind == TxKind.BALANCE_SYNC && single != null) {
            val current = accounts.firstOrNull { it.name == single.account }?.amount ?: single.delta
            AutoBookStore.calibrationRollbackPreview(txns, tx.id, single.account, current)
        } else single?.delta ?: 0.0
    }
}
