package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.layout
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import java.util.concurrent.atomic.AtomicBoolean
import com.example.butler.data.CloudData
import com.example.butler.data.CloudTask
import com.example.butler.data.CloudTaskStore
import com.example.butler.data.LocalTask
import com.example.butler.data.LunarCalendar
import com.example.butler.data.NoticeRow
import com.example.butler.data.ReminderSchedule
import com.example.butler.data.UpdateInfo
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

internal val DAY_LABELS = listOf("日", "一", "二", "三", "四", "五", "六")

/** 主看板：概览 + 最新提醒 + 4 大类入口 + ＋ 双选。旧参数保留默认值以兼容既有快照测试。 */
@Suppress("UNUSED_PARAMETER")
@Composable
fun HomeScreen(
    localTasks: List<LocalTask>,
    cloudTaskCount: Int,
    dataUpdatedAt: String,
    loading: Boolean,
    latestNotice: NoticeRow?,
    onOpenNotice: (NoticeRow) -> Unit,
    onRefresh: () -> Unit,
    onOpenResults: () -> Unit,
    onOpenFinance: () -> Unit = {},
    onOpenGold: () -> Unit = {},
    onOpenLocalConfig: () -> Unit = {},
    onOpenCloudTasks: () -> Unit,
    onAdd: () -> Unit,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    updateInfo: UpdateInfo? = null,
    onOpenUpdate: () -> Unit = {},
    onCheckUpdate: () -> Unit = {},
    // 2026-12-23 首页 4 大类重构：首页只放大类入口，具体页面在对应大类内选择。
    onOpenCategory: (String) -> Unit = {},
    onAddLocal: () -> Unit = onAdd,
    onAddCloud: () -> Unit = onAdd,
    // A183：点衡序艺术字切换日间浅色/夜间深色（默认值保证快照测试零回归）。
    onToggleTheme: () -> Unit = {},
    // 滚动状态提升：编辑页进出时 HomeScreen 会被移出组合树，若在此内部 remember，
    // 返回后滚动位置归零回到第一屏。由调用方持有并传入，跨页面保持位置。
    scrollState: ScrollState? = null
) {
    val cs = MaterialTheme.colorScheme
    val homeScroll = scrollState ?: rememberScrollState()
    val appDark = com.example.butler.LocalAppDark.current
    Box(Modifier.fillMaxSize()) {
    // A183：齿轮 + 时钟写实虚影，淡入背景做点缀（与图标/艺术字设计语言一致）。
    ThemeDecor(dark = appDark, ink = cs.onSurface)
    Column(Modifier.fillMaxSize()) {
        // 顶部品牌栏
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            // A183：点衡序艺术字（银灰齿轮+红宝石虚影）切换日间浅色/夜间深色。
            androidx.compose.foundation.Image(
                painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),
                contentDescription = "衡序，点击切换日间浅色/夜间深色",
                modifier = Modifier.height(56.dp)
                    .clickable { onToggleTheme() }
            )
            Spacer(Modifier.weight(1f))
        }

        Column(
            Modifier.fillMaxSize().verticalScroll(homeScroll).padding(horizontal = 16.dp)
        ) {
            // 数据截至徽标 + 刷新入口留在首页首行。检查更新已收进「设置 · 本机」。
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                val fresh = dataUpdatedAt.isNotBlank() && !dataUpdatedAt.startsWith("很久")
                // UI 重构第一批：数据截至戳变化走文字滚轴（等值不动画）。
                SwapText(
                    (if (fresh) "● " else "○ ") + (dataUpdatedAt.ifBlank { "正在同步云端…" }),
                    style = MaterialTheme.typography.labelSmall,
                    color = if (fresh) cs.secondary else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    if (loading) "同步中…" else "↻ 刷新",
                    fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                    color = cs.secondary,
                    modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp).wrapContentSize(Alignment.Center)
                        .pressScale(onClick = { onRefresh() }).padding(horizontal = 4.dp)
                )
            }
            Spacer(Modifier.height(12.dp))

            // 概览卡（A153 抽出真实组件，截图测试与实机同源）；UI 重构第一批：级联入场。
            Box(Modifier.appear(0)) {
                WorkspaceStatCard(
                    localCount = localTasks.count { it.enabled },
                    cloudCountText = if (loading && cloudTaskCount == 0) "…" else cloudTaskCount.toString(),
                    onOpenCloudTasks = onOpenCloudTasks
                )
            }
            Spacer(Modifier.height(12.dp))

            // 未读通知卡：首页直达，不用进二级页找。
            latestNotice?.let { n ->
                Card(
                    Modifier.appear(1).fillMaxWidth().pressScale(onClick = { onOpenNotice(n) })
                        .border(HomeCardTokens.CardBorderWidth,
                            if (appDark) HomeCardTokens.GlassRimDark else HomeCardTokens.GlassRimLight,
                            RoundedCornerShape(14.dp)),
                    colors = CardDefaults.cardColors(containerColor = cs.surface.copy(
                        alpha = if (appDark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight)),
                    shape = RoundedCornerShape(14.dp)
                ) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("🔔", style = MaterialTheme.typography.titleMedium)
                            Spacer(Modifier.width(8.dp))
                            Text("最新提醒", style = MaterialTheme.typography.labelMedium, color = cs.secondary)
                            Spacer(Modifier.weight(1f))
                            Text("查看详情 ›", style = MaterialTheme.typography.labelSmall, color = cs.secondary)
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(n.title, style = MaterialTheme.typography.titleSmall, color = cs.onSurface)
                        Spacer(Modifier.height(4.dp))
                        Text(n.body, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant, maxLines = 2)
                        Spacer(Modifier.height(4.dp))
                        Text(n.created_at, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                    }
                }
                Spacer(Modifier.height(12.dp))
            }

            // 首页只保留 4 大类入口（2026-12-23 用户拍板）：原业务入口、事项提醒、
            // 云端任务只读块分别收敛到「情报 · 日程」「设置 · 本机」等大类页。
            WorkspacePrimaryButtons(
                onOpenResults = onOpenResults, onOpenFinance = onOpenFinance,
                onOpenGold = onOpenGold, onOpenLocalConfig = onOpenLocalConfig,
                onOpenCategory = onOpenCategory
            )
            Spacer(Modifier.height(80.dp))
        }
    }

    var showAddSheet by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.BottomEnd) {
        FloatingActionButton(
            onClick = { showAddSheet = true },
            modifier = Modifier.padding(20.dp),
            containerColor = cs.primary,
            contentColor = cs.onPrimary
        ) { Text("＋", style = MaterialTheme.typography.headlineMedium) }
    }
    if (showAddSheet) {
        AddTaskChoiceSheet(
            onLocal = { showAddSheet = false; onAddLocal() },
            onCloud = { showAddSheet = false; onAddCloud() },
            onDismiss = { showAddSheet = false }
        )
    }
    }
}

