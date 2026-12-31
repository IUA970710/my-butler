package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.example.butler.data.LocalTask
import com.example.butler.data.UpdateInfo
import com.example.butler.health.BodyMetrics
import com.example.butler.health.HealthStore
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

// 2026-12-23 首页 4 大类重构：
// 首页只保留 4 个大类按钮，具体页面在本容器内二级选择；所有既有页面内部与通知直达路由零改动。
// 数据仅存本机，本文件不引入任何网络/云端写入。

private data class HubItem(
    val icon: String,
    val title: String,
    val subtitle: String,
    val badge: String? = null,
    val enabled: Boolean = true,
    val highlight: Boolean = false,
    val onClick: () -> Unit = {}
)

private data class HubGroup(val title: String, val desc: String, val items: List<HubItem>)

@Composable
fun CategoryHubScreen(
    category: String,
    onBack: () -> Unit,
    onOpenFinance: () -> Unit,
    onOpenGold: () -> Unit,
    onOpenWeather: () -> Unit,
    onOpenEtf: () -> Unit,
    onOpenFlight: () -> Unit,
    onOpenAutoBook: () -> Unit,
    onOpenLocalConfig: () -> Unit,
    onOpenCloudTasks: () -> Unit,
    onOpenLocalTasks: () -> Unit,
    onOpenBody: () -> Unit,
    onOpenNutrition: () -> Unit,
    onOpenIntake: () -> Unit,
    onOpenSupplements: () -> Unit,
    onOpenWorkout: () -> Unit,
    onCheckUpdate: () -> Unit,
    onOpenUpdate: () -> Unit,
    updateInfo: UpdateInfo? = null
) {
    val ctx = LocalContext.current
    val groups = when (category) {
        "财务" -> listOf(
            HubGroup("和钱有关的一切", "账户、余额、行情与自动记账流水，均仅存本机。", listOf(
                HubItem("资", "资产总览", "净资产 · 账户明细 · 消费统计", onClick = onOpenFinance),
                HubItem("净", "投资净值", "净值走势与持仓", onClick = onOpenFinance),
                HubItem("E", "ETF 看板", "净申赎 · 分位 · 异动", onClick = onOpenEtf),
                HubItem("金", "黄金行情", "现货黄金 · K线走势", onClick = onOpenGold),
                HubItem("账", "自动记账设置", "读屏开关 · 账户与规则", onClick = onOpenAutoBook)
            ))
        )
        "健康" -> listOf(
            HubGroup("吃进去 · 练出来 · 该提醒的时候提醒", "全部数据仅存本机，不上传、不模拟点击。", listOf(
                HubItem("身", "身体数据", "出生日期 · 身高体重 · BMI", badge = "先做", onClick = onOpenBody),
                HubItem("食", "摄入总账与精校", "每日碳蛋脂 · 同款复用", badge = "可用", onClick = onOpenIntake),
                HubItem("补", "食物 · 补剂 · 达标线", "自定三项 · 仅存本机", badge = "可用", highlight = true, onClick = onOpenNutrition),
                HubItem("打", "补剂打卡与提醒", "送达 +30 分钟", badge = "可用", onClick = onOpenSupplements),
                HubItem("练", "训练计划与消耗", "徒手/负重 · 按日打钩 · 可选MET估算 · 手动骑行", badge = "可用", onClick = onOpenWorkout),
                HubItem("骑", "骑行自动接入 · 手环", "iGPSPORT仍为只读探底 · 手环到货实测，未入账", badge = "规划中", enabled = false)
            ))
        )
        "情报" -> listOf(
            HubGroup("外部信息与时间事项", "沿用原「数据看板」的内部页签与左右滑动。", listOf(
                HubItem("天", "天气日报", "开窗建议 · 温度与天气", onClick = onOpenWeather),
                HubItem("飞", "机票监控", "去程 / 返程动态", onClick = onOpenFlight),
                HubItem("云", "云端任务", "定时执行清单", onClick = onOpenCloudTasks),
                HubItem("本", "本地任务", "事项提醒 · 到点本机提醒", onClick = onOpenLocalTasks)
            ))
        )
        else -> listOf(
            HubGroup("本机真值与版本", "数据只写入本机，不进入云端同步。", listOf(
                HubItem("导", "数据导入与配置", "天气坐标 · 财务真数据", onClick = onOpenLocalConfig),
                HubItem("钥", "云端写入凭据", "本机 PAT · 仅写操作需要，不内嵌安装包", onClick = {
                    ctx.startActivity(android.content.Intent(ctx, com.example.butler.ui.CloudCredentialActivity::class.java))
                }),
                HubItem("更", "检查更新", "版本号与更新说明", onClick = onCheckUpdate),
                HubItem("新", "发现新版本 ${updateInfo?.versionName ?: ""}", "点此查看更新说明", onClick = onOpenUpdate)
                    .takeIf { updateInfo != null }
            ).filterNotNull()),
            HubGroup("独立模块 · 手势投送", "前置摄像头手势截图，投送本机 PC；不与其他功能共用状态。", listOf(
                HubItem("手", "手势投送设置", "握拳截图 · 张手投送 · 权限引导", onClick = {
                    ctx.startActivity(android.content.Intent(ctx, com.example.butler.gesture.GestureSettingsActivity::class.java))
                })
            ))
        )
    }
    val title = when (category) {
        "财务" -> "财务 · 投资"
        "健康" -> "健康 · 饮食训练"
        "情报" -> "情报 · 日程"
        else -> "设置 · 本机"
    }

    val cs = MaterialTheme.colorScheme
    val appDark = com.example.butler.LocalAppDark.current
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = appDark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            AppBackButton(onBack = onBack)
            Spacer(Modifier.height(10.dp))
            Text(title, style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(16.dp))
            groups.forEach { group ->
                SectionTitle(group.title)
                Text(group.desc, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(10.dp))
                group.items.forEach { item ->
                    HubEntryRow(item, cs, appDark)
                    Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))
                }
                Spacer(Modifier.height(8.dp))
            }
            Spacer(Modifier.height(60.dp))
        }
    }
}

