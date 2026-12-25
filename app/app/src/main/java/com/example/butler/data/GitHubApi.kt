package com.example.butler.data

import com.google.gson.JsonObject
import kotlinx.coroutines.runBlocking
import okhttp3.Request
import okhttp3.OkHttpClient
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/**
 * GitHub Contents API 返回的文件对象，content 为 base64 编码。
 *
 * A38（2026-11-29 删除任务 sha=null 根治）：sha 必须可空。云端返回体在某些
 * 路径（并发写、代理缓存）会缺 sha 字段，Gson 反射会把 null 塞进声明为非空
 * 的 String 字段，随后 `"sha" to existing.sha` 把 null 放进 Map<String,Any>
 * → Retrofit 序列化抛 IllegalArgumentException，用户看到"删除失败"却无真实原因。
 * 改为可空后由调用方判空（有 sha 才是"更新"、无 sha 走新建/重试），绝不塞 null。
 */
data class GithubContent(
    val name: String,
    val path: String,
    val sha: String?,
    val size: Int,
    val content: String,
    val encoding: String
)

interface GitHubApi {
    @GET("repos/{owner}/{repo}/contents/{path}")
    suspend fun getContent(
        @Header("Authorization") auth: String,
        @Header("Accept") accept: String,
        @Header("X-GitHub-Api-Version") version: String,
        @Path("owner") owner: String,
        @Path("repo") repo: String,
        @Path(value = "path", encoded = true) path: String,
        @Query("ref") ref: String? = null
    ): GithubContent

    /**
     * 写入/更新文件内容。
     *
     * A39（2026-11-29 删除任务失败真根因）：body 必须传 JsonObject，禁止 Map<String, Any>。
     * Kotlin 的 Map 接口是协变的（Map<out K, out V>），编译到 JVM 后泛型签名带通配符
     * `? extends Object`，Retrofit 2.11 构造 RequestFactory 时直接抛
     * `IllegalArgumentException: Parameter type must not include a type variable or wildcard`，
     * 请求根本没发出去——所以 Python 用同一 token GET/PUT 全成功，APP 却必失败，
     * 且与 sha 无关（A38 判空修的是假根因）。JsonObject 是具体类、无泛型通配符，
     * Gson Converter 原生支持，可按需 addProperty("sha") 省略新建场景的 sha。
     */
    /**
     * A43（2026-11-29 保存假失败/删除失败真根因）：返回体必须是宽松的 JsonObject，
     * 禁止 Response<GithubContent>。
     *
     * GitHub Contents API 的 PUT 成功响应里 `content` 字段**可能为 null**（文件较大或
     * 某些路径），而 GithubContent.content 声明为非空 String，Gson 强制解析时抛
     * `IllegalStateException: Expected a string but was NULL`，被 Retrofit 包成
     * `JsonSyntaxException`——于是「写入其实成功了」却被判失败：新增任务弹「保存失败
     * HTTP 409」（409 是重试前的冲突中间态被记进错误），删除任务弹「删除失败
     * JsonSyntaxException」并回滚。调用方只读 isSuccessful/errorBody，从不读 content，
     * 改用 JsonObject 既不丢信息又不再强解析非空字段。
     */
    @PUT("repos/{owner}/{repo}/contents/{path}")
    suspend fun putContent(
        @Header("Authorization") auth: String,
        @Header("Accept") accept: String,
        @Header("X-GitHub-Api-Version") version: String,
        @Path("owner") owner: String,
        @Path("repo") repo: String,
        @Path(value = "path", encoded = true) path: String,
        @Body body: JsonObject
    ): Response<JsonObject>

    companion object {
        private const val ACCEPT = "application/vnd.github+json"
        private const val VERSION = "2022-11-28"

        /** 全局单例：复用 OkHttp 连接池与线程池，避免每次请求重建 Retrofit 带来的握手开销。
         *
         *  2026-11-28 P0 事故：用户反馈报告页"点着点着卡住、中间一直转圈"。根因是
         *  Retrofit 用默认 OkHttp 配置，无超时——跨境 GitHub 请求一旦挂起，await 永不返回，
         *  loading 全屏遮罩就永不消失。这里显式设三层超时，保证任何请求最多 call 20s 收尾。 */
        private val client: OkHttpClient by lazy {
            OkHttpClient.Builder()
                .connectTimeout(10, TimeUnit.SECONDS)
                .readTimeout(15, TimeUnit.SECONDS)
                .writeTimeout(15, TimeUnit.SECONDS)
                .callTimeout(20, TimeUnit.SECONDS)
                // A44（2026-11-29 云端任务增删显示延迟）：GitHub Contents API 的边缘缓存
                // 约 60s，PUT 成功后立即 GET 常拿到写入前的旧列表。APP 增删任务后若用
                // 这类陈旧响应覆盖乐观更新，用户就会看到「卡片过一会儿才出现/消失」。
                // 统一对所有 API 请求加 no-cache，让读一定拿到刚写的内容。
                .addInterceptor { chain ->
                    val req = chain.request().newBuilder()
                        .header("Cache-Control", "no-cache")
                        .build()
                    chain.proceed(req)
                }
                .build()
        }

        private val instance: GitHubApi by lazy {
            Retrofit.Builder()
                .baseUrl("https://api.github.com/")
                .client(client)
                .addConverterFactory(GsonConverterFactory.create())
                .build()
                .create(GitHubApi::class.java)
        }

        fun create(): GitHubApi = instance

        suspend fun readContent(token: String, repo: String, path: String): GithubContent {
            val parts = repo.split("/")
            require(parts.size == 2) { "仓库格式应为 owner/repo" }
            // A322：显式 ref=master 让 APP 读走独立 CDN 缓存键，
            // 避开工具链无 ref 请求共享的 s-maxage=60 边缘缓存导致"云端已更新但 APP 拉到昨日报告"。
            return create().getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], path, "master")
        }

        /** 阻塞式读取，供已在 IO 线程执行的调用方使用。 */
        fun readContentBlocking(token: String, repo: String, path: String): GithubContent =
            runBlocking { readContent(token, repo, path) }

        /**
         * 公开仓库匿名只读（A343）：走 raw.githubusercontent.com，不带任何 token/Authorization。
         * 通知/云端任务/报告等只读数据不再依赖内嵌凭据；写入仍由用户本机录入的最小权限 PAT 负责。
         */
        fun readPublicTextBlocking(repo: String, path: String): String {
            val parts = repo.split("/")
            require(parts.size == 2) { "仓库格式应为 owner/repo" }
            val url = "https://raw.githubusercontent.com/${parts[0]}/${parts[1]}/master/$path"
            val req = Request.Builder().url(url).header("Cache-Control", "no-cache")
                .header("Accept", "text/plain").build()
            val http: okhttp3.Response = client.newCall(req).execute()
            http.use { resp ->
                if (!resp.isSuccessful) throw java.io.IOException("公开只读失败 HTTP ${resp.code()}")
                val body = resp.body()
                return body?.string() ?: ""
            }
        }
    }
}
