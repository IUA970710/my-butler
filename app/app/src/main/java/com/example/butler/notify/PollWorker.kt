package com.example.butler.notify

import android.content.Context
import android.os.SystemClock
import androidx.work.Constraints
import androidx.work.Data
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import com.example.butler.data.NoticeRepository
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import retrofit2.HttpException
import java.util.concurrent.TimeUnit

/** A76（2026-12-01 用户拍板每次出包同改）：每 5 分钟轮询云端通知（原 15 分钟）。
 *  ① 云端执行结果通知 ② 本地任务到点提醒由 AlarmManager 独立负责，两条链路互不影响。
 *  5 分钟是量化后的推荐值：最坏延迟从 15min 降到 5min；3min 边际收益低、耗电多 60%。 */
class PollWorker(appContext: Context, params: WorkerParameters) : Worker(appContext, params) {
    override fun doWork(): Result = runBlocking {
        // A275：只有闹钟触发的轮询带 slot；APP 启动/前台服务/周期轮询不带，
        // 不会意外展开二次确认链。
        val slot = inputData.getString(CloudPollReceiver.EXTRA_SLOT).orEmpty()
        val confirm = inputData.getBoolean(CloudPollReceiver.EXTRA_CONFIRM, false)
        val retryAttempt = inputData.getInt(CloudPollReceiver.EXTRA_RETRY_ATTEMPT, if (confirm) 1 else 0)
        try {
            deliverOnce(applicationContext, slot, confirm, retryAttempt)
            Result.success()
        } catch (e: Exception) {
            // 401/403/404 是永久失败（token 失效/仓库错），重试只会空耗电。
            if (e is HttpException && e.code() in setOf(401, 403, 404)) Result.failure() else Result.retry()
        }
    }

