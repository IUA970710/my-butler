package com.example.butler.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.DarkColors
import com.github.takahirom.roborazzi.captureRoboImage
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * A234/A235 UI 提案：全 APP 视觉规范化（审核用真预览，不改生产代码）。
 *
 * 依据 2026-12 全网调研（Material 3 type scale / iOS HIG / 中文移动端排版规范）：
 *  - 字号阶梯收敛：11/12/14/16/20/28/32，正文锁 14sp；
 *  - 字重只用 400/500/700 三档；
 *  - 中文标题去掉 letterSpacing；数字统一 tnum 等宽；
 *  - 三个空的大描边按钮 → 图标+主标题+副标题+箭头的信息化入口行；
 *  - A235：任务卡片降高度（剔除按钮上方空白）、文字分级重做——
 *    时间加大加粗(32sp/700)作第一视觉焦点，标题降级(16sp/500)，倒计时/按钮为辅助信息。
 *
 * 用真实 Roborazzi + 真实主题色渲染，输出即实机渲染，供用户审核。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w411dp-h891dp-normal")
class UiProposalSnapshotTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val shots = "../../docs/design/screenshots/"

    // ===== 首页（更新紧凑卡片）=====
    @Test
    fun proposalHome_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalHome(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalHome_dark.png")
    }

    @Test
    fun proposalHome_light_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = LightColorsProposal) { ProposalHome(dark = false) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalHome_light.png")
    }

    // ===== A235 任务卡片特写（紧凑 + 文字分级）=====
    @Test
    fun proposalCard_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalCardFocus(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCard_dark.png")
    }

    @Test
    fun proposalCard_light_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = LightColorsProposal) { ProposalCardFocus(dark = false) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCard_light.png")
    }

    // ===== A235 结果页 / 报告导航（Tab 冷银灰统一）=====
    @Test
    fun proposalResults_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalResults(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalResults_dark.png")
    }

    // ===== A235 本地任务编辑页 =====
    @Test
    fun proposalLocalEdit_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalLocalEdit(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalLocalEdit_dark.png")
    }

    // ===== A235 云端任务编辑页 =====
    @Test
    fun proposalCloudEdit_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalCloudEdit(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCloudEdit_dark.png")
    }

    // ===== A235 财务页骨架 =====
    @Test
    fun proposalFinance_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalFinance(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalFinance_dark.png")
    }

    // ===== A235 黄金页骨架 =====
    @Test
    fun proposalGold_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalGold(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalGold_dark.png")
    }

    // ===== A236：基于真机样式的紧凑任务卡（保留字号/按钮尺寸，只重排布局）=====
    @Test
    fun proposalCompactCard_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalCompactCardReview(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCompactCard_v2_dark.png")
    }

    @Test
    fun proposalCompactCard_light_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = LightColorsProposal) { ProposalCompactCardReview(dark = false) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCompactCard_v2_light.png")
    }

    // 新旧对照：上=当前真机卡片（生产 LocalTaskCard），下=紧凑版（同一份数据）
    // 首页组合图：保留图1入口卡 + 应用A236紧凑任务卡（深/浅）
    @Test
    fun proposalHomeCompact_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalHomeCompact(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalHomeCompact_v3_dark.png")
    }

    @Test
    fun proposalHomeCompact_light_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = LightColorsProposal) { ProposalHomeCompact(dark = false) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalHomeCompact_v3_light.png")
    }

    // 入口卡特写（用户唯一满意、保留的部分）深/浅
    @Test
    fun proposalEntryRows_v2_dark_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = DarkColors) { ProposalEntryRowsFocus(dark = true) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalEntryRows_v3_dark.png")
    }

    @Test
    fun proposalEntryRows_v2_light_renderedFromRealCode() {
        composeRule.setContent { MaterialTheme(colorScheme = LightColorsProposal) { ProposalEntryRowsFocus(dark = false) } }
        composeRule.onRoot().captureRoboImage("${shots}ProposalEntryRows_v3_light.png")
    }

    // 新旧对照浅色版
    @Test
    fun proposalCardCompare_v2_light_renderedFromRealCode() {
        val task = com.example.butler.data.LocalTask(
            id = "cmp", name = "起床了", time = "07:00",
            category = "居住", enabled = true, advanceDays = 3,
            repeatRule = com.example.butler.data.ReminderSchedule.WEEKLY, note = ""
        )
        val fixedNow = java.util.Calendar.getInstance().apply { set(2026, 11, 13, 12, 0, 0) }
        composeRule.setContent {
            MaterialTheme(colorScheme = LightColorsProposal) {
                Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)
                    .verticalScroll(rememberScrollState()).padding(16.dp)) {
                    Text("改动前 · 当前真机卡片", fontSize = PType.Title, fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface)
                    Spacer(Modifier.height(8.dp))
                    LocalTaskCard(task = task, onEdit = {}, onDelete = {}, onToggle = {}, now = fixedNow)
                    Spacer(Modifier.height(24.dp))
                    Text("改动后 · 紧凑版（字号/按钮尺寸不变）", fontSize = PType.Title,
                        fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
                    Spacer(Modifier.height(8.dp))
                    RealStyleCompactCard("起床了", "07:00", "每天", "今天",
                        MaterialTheme.colorScheme, dark = false)
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCardCompare_v2_light.png")
    }

    @Test
    fun proposalCardCompare_dark_renderedFromRealCode() {
        val task = com.example.butler.data.LocalTask(
            id = "cmp", name = "起床了", time = "07:00",
            category = "居住", enabled = true, advanceDays = 3,
            repeatRule = com.example.butler.data.ReminderSchedule.WEEKLY, note = ""
        )
        val fixedNow = java.util.Calendar.getInstance().apply { set(2026, 11, 13, 12, 0, 0) }
        composeRule.setContent {
            MaterialTheme(colorScheme = DarkColors) {
                Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)
                    .verticalScroll(rememberScrollState()).padding(16.dp)) {
                    Text("改动前 · 当前真机卡片", fontSize = PType.Title, fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface)
                    Spacer(Modifier.height(8.dp))
                    LocalTaskCard(task = task, onEdit = {}, onDelete = {}, onToggle = {}, now = fixedNow)
                    Spacer(Modifier.height(24.dp))
                    Text("改动后 · 紧凑版（字号/按钮尺寸不变）", fontSize = PType.Title,
                        fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onSurface)
                    Spacer(Modifier.height(8.dp))
                    RealStyleCompactCard("起床了", "07:00", "每天", "今天",
                        MaterialTheme.colorScheme, dark = true)
                }
            }
        }
        composeRule.onRoot().captureRoboImage("${shots}ProposalCardCompare_v2_dark.png")
    }
}

