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

    /** 有新版本返回 UpdateInfo，否则 null。 */
    fun check(ctx: Context): UpdateInfo? = try {
        val token = Preferences.getToken(ctx)
        if (token.isBlank()) null
        else {
            val raw = GitHubApi.readContentBlocking(token, Preferences.getRepo(ctx), MANIFEST_PATH)
            val json = String(Base64.decode(raw.content.replace("\n", ""), Base64.DEFAULT), Charsets.UTF_8)
            val info = Gson().fromJson(json, UpdateInfo::class.java)
            if (info != null && info.versionCode > BuildConfig.VERSION_CODE) info else null
        }
    } catch (e: Exception) {
        null
    }

    /**
     * 解析最终可下载地址。关键安全点：token 只在 api.github.com 这一步带；
     * 302 跳到 Azure 签名 blob 后必须去掉 Authorization，否则 401（与 tools/fetch_apk.py 同坑）。
     */
    fun resolveDownloadUrl(ctx: Context, info: UpdateInfo): String? {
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
            location ?: asset.url
        } catch (e: Exception) {
            null
        }
    }
}
