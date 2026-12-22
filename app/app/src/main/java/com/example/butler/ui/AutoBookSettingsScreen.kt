package com.example.butler.ui

import android.content.Intent
import android.provider.Settings
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import com.example.butler.LocalAppDark
import com.example.butler.autobook.AutoBookRules
import com.example.butler.autobook.AutoBookService
import com.example.butler.autobook.AutoBookStore
import com.example.butler.autobook.TxKind
import com.example.butler.data.AssetStore
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 自动记账独立设置/流水页。
 * 全部数据只留本机（A6）；不弹悬浮窗、不模拟点击，全程后台自动完成。
 */
@Composable
fun AutoBookSettingsScreen(onBack: () -> Unit) {
    val dark = LocalAppDark.current
    val t = FinanceTokens.palette(dark)
    val ctx = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    var revision by remember { mutableIntStateOf(-1) }
    fun refresh() { revision = AutoBookStore.revision(ctx) }
    LaunchedEffect(Unit) { refresh() }
    DisposableEffect(lifecycleOwner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) refresh() }
        lifecycleOwner.lifecycle.addObserver(obs)
        onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
    }
    // 读一次 revision 让所有派生状态随落账/撤销即时重组。
    @Suppress("UNUSED_VARIABLE") val rev = revision

    val cfg = AutoBookStore.config(ctx)
    val accounts = AssetStore.load(ctx)
    val txns = AutoBookStore.loadTxns(ctx)
    val skipped = AutoBookStore.loadSkipped(ctx)
    val serviceOn = AutoBookService.isEnabled(ctx)
    val connected = AutoBookStore.isServiceConnected(ctx)
    var newPkg by remember { mutableStateOf("") }
    var showEvidence by remember { mutableStateOf<String?>(null) }
    var showDiagnostics by remember { mutableStateOf(false) }

    fun toggleService() {
        try {
            ctx.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) { }
    }

    Column(Modifier.fillMaxSize().background(t.Card)) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            AppBackButton(onBack = onBack, isDarkSurface = dark)
            Spacer(Modifier.weight(1f))
            Text("自动记账", color = t.Txt, fontSize = t.TitleSp, fontWeight = FontWeight.Bold, fontFamily = t.Font)
            Spacer(Modifier.weight(1f))
            Spacer(Modifier.width(AppChrome.MIN_HIT_DP.dp))
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp)) {
            // 醒目合规披露
            Section(t, "工作原理与隐私") {
                Text(
                    "仅读取已授权支付 App 的结果页文字，在本机按确定性规则解析金额与付款方式，并直接修正财务统计里的对应账户余额与净资产。" +
                        "不上传云端（A6）、不模拟点击、不代你操作支付、不自动新建账户。",
                    color = t.Sub, fontSize = 12.sp, fontFamily = t.Font, lineHeight = 20.sp
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "前提：请先在「财务统计」建好与付款方式同名的账户（如「京东白条」「花呗」「微信零钱」），否则为防误记不会落账。",
                    color = t.Warn, fontSize = 12.sp, fontFamily = t.Font, lineHeight = 20.sp
                )
            }

            Section(t, "开关与授权") {
                ToggleRow(t, "启用自动记账", cfg.enabled) { AutoBookStore.setEnabled(ctx, it); refresh() }
                Spacer(Modifier.height(6.dp))
                StatusRow(t, "无障碍服务", if (serviceOn) "已开启（只读屏）" else if (connected) "已连接但未在系统开启" else "未开启", serviceOn)
                Spacer(Modifier.height(6.dp))
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 44.dp)
                        .background(t.ActionBg, RoundedCornerShape(t.BtnRadius))
                        .clickable { toggleService() }.padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("前往系统无障碍设置 ›", color = t.Acc, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "银行短信解析（可选，默认关）", cfg.smsEnabled) { AutoBookStore.setSmsEnabled(ctx, it); refresh() }
                Text("短信同样只在本机匹配落账，需系统授予短信读取权限。", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
            }

            Section(t, "当前账户映射（${accounts.size}）") {
                if (accounts.isEmpty()) {
                    Text("账本为空：请先在财务统计新增账户。", color = t.Sub, fontSize = 12.sp, fontFamily = t.Font)
                } else {
                    accounts.forEach { a ->
                        Row(
                            Modifier.fillMaxWidth().padding(vertical = 4.dp)
                                .background(t.Item, RoundedCornerShape(t.InputRadius))
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(a.name, color = t.Txt, fontSize = 14.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
                            Text(t.money(a.amount), color = if (a.amount < 0) t.Down else t.Txt,
                                fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }

            Section(t, "覆盖的支付 App（${cfg.packages.size}）") {
                Text("默认覆盖微信 / 支付宝 / 云闪付 / 京东 / 美团 / 拼多多 / 抖音 / 淘宝 / 主流银行 App 与短信。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Spacer(Modifier.height(6.dp))
                cfg.packages.sorted().forEach { pkg ->
                    val label = AutoBookRules.profileFor(pkg)?.label ?: "自定义"
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 2.dp)
                            .background(t.Item, RoundedCornerShape(t.InputRadius))
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(label, color = t.Txt, fontSize = 12.sp, fontFamily = t.Font)
                            Text(pkg, color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                        }
                        Text("移除", color = t.EditorDeleteFg, fontSize = 11.sp, fontFamily = t.Font,
                            modifier = Modifier.clickable {
                                AutoBookStore.setPackages(ctx, cfg.packages - pkg); refresh()
                            })
                    }
                }
                Spacer(Modifier.height(6.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.weight(1f).background(t.Item, RoundedCornerShape(t.InputRadius))
                        .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius)).padding(horizontal = 10.dp, vertical = 8.dp)) {
                        BasicTextField(value = newPkg, onValueChange = { newPkg = it }, singleLine = true,
                            textStyle = TextStyle(color = t.Txt, fontSize = 12.sp, fontFamily = t.Font))
                    }
                    Spacer(Modifier.width(6.dp))
                    Text("添加包名", color = t.Acc, fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold,
                        modifier = Modifier.clickable {
                            val p = newPkg.trim()
                            if (p.contains('.')) { AutoBookStore.setPackages(ctx, cfg.packages + p); newPkg = ""; refresh() }
                        })
                }
            }

            Section(t, "安全参数") {
                Text("最低置信度：${cfg.minConfidence}（越高越保守）", color = t.Txt, fontSize = 12.sp, fontFamily = t.Font)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(65, 75, 85, 95).forEach { v ->
                        Text("$v", color = if (cfg.minConfidence == v) t.Acc else t.Sub,
                            fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold,
                            modifier = Modifier.background(if (cfg.minConfidence == v) t.ActionBg else t.Item, RoundedCornerShape(t.InputRadius))
                                .padding(horizontal = 12.dp, vertical = 6.dp)
                                .clickable { AutoBookStore.setMinConfidence(ctx, v); refresh() })
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text("去重时间窗：${cfg.dedupWindowMs / 1000} 秒（同来源同金额内不重复记账）", color = t.Txt, fontSize = 12.sp, fontFamily = t.Font)
            }

            Section(t, "自动流水（${txns.count { !it.revoked }} 条有效 / 共 ${txns.size} 条）") {
                if (txns.isEmpty()) {
                    Text("暂无自动流水。开启授权并完成一笔支付后会自动出现在这里。", color = t.Sub, fontSize = 12.sp, fontFamily = t.Font)
                } else {
                    txns.take(100).forEach { tx ->
                        val fmt = SimpleDateFormat("MM-dd HH:mm", Locale.CHINA).format(Date(tx.ts))
                        val sign = if (tx.kind == TxKind.EXPENSE || tx.kind == TxKind.TRANSFER) "-" else "+"
                        Column(
                            Modifier.fillMaxWidth().padding(vertical = 3.dp)
                                .background(t.Item, RoundedCornerShape(t.InputRadius))
                                .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius))
                                .padding(horizontal = 10.dp, vertical = 8.dp)
                        ) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text("${tx.appName} · ${tx.merchant}", color = t.Txt, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                                    Text("$fmt · ${tx.category} · ${tx.screen}", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                                }
                                Text("$sign${t.money(tx.amount)}", color = if (tx.kind == TxKind.EXPENSE || tx.kind == TxKind.TRANSFER) t.Txt else t.Down,
                                    fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(
                                "账户：" + tx.deltas.joinToString("，") { "${it.account} ${if (it.delta >= 0) "+" else ""}${t.money(it.delta)}" } +
                                    " · 置信度 ${tx.confidence}" + if (tx.revoked) " · 已撤销" else "",
                                color = if (tx.revoked) t.Sub else t.Acc, fontSize = 11.sp, fontFamily = t.Font
                            )
                            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                Text("查看证据", color = t.Acc, fontSize = 11.sp, fontFamily = t.Font,
                                    modifier = Modifier.clickable { showEvidence = if (showEvidence == tx.id) null else tx.id })
                                if (!tx.revoked) {
                                    Text("撤销并回滚余额", color = t.EditorDeleteFg, fontSize = 11.sp, fontFamily = t.Font,
                                        modifier = Modifier.clickable { AutoBookStore.revoke(ctx, tx.id); refresh() })
                                }
                            }
                            if (showEvidence == tx.id) {
                                Spacer(Modifier.height(4.dp))
                                Text(tx.evidence, color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                                Text("去重键：${tx.dedupKey.take(20)}", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                            }
                        }
                    }
                }
            }

            Section(t, "未落账诊断（${skipped.size}）") {
                Text("仅记录未通过安全门槛的原因，不改动余额。", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                Text(if (showDiagnostics) "收起" else "展开最近 ${skipped.size} 条", color = t.Acc, fontSize = 12.sp,
                    fontFamily = t.Font, fontWeight = FontWeight.Bold,
                    modifier = Modifier.clickable { showDiagnostics = !showDiagnostics })
                if (showDiagnostics) {
                    skipped.take(30).forEach { s ->
                        val fmt = SimpleDateFormat("MM-dd HH:mm:ss", Locale.CHINA).format(Date(s.ts))
                        Text("$fmt ${s.packageName}：${s.reason}", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                    }
                    if (skipped.isNotEmpty()) {
                        Text("清空诊断", color = t.EditorDeleteFg, fontSize = 11.sp, fontFamily = t.Font,
                            modifier = Modifier.clickable { AutoBookStore.clearSkipped(ctx); refresh() })
                    }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Section(t: FinancePalette, title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth().padding(vertical = 6.dp)
            .background(t.Item, RoundedCornerShape(t.CardRadius))
            .border(t.Border, t.Line, RoundedCornerShape(t.CardRadius))
            .padding(horizontal = 12.dp, vertical = 10.dp)
    ) {
        Text(title, color = t.Txt, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
        Spacer(Modifier.height(8.dp))
        content()
    }
}

@Composable
private fun ToggleRow(t: FinancePalette, label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 44.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = t.Txt, fontSize = 14.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
        Switch(checked = checked, onCheckedChange = onChange,
            colors = SwitchDefaults.colors(checkedThumbColor = t.Card, checkedTrackColor = t.Acc))
    }
}

@Composable
private fun StatusRow(t: FinancePalette, label: String, value: String, ok: Boolean) {
    Row(Modifier.fillMaxWidth().heightIn(min = 36.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = t.Sub, fontSize = 12.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
        Text(value, color = if (ok) t.Down else t.Warn, fontSize = 12.sp, fontFamily = t.Font)
    }
}