// ============ 提案浅色主题（与生产 MainTheme LightColors 同值）============
val LightColorsProposal = androidx.compose.material3.lightColorScheme(
    primary = Color(0xFF2E363B), onPrimary = Color.White,
    secondary = Color(0xFF2E363B), primaryContainer = Color(0xFFE3E8EA),
    onPrimaryContainer = Color(0xFF171D21), background = Color(0xFFF2F4F5),
    onBackground = Color(0xFF171D21), surface = Color.White,
    onSurface = Color(0xFF171D21), surfaceVariant = Color(0xFFE7EBED),
    onSurfaceVariant = Color(0xFF616A70), error = Color(0xFFC0554A),
    outlineVariant = Color(0xFFC9D0D4)
)

// ============ 提案设计令牌（调研结论的数值化，集中单一源）============
private object PType {
    val Hero = 32.sp   // 第一焦点：关键时间数字
    val Display = 28.sp  // 大数字：统计
    val Headline = 20.sp // 页面级标题
    val Title = 16.sp    // 卡片标题、入口主标题
    val Body = 14.sp     // 正文基准（全站唯一）
    val Caption = 12.sp  // 说明、副标题
    val Micro = 11.sp    // 角标下限
    const val Tnum = "tnum"
}
private object PShape {
    val Card = 16.dp
    val Row = 12.dp
    val Border = 1.dp
    val Gap = 8.dp
    val PagePad = 16.dp
}
private object PColor {
    fun ruby(dark: Boolean) = if (dark) Color(0xFFC05664) else Color(0xFFB0515F)
    fun border(dark: Boolean) = if (dark) Color(0xFF5A646B) else Color(0xFF8C959B)
    fun surface(dark: Boolean) = if (dark) 0.55f else 0.92f
}

// ============ 线性图标：无图标库依赖，Canvas 自绘，线宽 1.6dp ============
@Composable
private fun LineIcon(kind: Int, color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier) {
        val sw = 1.6.dp.toPx()
        val w = size.width; val h = size.height
        when (kind) {
            0 -> {
                drawLine(color, Offset(w * .2f, h * .82f), Offset(w * .2f, h * .38f), sw)
                drawLine(color, Offset(w * .5f, h * .82f), Offset(w * .5f, h * .2f), sw)
                drawLine(color, Offset(w * .8f, h * .82f), Offset(w * .8f, h * .55f), sw)
                drawLine(color, Offset(w * .12f, h * .86f), Offset(w * .88f, h * .86f), sw)
            }
            1 -> {
                val tl = Offset(w * .2f, h * .2f); val sz = Size(w * .6f, h * .6f)
                drawArc(color, 0f, 360f, false, topLeft = tl, size = sz, style = Stroke(sw))
                drawArc(color, -90f, 240f, false, topLeft = tl, size = sz, style = Stroke(sw * 2.2f))
            }
            2 -> {
                val pts = listOf(Offset(w * .14f, h * .66f), Offset(w * .38f, h * .42f),
                    Offset(w * .6f, h * .56f), Offset(w * .86f, h * .24f))
                for (i in 0 until pts.size - 1) drawLine(color, pts[i], pts[i + 1], sw)
                drawLine(color, Offset(w * .1f, h * .86f), Offset(w * .9f, h * .86f), sw)
            }
        }
    }
}

