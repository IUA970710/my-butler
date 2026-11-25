package com.example.butler.data

import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.GET
import retrofit2.http.Header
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

    companion object {
        fun create(): GitHubApi = Retrofit.Builder()
            .baseUrl("https://api.github.com/")
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(GitHubApi::class.java)
    }
}
