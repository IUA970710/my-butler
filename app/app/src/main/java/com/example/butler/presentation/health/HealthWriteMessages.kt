package com.example.butler.presentation.health

import com.example.butler.health.HealthWriteResult

/** 健康写盘结果的唯一展示映射；功能层与界面共用，避免界面各自抄一份提示。OK 返回 null。 */
internal fun healthWriteMessage(result: HealthWriteResult, noun: String, action: String): String? = when (result) {
    HealthWriteResult.OK -> null
    HealthWriteResult.LIMIT_REACHED -> "${noun}已达上限，请先删除不需要的条目再保存"
    HealthWriteResult.FAILED -> "${action}失败，本机数据未改动，请重试"
}
