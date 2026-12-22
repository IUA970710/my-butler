package com.example.butler.autobook

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings

/**
 * HyperOS / MIUI 后台防冻结（本机系统设置，不联网、不改财务数据）。
 *
 * 真机取证（2026-12-23）：衡序切到中国银行后 0.3 秒，系统 GreezeManager 就把 uid 10365
 * 标成冻结（`iso uid:10365 p:[24612] :true`），无障碍事件、前台轮询、Looper 全部停摆，
 * 直到 2.5 分钟后清后台 `THAW uid=10365 reason: Excute Service` 才恢复，导致「手动进目标页
 * 始终没反应，助手 adb 切却能成功」。加入电池优化白名单（Doze whitelist）后，真机在同场景
 * 持续存活 75 秒以上并正常轮询抓取，冻结日志消失。
 */
object AutoBookKeepAlive {

    /** 是否已加入系统电池优化白名单（小米/OPPO/vivo 等国产 ROM 据此豁免后台冻结）。 */
    fun ignoringBattery(ctx: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return true
        return try {
            val pm = ctx.getSystemService(Context.POWER_SERVICE) as PowerManager
            pm.isIgnoringBatteryOptimizations(ctx.packageName)
        } catch (_: Exception) { false }
    }

    /** 请求加入电池优化白名单；系统弹窗不可用时退回电池优化列表页。返回是否成功拉起。 */
    fun requestBatteryWhitelist(ctx: Context): Boolean {
        if (ignoringBattery(ctx)) return true
        return try {
            ctx.startActivity(
                Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                    Uri.parse("package:${ctx.packageName}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
            true
        } catch (_: Exception) {
            try {
                ctx.startActivity(
                    Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                )
                true
            } catch (_: Exception) { false }
        }
    }

    /** 小米/红米自启动管理页；非 MIUI 或入口不存在时回退应用详情。 */
    fun openAutoStart(ctx: Context): Boolean {
        val candidates = listOf(
            Intent().setComponent(ComponentName(
                "com.miui.securitycenter", "com.miui.permcenter.autostart.AutoStartManagementActivity")),
            Intent("miui.intent.action.OP_AUTO_START")
        )
        for (raw in candidates) {
            try {
                ctx.startActivity(raw.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                return true
            } catch (_: Exception) { }
        }
        return openAppDetails(ctx)
    }

    fun openAppDetails(ctx: Context): Boolean = try {
        ctx.startActivity(
            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:${ctx.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        )
        true
    } catch (_: Exception) { false }
}