@Composable
internal fun StatBlock(label: String, value: String, modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    val t = HomeCardTokens
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = t.StatNumSp.sp, fontWeight = FontWeight.Bold, color = cs.onPrimaryContainer)
        Spacer(Modifier.height(2.dp))
        Text(label, fontSize = t.StatLabelSp.sp, color = cs.onPrimaryContainer)
    }
}

// A153：工作区统计卡 — 从真实 HomeScreen 抽出，截图测试调用同一个组件。
// 假预览对齐：padding 垂直 14dp（原 20dp）、圆角令牌化 → 缩短卡片高度。
@Composable
internal fun WorkspaceStatCard(
    localCount: Int,
    cloudCountText: String,
    onOpenCloudTasks: () -> Unit,
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    val t = HomeCardTokens
    val appDark = com.example.butler.LocalAppDark.current
    // A207：统计卡同样勾边线，与任务卡/通知卡风格统一。
    Card(
        modifier.fillMaxWidth()
            .border(t.CardBorderWidth, if (appDark) t.GlassRimDark else t.GlassRimLight,
                RoundedCornerShape(t.StatCardRadius)),
        colors = CardDefaults.cardColors(containerColor = cs.primaryContainer.copy(alpha = t.StatCardAlpha)),
        shape = RoundedCornerShape(t.StatCardRadius)
    ) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp)
            .padding(top = t.StatCardPadV, bottom = t.StatCardPadBottom)) {
            // UI 重构第一批：数量变化 420ms 插值滚动（Robolectric 恒真值，快照零漂移）。
            StatBlock("本地提醒", rememberAnimatedCount(localCount).toString(), modifier = Modifier.weight(1f))
            StatBlock("云端任务 ›", cloudCountText,
                modifier = Modifier.clickable { onOpenCloudTasks() }.weight(1f)
                    .heightIn(min = AppChrome.MIN_HIT_DP.dp))
        }
    }
}

