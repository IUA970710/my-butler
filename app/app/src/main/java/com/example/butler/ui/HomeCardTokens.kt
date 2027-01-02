package com.example.butler.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * A152 首页卡片设计令牌（单一源）。
 *
 * 背景：编辑/删除按钮的色值/字号/高度原先硬编码在 CardActions.kt，
 * 手绘预览靠抄这些数字，抄错就「预览≠实机」（2026-12-09 已复发多次）。
 * 根治闭环 = 令牌单一源 + 截图测试（HomeCardSnapshotTest）从真实代码渲染
 * 出 PNG 基线 + CI verify 门禁。三处任一漂移即红。
 *
 * 注意：本令牌只负责「视觉数值」，实际样式仍由真实 Compose 组件渲染，
 * 截图测试调用的是 CardEditDeleteActions / LocalTaskCard 本身，不是画假图。
 *
 * A153（2026-12-09）：按用户确认的假预览效果补齐——编辑✓/删除✕图标、
 * 细描边、文字垂直水平居中、工作区统计卡缩短+按钮增高。
 */
object HomeCardTokens {
    // A205（2026-12-11 用户拍板方案 B）：卡片背景半透明，让底层 ThemeDecor 齿轮/时钟虚影
    // 在滚动时透出、始终可见。本主题 surface 与 background 色差本就极小（深 181C1F vs 101215、
    // 浅 FFFFFF vs F2F4F5），故半透明不损文字对比，只把底层虚影的对比按 (1-alpha) 透出。
    // 数值单一源，守卫锁定，避免三处卡片/按钮各写各的漂移。
    const val CardSurfaceAlpha = 0.38f      // 深色普通卡片（提醒卡/任务卡）：半透明让虚影透出
    const val StatCardAlpha = 0.68f         // 统计卡（数字为主，略实以保层次）
    const val PrimaryButtonAlpha = 0.82f    // 数据看板实心按钮（保文字可读，虚影隐约透出）

    // A207/A208（2026-12-11 用户真机反馈）：浅色模式下半透明白卡「白色面积偏小、发灰」，
    // 深色模式下卡片存在感低；但提实到接近不透明白后虚影又透不出来（A208 用户纠正）。
    // 对策=卡片加主题色边线 + 浅色卡片适度提实（保留透虚影空间）+ 浅色虚影对比相应提高：
    // - 深色：卡片保留半透明（虚影透出），加浅灰边线勾轮廓，提升存在感。
    // - 浅色：卡片提到白为主但仍透底层虚影（0.80），加深灰边线让白卡轮廓饱满不发灰。
    const val CardSurfaceAlphaLight = 0.80f   // 浅色卡片：白为主(80%)+透 20% 底层齿轮时钟虚影，配深灰边线显饱满
    val CardBorderDark = Color(0xFF5A646B)    // 深色卡片边线：浅灰，压在深底上可见但不刺眼
    val CardBorderLight = Color(0xFF8C959B)   // 浅色卡片边线：深灰，勾出白卡轮廓
    val CardBorderWidth = 1.dp

    // A183 冷银精密主题：编辑=中性灰、删除=红宝石点缀。
    val EditBg = Color(0xFF272D32)
    val EditFg = Color(0xFFCFD5D9)
    val DelBg = Color(0xFF2F1B21)
    val DelFg = Color(0xFFCE6B79)

    // A317b/DS 统一（2026-12-22 用户拍板）：14sp（Caption 档）/ SemiBold 拉开层级 / 8dp 按钮圆角档。
    const val ActionTextSp = 14
    val ActionMinW = 76.dp
    val ActionWeight = FontWeight.SemiBold
    val ActionVisibleH = 36.dp
    val ActionGap = 12.dp
    val ActionRadius = 8.dp
    val ActionPadH = 10.dp

    // 假预览对齐：✎/✕ 图标 + 描边 + 图标与文字间距。
    const val EditIcon = "✎"
    const val DelIcon = "✕"
    val EditBorder = Color(0xFF394147)
    val DelBorder = Color(0xFF6F3641)
    val ActionBorderW = 1.dp
    val IconTextGap = 6.dp

