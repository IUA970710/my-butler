package com.example.butler.ui

import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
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
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.math.abs
import kotlin.math.roundToInt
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

@Composable
fun PushGuideDialog(
    onGoSettings: () -> Unit,
    onDismiss: () -> Unit
) {
    val cs = MaterialTheme.colorScheme
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("让提醒准时到达", fontWeight = FontWeight.Bold) },
        text = {
            Column {
                Text(
                    "国产手机会限制后台应用。按下面三步设置，衡序才能准时提醒你。",
                    style = MaterialTheme.typography.bodySmall, color = cs.onSurfaceVariant
                )
                Spacer(Modifier.height(12.dp))
                GuideStep("1", "电池优化 → 不优化", "设置 → 电池 → 电池优化")
                GuideStep("2", "允许自启动", "设置 → 应用 → 自启动管理")
                GuideStep("3", "允许通知横幅", "锁屏也能看到提醒")
            }
        },
        confirmButton = {
            TextButton(onClick = { onGoSettings(); onDismiss() }) { Text("去设置") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("跳过") }
        }
    )
}

@Composable
internal fun GuideStep(num: String, title: String, hint: String) {
    val cs = MaterialTheme.colorScheme
    Row(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(28.dp).clip(RoundedCornerShape(14.dp)).background(cs.primaryContainer),
            contentAlignment = Alignment.Center
        ) { Text(num, color = cs.primary, style = MaterialTheme.typography.labelMedium) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, color = cs.onSurface)
            Text(hint, style = MaterialTheme.typography.labelSmall, color = cs.onSurfaceVariant)
        }
    }
}
