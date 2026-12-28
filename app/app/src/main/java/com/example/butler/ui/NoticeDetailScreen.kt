package com.example.butler.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.butler.IncomingNotice

/**
 * A366：通用到点提醒的只读全屏详情（本地医保/房租/生日、非报告类云端提醒）。
 * A324 明确取消通知详情弹窗与“知道了”确认；本页是类似其他一级页的全屏内容，
 * 只用统一返回箭头回到原页面，不弹窗、不调记账/写入接口。报告提醒仍直达原报告页。
 */
@Composable
internal fun NoticeDetailScreen(d: IncomingNotice, onBack: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.fillMaxSize().padding(horizontal = 20.dp)) {
        Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            AppBackButton(onBack = onBack)
            Spacer(Modifier.width(12.dp))
            Text("提醒详情", style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold, color = cs.onSurface)
        }
        Column(Modifier.fillMaxWidth().weight(1f).verticalScroll(rememberScrollState())
            .padding(top = 20.dp, bottom = 32.dp)) {
            Text(d.title.ifBlank { "最新提醒" }, style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold, color = cs.onSurface)
            Spacer(Modifier.height(24.dp))
            Text(d.body.ifBlank { "这条提醒没有附加正文。" }, style = MaterialTheme.typography.bodyLarge,
                color = cs.onSurface)
            Spacer(Modifier.height(24.dp))
            Text("提醒时间", style = MaterialTheme.typography.labelMedium, color = cs.secondary)
            Spacer(Modifier.height(4.dp))
            Text(d.createdAt.ifBlank { "时间未记录" }, style = MaterialTheme.typography.bodyMedium,
                color = cs.onSurfaceVariant)
            Spacer(Modifier.height(24.dp))
            Text("这里是本次提醒的完整内容。点左上返回即可继续使用。",
                style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant)
        }
    }
}