    // 工作区：统计卡 A（2026-12-10 用户拍板）——数字 24sp / 标签 11sp，
    // 数字在上标签在下，中间 2dp；卡片上下 9/7dp；按钮 64dp、间隙 12dp。
    val StatCardPadV = 9.dp
    val StatCardPadBottom = 7.dp
    const val StatNumSp = 24
    const val StatLabelSp = 12
    val StatCardRadius = 12.dp
    val PrimaryBtnH = 64.dp
    val PrimaryBtnRadius = 12.dp
    val PrimaryBtnGap = 12.dp

    // A173（2026-12-10）：卡片再降高 + 三行文字行距均匀加大。
    // 行距 2/2/2dp（标题/时间/倒计时/备注之间一致）；按钮 48dp 热区与 36dp 可见高不动，
    // 用 layout 只把热区上半 12dp 透明区折进上一行（按钮与文字左右分栏，视觉不重叠），
    // 卡片实测高度在 A172 基础上继续下降。padding 10dp / 字号 / 开关 48×28 全保留。
    // A177（2026-12-10 用户选 A 版出包）：基于认可 A 版，行距 4/4/4，
    // 按钮热区折高 lift 12→16（总高 -4dp），新增按钮上移 offset 8dp（下间隙加大且左右分栏不重叠）。
    val TaskTitleToTimeGap = 4.dp
    val TaskTimeToDueGap = 4.dp
    val TaskDueToNoteGap = 4.dp
    val TaskToActionGap = 0.dp
    // A178（2026-12-10 用户选 B 版）：lift 16→20、offset 8→12，总高更低且按钮下间隙仍 8dp。
    val TaskActionLift = 20.dp
    val TaskActionOffset = 12.dp

    // A238（2026-12-13 用户审核通过并拍板出包）：任务卡紧凑版。
    // 用户口径：字号/按钮尺寸/配色一律不动，仅 ①四周内边距统一 ②三行文字等距
    // ③删掉按钮独占底行、并入文字右侧——消除真机图3 两处红框空白、卡片降高。
    // 像素级复刻审核预览 RealStyleCompactCard，真机==预览（v2 图用户已确认）。
    val CompactCardPad = 16.dp          // DS 统一：12→16dp，4dp 基线留白更舒展
    val CompactTextGap = 8.dp           // 标题→时间→倒计时 三行统一行距
    val CompactLeftToButton = 12.dp     // 文字列与右侧按钮列间距
    val CompactButtonBottomOffset = 10.dp // 按钮下移，使下缘离卡片底约 8px（与改前一致）

    // A238 首页入口卡（图1：用户唯一满意、审核通过）：图标框 + 主标题 + 副标题 + 箭头。
    // 原 A207 三个 64dp 描边大按钮 → 信息化入口行，字号 16/12、图标自绘线性风格。
    val EntryRowH = 64.dp
    val EntryRowPadH = 14.dp
    val EntryRowPadV = 10.dp
    val EntryIconBox = 40.dp
    val EntryIconBoxRadius = 8.dp
    val EntryIconSize = 22.dp
    val EntryIconStroke = 1.6.dp
    val EntryTitleSp = 16
    val EntrySubSp = 14
    val EntryArrowSp = 22
    val EntryTextGap = 16.dp
    val EntryTitleSubGap = 4.dp

    // UI 重构第一批（2027-01-02 用户拍板解除 A205-A208 纯色边线约束）：
    // 结构化玻璃 rim——定向渐变描边替代纯色边线：左上最亮、侧边安静、右下再捕光。
    // 卡片半透明体系（虚影透出）保留不动，只升级描边材质。
    val GlassRimDark = Brush.linearGradient(
        0f to Color(0x8FCFD5D9), 0.25f to Color(0xFF5A646B),
        0.7f to Color(0xFF5A646B), 1f to Color(0xFF87939E)
    )
    val GlassRimLight = Brush.linearGradient(
        0f to Color(0xFFA9B3B9), 0.3f to Color(0xFF8C959B),
        0.8f to Color(0xFF8C959B), 1f to Color(0xFFA2ABB1)
    )
}
