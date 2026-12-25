package com.example.butler

import android.app.AlarmManager
import android.os.Build
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.lifecycle.lifecycleScope
import com.example.butler.autobook.AutoBookStore
import com.example.butler.notify.CloudPollAlarm
import com.example.butler.notify.LocalReminder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** 启动/回前台时的轻量修复：只做幂等恢复，不改变业务规则。 */
internal object StartupRecovery {
    private var exactAlarmGranted = false

    private fun canScheduleExactAlarmsNow(activity: ComponentActivity): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return true
        return try {
            (activity.getSystemService(AlarmManager::class.java)).canScheduleExactAlarms()
        } catch (_: Exception) {
            false
        }
    }

    fun onCreated(activity: ComponentActivity) {
        exactAlarmGranted = canScheduleExactAlarmsNow(activity)
        // 若自动记账上次在“余额已写/流水未写”之间被杀，启动时先幂等前滚再渲染。
        try { AutoBookStore.recoverPending(activity) } catch (_: Exception) { }
    }

    /** Android 14+ 首次安装时 SCHEDULE_EXACT_ALARM 默认拒绝；授权返回后把旧闹钟重排为精确闹钟。 */
    fun onResume(activity: ComponentActivity) {
        val canExactNow = canScheduleExactAlarmsNow(activity)
        if (canExactNow && !exactAlarmGranted) {
            exactAlarmGranted = true
            activity.lifecycleScope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        LocalReminder.rescheduleAll(activity)
                        CloudPollAlarm.rescheduleAll(activity)
                    }
                } catch (e: Exception) {
                    Log.w("ButlerStartup", "exact-alarm rearm failed: ${e.message}")
                }
            }
        } else if (!canExactNow) {
            exactAlarmGranted = false
        }
    }
}
