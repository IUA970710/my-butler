package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName

/**
 * 云端任务定义。字段与 backend/config/tasks.json 一一对应。
 * UI 只暴露名称、启停、通知标题和时间档位；脚本类工程字段由预设模板填充，避免用户误填。
 */
data class CloudTask(
    val id: String,
    val name: String,
    val enabled: Boolean,
    val cron: String,
    val kind: String = "script",
    val command: List<String> = emptyList(),
    val cwd: String = "",
    val expect: List<String> = emptyList(),
    @SerializedName("timeout_sec") val timeoutSec: Int = 600,
    val retry: Int = 1,
    @SerializedName("retry_delay_sec") val retryDelaySec: Int = 20,
    @SerializedName("grace_min") val graceMin: Int = 150,
    val notify: Boolean = true,
    @SerializedName("notify_level") val notifyLevel: String = "all",
    @SerializedName("notify_title") val notifyTitle: String = "",
    val tags: List<String> = emptyList()
)

/** 云端任务的读写与预设。执行时间只能选 GitHub Actions 已配置的 6 个档位。 */
object CloudTaskStore {
    private const val PATH = "backend/config/tasks.json"
    private const val ACCEPT = "application/vnd.github+json"
    private const val VERSION = "2022-11-28"
    private val gson = Gson()

    /** 时间档位：显示文本 -> cron 表达式（Asia/Shanghai）。 */
    val TIME_SLOTS: List<Pair<String, String>> = listOf(
        "01:00" to "0 1 * * *",
        "08:30" to "30 8 * * *",
        "08:35" to "35 8 * * *",
        "14:00" to "0 14 * * *",
        "20:00" to "0 20 * * *",
        "23:30" to "30 23 * * *"
    )

    /** 新增任务可用的脚本预设：key -> 显示名称。 */
    val PRESETS: List<Pair<String, String>> = listOf(
        "weather" to "天气日报",
        "etf" to "ETF 看板",
        "flight" to "机票监控",
        "watchdog" to "任务巡检"
    )

    fun cronForSlot(label: String): String =
        TIME_SLOTS.firstOrNull { it.first == label }?.second ?: TIME_SLOTS[1].second

    fun slotForCron(cron: String): String =
        TIME_SLOTS.firstOrNull { it.second == cron.trim() }?.first ?: "自定义"

    /** 读取完整任务定义（阻塞式，调用方需在 IO 线程）。失败返回空列表。 */
    fun load(ctx: Context): List<CloudTask> {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) return emptyList()
        return try {
            val c = GitHubApi.readContentBlocking(token, "${parts[0]}/${parts[1]}", PATH)
            val raw = String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
            val root = JsonParser.parseString(raw).asJsonObject
            val arr = root.getAsJsonArray("tasks") ?: return emptyList()
            arr.mapNotNull { gson.fromJson(it, CloudTask::class.java) }
        } catch (e: Exception) {
            emptyList()
        }
    }

    /**
     * 写回任务列表。保留 version/defaults/_note 等原有字段，带 sha 更新。
     *
     * 2026-11-27 修复：旧实现只重试 1 次且把 401/409/网络异常一律吞成 false，
     * 用户只看到"请检查网络后重试"（网络其实正常）。改为：
     * - 每次重试用最新 sha（解决 409 并发冲突）
     * - 3 次重试 + 递增退避
     * - 把失败原因写入 Preferences 供诊断（lastCloudSaveError）
     */
    suspend fun save(ctx: Context, tasks: List<CloudTask>): Boolean {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) {
            Preferences.setLastCloudSaveError(ctx, "未配置 token 或仓库")
            return false
        }
        val api = GitHubApi.create()
        val auth = "Bearer $token"
        for (attempt in 0 until 3) {
            try {
                val existing = api.getContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH)
                val raw = String(Base64.decode(existing.content.replace("\n", ""), Base64.DEFAULT))
                val root = JsonParser.parseString(raw).asJsonObject
                root.add("tasks", gson.toJsonTree(tasks))
                val body = mutableMapOf<String, Any>(
                    "message" to "feat: update cloud tasks from haodong app",
                    "content" to Base64.encodeToString(
                        root.toString().toByteArray(Charsets.UTF_8), Base64.NO_WRAP
                    ),
                    "branch" to "master",
                    "sha" to existing.sha
                )
                val resp = api.putContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH, body)
                if (resp.isSuccessful) {
                    Preferences.setLastCloudSaveError(ctx, "")
                    return true
                }
                val code = resp.code()
                Preferences.setLastCloudSaveError(ctx, "HTTP $code: ${resp.errorBody()?.string()?.take(120)}")
                if (code != 409 && code != 429) return false   // 非冲突不可重试
                if (attempt < 2) kotlinx.coroutines.delay(300L * (attempt + 1))
            } catch (e: Exception) {
                Preferences.setLastCloudSaveError(ctx, "${e.javaClass.simpleName}: ${e.message?.take(100)}")
                if (attempt < 2) kotlinx.coroutines.delay(300L * (attempt + 1))
            }
        }
        return false
    }

    /** 从预设创建一条新任务：脚本配置固定，仅由用户决定名称、时间和启停。 */
    fun newFromPreset(preset: String, name: String, slotLabel: String, enabled: Boolean): CloudTask {
        val id = "custom-" + System.currentTimeMillis().toString(36)
        val cron = cronForSlot(slotLabel)
        return when (preset) {
            "weather" -> CloudTask(
                id, name.ifBlank { "天气日报" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${WEATHER_DIR}/build_report.py", "--send", "--out", "\${RUN_DIR}/report_mail.html"),
                cwd = "\${WEATHER_DIR}", expect = listOf("SENT"), timeoutSec = 420,
                tags = listOf("weather", "daily"), notifyTitle = "天气日报已生成"
            )
            "etf" -> CloudTask(
                id, name.ifBlank { "ETF 看板更新" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/daily_update.py"),
                cwd = "\${REBUILD_DIR}", expect = listOf("=== 每日更新完成", "静默结束"), timeoutSec = 480,
                tags = listOf("etf", "daily"), notifyTitle = "ETF看板已更新"
            )
            "flight" -> CloudTask(
                id, name.ifBlank { "机票监控" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/flight/check.py"),
                cwd = "\${REBUILD_DIR}/flight", expect = listOf("FLIGHT_OK", "FLIGHT_NO_SOURCE"), timeoutSec = 300,
                tags = listOf("flight", "daily"), notifyTitle = "机票监控"
            )
            else -> CloudTask(
                id, name.ifBlank { "定时任务巡检" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${SHARED_DIR}/task_watchdog.py"),
                cwd = "\${SHARED_DIR}", expect = listOf("ALL_OK", "ALERT_SENT", "ALERT_SKIP"), timeoutSec = 300,
                tags = listOf("watchdog", "daily"), notifyTitle = "任务巡检"
            )
        }
    }
}
