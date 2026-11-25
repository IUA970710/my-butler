package com.example.butler.notify

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.example.butler.data.Preferences
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import java.io.OutputStream
import java.net.HttpURLConnection
import java.net.URL

/** 窗口临近闹钟到点：dispatch 云端复核 workflow，结论由 workflow 写入通知文件。 */
class WeatherRecheckReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != WeatherRecheckScheduler.ACTION_RECHECK) return
        val kind = intent.getStringExtra(WeatherRecheckScheduler.EXTRA_KIND).orEmpty()
        val ctx = context.applicationContext
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                dispatch(ctx, kind)
            } finally {
                pending.finish()
            }
        }
    }

    private fun dispatch(context: Context, kind: String) {
        val token = Preferences.getToken(context)
        val repo = Preferences.getRepo(context)
        if (token.isBlank() || repo.split("/").size != 2) return
        val url = URL("https://api.github.com/repos/$repo/actions/workflows/recheck.yml/dispatches")
        val conn = url.openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 15000
        conn.readTimeout = 15000
        conn.setRequestProperty("Authorization", "Bearer $token")
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("Content-Type", "application/json")
        conn.doOutput = true
        val body = "{\"ref\":\"master\",\"inputs\":{\"kind\":\"$kind\"}}"
        val os: OutputStream = conn.outputStream
        os.write(body.toByteArray(Charsets.UTF_8))
        os.flush()
        os.close()
        val code = conn.responseCode
        conn.disconnect()
        Notifier.show(
            context, (kind + "recheck").hashCode(),
            "窗口核准已触发",
            "已请求云端用最新天气复核「${kindName(kind)}」窗口，稍后会推送复核结论。",
            createdAt = ""
        )
        // 云端复核约需 1-3 分钟，用 WorkManager 延迟 90 秒拉一次结果（进程被杀也会执行）。
        if (code in 200..299) {
            val delay = androidx.work.OneTimeWorkRequestBuilder<PollWorker>()
                .setInitialDelay(90, java.util.concurrent.TimeUnit.SECONDS)
                .build()
            androidx.work.WorkManager.getInstance(context).enqueue(delay)
        }
        android.util.Log.d("WeatherRecheck", "dispatch $kind -> HTTP $code")
    }

    private fun kindName(kind: String) = when (kind) {
        "ride" -> "骑行"; "vent" -> "开窗通风"; "dry" -> "晾晒被褥"; else -> "天气窗口"
    }
}
