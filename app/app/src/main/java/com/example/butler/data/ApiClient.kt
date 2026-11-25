package com.example.butler.data

import com.example.butler.BuildConfig
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Query
import retrofit2.http.Body

data class Notice(
    val id: String,
    val decision_id: String,
    val task_id: String,
    val title: String,
    val body: String,
    val level: String,
    val created_at: String,
    val consumed: Boolean = false
)

data class UpdateResponse(
    val notices: List<Notice>,
    val server_time: String
)

data class TaskInfo(
    val id: String,
    val name: String,
    val enabled: Boolean,
    val cron: String,
    val next_run: String,
    val tags: List<String>
)

interface ButlerApi {
    @GET("/api/updates")
    suspend fun updates(@Query("since") since: String? = null): UpdateResponse

    @POST("/api/updates/consume")
    suspend fun consume(@Body ids: List<String>): Map<String, Any>

    @GET("/api/tasks")
    suspend fun tasks(): List<TaskInfo>

    companion object {
        fun create(): ButlerApi = Retrofit.Builder()
            .baseUrl(BuildConfig.API_BASE_URL + "/")
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(ButlerApi::class.java)
    }
}