    companion object {
        private const val WORK_NAME = "butler_poll"
        private const val WORK_NOW = "butler_poll_now"
        // A358：只合并同一进程内短窗重复的无档位轮询（前台启动/回前台/周期恰好重叠），绝不拦截精确闹钟探针。
        private const val SLOTLESS_COALESCE_WINDOW_MS = 10_000L
        // 只在一次无档位拉取完整成功返回后记录；异常不记，让队列里的下一次兜底仍真实重试。
        private var lastSlotlessSuccessAt = 0L
        // A354：闹钟直投、前台协程与 WorkManager 在同一进程共享串行门槛，避免短间隔重试
        // 与恰好到点的 5 分钟轮询并发读到同一条未记账通知而重复弹窗。
        private val DELIVERY_LOCK = Mutex()

        /** A346：云端通知直接投递核心。闹钟接收器(goAsync+WakeLock)、前台服务协程与
         *  WorkManager 三条链路共用，彻底消除「所有冗余最终都汇入 WorkManager」的单点瓶颈。
         *  HyperOS/Greeze 会在 App 后台冻结 WorkManager 作业到用户打开 App 才放行，
         *  导致 06:33/08:33/08:38 精确闹钟按时响却 10:02 才批量弹三条通知。 */
        suspend fun deliverOnce(appContext: Context, slot: String = "", confirm: Boolean = false,
                                retryAttempt: Int = 0) {
            // 升级兼容：旧确认闹钟只带 confirm 不带编号，等价于第 1 次重试；主闹钟为 0。
            val attempt = if (retryAttempt > 0) retryAttempt else if (confirm) 1 else 0
            // A358：-1 是早探针判别位；它沿用主闹钟 attempt=0 的日志/审计口径，但失败绝不启动第二条重试链。
            val earlyProbe = retryAttempt < 0
            DELIVERY_LOCK.withLock {
            val monoNow = SystemClock.elapsedRealtime()
            if (slot.isBlank() && lastSlotlessSuccessAt != 0L &&
                monoNow - lastSlotlessSuccessAt < SLOTLESS_COALESCE_WINDOW_MS) {
                android.util.Log.i("PollWorker", "poll slot=- coalesced ageMs=${monoNow - lastSlotlessSuccessAt}")
                return@withLock
            }
            val repo = NoticeRepository(appContext)
            // A354：只有闹钟链带 slot。该路径先读有 nonce 的匿名 Contents API（s-maxage=60，
            // 8 秒内收尾；出错才回退 raw），前台/周期轮询仍走 raw 做独立兜底。
            val fresh = try {
                repo.fetchNew(preferFresh = slot.isNotBlank())
            } catch (e: Exception) {
                // 早探针异常只让原 +3min 主链兜底，不另起链、不重复唤醒。
                if (!earlyProbe) armNextRetry(appContext, slot, attempt)
                throw e
            }
            // A357：只记录非敏感调度元数据，便于次日按日志核对真实到点到达；不写标题/正文/token。
            android.util.Log.i("PollWorker", "poll slot=${slot.ifBlank { "-" }} attempt=$attempt retry=${retryAttempt} fresh=${fresh.size}")
            var notifyFailed = false
            if (!earlyProbe) {
                if (fresh.isNotEmpty()) {
                    // 其它路径已投递成功，撤掉可能残留的确认/重试闹钟，避免无意义再拉。
                    if (slot.isNotBlank()) runCatching { CloudPollAlarm.cancelConfirmPoll(appContext, slot) }
                } else {
                    // 拉空可能是云端还在执行或源仍陈旧：排下一次有界短间隔探针，不再只确认一次。
                    armNextRetry(appContext, slot, attempt)
                }
            }
            for (n in fresh) {
                // A316：用户勾选取消的 5 类噪音（执行回执/回执详情/窗口复核/巡检告警/
                // 历史测试串）不在通知栏弹、不写本地镜像、不发事件。但必须 markProcessed，
                // 否则 fetchNew 每轮都会把它们当新通知重复拉取（24h 窗口内）。
                if (NoticeFilter.shouldHide(n.title, n.body)) {
                    repo.markProcessed(listOf(n))
                    continue
                }
                val target = Notifier.targetForNotice(n.task_id, n.title)
                // 2026-11-27 漏弹事故：REPLACE 会取消正在跑的 worker，
                // 若取消发生在 fetchNew 之后、notify 之前，旧实现会把水位提前推走 → 永久漏弹。
                // 这里用 NonCancellable 把「弹窗 + 记账」做成一个不可打断的原子动作；
                // 记账只发生在真正 notify 成功之后，失败的下次轮询还会重试。
                try {
                    withContext(NonCancellable) {
                        // 2026-11-28：云端标题带「机会分 N」时，高分票走强提醒渠道。
                        // 用标题解析而非新增 Gson 字段，兼容旧通知条目（缺失字段不崩）。
                        val strong = runCatching {
                            val m = Regex("机会分\\s*(\\d+)").find(n.title)
                            m != null && m.groupValues[1].toInt() >= 75
                        }.getOrDefault(false)
                        Notifier.show(appContext, n.id.hashCode(), n.title, n.body,
                            createdAt = n.created_at, target = target, strong = strong)
                        android.util.Log.i("PollWorker", "delivered hash=${n.id.hashCode()} slot=${slot.ifBlank { "-" }} attempt=$attempt")
                        // A105：弹窗成功即落一条本地执行记录，保证「每个弹窗在执行动态里都有对应一条」。
                        // 用云端 n.id 作记录 id（与云端条目同源，合并时按 id 去重只剩一条）；
                        // created_at 用云端原始时间，与通知详情口径一致。写失败静默不影响投递台账。
                        com.example.butler.data.LocalNoticeStore.add(
                            appContext, n.id, n.title, n.body, n.level, n.created_at,
                            taskId = n.task_id)
                        // A107：投递成功后发信号，让执行动态页立即重算、对应报告戳立即刷新。
                        // 不依赖用户 onResume / 下一轮云同步——解决「弹窗了但动态空、戳还是旧」。
                        // emit 内部 tryEmit 不抛异常，绝不影响投递台账。
                        NoticeEventBus.emit(NoticeEvent(target, n.created_at))
                        repo.markProcessed(listOf(n))
                    }
                } catch (e: Exception) {
                    notifyFailed = true
                    android.util.Log.w("PollWorker", "notify failed for ${n.id}: ${e.message}")
                }
            }
            // 通知权限/渠道错误或系统偶发失败也不能干等 5 分钟：未记账的条目下次 fetchNew
            // 仍会返回，借同一条有界重试链再试；次数耗尽后仍由前台轮询兜底，不无限空转。
            if (earlyProbe) {
                // A358：只有确实拿到新条目且全部展示/记账成功，才收掉今天原主链并预约下一周期；
                // 拉空、异常、权限/记账失败都不动原主链，由它按原 A346/A354 契约兜底。
                if (fresh.isNotEmpty() && !notifyFailed) {
                    runCatching { CloudPollAlarm.finishEarlyDelivery(appContext, slot) }
                }
            } else if (notifyFailed) armNextRetry(appContext, slot, attempt)
            if (slot.isBlank()) lastSlotlessSuccessAt = SystemClock.elapsedRealtime()
            }
        }

        /** A354：当前是第 attempt 次（主闹钟为 0）；只把编号加一交给独立的确认闹钟段。 */
        private fun armNextRetry(appContext: Context, slot: String, attempt: Int) {
            if (slot.isBlank()) return
            val next = attempt + 1
            if (!CloudPollAlarm.hasRetry(next)) return
            runCatching { CloudPollAlarm.scheduleConfirmPoll(appContext, slot, next) }
        }

        fun schedule(context: Context) {
            // 本 worker 只做云端拉取（本地提醒由 AlarmManager 独立负责），加网络约束避免无网空转。
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED).build()
            val request = PeriodicWorkRequestBuilder<PollWorker>(5, TimeUnit.MINUTES)
                .setConstraints(constraints).build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, request
            )
        }

        /** 立即执行一次轮询（APP 启动/前台服务每 5 分钟调用）。
         *  2026-11-27 起改为 APPEND_OR_REPLACE：REPLACE 会掐掉正在投递通知的 worker，
         *  造成"执行动态有、通知栏没有"。追加不打断在跑的那次，重复触发由投递台账去重。 */
        fun triggerNow(context: Context, slot: String = "", confirm: Boolean = false,
                       retryAttempt: Int = 0) {
            val constraints = Constraints.Builder()
                .setRequiredNetworkType(NetworkType.CONNECTED).build()
            val input = Data.Builder()
                .putString(CloudPollReceiver.EXTRA_SLOT, slot)
                .putBoolean(CloudPollReceiver.EXTRA_CONFIRM, confirm)
                .putInt(CloudPollReceiver.EXTRA_RETRY_ATTEMPT, retryAttempt)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                WORK_NOW, ExistingWorkPolicy.APPEND_OR_REPLACE,
                OneTimeWorkRequestBuilder<PollWorker>()
                    .setInputData(input)
                    .setConstraints(constraints)
                    .build()
            )
        }
    }
}
