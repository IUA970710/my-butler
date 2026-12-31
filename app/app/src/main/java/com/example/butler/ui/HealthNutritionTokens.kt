package com.example.butler.ui

import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color
import com.example.butler.health.HealthWriteResult

/** P1-B 健康资料库的视觉令牌：健康主动作沿用已审稿的品牌青绿；财务/首页原令牌不动。 */
@Immutable
internal data class HealthNutritionPalette(
    val accent: Color, val onAccent: Color, val accentSoft: Color, val accentText: Color,
    val accentBorder: Color, val cardBorder: Color, val inputBg: Color, val inputBorder: Color,
    val dangerBg: Color, val dangerFg: Color, val dangerBorder: Color,
    val carb: Color, val protein: Color, val fat: Color, val kcal: Color
)

internal object HealthNutritionTokens {
    private val Dark = HealthNutritionPalette(
        accent = Color(0xFF2FB89A), onAccent = Color(0xFF06221B),
        accentSoft = Color(0x292FB89A), accentText = Color(0xFF9BE5D6), accentBorder = Color(0x992FB89A),
        cardBorder = HomeCardTokens.CardBorderDark, inputBg = Color(0xFF15191C), inputBorder = Color(0xFF303D44),
        dangerBg = HomeCardTokens.DelBg, dangerFg = HomeCardTokens.DelFg, dangerBorder = HomeCardTokens.DelBorder,
        carb = Color(0xFFE5A93B), protein = Color(0xFF2FB89A), fat = Color(0xFFAFB7BD), kcal = Color(0xFFE07A6A)
    )
    private val Light = HealthNutritionPalette(
        accent = Color(0xFF0B7F6D), onAccent = Color(0xFFFFFFFF),
        accentSoft = Color(0xFFE2F3EE), accentText = Color(0xFF0B6D5E), accentBorder = Color(0xFF87CDC0),
        cardBorder = HomeCardTokens.CardBorderLight, inputBg = Color(0xFFF8FAFA), inputBorder = Color(0xFFB7C3C6),
        dangerBg = Color(0xFFFCE9EA), dangerFg = Color(0xFFA43D3D), dangerBorder = Color(0xFFE0A9AB),
        carb = Color(0xFF985E00), protein = Color(0xFF0B7F6D), fat = Color(0xFF596970), kcal = Color(0xFFB1493B)
    )

    fun palette(dark: Boolean): HealthNutritionPalette = if (dark) Dark else Light

    /** 写盘结果的唯一展示映射；OK 返回 null。 */
    fun writeMessage(result: HealthWriteResult, noun: String, action: String): String? = when (result) {
        HealthWriteResult.OK -> null
        HealthWriteResult.LIMIT_REACHED -> "${noun}已达上限，请先删除不需要的条目再保存"
        HealthWriteResult.FAILED -> "${action}失败，本机数据未改动，请重试"
    }
}