// A153：常用入口 — 从真实 HomeScreen 抽出，截图测试调用同一个组件。
// A238（2026-12-13 用户审核通过并拍板出包）：三个描边大按钮 → 图标+主标题+副标题+箭头的信息化入口行。
// 像素级复刻审核预览 EntryRow/LineIcon（图1 用户唯一满意部分），字号/图标/圆角走 HomeCardTokens 单一源。
@Composable
private fun EntryLineIcon(kind: Int, color: androidx.compose.ui.graphics.Color, modifier: Modifier = Modifier) {
    val t = HomeCardTokens
    Canvas(modifier) {
        val sw = t.EntryIconStroke.toPx()
        val w = size.width; val h = size.height
        when (kind) {
            0 -> { // 财务 · 投资：柱状图
                drawLine(color, Offset(w * .2f, h * .82f), Offset(w * .2f, h * .38f), sw)
                drawLine(color, Offset(w * .5f, h * .82f), Offset(w * .5f, h * .2f), sw)
                drawLine(color, Offset(w * .8f, h * .82f), Offset(w * .8f, h * .55f), sw)
                drawLine(color, Offset(w * .12f, h * .86f), Offset(w * .88f, h * .86f), sw)
            }
            1 -> { // 健康 · 饮食训练：心率折线
                val pts = listOf(Offset(w * .12f, h * .55f), Offset(w * .3f, h * .55f),
                    Offset(w * .42f, h * .24f), Offset(w * .56f, h * .76f),
                    Offset(w * .7f, h * .42f), Offset(w * .88f, h * .42f))
                for (i in 0 until pts.size - 1) drawLine(color, pts[i], pts[i + 1], sw)
            }
            2 -> { // 情报 · 日程：走势折线
                val pts = listOf(Offset(w * .14f, h * .66f), Offset(w * .38f, h * .42f),
                    Offset(w * .6f, h * .56f), Offset(w * .86f, h * .24f))
                for (i in 0 until pts.size - 1) drawLine(color, pts[i], pts[i + 1], sw)
                drawLine(color, Offset(w * .1f, h * .86f), Offset(w * .9f, h * .86f), sw)
            }
            3 -> { // 设置 · 本机：向下导入箭头 + 托盘
                drawLine(color, Offset(w * .5f, h * .18f), Offset(w * .5f, h * .6f), sw)
                drawLine(color, Offset(w * .32f, h * .43f), Offset(w * .5f, h * .61f), sw)
                drawLine(color, Offset(w * .68f, h * .43f), Offset(w * .5f, h * .61f), sw)
                drawLine(color, Offset(w * .2f, h * .8f), Offset(w * .8f, h * .8f), sw)
            }
        }
    }
}

@Composable
private fun HomeEntryRow(
    kind: Int, title: String, subtitle: String, onClick: () -> Unit,
    cs: androidx.compose.material3.ColorScheme
) {
    val t = HomeCardTokens
    val appDark = com.example.butler.LocalAppDark.current
    Row(
        Modifier.fillMaxWidth().heightIn(min = t.EntryRowH)
            // A239（2026-12-13 用户纠正）：A238 落地时误用不透明 cs.surface，把底层
            // ThemeDecor 齿轮/时钟虚影整块挡掉。改回与任务卡/统计卡一致的半透明令牌，
            // 深浅主题分流，让虚影透出（与改前描边按钮无填充的观感一致）。
            .background(cs.surface.copy(
                alpha = if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight),
                RoundedCornerShape(t.PrimaryBtnRadius))
            .border(t.CardBorderWidth,
                if (appDark) t.GlassRimDark else t.GlassRimLight,
                RoundedCornerShape(t.PrimaryBtnRadius))
            .padding(horizontal = t.EntryRowPadH, vertical = t.EntryRowPadV)
            .pressScale(onClick = onClick),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(Modifier.size(t.EntryIconBox).background(cs.primaryContainer,
            RoundedCornerShape(t.EntryIconBoxRadius)), contentAlignment = Alignment.Center) {
            EntryLineIcon(kind, cs.primary, Modifier.size(t.EntryIconSize))
        }
        Spacer(Modifier.width(t.EntryTextGap))
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = t.EntryTitleSp.sp, fontWeight = FontWeight.SemiBold, color = cs.onSurface)
            Spacer(Modifier.height(t.EntryTitleSubGap))
            Text(subtitle, fontSize = t.EntrySubSp.sp, color = cs.onSurfaceVariant, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
        }
        Text("›", fontSize = t.EntryArrowSp.sp, color = cs.onSurfaceVariant)
    }
}