@Composable
private fun EntryRow(kind: Int, title: String, subtitle: String, cs: androidx.compose.material3.ColorScheme, dark: Boolean) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 64.dp)
            // A239：与生产 HomeEntryRow 一致——半透明让 ThemeDecor 齿轮/时钟虚影透出。
            .background(cs.surface.copy(
                alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight),
                RoundedCornerShape(PShape.Row))
            .border(PShape.Border,
                if (dark) HomeCardTokens.CardBorderDark else HomeCardTokens.CardBorderLight,
                RoundedCornerShape(PShape.Row))
            .padding(horizontal = 14.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Box(Modifier.size(38.dp).background(cs.primaryContainer, RoundedCornerShape(10.dp)),
            contentAlignment = Alignment.Center) { LineIcon(kind, cs.primary, Modifier.size(22.dp)) }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = PType.Title, fontWeight = FontWeight.Medium, color = cs.onSurface)
            Spacer(Modifier.height(3.dp))
            Text(subtitle, fontSize = PType.Caption, color = cs.onSurfaceVariant, maxLines = 1,
                overflow = TextOverflow.Ellipsis)
        }
        Text("›", fontSize = 22.sp, color = cs.onSurfaceVariant)
    }
}

@Composable
private fun StatCell(label: String, value: String, cs: androidx.compose.material3.ColorScheme, mod: Modifier) {
    Column(mod, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, fontSize = PType.Display, fontWeight = FontWeight.Bold, color = cs.onSurface,
            style = MaterialTheme.typography.headlineMedium.copy(fontFeatureSettings = PType.Tnum))
        Spacer(Modifier.height(2.dp))
        Text(label, fontSize = PType.Caption, color = cs.onSurfaceVariant)
    }
}

// ============ A235 重做后的任务卡片：紧凑高度 + 文字分级突出关键信息 ============
// 分级策略：时间=Hero(32sp/700/ruby/tnum) 第一视觉焦点；标题=16sp/500 次焦点；
// 规则/倒计时/按钮=11~12sp 辅助。倒计时与按钮合并到底部一行，剔除原按钮行上方空白。
@Composable
private fun ProposalTaskCard(name: String, time: String, rule: String, due: String,
                             cs: androidx.compose.material3.ColorScheme, dark: Boolean) {
    Card(
        Modifier.fillMaxWidth().border(PShape.Border, PColor.border(dark), RoundedCornerShape(PShape.Card)),
        colors = CardDefaults.cardColors(containerColor = cs.surface.copy(alpha = PColor.surface(dark))),
        shape = RoundedCornerShape(PShape.Card)
    ) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 11.dp)) {
            // 第一行：标题 + 开关
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).background(cs.primary, RoundedCornerShape(3.dp)))
                Spacer(Modifier.width(9.dp))
                Text(name, fontSize = PType.Title, fontWeight = FontWeight.Medium,
                    color = cs.onSurface, modifier = Modifier.weight(1f))
                Box(Modifier.width(46.dp).height(26.dp).background(cs.primary, RoundedCornerShape(13.dp)),
                    contentAlignment = Alignment.CenterEnd) {
                    Box(Modifier.size(20.dp).offset(x = (-2).dp)
                        .background(Color.White, RoundedCornerShape(10.dp)))
                }
            }
            Spacer(Modifier.height(3.dp))
            // 第二行：时间（第一焦点，加大加粗）+ 规则小字
            Row(verticalAlignment = Alignment.Bottom) {
                Text(time, fontSize = PType.Hero, fontWeight = FontWeight.Bold,
                    color = PColor.ruby(dark),
                    style = MaterialTheme.typography.displaySmall.copy(fontFeatureSettings = PType.Tnum))
                Spacer(Modifier.width(8.dp))
                Text(rule, fontSize = PType.Caption, color = cs.onSurfaceVariant,
                    modifier = Modifier.padding(bottom = 6.dp))
            }
            Spacer(Modifier.height(2.dp))
            // 第三行：倒计时（左）+ 编辑/删除（右）合并，消除空白行
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("距下次触发 · $due", fontSize = PType.Micro, color = cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Text("编辑", fontSize = PType.Caption, color = cs.onSurfaceVariant,
                    modifier = Modifier.background(cs.surfaceVariant, RoundedCornerShape(8.dp))
                        .padding(horizontal = 10.dp, vertical = 5.dp))
                Spacer(Modifier.width(8.dp))
                Text("删除", fontSize = PType.Caption, color = PColor.ruby(dark),
                    modifier = Modifier.background(cs.surfaceVariant, RoundedCornerShape(8.dp))
                        .padding(horizontal = 10.dp, vertical = 5.dp))
            }
        }
    }
}

