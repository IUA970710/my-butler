package com.example.butler.data

import android.content.Context
import android.util.Base64
import com.example.butler.BuildConfig
import com.google.gson.Gson
import com.google.gson.annotations.SerializedName
import java.net.HttpURLConnection
import java.net.URL

/** 版本清单字段，与 backend/data/app_update.json 一一对应。 */
data class UpdateInfo(
    val versionCode: Int = 0,
    val versionName: String = "",
    @SerializedName("asset") val assetName: String = "",
    val sha256: String = "",
    val size: Long = 0,
    val notes: String = ""
)

/** GitHub Releases 返回的 asset 最小字段集。 */
data class ReleaseAsset(val name: String, val url: String, val size: Long)

private data class ReleaseAssets(val assets: List<ReleaseAsset> = emptyList())

/**
 * APP 内置更新：从私有仓库读版本清单；需要下载时再从 Releases API 解析签名 blob。
 * 两端都复用现有 GitHub token，0 额外费用。
 * 任何异常一律返回 null——更新检查绝不能影响 APP 启动（P0 铁律）。
 */
object UpdateRepository {
    private const val MANIFEST_PATH = "backend/data/app_update.json"

    /** 版本检查结果：info 有新版本；error 非空表示检查失败（绝不能误报"已是最新"）。 */
    data class CheckResult(val info: UpdateInfo? = null, val error: String = "")

    // 版本清单 30 秒内复用，避免反复点检查更新触发多次跨境请求。
    @Volatile private var cached: Pair<Long, CheckResult>? = null
    private const val CACHE_MS = 30_000L

    /**
     * 有新版本返回 UpdateInfo，否则 null（兼容旧调用）。
     * 2026-11-27 修复：过去把"网络失败"和"已是最新"都返回 null，
     * 用户网络失败也看到"已是最新版本"。新调用方请用 checkDetailed 区分。
     */
    fun check(ctx: Context): UpdateInfo? = checkDetailed(ctx).info

    /** 带真实错误 + 短缓存的检查；任何情况都不抛异常（P0 启动铁律）。 */
    fun checkDetailed(ctx: Context): CheckResult {
        val now = System.currentTimeMillis()
        cached?.let { (t, r) ->
            if (now - t < CACHE_MS) return r
        }
        val result = try {
            val token = Preferences.getToken(ctx)
            if (token.isBlank()) {
                CheckResult(error = "未配置 GitHub token，请先在设置里填写")
            } else {
                val raw = GitHubApi.readContentBlocking(token, Preferences.getRepo(ctx), MANIFEST_PATH)
                val json = String(Base64.decode(raw.content.replace("\n", ""), Base64.DEFAULT), Charsets.UTF_8)
                val info = Gson().fromJson(json, UpdateInfo::class.java)
                val newer = info != null && info.versionCode > BuildConfig.VERSION_CODE
                // 2026-11-28 事故闭环：清单 sha256/size 为空说明新包尚未构建完成（CI 回填中）。
                // 此时绝不弹更新——否则 Gitee tag 校验会把用户导向 GitHub 上的旧包，
                // 而空 sha256 会让下载校验跳过，旧包被静默安装，再次卡版本。
                val ready = info != null && info.sha256.matches(Regex("[0-9a-fA-F]{64}")) && info.size > 0
                CheckResult(
                    info = if (newer && ready) info else null,
                    error = if (newer && !ready) "新版本包生成中，请稍后再试" else ""
                )
            }
        } catch (e: java.net.SocketTimeoutException) {
            CheckResult(error = "检查失败：连接超时（15 秒），请稍后重试")
        } catch (e: java.net.UnknownHostException) {
            CheckResult(error = "检查失败：无法解析服务器地址，请检查网络")
        } catch (e: Exception) {
            CheckResult(error = "检查失败：${e.javaClass.simpleName} ${e.message ?: ""}".trim())
        }
        cached = now to result
        return result
    }

    /** 冷启动后台预热：首次点检查更新时连接已建立，显著减少感知延迟。 */
    fun warmUp(ctx: Context) {
        try {
            checkDetailed(ctx)
        } catch (_: Exception) { }
    }

    /**
     * 解析最终可下载地址：优先 Gitee 国内源（毫秒级，A19/B10），失败回退 GitHub。
     * 返回的 DownloadUrl 带分段标志：Gitee 附件不支持 Range（实测 200 非 206），
     * 单连接 1.4MB/s 已足够；GitHub 签名 blob 支持 Range，走 8 段并发。
     */
    data class DownloadUrl(val url: String, val segmented: Boolean, val source: String)

    fun resolveDownload(ctx: Context, info: UpdateInfo, preferGitHub: Boolean = false): DownloadUrl? {
        if (!preferGitHub) resolveGitee(info)?.let { return it }
        resolveGitHub(ctx, info)?.let { return it }
        return null
    }

    /** 兼容旧签名（守卫/调用方），返回 Gitee 优先的地址字符串。 */
    fun resolveDownloadUrl(ctx: Context, info: UpdateInfo): String? = resolveDownload(ctx, info)?.url

