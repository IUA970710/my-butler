package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.butler.data.LocalTask
import com.example.butler.data.ReminderSchedule
import java.util.Calendar

// A151 全 APP 卡片操作区统一规格（2026-12-09 用户拍板「版本一·文字按钮达标」）。
// A153 按用户确认的假预览补齐：✓/✕ 图标 + 细描边 + 文字垂直水平居中。
// 做法：Row(48dp 热区) 内两个 Box(36dp 可见高, Center) + border + clickable，
// 图标与文字同 Row 居中；删除保留 error 红警示。
@Composable
internal fun CardEditDeleteActions(
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    editText: String = "编辑",
    deleteText: String = "删除"
) {
    val t = HomeCardTokens
    val haptics = rememberHaptics()
    Row(
        modifier = Modifier.heightIn(min = AppChrome.MIN_HIT_DP.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(t.ActionGap)
    ) {
        // 编辑：✓ + 文字，墨绿底 + 描边，居中。
        Box(
            modifier = Modifier
                .widthIn(min = t.ActionMinW)
                .heightIn(min = t.ActionVisibleH)
                .clip(RoundedCornerShape(t.ActionRadius))
                .background(t.EditBg)
                .border(t.ActionBorderW, t.EditBorder, RoundedCornerShape(t.ActionRadius))
                .pressScale(onClick = { haptics.impact(); onEdit() }),
            contentAlignment = Alignment.Center
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(t.IconTextGap),
                modifier = Modifier.padding(horizontal = t.ActionPadH)
            ) {
                Text(t.EditIcon, color = t.EditFg, fontSize = t.ActionTextSp.sp, fontWeight = t.ActionWeight)
                Text(editText, color = t.EditFg, fontSize = t.ActionTextSp.sp, fontWeight = t.ActionWeight)
            }
        }
        // 删除：✕ + 文字，红棕底 + 描边，居中。
        Box(
            modifier = Modifier
                .widthIn(min = t.ActionMinW)
                .heightIn(min = t.ActionVisibleH)
                .clip(RoundedCornerShape(t.ActionRadius))
                .background(t.DelBg)
                .border(t.ActionBorderW, t.DelBorder, RoundedCornerShape(t.ActionRadius))
                .pressScale(onClick = { haptics.reject(); onDelete() }),
            contentAlignment = Alignment.Center
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(t.IconTextGap),
                modifier = Modifier.padding(horizontal = t.ActionPadH)
            ) {
                Text(t.DelIcon, color = t.DelFg, fontSize = t.ActionTextSp.sp, fontWeight = t.ActionWeight)
                Text(deleteText, color = t.DelFg, fontSize = t.ActionTextSp.sp, fontWeight = t.ActionWeight)
            }
        }
    }
}

/**
 * A151 方案 C：距下次触发还有多少天。当天到期显示「今天」，则显示「还有N天」。
 * 只按「日」精度比较（YEAR + DAY_OF_YEAR），避免时分秒导致的 0 天误差。
 * nextOccurrence 为 null（规则算不出）时返回空串，调用方不渲染该行。
 */
internal fun daysUntilText(task: LocalTask, now: Calendar = Calendar.getInstance()): String {
    val next = ReminderSchedule.nextOccurrence(task, now) ?: return ""
    val todayStart = (now.clone() as Calendar).apply {
        set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0)
        set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
    }
    val nextStart = (next.clone() as Calendar).apply {
        set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0)
        set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
    }
    // 用两个「当天零点」的毫秒差按整日折算，跨年/夏令时都可靠。
    val diff = Math.round((nextStart.timeInMillis - todayStart.timeInMillis) / 86400000.0).toInt()
    return if (diff <= 0) "今天" else "还有${diff}天"
}