@Composable
private fun SectionLabel(text: String, cs: androidx.compose.material3.ColorScheme) {
    Text(text, fontSize = PType.Caption, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant,
        modifier = Modifier.padding(bottom = 10.dp))
}

@Composable
private fun ProposalHome(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize().background(cs.background)) {
        Column(Modifier.fillMaxSize().padding(horizontal = PShape.PagePad)) {
            Spacer(Modifier.height(18.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Image(painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),
                    contentDescription = "衡序", modifier = Modifier.height(50.dp))
                Spacer(Modifier.weight(1f))
                Text("检查更新 ›", fontSize = PType.Body, fontWeight = FontWeight.Medium, color = cs.secondary)
            }
            Spacer(Modifier.height(14.dp))
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("● 数据截至 12-13 16:48", fontSize = PType.Micro, color = cs.onSurfaceVariant,
                    modifier = Modifier.weight(1f))
                Text("↻ 刷新", fontSize = PType.Caption, fontWeight = FontWeight.Medium, color = cs.secondary)
            }
            Spacer(Modifier.height(14.dp))
            Row(Modifier.fillMaxWidth().background(cs.primaryContainer, RoundedCornerShape(PShape.Card))
                    .padding(vertical = 14.dp)) {
                StatCell("本地提醒", "3", cs, Modifier.weight(1f))
                StatCell("云端任务", "5", cs, Modifier.weight(1f))
            }
            Spacer(Modifier.height(16.dp))
            EntryRow(0, "数据看板", "天气 · ETF · 执行记录", cs, dark)
            Spacer(Modifier.height(PShape.Gap))
            EntryRow(1, "财务统计", "净资产 · 账户明细", cs, dark)
            Spacer(Modifier.height(PShape.Gap))
            EntryRow(2, "黄金行情", "现货黄金 · K线走势", cs, dark)
            Spacer(Modifier.height(22.dp))
            SectionLabel("事项提醒 · 本机到点提醒", cs)
            Text("● 今天", fontSize = PType.Micro, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(PShape.Gap))
            ProposalTaskCard("起床了", "07:00", "每天", "今天", cs, dark)
            Spacer(Modifier.height(PShape.Gap))
            ProposalTaskCard("不看电子屏", "22:00", "每天", "今天", cs, dark)
        }
    }
}

// ============ A235 卡片特写：放大展示分级与紧凑高度（现状高度对比见回复）============
@Composable
private fun ProposalCardFocus(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background).padding(16.dp)) {
        Spacer(Modifier.height(6.dp))
        Text("事项提醒卡片 · 重做版", fontSize = PType.Headline, fontWeight = FontWeight.Bold, color = cs.onSurface)
        Spacer(Modifier.height(4.dp))
        Text("时间=第一焦点（32sp/700）· 标题降级（16sp/500）· 空白行剔除",
            fontSize = PType.Caption, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(18.dp))
        ProposalTaskCard("起床了", "07:00", "每天", "今天", cs, dark)
        Spacer(Modifier.height(12.dp))
        ProposalTaskCard("洗漱睡觉", "22:30", "工作日", "明天", cs, dark)
        Spacer(Modifier.height(12.dp))
        ProposalTaskCard("不看电子屏", "22:00", "每天", "今天", cs, dark)
        Spacer(Modifier.height(24.dp))
        // 分级标注示范
        Text("文字分级示意", fontSize = PType.Caption, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.Bottom) {
            Text("07:00", fontSize = PType.Hero, fontWeight = FontWeight.Bold, color = PColor.ruby(dark),
                style = MaterialTheme.typography.displaySmall.copy(fontFeatureSettings = PType.Tnum))
            Spacer(Modifier.width(10.dp))
            Text("起床了", fontSize = PType.Title, fontWeight = FontWeight.Medium, color = cs.onSurface,
                modifier = Modifier.padding(bottom = 6.dp))
        }
        Spacer(Modifier.height(6.dp))
        Text("每天 · 距下次触发 · 今天 · 编辑 · 删除（11~12sp 辅助层）",
            fontSize = PType.Caption, color = cs.onSurfaceVariant)
    }
}