@Composable
private fun HubEntryRow(
    item: HubItem,
    cs: ColorScheme,
    appDark: Boolean
) {
    val t = HomeCardTokens
    val pal = HealthNutritionTokens.palette(appDark)
    val shape = RoundedCornerShape(t.PrimaryBtnRadius)
    Row(
        Modifier.fillMaxWidth().heightIn(min = t.EntryRowH)
            .background(if (item.highlight) pal.accentSoft else cs.surface.copy(alpha = if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight), shape)
            .border(t.CardBorderWidth, if (item.highlight) pal.accentBorder else if (appDark) t.CardBorderDark else t.CardBorderLight, shape)
            .padding(horizontal = t.EntryRowPadH, vertical = t.EntryRowPadV)
            .clickable(enabled = item.enabled) { item.onClick() },
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(Modifier.size(t.EntryIconBox).background(if (item.highlight) pal.accentSoft else cs.primaryContainer,
            RoundedCornerShape(t.EntryIconBoxRadius)), contentAlignment = Alignment.Center) {
            Text(item.icon, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = if (item.highlight) pal.accentText else cs.primary)
        }
        Spacer(Modifier.width(t.EntryTextGap))
        Column(Modifier.weight(1f)) {
            Text(item.title, fontSize = t.EntryTitleSp.sp, fontWeight = FontWeight.SemiBold,
                color = if (item.enabled) cs.onSurface else cs.onSurfaceVariant)
            Spacer(Modifier.height(t.EntryTitleSubGap))
            Text(item.subtitle, fontSize = t.EntrySubSp.sp, color = if (item.highlight) pal.accentText.copy(alpha = 0.86f) else cs.onSurfaceVariant,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        if (item.badge != null) {
            if (item.highlight) {
                Box(Modifier.background(pal.accent, RoundedCornerShape(6.dp)).padding(horizontal = 7.dp, vertical = 3.dp)) {
                    Text(item.badge, fontSize = 10.5.sp, lineHeight = 14.sp, fontWeight = FontWeight.SemiBold, color = pal.onAccent)
                }
            } else {
                Text(item.badge, style = MaterialTheme.typography.labelSmall, color = cs.secondary)
            }
            Spacer(Modifier.width(6.dp))
        }
        if (item.enabled) Text("›", fontSize = t.EntryArrowSp.sp, color = if (item.highlight) pal.accentText else cs.onSurfaceVariant)
    }
}

/** 大类路由宿主：把三个新页面的分支与回调收敛在本文件，MainActivity 只保留一行分发。 */
@Composable
fun CategoryRouteScreen(
    route: String,
    localTasks: List<LocalTask>,
    updateInfo: UpdateInfo?,
    onBack: () -> Unit,
    onOpenFinance: () -> Unit,
    onOpenGold: () -> Unit,
    onOpenResults: () -> Unit,
    onOpenPage: (Int) -> Unit,
    onOpenAutoBook: () -> Unit,
    onOpenLocalConfig: () -> Unit,
    onOpenCloudTasks: () -> Unit,
    onCheckUpdate: () -> Unit,
    onOpenUpdate: () -> Unit,
    onAddLocal: () -> Unit,
    onEditLocal: (LocalTask) -> Unit,
    onDeleteLocal: (LocalTask) -> Unit,
    onToggleLocal: (LocalTask) -> Unit
) {
    // A366：首页最新提醒/系统通用提醒携通用哨兵时，直接复用「情报 → 本地任务」的同一清单。
    // 直接入口不在大类子路由内，返回箭头走顶层 onBack 回首页；原「情报→本地任务」仍走下方子路由。
    if (route == "本地任务") {
        LocalTasksScreen(localTasks, onBack, onAddLocal, onEditLocal, onDeleteLocal, onToggleLocal)
        return
    }
    // A331：子页在宿主内部局部管理，返回只退到父分类页；旧实现把 onNavigate 直接改顶层
    // categoryRoute，导致子页 onBack 复用顶层 onBack（清 route）直接跳回首页「乱跳转」。
    var subRoute by remember(route) { mutableStateOf<String?>(null) }
    val subBack = { subRoute = null }
    when (subRoute ?: route) {
        "本地任务" -> LocalTasksScreen(localTasks, subBack, onAddLocal, onEditLocal, onDeleteLocal, onToggleLocal)
        "身体数据" -> HealthBodyScreen(onBack = subBack)
        "饮食资料库" -> HealthNutritionScreen(onBack = subBack)
        "摄入总账" -> HealthIntakeScreen(onBack = subBack)
        "补剂打卡" -> SupplementIntakeScreen(onBack = subBack)
        "训练计划" -> WorkoutPlanScreen(onBack = subBack)
        else -> CategoryHubScreen(
            category = route, onBack = onBack,
            onOpenFinance = onOpenFinance, onOpenGold = onOpenGold,
            onOpenWeather = onOpenResults, onOpenEtf = { onOpenPage(2) }, onOpenFlight = { onOpenPage(3) },
            onOpenAutoBook = onOpenAutoBook, onOpenLocalConfig = onOpenLocalConfig,
            onOpenCloudTasks = onOpenCloudTasks,
            onOpenLocalTasks = { subRoute = "本地任务" },
            onOpenBody = { subRoute = "身体数据" },
            onOpenNutrition = { subRoute = "饮食资料库" },
            onOpenIntake = { subRoute = "摄入总账" },
            onOpenSupplements = { subRoute = "补剂打卡" },
            onOpenWorkout = { subRoute = "训练计划" },
            onCheckUpdate = onCheckUpdate, onOpenUpdate = onOpenUpdate,
            updateInfo = updateInfo
        )
    }
}

/** 原首页「事项提醒」时间流清单收敛到此页，功能与本地准点提醒链路零改动。 */
@Composable
fun LocalTasksScreen(
    localTasks: List<LocalTask>,
    onBack: () -> Unit,
    onAdd: () -> Unit,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit
) {
    val cs = MaterialTheme.colorScheme
    val appDark = com.example.butler.LocalAppDark.current
    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = appDark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            AppBackButton(onBack = onBack)
            Spacer(Modifier.height(10.dp))
            Text("本地任务", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(14.dp))
            if (localTasks.isEmpty()) {
                EmptyHint("还没有事项提醒，点右下角 ＋ 新建")
            } else {
                val (today, upcoming) = groupTasksByDue(localTasks)
                if (today.isNotEmpty()) {
                    Text("● 今天", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    today.forEach { task ->
                        LocalTaskCard(task, onEdit, onDelete, onToggle)
                        Spacer(Modifier.height(6.dp))
                    }
                }
                if (upcoming.isNotEmpty()) {
                    Text("● 即将到来", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(6.dp))
                    upcoming.forEach { task ->
                        LocalTaskCard(task, onEdit, onDelete, onToggle)
                        Spacer(Modifier.height(6.dp))
                    }
                }
            }
            Spacer(Modifier.height(80.dp))
        }
        Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
            FloatingActionButton(
                onClick = onAdd, modifier = Modifier.padding(20.dp),
                containerColor = cs.primary, contentColor = cs.onPrimary
            ) { Text("＋", style = MaterialTheme.typography.headlineMedium) }
        }
    }
}

