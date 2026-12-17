package com.example.butler.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.sizeIn
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/**
 * A232（第一批高级交互）：统一「空 / 错误 / 加载」状态视图。
 *
 * 把散落各页的「暂无执行记录 / 云端暂无任务 / 读取失败」收敛成一个一致结构：
 * 图标角色符 + 标题 + 原因 + 主操作 + 次操作。
 *
 * 设计约束：
 *  - 与首页 EmptyHint 不冲突：本组件用于「整块区域的全空/失败」，EmptyHint 仍用于
 *    页内小节提示（A232 只接入 CloudTaskList 空态与执行动态空态，不强替首页）。
 *  - 区分「无数据」与「筛选后为空」：由 [title]/[reason] 文案体现，不臆造统计数字。
 *  - 主/次操作均用 48dp 热区（AppChrome.MIN_HIT_DP），跟随 MaterialTheme 配色（A225 深色教训）。
 *  - 零新依赖 / 零 BOM 升级。
 */
@Composable
internal fun AppStateView(
    glyph: String,
    title: String,
    reason: String = "",
    actionText: String = "",
    onAction: (() -> Unit)? = null,
    secondaryText: String = "",
    onSecondary: (() -> Unit)? = null,
    modifier: Modifier = Modifier
) {
    val cs = MaterialTheme.colorScheme
    Column(
        modifier
            .fillMaxWidth()
            .sizeIn(minHeight = 168.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(cs.surface)
            .border(1.dp, cs.outline.copy(alpha = 0.5f), RoundedCornerShape(14.dp))
            .padding(horizontal = 20.dp, vertical = 24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Text(glyph, style = MaterialTheme.typography.headlineMedium, color = cs.primary)
        Spacer(Modifier.height(6.dp))
        Text(
            title,
            style = MaterialTheme.typography.titleMedium,
            color = cs.onSurface,
            textAlign = TextAlign.Center
        )
        if (reason.isNotBlank()) {
            Spacer(Modifier.height(6.dp))
            Text(
                reason,
                style = MaterialTheme.typography.bodySmall,
                color = cs.onSurfaceVariant,
                textAlign = TextAlign.Center
            )
        }
        if (actionText.isNotBlank() && onAction != null) {
            Spacer(Modifier.height(14.dp))
            Box(
                Modifier
                    .heightIn(min = AppChrome.MIN_HIT_DP.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(cs.primary)
                    .wrapContentSize(Alignment.Center)
                    .padding(horizontal = 20.dp)
                    .clickable(onClick = onAction)
            ) {
                Text(actionText, style = MaterialTheme.typography.labelLarge, color = cs.onPrimary)
            }
        }
        if (secondaryText.isNotBlank() && onSecondary != null) {
            Spacer(Modifier.height(4.dp))
            Box(
                Modifier
                    .heightIn(min = AppChrome.MIN_HIT_DP.dp)
                    .wrapContentSize(Alignment.Center)
                    .clickable(onClick = onSecondary)
                    .padding(horizontal = 16.dp)
            ) {
                Text(secondaryText, style = MaterialTheme.typography.labelLarge, color = cs.primary)
            }
        }
    }
}