// ============ A235 结果页 / 报告导航（Tab 从青绿统一为冷银灰）============
@Composable
private fun ProposalResults(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background)) {
        Spacer(Modifier.height(18.dp))
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("‹ 返回", fontSize = PType.Body, color = cs.onSurfaceVariant)
        }
        Spacer(Modifier.height(16.dp))
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
            Column {
                Text("天气日报", fontSize = PType.Body, fontWeight = FontWeight.Bold, color = cs.onSurface)
                Spacer(Modifier.height(6.dp))
                Box(Modifier.width(40.dp).height(2.dp).background(cs.primary))
            }
            Spacer(Modifier.width(22.dp))
            Text("ETF 看板", fontSize = PType.Body, color = cs.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 8.dp))
            Spacer(Modifier.width(22.dp))
            Text("机票监控", fontSize = PType.Body, color = cs.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 8.dp))
            Spacer(Modifier.width(22.dp))
            Text("云端任务", fontSize = PType.Body, color = cs.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 8.dp))
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(cs.outlineVariant))
        Spacer(Modifier.height(28.dp))
        Column(Modifier.fillMaxWidth().padding(horizontal = 18.dp)) {
            Text("天气日报", fontSize = PType.Headline, fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.height(6.dp))
            Text("报告生成于 12-13 08:30", fontSize = PType.Caption, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(20.dp))
            Row(Modifier.fillMaxWidth().background(cs.primaryContainer, RoundedCornerShape(PShape.Card))
                    .padding(16.dp)) {
                StatCell("今日温度", "18°", cs, Modifier.weight(1f))
                StatCell("空气质量", "良", cs, Modifier.weight(1f))
            }
            Spacer(Modifier.height(20.dp))
            Card(Modifier.fillMaxWidth().border(PShape.Border, PColor.border(dark), RoundedCornerShape(PShape.Card)),
                colors = CardDefaults.cardColors(containerColor = cs.surface.copy(alpha = PColor.surface(dark))),
                shape = RoundedCornerShape(PShape.Card)) {
                Column(Modifier.padding(16.dp)) {
                    Text("未来 7 天", fontSize = PType.Title, fontWeight = FontWeight.Medium, color = cs.onSurface)
                    Spacer(Modifier.height(12.dp))
                    Text("周一  晴  12° / 20°", fontSize = PType.Body, color = cs.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    Text("周二  多云  14° / 22°", fontSize = PType.Body, color = cs.onSurfaceVariant)
                }
            }
        }
    }
}

// ============ A235 通用页面标题栏 ============
@Composable
private fun PageHeader(title: String, cs: androidx.compose.material3.ColorScheme) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 18.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(title, fontSize = PType.Headline, fontWeight = FontWeight.Bold, color = cs.onSurface)
        Spacer(Modifier.weight(1f))
        Text("取消", fontSize = PType.Body, color = cs.onSurfaceVariant)
    }
}

@Composable
private fun FieldLabel(text: String, cs: androidx.compose.material3.ColorScheme) {
    Text(text, fontSize = PType.Caption, fontWeight = FontWeight.Medium, color = cs.onSurfaceVariant)
    Spacer(Modifier.height(6.dp))
}