@Suppress("UNUSED_PARAMETER")
@Composable
internal fun WorkspacePrimaryButtons(
    onOpenResults: () -> Unit,
    onOpenFinance: () -> Unit,
    onOpenGold: () -> Unit = {},
    onOpenLocalConfig: () -> Unit = {},
    onOpenCategory: (String) -> Unit = {},
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    Column(modifier.fillMaxWidth()) {
        HomeEntryRow(0, "财务 · 投资", "资产 · 净值 · ETF · 黄金 · 自动记账", { onOpenCategory("财务") }, cs)
        Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))
        HomeEntryRow(1, "健康 · 饮食训练", "身体数据 · 摄入 · 补剂 · 训练", { onOpenCategory("健康") }, cs)
        Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))
        HomeEntryRow(2, "情报 · 日程", "天气 · 机票 · 云端与本地任务", { onOpenCategory("情报") }, cs)
        Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))
        HomeEntryRow(3, "设置 · 本机", "数据导入与配置 · 检查更新", { onOpenCategory("设置") }, cs)
    }
}

/** 右下角 ＋ 的双选底部面板（M3 Modal bottom sheet + 独立取消）。 */
@Composable
private fun AddTaskChoiceSheet(
    onLocal: () -> Unit,
    onCloud: () -> Unit,
    onDismiss: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    androidx.compose.ui.window.Dialog(
        onDismissRequest = onDismiss,
        properties = androidx.compose.ui.window.DialogProperties(usePlatformDefaultWidth = false)
    ) {
        Box(
            Modifier.fillMaxSize().background(androidx.compose.ui.graphics.Color(0x88000000))
                .clickable { onDismiss() },
            contentAlignment = Alignment.BottomCenter
        ) {
            Column(
                Modifier.fillMaxWidth()
                    .background(cs.surface.copy(alpha = 0.96f), RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp))
                    .padding(horizontal = 16.dp, vertical = 14.dp)
                    .clickable(enabled = false) {}
            ) {
                Text("添加提醒", style = MaterialTheme.typography.titleMedium, color = cs.onSurface)
                Text("选择要创建的任务类型", style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
                Spacer(Modifier.height(12.dp))
                HomeEntryRow(3, "本地任务", "仅存本机 · 到点本机提醒", onLocal, cs)
                Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))
                HomeEntryRow(2, "云端任务", "云端定时执行 · 上报结果", onCloud, cs)
                Spacer(Modifier.height(12.dp))
                Box(
                    Modifier.fillMaxWidth().heightIn(min = AppChrome.MIN_HIT_DP.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(cs.surfaceVariant.copy(alpha = 0.6f))
                        .clickable { onDismiss() },
                    contentAlignment = Alignment.Center
                ) {
                    Text("取消", style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
                }
                Spacer(Modifier.height(12.dp))
            }
        }
    }
}

@Composable
internal fun SectionTitle(text: String) {
    Text(
        text, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.secondary, modifier = Modifier.padding(bottom = 8.dp)
    )
}

@Composable
internal fun EmptyHint(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(vertical = 4.dp))
}