    /**
     * Gitee 私有仓库附件地址。关键：token 只能放在 gitee.com API 的 access_token 查询参数里，
     * 302 跳到 foruda.gitee.com 时由 Gitee 换成带时效的临时 token，原始 PAT 不会出现在下载请求。
     * 该 CDN 不支持 Range，返回的是完整文件，故 segmented=false。
     */
    private fun resolveGitee(info: UpdateInfo): DownloadUrl? {
      return try {
        val token = BuildConfig.GITEE_TOKEN
        val repo = BuildConfig.GITEE_REPO
        if (token.isBlank() || repo.split("/").size != 2) return null
        val base = "https://gitee.com/api/v5/repos/$repo/releases"

        val latestConn = URL("$base/latest?access_token=$token").openConnection() as HttpURLConnection
        latestConn.requestMethod = "GET"
        latestConn.connectTimeout = 8000
        latestConn.readTimeout = 8000
        val latestBody = latestConn.inputStream.bufferedReader().use { it.readText() }
        latestConn.disconnect()
        // Gson 解析数字为 Double，直接拼 URL 会变成 1377286.0 → 404；必须 asLong。
        val latestJson = com.google.gson.JsonParser.parseString(latestBody).asJsonObject
        // 2026-11-28 事故闭环：Gitee 未补推新版时 latest 仍挂着旧版 release（如 v12），
        // 旧包内部版本 0.2.1 会被当成新版静默安装。tag 与清单版本不符即判源陈旧，直接回退 GitHub。
        // push_gitee.py 建的 tag 恒为 v{versionCode}（如 v13）；旧版命名 v6/v7 也含 versionName。
        val tag = latestJson.get("tag_name")?.asString.orEmpty()
        if (tag.isNotBlank() && !tag.equals("v${info.versionCode}", ignoreCase = true)
            && !(info.versionName.isNotBlank() && tag.contains(info.versionName, ignoreCase = true))) return null
        val releaseId = latestJson.get("id")?.asLong ?: return null

        val attConn = URL("$base/$releaseId/attach_files?access_token=$token").openConnection() as HttpURLConnection
        attConn.requestMethod = "GET"
        attConn.connectTimeout = 8000
        attConn.readTimeout = 8000
        val attBody = attConn.inputStream.bufferedReader().use { it.readText() }
        attConn.disconnect()
        val attachments = Gson().fromJson(attBody, Array<Attachment>::class.java)
        // 精确匹配清单 asset 名；2026-11-28 事故：手动补推时文件名变成 v6.apk 导致 MISS →
        // 静默回退 GitHub 慢源 43 秒。兜底：只接受唯一 .apk 附件（多附件时不敢猜，仍回落 GitHub）。
        val apks = attachments?.filter { it.name.endsWith(".apk", ignoreCase = true) }.orEmpty()
        val att = apks.firstOrNull { it.name == info.assetName }
            ?: if (apks.size == 1) apks[0] else null
            ?: return null

        DownloadUrl(
            url = "$base/$releaseId/attach_files/${att.id}/download?access_token=$token",
            segmented = false,
            source = "Gitee"
        )
      } catch (e: Exception) {
        null
      }
    }

    private data class Attachment(val id: Long = 0, val name: String = "")

    /**
     * GitHub 回退源。关键安全点：token 只在 api.github.com 这一步带；
     * 302 跳到 Azure 签名 blob 后必须去掉 Authorization，否则 401（与 tools/fetch_apk.py 同坑）。
     */
    private fun resolveGitHub(ctx: Context, info: UpdateInfo): DownloadUrl? {
        return try {
            val token = Preferences.getToken(ctx)
            val parts = Preferences.getRepo(ctx).split("/")
            if (token.isBlank() || parts.size != 2) return null

            val latest = URL("https://api.github.com/repos/${parts[0]}/${parts[1]}/releases/latest")
            val conn = latest.openConnection() as HttpURLConnection
            conn.requestMethod = "GET"
            conn.setRequestProperty("Authorization", "Bearer $token")
            conn.setRequestProperty("Accept", "application/vnd.github+json")
            conn.setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
            conn.connectTimeout = 15000
            conn.readTimeout = 15000
            val code = conn.responseCode
            if (code !in 200..299) {
                conn.disconnect()
                return null
            }
            val body = conn.inputStream.bufferedReader().use { it.readText() }
            conn.disconnect()

            val assets = Gson().fromJson(body, ReleaseAssets::class.java)?.assets.orEmpty()
            val asset = assets.firstOrNull { it.name == info.assetName } ?: return null

            val assetConn = URL(asset.url).openConnection() as HttpURLConnection
            assetConn.requestMethod = "GET"
            assetConn.setRequestProperty("Authorization", "Bearer $token")
            assetConn.setRequestProperty("Accept", "application/octet-stream")
            assetConn.instanceFollowRedirects = false
            assetConn.connectTimeout = 15000
            assetConn.readTimeout = 15000
            val location = assetConn.getHeaderField("Location")
            assetConn.disconnect()
            val downloadUrl = location ?: asset.url
            DownloadUrl(downloadUrl, segmented = true, source = "GitHub")
        } catch (e: Exception) {
            null
        }
    }
}
