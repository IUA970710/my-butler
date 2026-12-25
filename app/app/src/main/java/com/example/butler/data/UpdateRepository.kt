package com.example.butler.data

import android.content.Context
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
 * APP 内置更新（A343）：公开仓库匿名只读版本清单（raw），Gitee 公开只读镜像优先，
 * GitHub Release 匿名直链兜底；全程零内嵌凭据。任何异常返回 null/错误——绝不影响启动（P0 铁律）。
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
            // A343：版本清单走公开 raw，匿名只读，不再需要任何内嵌 token。
            val json = GitHubApi.readPublicTextBlocking(Preferences.getRepo(ctx), MANIFEST_PATH)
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
     * A343：Gitee 改为公开只读镜像，API 匿名调用，URL 中不携带任何访问令牌参数。
     * 该 CDN 不支持 Range，返回的是完整文件，故 segmented=false。
     */
    private fun resolveGitee(info: UpdateInfo): DownloadUrl? {
      return try {
        val repo = BuildConfig.GITEE_REPO
        if (repo.split("/").size != 2) return null
        val base = "https://gitee.com/api/v5/repos/$repo/releases"

        val latestConn = URL("$base/latest").openConnection() as HttpURLConnection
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

        val attConn = URL("$base/$releaseId/attach_files").openConnection() as HttpURLConnection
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

        // 匿名实测：/attach_files/{id}/download API 端点需登录(401)；
        // 公开仓库的 browser_download_url 走浏览器下载链 302→foruda CDN 200，无需任何令牌。
        val url = att.browserDownloadUrl.takeIf { it.startsWith("https://gitee.com/") }
            ?: "$base/$releaseId/attach_files/${att.id}/download"
        DownloadUrl(url = url, segmented = false, source = "Gitee")
      } catch (e: Exception) {
        null
      }
    }

    private data class Attachment(
        val id: Long = 0,
        val name: String = "",
        @SerializedName("browser_download_url") val browserDownloadUrl: String = ""
    )

    /**
     * A343：GitHub 回退源匿名直链（不调用 api.github.com，避开共享出口匿名配额；
     * 不带 Authorization，避免签名 blob 401）。解析 302 得到带时效的签名 CDN 地址。
     */
    private fun resolveGitHub(ctx: Context, info: UpdateInfo): DownloadUrl? {
        return try {
            val parts = Preferences.getRepo(ctx).split("/")
            if (parts.size != 2 || info.assetName.isBlank()) return null
            val direct = "https://github.com/${parts[0]}/${parts[1]}/releases/download/latest/${info.assetName}"
            val assetConn = URL(direct).openConnection() as HttpURLConnection
            assetConn.requestMethod = "GET"
            assetConn.setRequestProperty("Accept", "application/octet-stream")
            assetConn.instanceFollowRedirects = false
            assetConn.connectTimeout = 15000
            assetConn.readTimeout = 15000
            val code = assetConn.responseCode
            val location = assetConn.getHeaderField("Location")
            assetConn.disconnect()
            if (code !in 300..399 || location.isNullOrBlank()) return null
            DownloadUrl(location, segmented = true, source = "GitHub")
        } catch (e: Exception) {
            null
        }
    }
}
