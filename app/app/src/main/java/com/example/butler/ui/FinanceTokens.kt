package com.example.butler.ui

import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.R

// P1 财务统计设计令牌：必须与 docs/design/P1财务统计_预览稿.html 的 :root CSS 变量逐字一致。
// 守卫 test_p1_finance_ui_guard.py 自动提取两边做比对，改一处不改另一处即红。
object FinanceTokens {
    val Bg = Color(0xFF101215)
    val Card = Color(0xFF181C1F)
    val Item = Color(0xFF15181B)
    val Line = Color(0xFF333B41)
    val Txt = Color(0xFFE4E8EA)
    val Sub = Color(0xFF969FA5)
    val Acc = Color(0xFFCFD5D9)
    val Up = Color(0xFFE5484D)
    val Down = Color(0xFF30A46C)
    val Warn = Color(0xFFE5A93B)
    val WarnBg = Color(0xFF2A2418)

    // 与预览稿 @font-face 共用同一份字体子集文件（OFL 授权的 Noto Sans CJK SC），
    // 不再依赖系统是否安装 PingFang/微软雅黑——真机与预览逐字形一致。
    val Font = FontFamily(
        Font(R.font.finance_sans_regular, FontWeight.Normal),
        Font(R.font.finance_sans_medium, FontWeight.Medium),
        Font(R.font.finance_sans_bold, FontWeight.Bold)
    )

    // 预览稿设计基准：手机框固定 340px 宽。真机屏宽普遍 360~412dp，
    // 若直接照搬 px→sp 数值，字号占画幅比例会偏小（用户 12-08 截图反馈根因）。
    // 统一按屏宽等比缩放，保证真机观感与已确认预览稿一致；clamp 防平板/小屏失真。
    const val DESIGN_FRAME_DP = 340
    fun scaled(base: TextUnit, screenWidthDp: Int): TextUnit {
        val ratio = (screenWidthDp.toFloat() / DESIGN_FRAME_DP).coerceIn(0.9f, 1.35f)
        return (base.value * ratio).sp
    }

    val TitleSp = 16.sp
    // A129（2026-12-08）：用户反馈折叠箭头太小——10sp→19sp，调用处再补 Bold。
    val ArrowSp = 19.sp
    val BigSp = 30.sp
    val SmallSp = 12.sp
    val RowSp = 12.sp
    val RowValueSp = 15.sp
    val AsofSp = 11.sp
    val SummarySp = 12.sp
    val SummaryValueSp = 14.sp
    val ItemSp = 13.sp
    val BtnSp = 12.sp

    // A134 字体层级（用户 2026-12-08 拍板）：目标区 > 表头 > 数字热键 > 功能按钮。
    // 字重是层级主手段；字号只做辅助。APP 与预览稿共用本令牌，禁止散落裸数值。
    val EditorAmountSp = BigSp              // 30sp / 700 目标输入区（最粗最醒目）
    val EditorTitleSp = 16.sp               // 16sp / 700 弹层表头（次粗）
    val EditorKeySp = 20.sp                 // 20sp / 400 数字热键（次轻但好点）
    val EditorFnSp = 14.sp                  // 14sp / 500 改名/删除功能键（最轻）
    val EditorSignSp = 17.sp                // A138：+/− 单独 17sp（14 太细、20 太粗的中点）
    val EditorConfirmSp = 17.sp             // A145：17sp / 500 确定（对齐权威预览，原 15sp 显细）
    val EditorKeyWeight = FontWeight.Normal   // 数字键 20sp/400 保持视觉参照
    val EditorFnWeight = FontWeight.Medium    // A137：功能键 14sp/500
    val EditorSignWeight = FontWeight.Medium  // A138：+/− 单线符号需 500 补偿才不显细
    val EditorConfirmWeight = FontWeight.Medium // A137：确定 15sp/500，同上