// ============ A235 本地任务编辑页 =====
@Composable
private fun ProposalLocalEdit(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background)) {
        PageHeader("新建提醒", cs)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            FieldLabel("任务名称", cs)
            OutlinedTextField(value = "起床了", onValueChange = {}, singleLine = true,
                modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(18.dp))
            FieldLabel("提醒时间", cs)
            // 滚轮示意：选中行居中高对比
            Column(Modifier.fillMaxWidth().height(150.dp).background(cs.surfaceVariant,
                RoundedCornerShape(PShape.Row)), horizontalAlignment = Alignment.CenterHorizontally) {
                Spacer(Modifier.height(20.dp))
                Text("06", fontSize = PType.Title, color = cs.onSurfaceVariant)
                Text("07 : 00", fontSize = PType.Hero, fontWeight = FontWeight.Bold, color = PColor.ruby(dark))
                Text("08", fontSize = PType.Title, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(18.dp))
            FieldLabel("重复规则", cs)
            Row {
                listOf("每天", "工作日", "周末", "自定义").forEachIndexed { i, s ->
                    Text(s, fontSize = PType.Caption,
                        color = if (i == 0) cs.onPrimary else cs.onSurfaceVariant,
                        modifier = Modifier.background(if (i == 0) cs.primary else cs.surfaceVariant,
                            RoundedCornerShape(16.dp)).padding(horizontal = 14.dp, vertical = 7.dp))
                    Spacer(Modifier.width(8.dp))
                }
            }
            Spacer(Modifier.height(18.dp))
            FieldLabel("分类", cs)
            Row {
                listOf("居住", "健康", "人情", "其他").forEachIndexed { i, s ->
                    Text(s, fontSize = PType.Caption,
                        color = if (i == 1) cs.onPrimary else cs.onSurfaceVariant,
                        modifier = Modifier.background(if (i == 1) cs.primary else cs.surfaceVariant,
                            RoundedCornerShape(16.dp)).padding(horizontal = 14.dp, vertical = 7.dp))
                    Spacer(Modifier.width(8.dp))
                }
            }
            Spacer(Modifier.height(28.dp))
            Text("保存", fontSize = PType.Body, fontWeight = FontWeight.Bold,
                color = if (dark) Color(0xFF171D21) else Color.White,
                modifier = Modifier.fillMaxWidth().background(cs.primary, RoundedCornerShape(12.dp))
                    .padding(vertical = 14.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
    }
}

// ============ A235 云端任务编辑页 =====
@Composable
private fun ProposalCloudEdit(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background)) {
        PageHeader("新增云端任务", cs)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            FieldLabel("任务类型", cs)
            Row {
                listOf("天气日报", "ETF 看板", "机票监控").forEachIndexed { i, s ->
                    Text(s, fontSize = PType.Caption,
                        color = if (i == 0) cs.onPrimary else cs.onSurfaceVariant,
                        modifier = Modifier.background(if (i == 0) cs.primary else cs.surfaceVariant,
                            RoundedCornerShape(16.dp)).padding(horizontal = 12.dp, vertical = 7.dp))
                    Spacer(Modifier.width(8.dp))
                }
            }
            Spacer(Modifier.height(18.dp))
            FieldLabel("任务名称", cs)
            OutlinedTextField(value = "机票比价", onValueChange = {}, singleLine = true,
                modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(18.dp))
            FieldLabel("执行时间（每天）", cs)
            Column(Modifier.fillMaxWidth().height(150.dp).background(cs.surfaceVariant,
                RoundedCornerShape(PShape.Row)), horizontalAlignment = Alignment.CenterHorizontally) {
                Spacer(Modifier.height(20.dp))
                Text("15", fontSize = PType.Title, color = cs.onSurfaceVariant)
                Text("16 : 00", fontSize = PType.Hero, fontWeight = FontWeight.Bold, color = PColor.ruby(dark))
                Text("17", fontSize = PType.Title, color = cs.onSurfaceVariant)
            }
            Spacer(Modifier.height(18.dp))
            FieldLabel("通知标题", cs)
            OutlinedTextField(value = "机票比价结果", onValueChange = {}, singleLine = true,
                modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(28.dp))
            Text("保存", fontSize = PType.Body, fontWeight = FontWeight.Bold,
                color = if (dark) Color(0xFF171D21) else Color.White,
                modifier = Modifier.fillMaxWidth().background(cs.primary, RoundedCornerShape(12.dp))
                    .padding(vertical = 14.dp), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
    }
}

// ============ A235 财务页骨架 =====
@Composable
private fun ProposalFinance(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background)) {
        Spacer(Modifier.height(18.dp))
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("‹ 返回", fontSize = PType.Body, color = cs.onSurfaceVariant)
            Spacer(Modifier.weight(1f))
            Text("财务统计", fontSize = PType.Title, fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.weight(1f))
            Text("   ", fontSize = PType.Body)
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp)) {
            Text("净资产", fontSize = PType.Caption, color = cs.onSurfaceVariant)
            Text("¥ 136,780.00", fontSize = PType.Hero, fontWeight = FontWeight.Bold, color = cs.onSurface,
                style = MaterialTheme.typography.displaySmall.copy(fontFeatureSettings = PType.Tnum))
            Spacer(Modifier.height(18.dp))
            Row(Modifier.fillMaxWidth().background(cs.primaryContainer, RoundedCornerShape(PShape.Card))
                    .padding(16.dp)) {
                StatCell("本月收入", "¥8,200", cs, Modifier.weight(1f))
                StatCell("本月支出", "¥3,450", cs, Modifier.weight(1f))
            }
            Spacer(Modifier.height(20.dp))
            SectionLabel("账户明细", cs)
            Card(Modifier.fillMaxWidth().border(PShape.Border, PColor.border(dark), RoundedCornerShape(PShape.Card)),
                colors = CardDefaults.cardColors(containerColor = cs.surface.copy(alpha = PColor.surface(dark))),
                shape = RoundedCornerShape(PShape.Card)) {
                Column(Modifier.padding(16.dp)) {
                    Text("工资入账", fontSize = PType.Body, color = cs.onSurface)
                    Text("12-10  ¥9,350.00", fontSize = PType.Caption, color = cs.onSurfaceVariant)
                }
            }
        }
    }
}

