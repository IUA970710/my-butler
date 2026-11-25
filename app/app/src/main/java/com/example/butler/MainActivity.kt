package com.example.butler

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material3.MaterialTheme
import androidx.core.content.ContextCompat
import com.example.butler.data.ButlerApi
import com.example.butler.data.TaskInfo
import com.example.butler.notify.Notifier
import com.example.butler.notify.PollWorker
import com.example.butler.ui.ChatScreen
import com.example.butler.ui.ResultsScreen
import androidx.compose.runtime.*
import kotlinx.coroutines.launch
import androidx.lifecycle.lifecycleScope

class MainActivity : ComponentActivity() {
    private val requestNotif = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { /* 用户选择后无需额外处理 */ }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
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
                var showResults by remember { mutableStateOf(false) }
                var tasks by remember { mutableStateOf<List<TaskInfo>>(emptyList()) }
                val scope = rememberCoroutineScope()

                if (showResults) {
                    ResultsScreen(
                        tasks = tasks,
                        reportUrl = BuildConfig.API_BASE_URL + "/api/tasks",
                        onBack = { showResults = false }
                    )
                } else {
                    ChatScreen(onOpenResults = {
                        scope.launch {
                            runCatching { ButlerApi.create().tasks() }
                                .onSuccess { tasks = it }
                            showResults = true
                        }
                    })
                }
            }
        }
    }
}
