package com.example.butler.data

/**
 * 健康数据扩展契约（预留层，未接入运行时）。
 *
 * 设计原则：
 * - 身体数据缺省为空，绝不臆测年龄/身高/体重；
 * - 一次记录同时兼容拍照（photoRef）与勾选（items）两种录入方式；
 * - 建议必须携带 evidenceIds，前端只输出最优一条。
 *
 * 后续新增「饮食/训练记录、身体数据监测、补剂提醒」时在此扩展，
 * 不改动现有 CloudData / NoticeRepository 的既有字段与拉取流程。
 */

/** 一条权威依据（文献/实验/机构指南）。 */
data class EvidenceRef(
    val id: String,
    val source: String,
    val url: String = "",
    val published: String = "",
    val strength: String = "moderate", // high | moderate | low | insufficient
    val summary: String = ""           // 可仅开发期可见
)

/** 量身定制所需的身体档案；缺省留空。 */
data class BodyProfile(
    val age: Int? = null,
    val sex: String = "",
    val heightCm: Double? = null,
    val weightKg: Double? = null,
    val goal: String = "",             // fat_loss | endurance | strength | ...
    val conditions: List<String> = emptyList(),
    val updatedAt: String = ""
)

/** 一次饮食 / 训练 / 身体指标记录。 */
data class HealthLog(
    val id: String,
    val kind: String,                  // meal | workout | body_metric
    val loggedAt: String,
    val category: String = "",         // strength | cardio | protein | supplement
    val items: List<String> = emptyList(),
    val photoRef: String = "",
    val amount: Double? = null,
    val unit: String = "",
    val note: String = ""
)

/** 前端唯一输出物；evidenceIds 供开发期追溯，可不展示。 */
data class Advice(
    val id: String,
    val title: String,
    val body: String,
    val level: String = "info",
    val evidenceIds: List<String> = emptyList(),
    val score: Double = 0.0,
    val createdAt: String = ""
)
