package com.example.butler.data

import kotlinx.coroutines.runBlocking
import retrofit2.Response
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/** GitHub Contents API 返回的文件对象，content 为 base64 编码。 */
data class GithubContent(
    val name: String,
    val path: String,
    val sha: String,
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

    /** 写入/更新文件内容。body 用 Map 以便按需省略 sha（新建文件时无 sha）。 */
    @PUT("repos/{owner}/{repo}/contents/{path}")
    suspend fun putContent(
        @Header("Authorization") auth: String,
        @Header("Accept") accept: String,
        @Header("X-GitHub-Api-Version") version: String,
        @Path("owner") owner: String,
        @Path("repo") repo: String,
        @Path(value = "path", encoded = true) path: String,
        @Body body: Map<String, Any>
    ): Response<GithubContent>

    companion object {
        private const val ACCEPT = "application/vnd.github+json"
        private const val VERSION = "2022-11-28"

        /** 全局单例：复用 OkHttp 连接池与线程池，避免每次请求重建 Retrofit 带来的握手开销。 */
        private val instance: GitHubApi by lazy {
            Retrofit.Builder()
                .baseUrl("https://api.github.com/")
                .addConverterFactory(GsonConverterFactory.create())
                .build()
                .create(GitHubApi::class.java)
        }

        fun create(): GitHubApi = instance

        suspend fun readContent(token: String, repo: String, path: String): GithubContent {
            val parts = repo.split("/")
            require(parts.size == 2) { "仓库格式应为 owner/repo" }
            return create().getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], path)
        }

        /** 阻塞式读取，供已在 IO 线程执行的调用方使用。 */
        fun readContentBlocking(token: String, repo: String, path: String): GithubContent =
            runBlocking { readContent(token, repo, path) }
    }
}
