package com.example.butler

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.*
import androidx.core.content.ContextCompat
import androidx.lifecycle.lifecycleScope
import com.example.butler.data.Preferences
import com.example.butler.notify.Notifier
import com.example.butler.notify.PollWorker
import com.example.butler.ui.ChatScreen
import com.example.butler.ui.ResultsScreen
import com.example.butler.ui.TaskRow
import com.example.butler.ui.loadReportUrl
import com.example.butler.ui.loadTasks
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val requestNotif = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* 用户选择后无需额外处理 */ }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // 把构建期注入的 token 作为默认值落到本地（用户后续可在设置里覆盖）
        Preferences.seedFromBuildConfig(this, BuildConfig.GITHUB_TOKEN, BuildConfig.GITHUB_REPO)
        Notifier.ensureChannel(this)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
                requestNotif.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
        PollWorker.schedule(this)

        setContent {
            MaterialTheme {
                var configured by remember { mutableStateOf(Preferences.isConfigured(this@MainActivity)) }
                var showResults by remember { mutableStateOf(false) }
                var tasks by remember { mutableStateOf<List<TaskRow>>(emptyList()) }
                var reportUrl by remember { mutableStateOf("") }
                val scope = rememberCoroutineScope()

                if (!configured) {
                    com.example.butler.ui.SetupScreen(onSaved = { configured = true })
                } else if (showResults) {
                    ResultsScreen(tasks = tasks, reportUrl = reportUrl, onBack = { showResults = false })
                } else {
                    ChatScreen(onOpenResults = {
                        scope.launch {
                            tasks = loadTasks(this@MainActivity)
                            reportUrl = loadReportUrl(this@MainActivity)
                            showResults = true
                        }
                    })
                }
            }
        }
    }
}