// ============ A235 黄金页骨架 =====
@Composable
private fun ProposalGold(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background)) {
        Spacer(Modifier.height(18.dp))
        Row(Modifier.fillMaxWidth().padding(horizontal = 18.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("‹ 返回", fontSize = PType.Body, color = cs.onSurfaceVariant)
            Spacer(Modifier.weight(1f))
            Text("黄金行情", fontSize = PType.Title, fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.weight(1f))
            Text("   ", fontSize = PType.Body)
        }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(18.dp)) {
            Text("现货黄金 XAU/USD", fontSize = PType.Caption, color = cs.onSurfaceVariant)
            Text("¥ 612.38 /g", fontSize = PType.Hero, fontWeight = FontWeight.Bold, color = PColor.ruby(dark),
                style = MaterialTheme.typography.displaySmall.copy(fontFeatureSettings = PType.Tnum))
            Text("+1.24%  今日", fontSize = PType.Caption, color = PColor.ruby(dark))
            Spacer(Modifier.height(18.dp))
            Card(Modifier.fillMaxWidth().height(240.dp).border(PShape.Border, PColor.border(dark),
                RoundedCornerShape(PShape.Card)),
                colors = CardDefaults.cardColors(containerColor = cs.surface.copy(alpha = PColor.surface(dark))),
                shape = RoundedCornerShape(PShape.Card)) {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    LineIcon(2, PColor.ruby(dark), Modifier.size(120.dp))
                }
            }
            Spacer(Modifier.height(16.dp))
            Row {
                listOf("1H", "4H", "1D", "1W").forEachIndexed { i, s ->
                    Text(s, fontSize = PType.Caption,
                        color = if (i == 2) cs.onPrimary else cs.onSurfaceVariant,
                        modifier = Modifier.background(if (i == 2) cs.primary else cs.surfaceVariant,
                            RoundedCornerShape(8.dp)).padding(horizontal = 14.dp, vertical = 6.dp))
                    Spacer(Modifier.width(8.dp))
                }
            }
        }
    }
}

// ============ A236：基于真机样式的紧凑任务卡（字号/按钮尺寸不变，仅重排布局）============
// 用户拍板口径（2026-12-13）：
//  - 只保留图1 入口卡（本文件的 EntryRow），任务卡回到「真机当前样式」= 21sp/Black 标题 +
//    28sp/500 红宝石时间 + 13sp 规则/倒计时 + 真实 CardEditDeleteActions 按钮 + 48x26 开关；
//  - 图3 两处红框空白（时间行右侧 / 按钮左侧）由「删掉按钮独占底行、并入文字右侧」消除；
//  - 三行文字行距均匀（TaskRowGap），卡片四周内边距均匀（CardPad），总高度下降。
private object CompactCardTokens {
    val CardPad = 12.dp          // 卡片四周统一内边距（原 10dp 上下）
    val TextGap = 8.dp           // 三行文字统一行距（原 4/4/0）
    val LeftToButton = 12.dp     // 文字列与按钮列间距
    // 用户要求：编辑/删除按钮相对卡片下边缘的间隙还原真机当前值。
    // 生产 LocalTaskCard 用 lift20+offset12，按钮绘制下缘离卡片底 ≈ 2~4dp。
    // 本紧凑版按钮改与文字列底对齐后，再用 offset 下移 8dp → 底间隙 = 12-8 = 4dp。
    val ButtonBottomOffset = 10.dp
}

@Composable
private fun RealStyleCompactCard(name: String, time: String, rule: String, due: String,
                                 cs: androidx.compose.material3.ColorScheme, dark: Boolean) {
    val t = CompactCardTokens
    Card(
        Modifier.fillMaxWidth().border(
            HomeCardTokens.CardBorderWidth,
            if (dark) HomeCardTokens.CardBorderDark else HomeCardTokens.CardBorderLight,
            RoundedCornerShape(HomeCardTokens.StatCardRadius)),
        colors = CardDefaults.cardColors(containerColor = cs.surface.copy(
            alpha = if (dark) HomeCardTokens.CardSurfaceAlpha else HomeCardTokens.CardSurfaceAlphaLight)),
        shape = RoundedCornerShape(HomeCardTokens.StatCardRadius)
    ) {
        Column(Modifier.padding(t.CardPad)) {
            // 第 1 行：圆点 + 标题（21sp/Black 不变）+ 开关（48x26 不变）
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(6.dp).clip(RoundedCornerShape(3.dp))
                    .background(cs.primary))
                Spacer(Modifier.width(8.dp))
                Text(name, fontSize = 21.sp, fontWeight = FontWeight.Black,
                    color = cs.onSurface, modifier = Modifier.weight(1f))
                Box(Modifier.width(48.dp).height(26.dp).clip(RoundedCornerShape(13.dp))
                    .background(cs.primary), contentAlignment = Alignment.CenterEnd) {
                    Box(Modifier.size(22.dp).offset(x = (-2).dp)
                        .clip(RoundedCornerShape(11.dp)).background(Color.White))
                }
            }
            Spacer(Modifier.height(t.TextGap))
            // 第 2/3 行：时间+规则、倒计时在左；按钮在右并与文字底端对齐
            Row(verticalAlignment = Alignment.Bottom) {
                Column(Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(time, fontSize = 28.sp, fontWeight = FontWeight(500),
                            color = if (dark) Color(0xFFC05664) else Color(0xFFD27B87))
                        Spacer(Modifier.width(10.dp))
                        Text(rule, fontSize = 13.sp, color = cs.onSurfaceVariant)
                    }
                    Spacer(Modifier.height(t.TextGap))
                    // 第 3 行：距下次触发（13sp，与行距一致）
                    Text("距下次触发 · $due", fontSize = 13.sp, color = cs.secondary)
                }
                Spacer(Modifier.width(t.LeftToButton))
                // 真实生产按钮组件：76dp 宽 / 36dp 可见高 / 13sp 文字全部不动。
                // 用 offset 下移 8dp 使按钮下缘贴近卡片底部（间隙 4dp），还原真机观感。
                Box(Modifier.offset(y = t.ButtonBottomOffset)) {
                    CardEditDeleteActions(onEdit = {}, onDelete = {})
                }
            }
        }
    }
}

