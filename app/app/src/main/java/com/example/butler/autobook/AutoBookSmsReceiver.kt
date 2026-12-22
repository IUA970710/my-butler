package com.example.butler.autobook

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import com.example.butler.data.AssetStore
import java.util.concurrent.Executors

/**
 * 可选银行短信解析（默认关闭，需在自动记账设置页显式开启）。
 * 仅本地匹配，不上传；解析链路与读屏完全共用 [AutoBookRules] 与去重/撤销闭环。
 */
class AutoBookSmsReceiver : BroadcastReceiver() {
    companion object {
        private val WORKER = Executors.newSingleThreadExecutor { r ->
            Thread(r, "butler-autobook-sms").apply { priority = Thread.MIN_PRIORITY }
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return
        if (!AutoBookStore.isEnabled(context) || !AutoBookStore.config(context).smsEnabled) return
        val messages = try { Telephony.Sms.Intents.getMessagesFromIntent(intent) } catch (_: Exception) { return }
        if (messages.isNullOrEmpty()) return
        val body = messages.joinToString("\n") { it.messageBody.orEmpty() }
        if (body.isBlank()) return
        val appCtx = context.applicationContext
        val pending = goAsync()
        WORKER.execute {
            try {
                val lines = body.lines().map { it.trim() }.filter { it.isNotEmpty() }
                val refs = AssetStore.load(appCtx).map { AccountRef(it.name, it.amount, it.group) }
                val cfg = AutoBookStore.config(appCtx)
                val res = AutoBookRules.analyze(lines, AutoBookRules.SMS_PACKAGE, refs, cfg.minConfidence)
                if (res.ok && res.txn != null) {
                    val commit = AutoBookStore.commit(appCtx, res.txn)
                    if (!commit.committed) AutoBookStore.recordSkipped(appCtx, AutoBookRules.SMS_PACKAGE, commit.reason, body.take(240))
                } else {
                    AutoBookStore.recordSkipped(appCtx, AutoBookRules.SMS_PACKAGE, res.reason, body.take(240))
                }
            } catch (e: Exception) {
                AutoBookStore.recordSkipped(appCtx, AutoBookRules.SMS_PACKAGE, "短信解析异常: ${e.message}", "")
            } finally {
                try { pending.finish() } catch (_: Exception) { }
            }
        }
    }
}