@Composable
internal fun LocalTaskCard(
    task: LocalTask,
    onEdit: (LocalTask) -> Unit,
    onDelete: (LocalTask) -> Unit,
    onToggle: (LocalTask) -> Unit,
    now: java.util.Calendar = java.util.Calendar.getInstance()
) {
    val cs = MaterialTheme.colorScheme
    val t = HomeCardTokens
    val appDark = com.example.butler.LocalAppDark.current
    val haptics = rememberHaptics() // A232：开关/卡片点按分层反馈
    // A207：深色半透明卡勾浅灰边线提升存在感；浅色卡填充提实（白面积饱满）+深灰边线勾轮廓。
    Card(
        Modifier.fillMaxWidth().pressScale(onClick = { haptics.impact(); onEdit(task) })
            .border(t.CardBorderWidth, if (appDark) t.GlassRimDark else t.GlassRimLight, RoundedCornerShape(12.dp)),
        colors = CardDefaults.cardColors(containerColor = cs.surface.copy(
            alpha = if (appDark) t.CardSurfaceAlpha else t.CardSurfaceAlphaLight)),
        shape = RoundedCornerShape(12.dp)
        // A210：去掉 elevation=1.dp——阴影会透过半透明卡片(alpha 0.80/0.38)在下半部显现，
        // 造成「中间纯白、底部/左缘灰白」的双色分层（用户真机截图 + 像素采样坐实）。
        // 去掉后卡片均匀填充，A208 齿轮/时钟虚影透出与深灰边线全部保留。
    ) {
        // A238：四周内边距统一 12dp（用户要求文字与卡片边缘间距均匀）
        Column(Modifier.padding(t.CompactCardPad)) {
            // 第 1 行：圆点 + 置顶 + 标题（21sp/Black 不变）+ 开关（48×26/白圆22 不变）
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(RoundedCornerShape(3.dp)).background(categoryColor(task.cat)))
                Spacer(Modifier.width(8.dp))
                if (task.isPinned) {
                    Text("置顶", style = MaterialTheme.typography.labelSmall, color = cs.secondary)
                    Spacer(Modifier.width(6.dp))
                }
                // A178（2026-12-10 用户选 B 版）：标题 21sp、开关 48×26 / 白圆 22。
                Text(task.name, fontSize = 20.sp,
                    fontWeight = FontWeight.Bold,
                    color = if (task.enabled) cs.onSurface else cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Box(
                    Modifier.width(48.dp).height(26.dp)
                        .clip(RoundedCornerShape(13.dp))
                        .background(if (task.enabled) cs.primary else androidx.compose.ui.graphics.Color(0xFF515A61))
                        .clickable { haptics.toggle(!task.enabled); onToggle(task) }
                ) {
                    androidx.compose.foundation.layout.Box(
                        Modifier.size(22.dp).offset(x = if (task.enabled) 24.dp else 3.dp, y = 2.dp)
                            .clip(RoundedCornerShape(11.dp))
                            .background(androidx.compose.ui.graphics.Color.White)
                    )
                }
            }
            Spacer(Modifier.height(t.CompactTextGap))
            // A238：三行文字等距 + 按钮并入右侧（删掉按钮独占底行，消除图3两处红框空白）。
            // Bottom 对齐让按钮与「距下次触发」行底对齐；再下移 10dp 使按钮下缘间隙还原真机。
            Row(verticalAlignment = Alignment.Bottom) {
                Column(Modifier.weight(1f)) {
                    // A183：时间红宝石点缀（深底深红 / 浅底浅红）——配色不动。
                    val timeText = @Composable {
                        Text(task.time, fontSize = 24.sp, fontWeight = FontWeight.SemiBold,
                            color = androidx.compose.ui.graphics.Color(
                                if (appDark) 0xFFC05664 else 0xFFD27B87))
                    }
                    val ruleText = @Composable {
                        Text(ruleLabel(task), fontSize = 14.sp, color = cs.onSurfaceVariant,
                            maxLines = 1, softWrap = false, overflow = TextOverflow.Ellipsis)
                    }
                    if (task.isLunar) {
                        // A322：农历「农历X月X日 · 每年」较长，与时间同行会被右侧按钮挤到断行；
                        // 农历单独占满文字列一行，单行完整显示，其余卡片布局像素不动。
                        timeText()
                        Spacer(Modifier.height(t.CompactTextGap))
                        ruleText()
                    } else {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            timeText()
                            Spacer(Modifier.width(10.dp))
                            ruleText()
                        }
                    }
                    val dueText = daysUntilText(task, now)
                    if (dueText.isNotBlank()) {
                        Spacer(Modifier.height(t.CompactTextGap))
                        Text("距下次触发 · $dueText", fontSize = 13.sp, color = cs.secondary)
                    }
                    if (task.note.isNotBlank()) {
                        Spacer(Modifier.height(t.CompactTextGap))
                        Text(task.note, style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
                    }
                }
                Spacer(Modifier.width(t.CompactLeftToButton))
                Box(Modifier.offset(y = t.CompactButtonBottomOffset)) {
                    CardEditDeleteActions(onEdit = { onEdit(task) }, onDelete = { onDelete(task) })
                }
            }
        }
    }
}

