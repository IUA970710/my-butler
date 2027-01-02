package com.example.butler.presentation.report

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.butler.data.CloudData

/** 结果页报告来源/降级标记展示状态；刷新与手势仍由界面和 AppRootController 驱动。 */
internal class ReportStatusPresenter(private val context: Context) {
    var reportMetaState by mutableStateOf(CloudData.reportMeta("weather")); private set
    var channelDegraded by mutableStateOf(false); private set
    val metaEpoch: Int get() = CloudData.metaEpoch()

    fun refresh(activeKey: String, isFlightPage: Boolean) {
        reportMetaState = CloudData.reportMeta(activeKey)
        channelDegraded = isFlightPage && CloudData.channelDegraded(context, activeKey)
    }
}
