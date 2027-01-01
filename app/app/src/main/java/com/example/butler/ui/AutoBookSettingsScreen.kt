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
import com.example.butler.autobook.AutoBookKeepAlive
import com.example.butler.autobook.AutoBookMealCapture
import com.example.butler.autobook.AutoBookRules
import com.example.butler.autobook.MealCaptureState
import com.example.butler.autobook.AutoBookService
import com.example.butler.autobook.AutoBookStore
import com.example.butler.autobook.TxKind
import com.example.butler.data.AssetStore
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 消费类目识别色：深色底专用，低饱和中明度，只用于色点/进度条/明细竖条，正文一律保持中性文字色。 */
private object CategoryColors {
    private val MAP = mapOf(
        "餐饮外卖" to Color(0xFFF28B5C),
        "购物消费" to Color(0xFFE8C468),
        "交通出行" to Color(0xFF6BA8F5),
        "生活缴费" to Color(0xFFB69BF2),
        "娱乐休闲" to Color(0xFFF08CB4),
        "医疗健康" to Color(0xFF5ECFC0),
        "转账还款" to Color(0xFF9AA7B4),
        "退款收入" to Color(0xFF7DD39C)
    )
    val Fallback = Color(0xFF8C959B)
    fun of(cat: String): Color = MAP[cat] ?: Fallback
}

/**
 * 自动记账独立设置/流水页。
 * 全部数据只留本机（A6）；不模拟点击、不代操作支付，悬浮回执双通道 + Toast 兜底。
 */