internal fun repeatLabel(days: List<Int>): String = when {
    days.isEmpty() -> "每天"
    days.size == 7 -> "每天"
    days == listOf(1, 2, 3, 4, 5) -> "工作日"
    days == listOf(0, 6) -> "周末"
    else -> "每" + days.sorted().joinToString("、") { DAY_LABELS[it] }
}

/** 把事项按"今天到期 / 即将到来"分组；置顶项各组内排前。 */
internal fun groupTasksByDue(
    tasks: List<LocalTask>,
    now: java.util.Calendar = java.util.Calendar.getInstance()
): Pair<List<LocalTask>, List<LocalTask>> {
    // 以传入 now 为零点基准，保证跨年/注入固定时刻时 today 与 nextOccurrence 同源。
    val today = (now.clone() as java.util.Calendar).apply {
        set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
        set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0)
    }
    val dueToday = mutableListOf<LocalTask>()
    val upcoming = mutableListOf<LocalTask>()
    tasks.forEach { task ->
        val occ = ReminderSchedule.nextOccurrence(task, now)
        val isToday = occ != null && !occ.before(today) && occ.before(
            (today.clone() as java.util.Calendar).apply { add(java.util.Calendar.DAY_OF_YEAR, 1) }
        )
        (if (isToday) dueToday else upcoming).add(task)
    }
    // A181：越临近触发越靠上。排序键与卡片 daysUntilText 同一口径（下次发生日零点
    // - 今天零点的整日差），保证显示"还有18天"一定排在"还有22天"之上；
    // 置顶项仍优先，同天按时间先后。无法算出下一次触发的任务排末尾。
    fun dueDays(task: LocalTask): Int {
        val next = ReminderSchedule.nextOccurrence(task, now) ?: return Int.MAX_VALUE
        val nextStart = (next.clone() as java.util.Calendar).apply {
            set(java.util.Calendar.HOUR_OF_DAY, 0); set(java.util.Calendar.MINUTE, 0)
            set(java.util.Calendar.SECOND, 0); set(java.util.Calendar.MILLISECOND, 0)
        }
        return Math.round((nextStart.timeInMillis - today.timeInMillis) / 86400000.0).toInt()
    }
    val cmp = compareBy<LocalTask> { !it.isPinned }.thenBy { dueDays(it) }.thenBy { it.time }
    return Pair(dueToday.sortedWith(cmp), upcoming.sortedWith(cmp))
}

/** 重复规则的中文短标签（卡片右下角展示）。 */
internal fun ruleLabel(task: LocalTask): String = when (task.rule) {
    ReminderSchedule.MONTHLY_DAY -> "每月${task.day}号"
    ReminderSchedule.MONTHLY_LAST -> "每月最后一天"
    ReminderSchedule.YEARLY -> if (task.isLunar) "农历${task.lunarMonth}月${task.lunarDay}日 · 每年" else "${task.yearMonth ?: 1}月${task.day}日 · 每年"
    else -> repeatLabel(task.repeatDays)
}

internal val CATEGORY_COLORS = mapOf("居住" to "#8D969C", "健康" to "#E8A13A", "人情" to "#98A5A6", "其他" to "#98A5A6")
internal fun categoryColor(cat: String): androidx.compose.ui.graphics.Color =
    androidx.compose.ui.graphics.Color(android.graphics.Color.parseColor(CATEGORY_COLORS[cat] ?: "#98A5A6"))


/**
 * A183：首页背景的写实齿轮 + 时钟虚影，只做点缀不抢内容。
 * 右上 16 齿轮（齿形+内外圈+8轮辐+轴心）、左下时钟（表盘+12刻度+时分针），
 * alpha 0.075~0.10，深底稍亮浅底稍暗，随主题 ink 走。
 */
