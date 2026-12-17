package com.example.butler.notify

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/**
 * A107（2026-12-02 P0）：通知投递成功后的进程内事件总线。
 *
 * 为什么需要它：A105 让 PollWorker 弹窗后写一条 LocalNoticeStore 执行记录，
 * 但执行动态页只在 onResume / 云同步完成时重算（可见性靠 `resumeSignal`）。
 * 通知在后台到达时页面不在前台，用户点开 APP 的 onResume 重算可能早于
 * PollWorker 的异步投递完成 → 看到"弹窗了但执行动态空"，过几秒云同步
 * 完成才出现（用户实测的"延迟"）。本总线让投递完成主动发一次信号，
 * UI 收到即重算，不依赖用户动作或下一轮云同步。
 *
 * 用 replay=0 的 SharedFlow：事件是"刚发生的一次投递"，只在订阅者活跃时
 * 触达；APP 未打开时发事件无人接收也无妨——用户打开时 onResume 仍会
 * 重算 + triggerNow 补拉，不会漏（A76/A98 兜底不变）。
 */
object NoticeEventBus {
    private val _events = MutableSharedFlow<NoticeEvent>(extraBufferCapacity = 8)
    val events: SharedFlow<NoticeEvent> = _events.asSharedFlow()

    /** 通知投递成功（已弹窗 + 已写执行记录）后调用，绝不抛异常影响投递台账。 */
    fun emit(event: NoticeEvent) {
        _events.tryEmit(event)
    }
}

/** target 复用 Notifier.targetForTitle 的口径：etf / flight / weather / flight_return / 空。 */
data class NoticeEvent(
    val target: String,
    val createdAt: String
)