/** 身体数据页：只存出生日期，年龄实时派生；身高/体重/BMI 复用 HealthStore。 */
@Composable
fun HealthBodyScreen(onBack: () -> Unit) {
    val ctx = LocalContext.current
    var profile by remember { mutableStateOf(HealthStore.bodyProfile(ctx)) }
    var editing by remember { mutableStateOf<String?>(null) } // birthDate | heightCm | weightKg | bodyFatPct

    fun save(updated: com.example.butler.health.BodyProfile) {
        HealthStore.saveBodyProfile(ctx, updated.copy(age = null, updatedAt = System.currentTimeMillis()))
        profile = HealthStore.bodyProfile(ctx)
    }

    val cs = MaterialTheme.colorScheme
    val appDark = com.example.butler.LocalAppDark.current
    val today = Calendar.getInstance()
    val age = BodyMetrics.ageAt(profile.birthDate, today)
    val bmi = profile.bmi()
    val updatedText = if (profile.updatedAt > 0L)
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date(profile.updatedAt)) else "未记录"

    Box(Modifier.fillMaxSize()) {
        ThemeDecor(dark = appDark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            Spacer(Modifier.height(12.dp))
            AppBackButton(onBack = onBack)
            Spacer(Modifier.height(10.dp))
            Text("身体数据", style = MaterialTheme.typography.headlineSmall, color = cs.onSurface)
            Spacer(Modifier.height(6.dp))
            Text("仅存本机 · 出生日期自动换算年龄，随生日更新", style = MaterialTheme.typography.bodySmall,
                color = cs.onSurfaceVariant)
            Spacer(Modifier.height(16.dp))

            BodyRow("出生日期", "自动计算年龄 · 随生日更新", profile.birthDate ?: "未设置",
                cs, appDark) { editing = "birthDate" }
            BodyRow("当前年龄", "由出生日期实时推算，不可手填", BodyMetrics.formatAge(age),
                cs, appDark, clickable = false) {}
            BodyRow("身高", "一次性录入，改动会重算 BMI",
                formatNum(profile.heightCm), cs, appDark) { editing = "heightCm" }
            BodyRow("体重", "最近一次", formatNum(profile.weightKg), cs, appDark) { editing = "weightKg" }
            BodyRow("体脂率", "可选 · 暂无测量工具时留空", formatNum(profile.bodyFatPct),
                cs, appDark) { editing = "bodyFatPct" }

            Spacer(Modifier.height(16.dp))
            Card(
                Modifier.fillMaxWidth().border(1.dp,
                    if (appDark) HomeCardTokens.CardBorderDark else HomeCardTokens.CardBorderLight,
                    RoundedCornerShape(14.dp)),
                colors = CardDefaults.cardColors(containerColor = cs.surface.copy(
                    alpha = if (appDark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight)),
                shape = RoundedCornerShape(14.dp)
            ) {
                Column(Modifier.padding(14.dp)) {
                    Text("BMI 身体质量指数", style = MaterialTheme.typography.labelMedium, color = cs.secondary)
                    Spacer(Modifier.height(6.dp))
                    Text(bmi?.let { String.format(Locale.CHINA, "%.1f", it) } ?: "—",
                        fontSize = 30.sp, fontWeight = FontWeight.Bold, color = cs.onSurface)
                    Text("${BodyMetrics.bmiLabel(bmi)} · 最近更新 $updatedText",
                        style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                }
            }
            Spacer(Modifier.height(60.dp))
        }
    }

    editing?.let { field ->
        when (field) {
            "birthDate" -> BirthDateSheet(
                initial = profile.birthDate,
                onSave = { save(profile.copy(birthDate = it)); editing = null },
                onDismiss = { editing = null }
            )
            else -> BodyNumberSheet(
                field = field,
                initial = when (field) {
                    "heightCm" -> profile.heightCm
                    "weightKg" -> profile.weightKg
                    else -> profile.bodyFatPct
                },
                onSave = { v ->
                    when (field) {
                        "heightCm" -> save(profile.copy(heightCm = v))
                        "weightKg" -> save(profile.copy(weightKg = v))
                        else -> save(profile.copy(bodyFatPct = v))
                    }
                    editing = null
                },
                onDismiss = { editing = null }
            )
        }
    }
}

private fun formatNum(v: Double?): String = when {
    v == null -> "未设置"
    v == v.toLong().toDouble() -> "${v.toLong()}"
    else -> String.format(Locale.CHINA, "%.1f", v)
}

@Composable
private fun BodyRow(
    label: String, hint: String, value: String,
    cs: ColorScheme, appDark: Boolean, clickable: Boolean = true,
    onClick: () -> Unit
) {
    Column {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp)
                .background(cs.surface.copy(alpha = if (appDark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight),
                    RoundedCornerShape(12.dp))
                .border(1.dp, if (appDark) HomeCardTokens.CardBorderDark else HomeCardTokens.CardBorderLight,
                    RoundedCornerShape(12.dp))
                .padding(horizontal = 14.dp, vertical = 10.dp)
                .clickable(enabled = clickable) { onClick() },
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(Modifier.weight(1f)) {
                Text(label, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
                Text(hint, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
            }
            Text(value, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = cs.secondary)
            if (clickable) {
                Spacer(Modifier.width(6.dp))
                Text("›", fontSize = 18.sp, color = cs.onSurfaceVariant)
            }
        }
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun BirthDateSheet(initial: String?, onSave: (String) -> Unit, onDismiss: () -> Unit) {
    val ctx = LocalContext.current
    val today = Calendar.getInstance()
    val initCal = initial?.let { s ->
        val p = s.split("-")
        if (p.size == 3) {
            val y = p[0].toIntOrNull(); val m = p[1].toIntOrNull(); val d = p[2].toIntOrNull()
            if (y != null && m != null && d != null) Calendar.getInstance().apply { clear(); set(y, m - 1, d) } else null
        } else null
    } ?: Calendar.getInstance().apply { clear(); set(1998, 5, 15) }

    var year by remember { mutableStateOf(initCal.get(Calendar.YEAR).toString()) }
    var month by remember { mutableStateOf((initCal.get(Calendar.MONTH) + 1).toString()) }
    var day by remember { mutableStateOf(initCal.get(Calendar.DAY_OF_MONTH).toString()) }
    val candidate = BodyMetrics.formatDate(year.toIntOrNull() ?: 0, month.toIntOrNull() ?: 0, day.toIntOrNull() ?: 0)
    val valid = BodyMetrics.isValidBirthDate(candidate, today)

    BottomSheetFrame(onDismiss = onDismiss) {
        Text("出生日期", style = MaterialTheme.typography.titleMedium)
        Text("只存出生日期，年龄自动派生并随时间推移更新",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(year, { year = it.filter(Char::isDigit).take(4) },
                label = { Text("年") }, singleLine = true, modifier = Modifier.weight(1.4f))
            OutlinedTextField(month, { month = it.filter(Char::isDigit).take(2) },
                label = { Text("月") }, singleLine = true, modifier = Modifier.weight(1f))
            OutlinedTextField(day, { day = it.filter(Char::isDigit).take(2) },
                label = { Text("日") }, singleLine = true, modifier = Modifier.weight(1f))
        }
        Spacer(Modifier.height(8.dp))
        TextButton(onClick = {
            android.app.DatePickerDialog(ctx, { _, y, m, d ->
                year = y.toString(); month = (m + 1).toString(); day = d.toString()
            }, initCal.get(Calendar.YEAR), initCal.get(Calendar.MONTH), initCal.get(Calendar.DAY_OF_MONTH)).apply {
                datePicker.minDate = Calendar.getInstance().apply { clear(); set(1900, 0, 1) }.timeInMillis
                datePicker.maxDate = today.timeInMillis
            }.show()
        }) { Text("或点此选日历") }
        if (!valid) {
            Text("请输入 1900 年至今天之间的有效日期", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.error)
        }
        Spacer(Modifier.height(10.dp))
        Button(onClick = { if (valid) onSave(candidate) }, enabled = valid, modifier = Modifier.fillMaxWidth()) {
            Text("保存")
        }
    }
}

@Composable
private fun BodyNumberSheet(
    field: String,
    initial: Double?,
    onSave: (Double?) -> Unit,
    onDismiss: () -> Unit
) {
    val meta = when (field) {
        "heightCm" -> Triple("身高（cm）", "50 ~ 250", 1.0)
        "weightKg" -> Triple("体重（kg）", "10 ~ 300", 0.5)
        else -> Triple("体脂率（%）", "3 ~ 60 · 可留空", 0.5)
    }
    var text by remember { mutableStateOf(initial?.let { formatNum(it) } ?: "") }
    val value = text.toDoubleOrNull()
    val valid = text.isBlank() || (value != null && value > 0.0)
    BottomSheetFrame(onDismiss = onDismiss) {
        Text(meta.first, style = MaterialTheme.typography.titleMedium)
        Text(meta.second, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(text, { text = it.filter { c -> c.isDigit() || c == '.' }.take(6) },
            singleLine = true, modifier = Modifier.fillMaxWidth())
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            for (delta in listOf(-5 * meta.third, -meta.third, meta.third, 5 * meta.third)) {
                TextButton(modifier = Modifier.weight(1f), onClick = {
                    val base = value ?: 0.0
                    val next = (base + delta).coerceAtLeast(0.0)
                    text = formatNum(next)
                }) { Text(if (delta > 0) "+${formatNum(delta)}" else formatNum(delta)) }
            }
        }
        if (!valid) {
            Text("请输入有效数字或留空", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.error)
        }
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { onSave(null) }, modifier = Modifier.weight(1f)) { Text("清除") }
            Button(onClick = { if (valid) onSave(value) }, enabled = valid, modifier = Modifier.weight(1f)) {
                Text("保存")
            }
        }
    }
}

@Composable
private fun BottomSheetFrame(onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    Dialog(onDismissRequest = onDismiss,
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color(0x88000000))
            .clickable { onDismiss() }, contentAlignment = Alignment.BottomCenter) {
            Column(
                Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.surface,
                    RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp))
                    .padding(horizontal = 16.dp, vertical = 16.dp)
                    .clickable(enabled = false) {},
                content = content
            )
        }
    }
}