@Composable
internal fun ThemeDecor(dark: Boolean, ink: androidx.compose.ui.graphics.Color) {
    // A205：卡片改半透明后，虚影需适度提高对比才能在卡片上透出可见。
    // A208：浅色卡片提到 0.80 白为主后，浅色虚影同步从 0.14 提到 0.32 才能在白卡上透出可辨轮廓；
    // 深色 0.18 不变（用户已确认深色效果达标）。卡片外仍是淡点缀不过抢。
    val alpha = if (dark) 0.18f else 0.32f
    val line = ink.copy(alpha = alpha)
    val lineSoft = ink.copy(alpha = alpha * 0.55f)
    Canvas(Modifier.fillMaxSize()) {
        val w = size.width
        val h = size.height
        // 写实齿轮：右上大幅铺开
        val gx = w * 0.82f
        val gy = h * 0.065f
        val gr = w * 0.42f
        val teeth = 16
        val gearPath = androidx.compose.ui.graphics.Path().apply {
            for (i in 0 until teeth) {
                val a0 = (i * 2.0 * Math.PI / teeth).toFloat()
                val a1 = ((i + 0.30) * 2.0 * Math.PI / teeth).toFloat()
                val a2 = ((i + 0.70) * 2.0 * Math.PI / teeth).toFloat()
                val a3 = ((i + 1.0) * 2.0 * Math.PI / teeth).toFloat()
                fun P(a: Float, r: Float) = androidx.compose.ui.geometry.Offset(
                    gx + Math.cos(a.toDouble()).toFloat() * r, gy + Math.sin(a.toDouble()).toFloat() * r)
                val p0 = P(a0, gr * 0.80f); val p1 = P(a1, gr)
                val p2 = P(a2, gr); val p3 = P(a3, gr * 0.80f)
                if (i == 0) moveTo(p0.x, p0.y) else lineTo(p0.x, p0.y)
                lineTo(p1.x, p1.y); lineTo(p2.x, p2.y); lineTo(p3.x, p3.y)
            }
            close()
        }
        drawPath(gearPath, line, style = androidx.compose.ui.graphics.drawscope.Stroke(2.2f))
        drawCircle(line, radius = gr * 0.70f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.8f))
        drawCircle(lineSoft, radius = gr * 0.55f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.2f))
        for (i in 0 until 8) {
            val a = i * Math.PI / 4
            drawLine(lineSoft,
                androidx.compose.ui.geometry.Offset(gx + Math.cos(a).toFloat() * gr * 0.28f, gy + Math.sin(a).toFloat() * gr * 0.28f),
                androidx.compose.ui.geometry.Offset(gx + Math.cos(a).toFloat() * gr * 0.68f, gy + Math.sin(a).toFloat() * gr * 0.68f),
                strokeWidth = 1.6f)
        }
        drawCircle(line, radius = gr * 0.24f, center = androidx.compose.ui.geometry.Offset(gx, gy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(2.0f))
        drawCircle(lineSoft, radius = gr * 0.07f, center = androidx.compose.ui.geometry.Offset(gx, gy))
        // 写实时钟：左下大幅铺开
        val ox = w * 0.07f
        val oy = h * 0.735f
        val rr = w * 0.36f
        drawCircle(line, radius = rr, center = androidx.compose.ui.geometry.Offset(ox, oy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(2.0f))
        drawCircle(lineSoft, radius = rr * 0.90f, center = androidx.compose.ui.geometry.Offset(ox, oy),
            style = androidx.compose.ui.graphics.drawscope.Stroke(1.0f))
        for (i in 0 until 12) {
            val a = i * Math.PI / 6
            val inner = if (i % 3 == 0) 0.78f else 0.84f
            drawLine(if (i % 3 == 0) line else lineSoft,
                androidx.compose.ui.geometry.Offset(ox + Math.cos(a).toFloat() * rr * inner, oy + Math.sin(a).toFloat() * rr * inner),
                androidx.compose.ui.geometry.Offset(ox + Math.cos(a).toFloat() * rr * 0.92f, oy + Math.sin(a).toFloat() * rr * 0.92f),
                strokeWidth = if (i % 3 == 0) 2.4f else 1.4f)
        }
        drawLine(line, androidx.compose.ui.geometry.Offset(ox, oy),
            androidx.compose.ui.geometry.Offset(ox + Math.cos(-1.3).toFloat() * rr * 0.50f, oy + Math.sin(-1.3).toFloat() * rr * 0.50f), strokeWidth = 3.0f)
        drawLine(line, androidx.compose.ui.geometry.Offset(ox, oy),
            androidx.compose.ui.geometry.Offset(ox + Math.cos(0.5).toFloat() * rr * 0.74f, oy + Math.sin(0.5).toFloat() * rr * 0.74f), strokeWidth = 2.2f)
        drawCircle(line, radius = rr * 0.035f, center = androidx.compose.ui.geometry.Offset(ox, oy))
    }
}
