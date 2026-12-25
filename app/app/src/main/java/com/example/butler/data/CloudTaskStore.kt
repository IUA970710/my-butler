package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.google.gson.annotations.SerializedName
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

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
    val tags: List<String> = emptyList(),
    // A77：返程机票的可选自比价窗口。仅 flight_return 预设使用；其他任务为空。
    // A85（2026-12-01 P0）：字段必须可空。Gson 反序列化不走 Kotlin 构造函数，
    // 云端 5 个去程任务 JSON 没有 window_start/window_end，Gson 用 Unsafe 分配后
    // 这两个"非空 String"字段实际是 null；save() 里 isNotBlank() 直接抛 NPE
    // "Parameter specified as non-null is null"——用户看到「保存失败/删除失败又复活」。
    // 声明为可空让类型系统与运行时一致，所有使用处一律 ?. 安全调用。
    @SerializedName("window_start") val windowStart: String? = null,
    @SerializedName("window_end") val windowEnd: String? = null
)

/** 云端任务的读写与预设。A226 起执行时间可任意设置（HH:mm），不再限于 6 档。 */
object CloudTaskStore {
    private const val PATH = "backend/config/tasks.json"
    private const val ACCEPT = "application/vnd.github+json"
    private const val VERSION = "2022-11-28"
    private val gson = Gson()
    // 保存是整份列表读-改-写：同一进程内的保存/删除必须串行，否则两个协程各自
    // 基于旧快照 PUT，409 重试会把另一操作刚删掉的任务写回来。
    private val saveMutex = Mutex()

    /** 时间档位：显示文本 -> cron 表达式（Asia/Shanghai）。 */
    val TIME_SLOTS: List<Pair<String, String>> = listOf(
        "01:00" to "0 1 * * *",
        "08:30" to "30 8 * * *",
        "08:35" to "35 8 * * *",
        "14:00" to "0 14 * * *",
        "20:00" to "0 20 * * *",
        "23:30" to "30 23 * * *"
    )

    /** 新增任务可用的脚本预设：key -> 显示名称。
     *  A75/A76（2026-12-01）：watchdog 巡检任务已永久删除（云端空转任务），
     *  从预设里移除，堵住"手点新增一个巡检任务"的复活入口。 */
    val PRESETS: List<Pair<String, String>> = listOf(
        "weather" to "天气日报",
        "etf" to "ETF 看板",
        "flight" to "机票监控",
        "flight_return" to "返程机票"   // A77：哈尔滨→深圳返程票，日期自选
    )

    /** A226：任意 HH:mm → cron `M H * * *`。保留 6 档查表（等价），任意时间直接拼。 */
    fun cronForSlot(label: String): String {
        TIME_SLOTS.firstOrNull { it.first == label }?.let { return it.second }
        val (h, m) = parseSlot(label) ?: return TIME_SLOTS[1].second
        return "$m $h * * *"
    }

    /** 校验并解析 HH:mm（24h，00:00–23:59）。非法返回 null。 */
    fun parseSlot(label: String): Pair<Int, Int>? {
        val re = Regex("^([01]?\\d|2[0-3]):([0-5]\\d)$")
        val m = re.matchEntire(label.trim()) ?: return null
        return m.groupValues[1].toInt() to m.groupValues[2].toInt()
    }

    /** cron `M H * * *` → HH:mm；非日频或非法返回 "自定义"。 */
    fun slotForCron(cron: String): String {
        TIME_SLOTS.firstOrNull { it.second == cron.trim() }?.let { return it.first }
        val p = cron.trim().split(Regex("\\s+"))
        if (p.size != 5 || p[2] != "*" || p[3] != "*" || p[4] != "*") return "自定义"
        val h = p[1].toIntOrNull() ?: return "自定义"
        val m = p[0].toIntOrNull() ?: return "自定义"
        if (h !in 0..23 || m !in 0..59) return "自定义"
        return "%02d:%02d".format(h, m)
    }