@Composable
fun AutoBookSettingsScreen(onBack: () -> Unit) {
    val dark = LocalAppDark.current
    val t = FinanceTokens.palette(dark)
    val ctx = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    var revision by remember { mutableIntStateOf(-1) }
    var enabledOn by remember { mutableStateOf(false) }
    var toastOn by remember { mutableStateOf(true) }
    var smsOn by remember { mutableStateOf(false) }
    var overlayOn by remember { mutableStateOf(true) }
    var confirmOn by remember { mutableStateOf(false) }
    var etaIslandOn by remember { mutableStateOf(true) }
    var mealTestOn by remember { mutableStateOf(false) }
    var batteryFree by remember { mutableStateOf(false) }
    var manualTick by remember { mutableIntStateOf(0) }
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
    LaunchedEffect(Unit) { refresh() }
    DisposableEffect(lifecycleOwner) {
        val obs = LifecycleEventObserver { _, e -> if (e == Lifecycle.Event.ON_RESUME) { refresh(); manualTick++ } }
        lifecycleOwner.lifecycle.addObserver(obs)
        onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
    }
    // 读一次 revision 让所有派生状态随落账/撤销即时重组。
    @Suppress("UNUSED_VARIABLE") val rev = revision

    val cfg = AutoBookStore.config(ctx)
    val accounts = AssetStore.load(ctx)
    val txns = AutoBookStore.loadTxns(ctx)
    val skipped = AutoBookStore.loadSkipped(ctx)
    val trace = AutoBookStore.loadTrace(ctx)
    val serviceOn = AutoBookService.isEnabled(ctx)
    val connected = AutoBookStore.isServiceConnected(ctx)
    var newPkg by remember { mutableStateOf("") }
    var showEvidence by remember { mutableStateOf<String?>(null) }
    var showDiagnostics by remember { mutableStateOf(false) }
    var showTrace by remember { mutableStateOf(true) }
    var statMonth by remember { mutableStateOf(true) }
    var expandedCats by remember { mutableStateOf(setOf<String>()) }
    var manualUnavailable by remember { mutableStateOf(false) }
    @Suppress("UNUSED_VARIABLE") val manualRev = manualTick
    val mealState = AutoBookMealCapture.state(System.currentTimeMillis())

    fun toggleService() {
        try {
            ctx.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) { }
    }

    fun toggleOverlayPermission() {
        try {
            ctx.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Exception) { }
    }

    val overlayGranted = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.M) {
        Settings.canDrawOverlays(ctx)
    } else true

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
                    "仅在你主动打开白名单 App 时被动读屏：支付/账单结果页按实付金额与付款方式落账；六类金融页（支付宝基金、东方财富、中国银行、美团月付、京东白条、抖音月付）按资产/收益/全部待还锚点校准余额与记录收益。" +
                        "生效时在当前页弹「衡序已记账」悬浮回执；未生效不弹，原因与证据记入「未落账诊断」。安全红线：所有财务数据仅存本机（butler_autobook_v1 / butler_assets_v1），不监听通知栏、不拉行情/接口、不上传云端、不模拟点击、不代你操作支付、不自动新建账户。",
                    color = t.Sub, fontSize = 12.sp, fontFamily = t.Font, lineHeight = 20.sp
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "前提：请先在「财务统计」建好与付款方式同名的账户（如「京东白条」「花呗」「微信零钱」），否则为防误记不会落账。",
                    color = t.Warn, fontSize = 12.sp, fontFamily = t.Font, lineHeight = 20.sp
                )
            }

            Section(t, "开关与授权") {
                ToggleRow(t, "启用自动记账", enabledOn) {
                    enabledOn = it; AutoBookStore.setEnabled(ctx, it); refresh()
                    // 小米/OPPO 等系统会立刻冻结后台进程（切到目标 App 后无障碍全部停摆）；
                    // 打开总开关时顺手拉起系统电池优化白名单授权，一次授权长期有效。
                    if (it && !AutoBookKeepAlive.ignoringBattery(ctx)) AutoBookKeepAlive.requestBatteryWhitelist(ctx)
                }
                Spacer(Modifier.height(6.dp))
                StatusRow(t, "无障碍服务", if (serviceOn) "已开启（只读屏）" else if (connected) "已连接但未在系统开启" else "未开启", serviceOn)
                Text("覆盖安装新版本后系统可能重置无障碍权限；若完全静默，请关闭再打开一次。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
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
                StatusRow(t, "后台防冻结（电池优化白名单）",
                    if (batteryFree) "已加入，切到目标 App 不会被系统冻结" else "未加入：小米/OPPO 会冻结后台导致手动进目标页没反应",
                    batteryFree)
                Spacer(Modifier.height(6.dp))
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 44.dp)
                        .background(t.ActionBg, RoundedCornerShape(t.BtnRadius))
                        .clickable { AutoBookKeepAlive.requestBatteryWhitelist(ctx); refresh() }
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("加入电池优化白名单（防后台冻结）›", color = t.Acc, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                }
                Spacer(Modifier.height(4.dp))
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 40.dp)
                        .clickable { AutoBookKeepAlive.openAutoStart(ctx) }
                        .padding(horizontal = 4.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("小米/红米：自启动管理 ›", color = t.Acc, fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                    Spacer(Modifier.weight(1f))
                    Text("省电策略设「无限制」并加锁后台", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "抓取时弹出小提示", toastOn) {
                    toastOn = it; AutoBookStore.setToastEnabled(ctx, it); refresh()
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "银行短信解析（可选，默认关）", smsOn) {
                    smsOn = it; AutoBookStore.setSmsEnabled(ctx, it); refresh()
                }
                Text("短信同样只在本机匹配落账，需系统授予短信读取权限。", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
            }

            Section(t, "悬浮回执与确认记账") {
                Text("优先走无障碍专属悬浮窗；若目标 App 或系统支付保护拦截，会自动降级 Toast 提示。自动落账不依赖悬浮窗。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Spacer(Modifier.height(6.dp))
                StatusRow(t, "显示在其他应用上层", if (overlayGranted) "已授权（回退通道可用）" else "未授权（仅无障碍通道）", overlayGranted)
                Spacer(Modifier.height(6.dp))
                Row(
                    Modifier.fillMaxWidth().heightIn(min = 44.dp)
                        .background(t.ActionBg, RoundedCornerShape(t.BtnRadius))
                        .clickable { toggleOverlayPermission() }.padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text("前往悬浮窗权限设置 ›", color = t.Acc, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "显示记账回执 / 确认弹窗", overlayOn) {
                    overlayOn = it; AutoBookStore.setOverlayEnabled(ctx, it); refresh()
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "先确认再落账（测试用，默认关）", confirmOn) {
                    confirmOn = it; AutoBookStore.setConfirmBeforeCommit(ctx, it); refresh()
                }
                Spacer(Modifier.height(6.dp))
                ToggleRow(t, "送达时间灵动岛（顶部常驻）", etaIslandOn) {
                    etaIslandOn = it; AutoBookStore.setEtaIslandEnabled(ctx, it); refresh()
                }
                Spacer(Modifier.height(8.dp))
                ToggleRow(t, "明细识别测试模式（手动测试胶囊，默认关）", mealTestOn) {
                    mealTestOn = it
                    AutoBookStore.setMealTestMode(ctx, it)
                    AutoBookService.refreshMealTestOverlay()
                    refresh()
                }
                Text(when {
                    mealTestOn && serviceOn -> "已开启：切到美团/京东外卖订单页，顶部出现黄色「识别测试 · 点我」胶囊；滑到任意位置点它，只显示本次解析的店铺、菜品、份量及来源（无障碍树/离线OCR）。再点即重测当前屏；离开外卖页或关闭本开关立即收起，正式送达灵动岛暂不显示。"
                    mealTestOn -> "已开启但无障碍服务未连接：请先开启无障碍并回到外卖订单页，测试胶囊才会出现。"
                    else -> "默认关。开启后仅在美团/京东外卖订单页显示可点的独立测试胶囊；每次点击只解析当前屏并展示，不新建/回滚流水、不改余额、不写营养、不回填已有明细，也不保存截图/OCR或联网。用途是滑到不同位置快速自测并回报错例；正式灵动岛右侧金色「识别明细」仍走独立的手动识别通路，测试胶囊不会触发它或任何写入。"
                }, color = if (mealTestOn) t.Acc else t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Text("「预计送达时间」以顶部居中深色胶囊常驻显示（关闭外卖 App 后仍在；解锁后任意界面可见，锁屏页受系统限制）。配送阶段只显示送达时间与骑手进度，轻点左侧/卡片可展开或收起，不自动展示店名、菜品。未有在途送达胶囊时，真实消费落账成功会让同一顶部胶囊短暂显示「✓ 衡序已记账」和实付金额约 3 秒（需同时开启记账回执）；期间送达信息到达立即让位给送达胶囊。已有在途送达岛常驻时不叠第二个浮窗，仍由记账回执显示成功。付款记账完成后，到订单明细页滑到菜品位置，点右侧金色「识别明细」：仅识别当前屏，识别中短暂提示，成功后自动展开可信店铺/菜品并更新最近一笔同来源流水（不回写则如实提示）；未识别不写、不猜，保留上次有效明细，金额和余额始终不变。左右轻滑可关闭；到点提示并保留 10 分钟后自动收起；仅存本机，不监听通知栏。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Text("默认自动落账 + 3 秒回执（错过撤销可在下方流水列表撤销）；打开「先确认再落账」后需点「记一笔」才改余额。" +
                        "东方财富仅在非交易时段（午休、收盘后、周末）校准资产，避免交易时段价格实时变动导致反复抓取。" +
                        "若目标页仍只弹 Toast 不弹卡片：系统设置搜「支付保护 / 支付保险箱 / 支付安全检测」关闭对应 App 开关；" +
                        "小米另需开启「后台弹出界面」、省电策略设为「无限制」、允许自启动（主流自动记账 App 官方同口径）。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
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

            val manualNames = AutoBookStore.manualAccounts(ctx)
            val autoCount = accounts.count { it.name !in manualNames }
            Section(t, "自动账户范围（$autoCount / ${accounts.size}）") {
                Text("仅「自动」账户参与自动记账与余额修正；「手动」账户保持原样，由你手动编辑。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Spacer(Modifier.height(6.dp))
                accounts.forEach { a ->
                    val auto = a.name !in manualNames
                    Row(
                        Modifier.fillMaxWidth().padding(vertical = 2.dp)
                            .background(t.Item, RoundedCornerShape(t.InputRadius))
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(a.name, color = t.Txt, fontSize = 12.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
                        Text(if (auto) "自动" else "手动",
                            color = if (auto) t.Down else t.Warn,
                            fontSize = 11.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold,
                            modifier = Modifier.clickable {
                                val next = if (auto) manualNames + a.name else manualNames - a.name
                                AutoBookStore.setManualAccounts(ctx, next); refresh()
                            })
                    }
                }
            }

            val stats = AutoBookStore.expenseStats(txns, System.currentTimeMillis(), statMonth)
            Section(t, "消费支出统计") {
                Text("仅统计自动识别且未撤销的消费支出（不含转账、资产校准与手动账）；金额和账户仍自动记账。外卖店铺/菜品只在用户主动点击顶部灵动岛金色「识别明细」或下方备用「识别菜品明细」后更新，默认不展示不可靠明细。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Spacer(Modifier.height(6.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(true to "本月", false to "累计").forEach { (m, label) ->
                        Text(label, color = if (statMonth == m) t.Acc else t.Sub,
                            fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold,
                            modifier = Modifier.background(if (statMonth == m) t.ActionBg else t.Item, RoundedCornerShape(t.InputRadius))
                                .padding(horizontal = 12.dp, vertical = 6.dp)
                                .clickable { statMonth = m; refresh() })
                    }
                }
                Spacer(Modifier.height(8.dp))
                Row {
                    Column(Modifier.weight(1f)) {
                        Text(if (statMonth) "本月消费支出" else "累计消费支出", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                        Text(t.money(stats.total), color = t.Txt, fontSize = 20.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
                    }
                    Column(Modifier.weight(1f)) {
                        Text("笔数", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                        Text("${stats.count}", color = t.Txt, fontSize = 20.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
                    }
                }
                val maxCat = stats.byCategory.values.maxOrNull() ?: 1.0
                stats.byCategory.forEach { (cat, v) ->
                    val catColor = CategoryColors.of(cat)
                    val pct = if (stats.total > 0) v / stats.total * 100.0 else 0.0
                    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(7.dp).background(catColor, RoundedCornerShape(50)))
                        Spacer(Modifier.width(5.dp))
                        Text(cat, color = t.Txt, fontSize = 11.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
                        Box(Modifier.weight(1.2f).height(8.dp).background(t.Card, RoundedCornerShape(t.BtnRadius))) {
                            Box(Modifier.fillMaxWidth(fraction = (v / maxCat).toFloat().coerceIn(0.02f, 1f))
                                .height(8.dp).background(catColor, RoundedCornerShape(t.BtnRadius)))
                        }
                        Text("${t.money(v)} (${String.format(Locale.CHINA, "%.1f%%", pct)})",
                            color = t.Txt, fontSize = 11.sp, fontFamily = t.Font,
                            modifier = Modifier.padding(start = 8.dp))
                    }
                    val catItems = stats.items.filter { it.category == cat }
                    val expanded = cat in expandedCats
                    Row(
                        Modifier.fillMaxWidth().padding(start = 10.dp, top = 4.dp, bottom = 2.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically
                    ) {
                        if (cat == "餐饮外卖") {
                            // 默认折叠；只有用户主动点击才待命识别一次，不在支付成功/未就绪页乱写菜品。
                            Box(
                                Modifier.heightIn(min = 40.dp).background(t.ActionBg, RoundedCornerShape(t.BtnRadius))
                                    .border(1.dp, t.Acc.copy(alpha = 0.55f), RoundedCornerShape(t.BtnRadius))
                                    .clickable {
                                        val armed = AutoBookService.armManualMealDetail()
                                        manualUnavailable = !armed
                                        manualTick++
                                    }.padding(horizontal = 12.dp, vertical = 8.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                Text("识别菜品明细", color = t.Acc, fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Bold)
                            }
                        }
                        Box(
                            Modifier.heightIn(min = 40.dp).background(t.Item, RoundedCornerShape(t.BtnRadius))
                                .border(1.dp, t.Line, RoundedCornerShape(t.BtnRadius))
                                .clickable { expandedCats = if (expanded) expandedCats - cat else expandedCats + cat }
                                .padding(horizontal = 12.dp, vertical = 8.dp),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(if (expanded) "收起明细 ▴" else "展开全部（${catItems.size} 笔）▾",
                                color = if (expanded) t.Txt else t.Sub, fontSize = 12.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                        }
                    }
                    if (cat == "餐饮外卖") {
                        Text(
                            when {
                                manualUnavailable -> "识别服务未连接：请先开启并确认无障碍服务及总开关。"
                                mealState == MealCaptureState.ARMED -> "已准备：请切到美团/京东外卖的菜品明细页停留约1秒；仅识别这一次，2分钟内有效。"
                                mealState == MealCaptureState.COMPLETED -> "已识别并更新最近一笔外卖明细；金额、账户、时间均未改动。"
                                mealState == MealCaptureState.EXPIRED -> "上次识别请求已过期，请重新点「识别菜品明细」。"
                                else -> "不自动写入菜品；想看已落账明细，点「展开全部」完整展开，不是只显示前几笔。"
                            },
                            color = if (manualUnavailable) t.Warn else t.Sub,
                            fontSize = 10.sp, fontFamily = t.Font, lineHeight = 15.sp,
                            modifier = Modifier.padding(start = 10.dp, end = 4.dp, bottom = 2.dp)
                        )
                    }
                    if (expanded) {
                        catItems.forEach { item ->
                            val fmtItem = SimpleDateFormat("MM-dd HH:mm", Locale.CHINA).format(Date(item.ts))
                            // 只展示清洗后的「店名 · 菜品」：费用标签/支付提示等不可靠 OCR 已从展示字段剔除。
                            val parts = item.merchant.split(" · ", limit = 2)
                            val shop = parts.firstOrNull().orEmpty().trim()
                            val dish = parts.getOrNull(1).orEmpty().trim()
                            val unknown = shop.isBlank() && dish.isBlank()
                            val title = when { unknown -> "商户/菜品待识别"; dish.isNotBlank() -> dish; else -> shop }
                            Column(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp)) {
                                Row(verticalAlignment = Alignment.Top) {
                                    Box(Modifier.padding(top = 5.dp).size(3.dp).background(catColor, RoundedCornerShape(50)))
                                    Spacer(Modifier.width(5.dp))
                                    Text(title, color = if (unknown) t.Sub else t.Txt,
                                        fontSize = 11.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
                                    Text(t.money(item.amount), color = t.Txt, fontSize = 11.sp, fontFamily = t.Font)
                                }
                                Text(if (dish.isNotBlank() && shop.isNotBlank()) "$fmtItem · ${shop.take(24)}" else fmtItem,
                                    color = t.Sub, fontSize = 10.sp, fontFamily = t.Font,
                                    modifier = Modifier.padding(start = 8.dp))
                            }
                        }
                    }
                }
                if (stats.byAccount.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Text("按账户", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                    stats.byAccount.forEach { (acc, v) ->
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                            Text(acc, color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, modifier = Modifier.weight(1f))
                            Text(t.money(v), color = t.Txt, fontSize = 11.sp, fontFamily = t.Font)
                        }
                    }
                }
            }

            Section(t, "覆盖的支付 App（${cfg.packages.size}）") {
                Text("默认覆盖微信 / 支付宝 / 云闪付 / 京东 / 美团 / 拼多多 / 抖音 / 淘宝 / 东方财富 / 主流银行 App 与短信。",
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
                Text("防重：同来源同金额 ${cfg.dedupWindowMs / 1000} 秒；同一支付凭证 OCR 顺序漂移或短时重访，即使键位变化也不会重复落账。", color = t.Txt, fontSize = 12.sp, fontFamily = t.Font, lineHeight = 16.sp)
            }

            Section(t, "自动流水（${txns.count { !it.revoked }} 条有效 / 共 ${txns.size} 条）") {
                if (txns.isEmpty()) {
                    Text("暂无自动流水。开启授权并完成一笔支付后会自动出现在这里。", color = t.Sub, fontSize = 12.sp, fontFamily = t.Font)
                } else {
                    txns.take(100).forEach { tx ->
                        val fmt = SimpleDateFormat("MM-dd HH:mm", Locale.CHINA).format(Date(tx.ts))
                        val sign = when (tx.kind) {
                            TxKind.EXPENSE, TxKind.TRANSFER -> "-"
                            TxKind.BALANCE_SYNC -> "="
                            else -> "+"
                        }
                        Column(
                            Modifier.fillMaxWidth().padding(vertical = 3.dp)
                                .background(t.Item, RoundedCornerShape(t.InputRadius))
                                .border(t.Border, t.Line, RoundedCornerShape(t.InputRadius))
                                .padding(horizontal = 10.dp, vertical = 8.dp)
                        ) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text("${tx.appName}${if (tx.merchant.isNotBlank()) " · ${tx.merchant}" else ""}", color = t.Txt, fontSize = 14.sp, fontFamily = t.Font, fontWeight = FontWeight.Medium)
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        Box(Modifier.size(6.dp).background(CategoryColors.of(tx.category), RoundedCornerShape(50)))
                                        Spacer(Modifier.width(4.dp))
                                        Text("$fmt · ${tx.category} · ${tx.screen}", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font)
                                    }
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
                                    // 绝对校准只能按有效锚点回滚；被较新校准取代时如实告知只撤记录，不冒充回滚。
                                    val single = tx.deltas.singleOrNull()
                                    val effectiveRollback = if (tx.kind == TxKind.BALANCE_SYNC && single != null) {
                                        val current = accounts.firstOrNull { it.name == single.account }?.amount ?: single.delta
                                        AutoBookStore.calibrationRollbackPreview(txns, tx.id, single.account, current)
                                    } else single?.delta ?: 0.0
                                    val actionLabel = if (tx.kind == TxKind.BALANCE_SYNC && kotlin.math.abs(effectiveRollback) < 0.005) {
                                        "撤销此记录（余额不回滚）"
                                    } else "撤销并回滚余额"
                                    Text(actionLabel, color = t.EditorDeleteFg, fontSize = 11.sp, fontFamily = t.Font,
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

            Section(t, "服务运行诊断（${trace.size}）") {
                StatusRow(t, "启用自动记账", if (enabledOn) "已开启" else "未开启", enabledOn)
                StatusRow(t, "系统无障碍", if (serviceOn) "已开启" else "未开启", serviceOn)
                StatusRow(t, "服务进程", if (connected) "已连接" else "未连接（覆盖安装后需开关一次无障碍）", connected)
                Text("白名单 ${cfg.packages.size} 个包。若下方「事件」轨迹为空，说明系统未向衡序派发事件：请关闭再打开系统无障碍权限。",
                    color = t.Warn, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Text("仅记录最近事件与链路阶段，不含金额与账户名；完全静默时看这里定位断点。",
                    color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                Spacer(Modifier.height(4.dp))
                Text(if (showTrace) "收起" else "展开最近 ${trace.size} 条", color = t.Acc, fontSize = 12.sp,
                    fontFamily = t.Font, fontWeight = FontWeight.Bold,
                    modifier = Modifier.clickable { showTrace = !showTrace })
                if (showTrace) {
                    trace.take(20).forEach { s ->
                        val fmt = SimpleDateFormat("HH:mm:ss", Locale.CHINA).format(Date(s.ts))
                        Text("$fmt ${s.packageName}${if (s.reason.isNotBlank()) " · ${s.reason}" else ""}",
                            color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                    }
                    if (trace.isNotEmpty()) {
                        Text("清空运行轨迹", color = t.EditorDeleteFg, fontSize = 11.sp, fontFamily = t.Font,
                            modifier = Modifier.clickable { AutoBookStore.clearTrace(ctx); refresh() })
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
                        if (s.evidence.isNotBlank()) {
                            Text("证据：${s.evidence}", color = t.Sub, fontSize = 11.sp, fontFamily = t.Font, lineHeight = 16.sp)
                        }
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