    // A135（2026-12-08）：金额弹层向「目标态预览」逐像素对齐。四条硬约束：
    // ① 弹层内所有字号用绝对值（不走 fs 屏宽缩放，那是实机偏大的根因）；
    // ② 底色/数字键色/描边改用专用令牌，不再借全局 Card/Item；
    // ③ 数字键补 1px 描边环（v60 无描边）；④ 左右内边距 16→14dp 对齐预览。
    val EditorSheetBg = Color(0xFF14171A)
    val EditorSheetRadius = 14.dp
    val EditorInputRadius = 9.dp
    val EditorKeyBg = Color(0xFF20262A)
    val EditorKeyBorder = Color(0xFF394147)
    val EditorDeleteFg = Color(0xFFE5484D) // 删除此账户字色：红（设计源 deleteFg），勿用 t.Down 绿
    val EditorConfirmBorder = Color(0xFFCFD5D9) // A145：确定键描边，对齐权威预览（原实机无描边）
    val EditorPadH = 14.dp

    // A134 弹层显示逻辑（用户 2026-12-08 拍板）：贴底、高度锁定、不竖起来遮全屏。
    // 高度内容自适应但硬上限屏高 58%（v60 真机实测占比）；增大字号靠缩竖向 padding 抵消，
    // 保证四行键帽/功能行/确定行的行高与 v60 逐行一致，整层高度不因本轮字体改动而变。
    const val EDITOR_SHEET_MAX_H_FRACTION = 0.58f
    val EditorSheetAlign: Alignment = Alignment.BottomCenter
    val EditorKeyPadV = 2.dp     // 20sp 行高 ~30.8dp + 2*2 = 34.8dp，等同 v60 12sp+8*2
    val EditorFnPadV = 6.dp      // 14sp 行高 ~21.5dp + 2*6 = 33.5dp
    val EditorConfirmPadV = 5.dp // 15sp 行高 ~23dp + 2*5 = 33dp
    // A139：字体 ascent 1160/descent 288 不对称，Compose Alignment.Center 按行高盒居中，
    // 字形视觉中心比盒中心低 ~0.06em，功能键字号小+padding大时暴露为下沉。文字上移 2dp 校正。
    val EditorFnTextOffsetY = 2.dp
    // A147：金额框固定36dp，30sp Bold 行高盒>36dp，CenterVertically 按行高盒居中致字形下沉（v67 实机实测5.6dp）；上移6dp 对齐预览 flex 字形居中。compose-only，预览不套。
    val EditorAmountTextOffsetY = 6.dp
    // A148/A149：光标高度跟随行高盒（30sp Bold≈44dp）>框高36dp，且上移6dp后顶端更突出；用垂直渐变把光标上下透明段裁进框内。compose-only，预览无真实光标不套。
    // A159（2026-12-09 用户反馈）：光标必须相对输入框上下边缘居中。
    //   实测 0.25/1.00 上 2px、下 5px（偏上）→ 顶 0.30 / 底 1.00：
    //   行高盒44dp、顶端框坐标 -10dp → 可见段框内 3.2..34dp；预览量像素上 4px / 下 4px，上下相等。
    //   可见段约 30px，仍覆盖 30sp 数字字形高；框高36/上移6dp不动。
    val EditorCursorTopTransparent = 0.36f
    val EditorCursorBottomTransparent = 0.95f
    // A142/A144 拍板：方案A确定键竖跨键盘右侧，数字键3列；B档输入框36px、数字键44dp、确定键194dp（4行44+3gap6）、功能键40dp。
    val EditorKeyHeight = 44.dp
    val EditorLongPressClearMs = 1000L // A141：长按退格清空金额阈值（纯行为令牌，无视觉变化）
    val EditorFnHeight = 40.dp
    val EditorConfirmWidth = 90.dp
    val EditorConfirmHeight = 194.dp
    val EditorInputHeight = 36.dp
    val EditorInputPadV = 0.dp
    val AsOfInputWidth = 104.dp // A145：数据截至日期框固定宽，文字居中（对齐权威预览）

    val CardRadius = 10.dp
    val InputRadius = 7.dp
    val BtnRadius = 9.dp
    val Border = 1.dp