    /** A226：把启用任务的任意时间写入本地缓存，供 APP 端精确闹钟兜底。 */
    fun syncCustomSlots(ctx: android.content.Context, tasks: List<CloudTask>) {
        val slots = tasks.filter { it.enabled }
            .map { slotForCron(it.cron) }
            .filter { it != "自定义" && it !in TIME_SLOTS.map { s -> s.first } }
            .distinct().sorted().joinToString(",")
        Preferences.setCloudCustomSlots(ctx, slots)
    }

    /**
     * 读取完整任务定义（阻塞式，调用方需在 IO 线程）。失败返回空列表，真实原因写 Preferences。
     *
     * A90（2026-12-01 P0「云端任务还是读取失败」根因）：A85 为补 window_* 的 null，用
     * `gson.fromJson(...).map { it.copy(...) }` 归一化。但 Gson 反序列化 Kotlin data class 是
     * 用 Unsafe 绕过构造函数的：JSON 里缺的字段会被填 null，而不是 Kotlin 声明的默认值。
     * 云端 6 个任务里 **flight_* 4 个没有 kind、weather/etf 2 个没有 notify_level**，
     * 这两个字段都是非空 String；`copy()` 会重新调用构造函数并做 null 检查，于是每个任务
     * 都抛 `NullPointerException: Parameter specified as non-null is null`，被 catch 吞成
     * emptyList → UI 永远显示「读取失败」（用户网络正常）。A88 的「空结果保留缓存」只治
     * 缓存被覆盖，缓存本就为空时无效。
     *
     * 治本：不再用 Gson 反射构造 data class，改成逐字段从 JsonObject 读并给默认值，
     * 保证任何缺失/非法字段都不会把 null 塞进非空参数。真实错误写入 lastCloudReadError，
     * UI 显示具体原因，不再一律「请检查网络后刷新」。
     */
    fun load(ctx: Context): List<CloudTask> {
        val token = Preferences.getToken(ctx)
        val parts = Preferences.getRepo(ctx).split("/")
        if (token.isBlank() || parts.size != 2) {
            Preferences.setLastCloudReadError(ctx, "未配置 token 或仓库")
            return emptyList()
        }
        return try {
            val c = GitHubApi.readContentBlocking(token, "${parts[0]}/${parts[1]}", PATH)
            val raw = String(Base64.decode(c.content.replace("\n", ""), Base64.DEFAULT))
            val root = JsonParser.parseString(raw).asJsonObject
            val arr = root.getAsJsonArray("tasks")
            if (arr == null) {
                Preferences.setLastCloudReadError(ctx, "云端任务文件缺少 tasks 数组")
                return emptyList()
            }
            val out = arr.mapNotNull { el ->
                if (!el.isJsonObject) return@mapNotNull null
                val o = el.asJsonObject
                // 每个字段都有类型正确、非 null 的默认值，杜绝任何非空参数收到 null。
                fun s(key: String, def: String = ""): String =
                    o.get(key)?.takeIf { it.isJsonPrimitive && !it.isJsonNull }?.asString ?: def
                fun b(key: String, def: Boolean): Boolean =
                    o.get(key)?.takeIf { it.isJsonPrimitive && !it.isJsonNull }?.asBoolean ?: def
                fun i(key: String, def: Int): Int =
                    o.get(key)?.takeIf { it.isJsonPrimitive && !it.isJsonNull }?.asInt ?: def
                fun ls(key: String): List<String> = o.get(key)?.takeIf { it.isJsonArray }
                    ?.asJsonArray?.mapNotNull { it.takeIf { x -> !x.isJsonNull && x.isJsonPrimitive }?.asString }
                    ?: emptyList()
                val id = s("id")
                if (id.isBlank()) return@mapNotNull null   // 无 id 的脏数据直接跳过
                CloudTask(
                    id = id,
                    name = s("name", id),
                    enabled = b("enabled", true),
                    cron = s("cron"),
                    kind = s("kind", "script"),
                    command = ls("command"),
                    cwd = s("cwd"),
                    expect = ls("expect"),
                    timeoutSec = i("timeout_sec", 600),
                    retry = i("retry", 1),
                    retryDelaySec = i("retry_delay_sec", 20),
                    graceMin = i("grace_min", 150),
                    notify = b("notify", true),
                    notifyLevel = s("notify_level", "all"),
                    notifyTitle = s("notify_title"),
                    tags = ls("tags"),
                    windowStart = s("window_start"),
                    windowEnd = s("window_end")
                )
            }
            Preferences.setLastCloudReadError(ctx, "")   // 读取成功：清空上次错误
            out
        } catch (e: Exception) {
            Preferences.setLastCloudReadError(ctx, "${e.javaClass.simpleName}: ${e.message?.take(120)}")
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
    suspend fun save(ctx: Context, tasks: List<CloudTask>): Boolean = saveMutex.withLock {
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
                // A38：sha 可空。云端缺 sha 属异常（并发写/代理缓存），绝不把 null 塞进
                // Map<String,Any>——否则 Retrofit 抛 IllegalArgumentException（用户实测
                // "删除任务失败"却看不到真实原因）。记录明确错误并重试，不当成新建覆盖。
                val sha = existing.sha
                if (sha.isNullOrBlank()) {
                    Preferences.setLastCloudSaveError(ctx, "云端未返回文件 sha（重试 $attempt/3）")
                    if (attempt < 2) kotlinx.coroutines.delay(300L * (attempt + 1))
                    continue
                }
                val raw = String(Base64.decode(existing.content.replace("\n", ""), Base64.DEFAULT))
                val root = JsonParser.parseString(raw).asJsonObject
                // A58（2026-11-30 P0）：只让 UI 可编辑字段从内存覆盖，调度工程字段
                // 一律保留云端原值。历史事故：APP 保存一次任务就把云端 tasks.json 的
                // notify/grace_min/retry/timeout_sec 写成 false/0，云端定时任务跑完
                // 不再写通知，电脑一关 APP 就一条弹窗都收不到。
                val engineeringBy = linkedMapOf<String, JsonObject>()
                root.getAsJsonArray("tasks")?.forEach { el ->
                    if (el.isJsonObject) {
                        val o = el.asJsonObject
                        o.get("id")?.asString?.let { engineeringBy[it] = o }
                    }
                }
                val merged = tasks.map { t ->
                    val orig = engineeringBy[t.id]
                    if (orig == null) {
                        gson.toJsonTree(t).asJsonObject
                    } else {
                        JsonObject().apply {
                            orig.entrySet().forEach { (k, v) -> add(k, v) }
                            addProperty("name", t.name)
                            addProperty("enabled", t.enabled)
                            addProperty("cron", t.cron)
                            addProperty("notify_title", t.notifyTitle)
                            // A77：日期窗口是 UI 可编辑字段（仅返程任务非空）。
                            // 必须显式写入，否则原值永远盖掉用户在 APP 里改的日期。
                            // A85 P0：可空字段一律安全调用——去程任务 Gson 反序列化后为 null，
                            // 直接 isNotBlank() 抛 NPE 让全部保存/删除失败（用户实测两例）。
                            if (!t.windowStart.isNullOrBlank()) addProperty("window_start", t.windowStart)
                            if (!t.windowEnd.isNullOrBlank()) addProperty("window_end", t.windowEnd)
                        }
                    }
                }
                root.add("tasks", gson.toJsonTree(merged))
                // A39：@Body 必须用 JsonObject。Map<String,Any> 的 JVM 签名带通配符，
                // Retrofit 构造请求即抛 IllegalArgumentException，请求根本发不出去。
                val body = JsonObject().apply {
                    addProperty("message", "feat: update cloud tasks from haodong app")
                    addProperty("content", Base64.encodeToString(
                        root.toString().toByteArray(Charsets.UTF_8), Base64.NO_WRAP
                    ))
                    addProperty("branch", "master")
                    addProperty("sha", sha)
                }
                val resp = api.putContent(auth, ACCEPT, VERSION, parts[0], parts[1], PATH, body)
                if (resp.isSuccessful) {
                    Preferences.setLastCloudSaveError(ctx, "")
                    syncCustomSlots(ctx, tasks)  // A226：任意时间写入本地闹钟缓存
                    // A228：保存/删除成功后即时重排精确闹钟 + 触发一次轮询，
                    // 消除「新增/改时间/删除后必须重启 APP 才生效」的缺口。
                    // save() 是保存与删除的公共出口，放这里一次覆盖两条链路。
                    com.example.butler.notify.CloudPollAlarm.rescheduleAll(ctx)
                    com.example.butler.notify.PollWorker.triggerNow(ctx)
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
        false
    }

    /** 从预设创建一条新任务：脚本配置固定，仅由用户决定名称、通知标题、时间和启停。
     *  A229：notifyTitle 由调用方传入——用户在编辑页填的通知标题必须落库，
     *  否则云端 executor 用预设默认值，用户填的标题静默失效。留空回退预设默认。 */
    fun newFromPreset(preset: String, name: String, slotLabel: String, enabled: Boolean,
                      notifyTitle: String = ""): CloudTask {
        val id = "custom-" + System.currentTimeMillis().toString(36)
        val cron = cronForSlot(slotLabel)
        return when (preset) {
            "weather" -> CloudTask(
                id, name.ifBlank { "天气日报" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${WEATHER_DIR}/build_report.py", "--send", "--out", "\${RUN_DIR}/report_mail.html"),
                cwd = "\${WEATHER_DIR}", expect = listOf("SENT"), timeoutSec = 420,
                tags = listOf("weather", "daily"), notifyTitle = notifyTitle.ifBlank { "天气日报已生成" }
            )
            "etf" -> CloudTask(
                id, name.ifBlank { "ETF 看板更新" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/daily_update.py"),
                cwd = "\${REBUILD_DIR}", expect = listOf("=== 每日更新完成", "静默结束"), timeoutSec = 480,
                tags = listOf("etf", "daily"), notifyTitle = notifyTitle.ifBlank { "ETF看板已更新" }
            )
            "flight" -> CloudTask(
                id, name.ifBlank { "机票监控" }, enabled, cron,
                // A243：新建机票任务必须带 --task-id，check.py 的 slot_tag 才能回读本任务
                // cron 生成 HH:mm 档位标识；否则新档通知全雷同（A242 曾靠手工补，必复发）。
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/flight/check.py", "--task-id", id),
                cwd = "\${REBUILD_DIR}/flight", expect = listOf("FLIGHT_OK", "FLIGHT_NO_SOURCE"), timeoutSec = 300,
                tags = listOf("flight", "daily"), notifyTitle = notifyTitle.ifBlank { "机票监控" }
            )
            // A77：返程票 HRB→SZX。日期存顶层字段 window_start/window_end（UI 可编辑，
            // command 属 A58 工程字段不可由 APP 改），check.py 用 --task-id 回读本任务日期。
            "flight_return" -> CloudTask(
                id, name.ifBlank { "返程机票监控" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/flight/check.py", "--route", "return",
                    "--task-id", id),
                cwd = "\${REBUILD_DIR}/flight", expect = listOf("FLIGHT_OK", "FLIGHT_NO_SOURCE"), timeoutSec = 300,
                tags = listOf("flight", "return", "daily"), notifyTitle = notifyTitle.ifBlank { "返程机票" },
                windowStart = "2027-02-06", windowEnd = "2027-02-28"
            )
            // A76：未知 preset 兜底改为 flight，绝不落到已删除的 watchdog。
            // A243：兜底分支同样带 --task-id，避免任何新建路径漏掉档位标识。
            else -> CloudTask(
                id, name.ifBlank { "机票监控" }, enabled, cron,
                command = listOf("\${PYTHON}", "\${REBUILD_DIR}/flight/check.py", "--task-id", id),
                cwd = "\${REBUILD_DIR}/flight", expect = listOf("FLIGHT_OK", "FLIGHT_NO_SOURCE"), timeoutSec = 300,
                tags = listOf("flight", "daily"), notifyTitle = notifyTitle.ifBlank { "机票监控" }
            )
        }
    }
}