@Composable
private fun ProposalCompactCardReview(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().background(cs.background).padding(16.dp)) {
        Text("紧凑任务卡 · 真机样式基准", fontSize = PType.Headline,
            fontWeight = FontWeight.Bold, color = cs.onSurface)
        Spacer(Modifier.height(4.dp))
        Text("字号/按钮尺寸不变 · 三行文字等距 · 四周内边距均匀 · 删除按钮独占行空白",
            fontSize = PType.Caption, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(16.dp))
        RealStyleCompactCard("起床了", "07:00", "每天", "今天", cs, dark)
        Spacer(Modifier.height(12.dp))
        RealStyleCompactCard("洗漱睡觉", "22:30", "工作日", "明天", cs, dark)
        Spacer(Modifier.height(12.dp))
        RealStyleCompactCard("还房贷", "09:00", "每月5号", "还有8天", cs, dark)
    }
}

// ============ 首页组合：图1 入口卡（保留） + A236 紧凑任务卡 ============
@Composable
private fun ProposalHomeCompact(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize().background(cs.background)) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp)) {
        Spacer(Modifier.height(18.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Image(painter = androidx.compose.ui.res.painterResource(com.example.butler.R.drawable.hengxu_logo),
                contentDescription = "衡序", modifier = Modifier.height(50.dp))
            Spacer(Modifier.weight(1f))
            Text("检查更新 ›", fontSize = PType.Body, fontWeight = FontWeight.Medium, color = cs.secondary)
        }
        Spacer(Modifier.height(14.dp))
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("● 数据截至 12-13 16:48", fontSize = PType.Micro, color = cs.onSurfaceVariant,
                modifier = Modifier.weight(1f))
            Text("↻ 刷新", fontSize = PType.Caption, fontWeight = FontWeight.Medium, color = cs.secondary)
        }
        Spacer(Modifier.height(14.dp))
        Row(Modifier.fillMaxWidth().background(cs.primaryContainer, RoundedCornerShape(PShape.Card))
            .padding(vertical = 14.dp)) {
            StatCell("本地提醒", "3", cs, Modifier.weight(1f))
            StatCell("云端任务", "5", cs, Modifier.weight(1f))
        }
        Spacer(Modifier.height(16.dp))
        EntryRow(0, "数据看板", "天气 · ETF · 执行记录", cs, dark)
        Spacer(Modifier.height(PShape.Gap))
        EntryRow(1, "财务统计", "净资产 · 账户明细", cs, dark)
        Spacer(Modifier.height(PShape.Gap))
        EntryRow(2, "黄金行情", "现货黄金 · K线走势", cs, dark)
        Spacer(Modifier.height(22.dp))
        SectionLabel("事项提醒 · 本机到点提醒", cs)
        Text("● 今天", fontSize = PType.Micro, color = cs.onSurfaceVariant)
        Spacer(Modifier.height(PShape.Gap))
        RealStyleCompactCard("起床了", "07:00", "每天", "今天", cs, dark)
        Spacer(Modifier.height(PShape.Gap))
        RealStyleCompactCard("不看电子屏", "22:00", "每天", "今天", cs, dark)
        Spacer(Modifier.height(24.dp))
        }
    }
}

// ============ 入口卡特写（图1 保留部分，深/浅两版）============
@Composable
private fun ProposalEntryRowsFocus(dark: Boolean) {
    val cs = MaterialTheme.colorScheme
    Box(Modifier.fillMaxSize().background(cs.background)) {
        ThemeDecor(dark = dark, ink = cs.onSurface)
        Column(Modifier.fillMaxSize().padding(16.dp)) {
            Text("入口卡（保留）· 深/浅", fontSize = PType.Headline,
                fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.height(4.dp))
            Text("图标 + 主标题 + 副标题 + 箭头 + 半透明透虚影（A239 修复）",
                fontSize = PType.Caption, color = cs.onSurfaceVariant)
            Spacer(Modifier.height(18.dp))
            EntryRow(0, "数据看板", "天气 · ETF · 执行记录", cs, dark)
            Spacer(Modifier.height(PShape.Gap))
            EntryRow(1, "财务统计", "净资产 · 账户明细", cs, dark)
            Spacer(Modifier.height(PShape.Gap))
            EntryRow(2, "黄金行情", "现货黄金 · K线走势", cs, dark)
        }
    }
}