    // A145：取消千分位逗号——权威预览与实机同口径，所有金额一律无分隔符。
    fun money(v: Double): String = String.format("%.2f", v)

    // ---- A282：浅色模式配色（C 冷银浅色，与 MainTheme.LightColors / ReportTheme 一致） ----
    // 深色常量（上方 val Bg/Card/...）逐字保留——守卫 test_p1_finance_ui_guard 锁定其与预览稿一致。
    private val LightBg = Color(0xFFF2F4F5)
    private val LightCard = Color(0xFFFFFFFF)
    private val LightItem = Color(0xFFF7F9FA)
    private val LightLine = Color(0xFFD5DBDE)
    private val LightTxt = Color(0xFF171D21)
    private val LightSub = Color(0xFF616A70)
    private val LightAcc = Color(0xFF2E363B)
    private val LightUp = Color(0xFFC0392B)      // 红涨（浅底加深保对比）
    private val LightDown = Color(0xFF1E8E6B)    // 绿跌
    private val LightWarn = Color(0xFF8A6D1F)
    private val LightWarnBg = Color(0xFFFBF3DD)
    private val LightEditorSheetBg = Color(0xFFEDF1F3)
    private val LightEditorKeyBg = Color(0xFFFFFFFF)
    private val LightEditorKeyBorder = Color(0xFFC7D0D5)
    private val LightEditorConfirmBorder = Color(0xFF2E363B)

    /**
     * A282：按 APP 主题返回财务页令牌。成员名与 FinanceTokens object 完全一致，
     * 各 composable 只需把 `val t = FinanceTokens` 换成 `val t = FinanceTokens.palette(dark)`，
     * 其余引用零改动；深色取值逐字等于原常量，深色模式观感零回归。
     */
    fun palette(dark: Boolean) = FinancePalette(dark)
}

class FinancePalette(val dark: Boolean) {
    val EDITOR_SHEET_MAX_H_FRACTION: Float get() = FinanceTokens.EDITOR_SHEET_MAX_H_FRACTION
    val DESIGN_FRAME_DP: Int get() = FinanceTokens.DESIGN_FRAME_DP
    val Bg get() = if (dark) FinanceTokens.Bg else Color(0xFFF2F4F5)
    val Card get() = if (dark) FinanceTokens.Card else Color(0xFFFFFFFF)
    val Item get() = if (dark) FinanceTokens.Item else Color(0xFFF7F9FA)
    val Line get() = if (dark) FinanceTokens.Line else Color(0xFFD5DBDE)
    val Txt get() = if (dark) FinanceTokens.Txt else Color(0xFF171D21)
    val Sub get() = if (dark) FinanceTokens.Sub else Color(0xFF616A70)
    val Acc get() = if (dark) FinanceTokens.Acc else Color(0xFF2E363B)
    val Up get() = if (dark) FinanceTokens.Up else Color(0xFFC0392B)
    val Down get() = if (dark) FinanceTokens.Down else Color(0xFF1E8E6B)
    val Warn get() = if (dark) FinanceTokens.Warn else Color(0xFF8A6D1F)
    val WarnBg get() = if (dark) FinanceTokens.WarnBg else Color(0xFFFBF3DD)

    val EditorSheetBg get() = if (dark) FinanceTokens.EditorSheetBg else Color(0xFFEDF1F3)
    val EditorKeyBg get() = if (dark) FinanceTokens.EditorKeyBg else Color(0xFFFFFFFF)
    val EditorKeyBorder get() = if (dark) FinanceTokens.EditorKeyBorder else Color(0xFFC7D0D5)
    val EditorConfirmBorder get() = if (dark) FinanceTokens.EditorConfirmBorder else Color(0xFF2E363B)
    val EditorDeleteFg get() = FinanceTokens.EditorDeleteFg  // 删除红语义色两主题一致

    // A282 同类审计补漏：按钮/分组的深色底原本硬编码在 ScreensFinance，浅色模式必须反向。
    val ActionBg get() = if (dark) Color(0xFF243630) else Color(0xFFE6EFEA)
    val NeutralBg get() = if (dark) Color(0xFF233038) else Color(0xFFEDF1F3)
    val SignBg get() = if (dark) Color(0xFF2A3540) else Color(0xFFE4E9ED)
    val DangerBg get() = if (dark) Color(0xFF3A2326) else Color(0xFFFBE9EA)

    // 非颜色令牌：完全沿用 object，保证几何/字体/行为零改变。
    val Font get() = FinanceTokens.Font
    val TitleSp get() = FinanceTokens.TitleSp
    val ArrowSp get() = FinanceTokens.ArrowSp
    val BigSp get() = FinanceTokens.BigSp
    val SmallSp get() = FinanceTokens.SmallSp
    val RowSp get() = FinanceTokens.RowSp
    val RowValueSp get() = FinanceTokens.RowValueSp
    val AsofSp get() = FinanceTokens.AsofSp
    val SummarySp get() = FinanceTokens.SummarySp
    val SummaryValueSp get() = FinanceTokens.SummaryValueSp
    val ItemSp get() = FinanceTokens.ItemSp
    val BtnSp get() = FinanceTokens.BtnSp
    val EditorAmountSp get() = FinanceTokens.EditorAmountSp
    val EditorTitleSp get() = FinanceTokens.EditorTitleSp
    val EditorKeySp get() = FinanceTokens.EditorKeySp
    val EditorFnSp get() = FinanceTokens.EditorFnSp
    val EditorSignSp get() = FinanceTokens.EditorSignSp
    val EditorConfirmSp get() = FinanceTokens.EditorConfirmSp
    val EditorKeyWeight get() = FinanceTokens.EditorKeyWeight
    val EditorFnWeight get() = FinanceTokens.EditorFnWeight
    val EditorSignWeight get() = FinanceTokens.EditorSignWeight
    val EditorConfirmWeight get() = FinanceTokens.EditorConfirmWeight
    val EditorSheetRadius get() = FinanceTokens.EditorSheetRadius
    val EditorInputRadius get() = FinanceTokens.EditorInputRadius
    val EditorPadH get() = FinanceTokens.EditorPadH
    val EditorKeyPadV get() = FinanceTokens.EditorKeyPadV
    val EditorFnPadV get() = FinanceTokens.EditorFnPadV
    val EditorConfirmPadV get() = FinanceTokens.EditorConfirmPadV
    val EditorFnTextOffsetY get() = FinanceTokens.EditorFnTextOffsetY
    val EditorAmountTextOffsetY get() = FinanceTokens.EditorAmountTextOffsetY
    val EditorCursorTopTransparent get() = FinanceTokens.EditorCursorTopTransparent
    val EditorCursorBottomTransparent get() = FinanceTokens.EditorCursorBottomTransparent
    val EditorKeyHeight get() = FinanceTokens.EditorKeyHeight
    val EditorLongPressClearMs get() = FinanceTokens.EditorLongPressClearMs
    val EditorFnHeight get() = FinanceTokens.EditorFnHeight
    val EditorConfirmWidth get() = FinanceTokens.EditorConfirmWidth
    val EditorConfirmHeight get() = FinanceTokens.EditorConfirmHeight
    val EditorInputHeight get() = FinanceTokens.EditorInputHeight
    val EditorInputPadV get() = FinanceTokens.EditorInputPadV
    val AsOfInputWidth get() = FinanceTokens.AsOfInputWidth
    val CardRadius get() = FinanceTokens.CardRadius
    val InputRadius get() = FinanceTokens.InputRadius
    val BtnRadius get() = FinanceTokens.BtnRadius
    val Border get() = FinanceTokens.Border
    val EditorSheetAlign get() = FinanceTokens.EditorSheetAlign
    fun scaled(base: TextUnit, w: Int): TextUnit = FinanceTokens.scaled(base, w)
    fun money(v: Double): String = FinanceTokens.money(v)
}
