# -*- coding: utf-8 -*-
"""自动记账隔离与零回归守卫（子任务对话专项）。

锁定五条硬约束：
1) 独立本机存储键 butler_autobook_v1，不碰 AssetStore 存储键与 totals()；
2) 无障碍服务只读屏，禁止 performAction / performGlobalAction；
3)  Manifest 必须声明 BIND_ACCESSIBILITY_SERVICE 与 @xml/auto_book_service；
4) 落账必须过去重与"账户已存在"校验，撤销必须写回反向 delta；
5) 财务入口只是新增按钮 + ON_RESUME 刷新，既有 5 页 Pager / 报告组 / 键盘零改动。
"""
import re
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KT = ROOT / "app/app/src/main/java/com/example/butler"
AB = KT / "autobook"
MANIFEST = ROOT / "app/app/src/main/AndroidManifest.xml"
SCREEN = KT / "ui/ScreensFinance.kt"
STORE = KT / "data/AssetStore.kt"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p) or getattr(p, 'name', '') in {'AutoBookSettingsScreen.kt', 'ScreensFinance.kt'}:
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_autobook_storage_isolated_from_asset_store():
    store = _s(AB / "AutoBookStore.kt")
    assert 'PREF = "butler_autobook_v1"' in store
    # 落账改为可恢复事务：仍只通过 AssetStore 的公开接口改余额/截止日，不直接碰其存储键。
    assert 'AssetStore.saveRawSync(ctx, itemsRaw, asof)' in store
    assert 'AssetStore.serialize(updated' in store
    assert 'AssetStore.reset(' not in store
    assert 'butler_assets_v1' not in store
    # AssetStore 本体逐字不动：存储键与 totals 口径保持已验证基线
    asset = _s(STORE)
    assert 'PREF = "butler_assets_v1"' in asset
    assert 'fun totals(items: List<Item>): Triple<Double, Double, Double>' in asset


def test_accessibility_service_is_read_only():
    svc = _s(AB / "AutoBookService.kt")
    assert 'AccessibilityService' in svc
    assert 'performAction(' not in svc and 'performGlobalAction(' not in svc
    assert 'canPerformGestures="false"' in _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")


def test_manifest_declares_accessibility_service_and_sms():
    m = _s(MANIFEST)
    assert 'android:name=".autobook.AutoBookService"' in m
    assert 'android:permission="android.permission.BIND_ACCESSIBILITY_SERVICE"' in m
    assert 'android:resource="@xml/auto_book_service"' in m
    assert 'android:name=".autobook.AutoBookSmsReceiver"' in m
    assert 'android:name=".ui.AutoBookSettingsActivity"' in m


def test_commit_has_dedup_and_account_guard_and_revoke_rolls_back():
    store = _s(AB / "AutoBookStore.kt")
    assert 'it.dedupKey == txn.dedupKey' in store
    assert 'AutoBookRules.deltasApplyCleanly(' in store
    assert 'item.copy(amount = round2(item.amount + d))' in store
    assert 'item.copy(amount = round2(item.amount - d))' in store
    assert 'it.copy(revoked = true)' in store


def test_finance_entry_additive_only():
    scr = _s(SCREEN)
    assert 'AutoBookSettingsActivity::class.java' in scr
    assert 'Lifecycle.Event.ON_RESUME' in scr
    assert 'AutoBookStore.revision(ctx)' in scr
    # 既有零回归锚点
    assert 'pageCount = { 2 }' in scr
    assert 'listOf("资产总览", "投资净值")' in scr
    assert 'AmountEditorDialog(' in scr and 'AddAccountDialog(' in scr

def test_guard_fails_when_readonly_service_gains_click_injection():
    """故障注入：只读屏服务若被改成可模拟点击，守卫必须变红。"""
    ok = _s(AB / "AutoBookService.kt")
    assert 'performAction(' not in ok
    broken = ok + "\nfun injected() { performAction(null) }\n"
    try:
        assert 'performAction(' not in broken, "只读屏被破坏"
    except AssertionError:
        return  # 守卫正确拦截
    raise AssertionError("故障注入未被识别：守卫是假绿")


def test_guard_fails_when_asset_store_key_touched():
    """故障注入：autobook 若写入 AssetStore 存储键，守卫必须变红。"""
    ok = _s(AB / "AutoBookStore.kt")
    assert 'butler_assets_v1' not in ok
    broken = ok + '\n// butler_assets_v1\n'
    try:
        assert 'butler_assets_v1' not in broken, "存储键被污染"
    except AssertionError:
        return
    raise AssertionError("故障注入未被识别：守卫是假绿")


def test_financial_data_stays_local_only():
    """安全红线：所有财务数据仅存本机，不监听通知栏、不自动拉取、不上传。"""
    all_autobook = "\n".join(_s(p) for p in AB.glob("*.kt"))
    for banned in ("NotificationListenerService", "BIND_NOTIFICATION_LISTENER_SERVICE",
                   "HttpURLConnection", "OkHttpClient", "URL(", "HttpClient",
                   "Retrofit", "Firebase", "upload", "Socket("):
        assert banned not in all_autobook, f"自动记账不应包含 {banned}"
    store = _s(AB / "AutoBookStore.kt")
    assert 'PREF = "butler_autobook_v1"' in store
    assert 'Context.MODE_PRIVATE' in store
    assert 'SQLite' not in store
    manifest = _s(MANIFEST)
    assert 'BIND_NOTIFICATION_LISTENER_SERVICE' not in manifest


def test_snapshot_capture_and_manual_account_scope():
    """六类金融页资产/收益/待还抓屏 + 抓取提示 + 9/5 双重过滤 + 消费统计。"""
    snap = _s(AB / "AutoBookSnapshot.kt")
    for pkg in ("com.eg.android.AlipayGphone", "com.eastmoney.android.berlin",
                "com.chinamworld.bocmbci", "com.sankuai.meituan",
                "com.jingdong.app.mall", "com.ss.android.ugc.aweme"):
        assert f'"{pkg}"' in snap, f"缺少快照规则 {pkg}"
    assert '总资产(元)' in snap and '全部待还' in snap and '全部账单' in snap
    assert 'PROFIT_SNAPSHOT' in snap
    assert 'fun findAnchor(' in snap, '锚点必须长匹配优先并排除按钮噪声'
    assert 'abs(c.y - anchor.y) <= 220' in snap, '遮蔽检测必须限定锚点附近，禁止全页一票否决'
    assert 'normalizeSpokenAmount(' in snap, 'H5 语音化「点」金额必须归一化'
    assert '折算人民币' in snap, '锚点行中文描述前缀必须剥离'
    assert 'isCountUnit(' in snap, '必须排除「2 份」这类计数数字，禁止当成总资产'
    assert 'c.x - anchor.x <= rule.rightAlignMaxPx' in snap and 'rightAlignMaxPx: Int = 320' in snap, '同行右侧金额必须限定水平距离，禁止误读远端列'
    assert '(sameRow + below).distinct()' in snap, '同行与下一行同列金额必须合并判歧义'
    models = _s(AB / "AutoBookModels.kt")
    assert 'fun normalizeSpokenAmount(' in models
    rules = _s(AB / "AutoBookRules.kt")
    assert 'normalizeSpokenAmount(line)' in rules, '支付页同类语音化金额必须同步兼容'
    svc = _s(AB / "AutoBookService.kt")
    assert 'AutoBookSnapshot.analyzeCapture(' in svc
    assert 'sortedWith(compareBy<CaptureLine>' in svc, '节点采集必须归一化为屏幕阅读顺序'
    assert 'fun windowRoot(' in svc and 'cur?.parent' in svc, '局部事件源必须上溯到窗口根，避免只读到 8 个 tab 节点'
    assert 'fun pickRicherRoot(' in svc and 'w.root' in svc, 'HyperOS 下必须从 windows 列表按包名选文本最全的窗口根'
    assert '窗口列表兜底' in svc and svc.index('val richer = pickRicherRoot(probe.pkg, null)') < svc.index('trace("拒读非目标窗口"'), 'root 与 source 均非目标包时必须先从 windows 列表按严格包名兜底，禁止直接拒读'
    assert 'MAX_DEPTH = 64' in svc and 'MAX_NODES = 1200' in svc, 'H5/WebView 深层金额节点必须放宽采集深度与节点上限'
    overlay = _s(AB / "AutoBookOverlay.kt")
    assert '衡序正在抓取' in overlay
    assert 'lastHintMs' in overlay, '抓取提示必须按 App 节流去重，禁止重复弹出'
    assert 'hintLimiter' in svc, 'Toast 提示必须节流去重'
    assert 'showReceipt("✓ 衡序已记账 ¥${money(txn.amount)}"' in svc, '回执必须显示金额，禁止改成无金额的状态提示'
    assert 'ACCEPT_GAP_MS = 150L' in svc and 'POLL_INTERVAL_MS = 800L' in svc, '抓取节流与轮询间隔必须压到最短'
    assert 'AutoBookStore.autoAccountNames(' in svc
    store = _s(AB / "AutoBookStore.kt")
    assert '目标账户不在自动记账范围' in store
    assert 'fun expenseStats(' in store
    assert 'DEFAULT_MANUAL_ACCOUNTS' in store
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert '自动账户范围' in screen and '消费支出统计' in screen
    assert '抓取时弹出小提示' in screen


def test_overlay_uses_dual_channel_with_toast_fallback():
    """悬浮回执：无障碍专属层优先，SAW 回退，支付保护拦截时 Toast 兜底；只读不变。"""
    overlay = _s(AB / "AutoBookOverlay.kt")
    assert 'TYPE_ACCESSIBILITY_OVERLAY' in overlay
    assert 'TYPE_APPLICATION_OVERLAY' in overlay
    assert 'Settings.canDrawOverlays(' in overlay
    assert 'toastFallback(' in overlay
    assert 'FLAG_NOT_TOUCHABLE' not in overlay
    assert 'IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS' in overlay
    assert 'android.permission.SYSTEM_ALERT_WINDOW' in _s(MANIFEST)
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert 'ACTION_MANAGE_OVERLAY_PERMISSION' in screen
    assert '支付保护' in screen


def test_window_gate_prevents_cross_window_misread():
    """事件窗口与目标窗口双校验：不把衡序自身页面/桌面弹窗当目标 App 证据。"""
    assert (AB / "AutoBookWindowGate.kt").exists()
    gate = _s(AB / "AutoBookWindowGate.kt")
    assert 'fun matches(' in gate and 'fun isNoisePackage(' in gate
    assert 'fun sameApp(' in gate
    svc = _s(AB / "AutoBookService.kt")
    assert 'AutoBookWindowGate.matches(' in svc
    assert 'AutoBookWindowGate.sameApp(' in svc
    assert 'AutoBookWindowGate.isNoisePackage(' in svc
    assert 'rootInActiveWindow' in svc and 'WINDOW_RETRY_MS' in svc
    assert 'val source = try { event.source }' in svc
    assert '改用事件源窗口' in svc
    assert 'probeToken' not in svc, '禁止自增 token 作废重试链导致持续变化时永远静默'
    assert 'trace("事件"' in svc, '事件入口必须留轨迹'
    assert 'fun startForegroundProbe(' in svc and 'fun probeForeground(' in svc, 'HyperOS 漏派发目标 App 事件时必须有前台窗口轮询兜底'
    assert 'AccessibilityWindowInfo.TYPE_APPLICATION' in svc and 'trace("前台轮询"' in svc
    assert 'clearCache()' in svc, 'API 33+ 读取前必须清 WebView 陈旧节点缓存'
    assert 'TYPE_WINDOWS_CHANGED' in svc and 'typeWindowsChanged' in _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")
    assert 'flagDefault' in _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")


def test_settings_switches_refresh_immediately():
    """三个开关点击当页即时回显：所有配置 setter 递增 revision + 独立 Compose state。"""
    store = _s(AB / "AutoBookStore.kt")
    for fn in ("setEnabled", "setToastEnabled", "setSmsEnabled", "setMinConfidence",
               "setOverlayEnabled", "setConfirmBeforeCommit", "setPackages", "setManualAccounts"):
        start = store.find(f"fun {fn}(")
        assert start >= 0, f"缺少 {fn}"
        end = store.find("\n    fun ", start + 1)
        assert 'bumpRevision(ctx)' in store[start:end if end > 0 else None], f"{fn} 未递增 revision"
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    for state in ("var enabledOn by mutableStateOf", "var toastOn by mutableStateOf", "var smsOn by mutableStateOf",
                  "var overlayOn by mutableStateOf", "var confirmOn by mutableStateOf"):
        assert state in screen
    assert '悬浮回执与确认记账' in screen
    assert '先确认再落账' in screen


def test_diagnostics_never_silent_on_capture_failure():
    """抓屏失败必须写诊断并提示，不再静默盲调；限流不吞页面加载期。"""
    svc = _s(AB / "AutoBookService.kt")
    assert 'recordSkippedOnce(' in svc
    assert 'showDiagnosis(' in svc
    assert '未读到窗口节点' in svc
    assert 'COLLECT_GAP_MS' in svc and 'fineAllow(' in svc
    assert 'showReceipt(' in svc and 'showConfirm(' in svc
    assert 'AutoBookStore.recordTrace(' in svc
    store = _s(AB / "AutoBookStore.kt")
    assert 'fun recordTrace(' in store and 'fun loadTrace(' in store
    assert 'KEY_SNAPSHOT_MIGRATED_V3' in store
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert '服务运行诊断' in screen and 'AutoBookStore.loadTrace(' in screen


def test_target_anchor_bypasses_fine_allow_throttle():
    """真机根因：加载期高频事件耗尽 12次/分钟配额，目标页 31 节点被节流吞掉。
    命中六类快照锚点的目标页必须绕过 fineAllow 配额与 5s 同签名节流，只保留 150ms 硬间隔。"""
    svc = _s(AB / "AutoBookService.kt")
    start = svc.find("private fun handleCapture(")
    assert start >= 0, "缺少 handleCapture"
    body = svc[start:]
    anchor = body.find("AutoBookSnapshot.hasBalanceAnchor(")
    throttle = body.find("if (!onTargetPage && !fineAllow(")
    assert anchor >= 0 and throttle > anchor, "目标锚点判定必须在节流之前且参与放行"
    assert "if (onTargetPage)" in body and "ACCEPT_GAP_MS" in body, "目标页仍需 150ms 硬间隔"
    snap = _s(AB / "AutoBookSnapshot.kt")
    assert "fun hasBalanceAnchor(" in snap and "findAnchor(clean, it.balanceAnchors, it.anchorExcludes)" in snap



def test_hyperos_greeze_keepalive_and_nonblocking_capture():
    """真机根因：HyperOS GreezeManager 在切到中国银行 0.3s 后冻结 uid 10365，无障碍/轮询停摆 151s，
    手动进目标页永远无反应；修复 = 电池优化白名单 + 所有无障碍 IPC 离开主线程并带看门狗/过期丢弃。"""
    keep = _s(AB / "AutoBookKeepAlive.kt")
    assert 'isIgnoringBatteryOptimizations(' in keep and 'ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS' in keep
    assert 'REQUEST_IGNORE_BATTERY_OPTIMIZATIONS' in _s(MANIFEST)
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert '后台防冻结' in screen and 'AutoBookKeepAlive.ignoringBattery(' in screen
    assert 'AutoBookKeepAlive.requestBatteryWhitelist(' in screen
    svc = _s(AB / "AutoBookService.kt")
    assert 'private val ipcPool' in svc and 'fun runIpcGuarded(' in svc, '节点/窗口 IPC 必须有界后台执行'
    assert 'fun scheduleVerify(' in svc and 'scheduleVerify(probe, WINDOW_RETRY_MS)' in svc
    assert 'captureHandler.postDelayed({ verifyAndCapture(probe) }' not in svc, '主线程禁止直接跑节点校验 IPC'
    assert 'STALE_CAPTURE_MS' in svc and '过期抓取丢弃' in svc, '迟到结果必须丢弃，禁止冻结解除后迟到落账'
    assert '余额已对齐' in svc, 'delta=0 目标页应记余额已对齐，不误写未命中锚点'
    assert 'NotificationListenerService' not in keep and 'HttpURLConnection' not in keep


def test_finance_amount_editor_can_switch_auto_manual():
    """财务统计页改金额时，自动账户会被目标页校准覆盖；金额编辑弹窗内必须可直接切「手动/自动」，
    与设置页共用 AutoBookStore.manualAccounts 名单。"""
    fin = _s(KT / "ui/ScreensFinance.kt")
    assert "fun AmountEditorDialog(" in fin
    start = fin.find("fun AmountEditorDialog(")
    body = fin[start:]
    assert "manual: Boolean" in body and "onToggleManual: () -> Unit" in body
    assert "AutoBookStore.manualAccounts(ctx)" in fin and "AutoBookStore.setManualAccounts(ctx, next)" in fin
    assert "改为手动 ›" in body and "改为自动 ›" in body
    assert "手动账户 · 不会被自动校准覆盖" in body and "自动账户 · 目标页会校准余额" in body


def test_multi_account_snapshot_rules_and_manual_defaults():
    """微信钱包（零钱+零钱通）、花呗总计账单、京东账户设置「我的账单」两处，
    均可自动校准且仍是自动账户（可经财务页弹窗切手动编辑）。"""
    snap = _s(AB / "AutoBookSnapshot.kt")
    assert "fun rulesFor(" in snap and "for (rule in rules)" in snap
    for acc in ('"微信零钱"', '"微信零钱通"', '"花呗"', '"我的账单"', '"全部待还(元)"'):
        assert acc in snap, f"缺少目标账户/锚点 {acc}"
    assert "anchorExcludes" in snap and "belowOnlyAnchors" in snap
    assert "rightAlignMaxPx = 900" in snap
    models = _s(AB / "AutoBookModels.kt")
    assert 'DEFAULT_MANUAL_ACCOUNTS: Set<String> = setOf("出租屋押金", "现金")' in models
    a11y = _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")
    assert "feedbackGeneric|feedbackSpoken" in a11y


def test_finance_amount_edit_survives_resume_reload():
    """财务页金额/改名/删除不能依赖对象引用 ===：ON_RESUME 重载列表后引用会换掉，
    导致点确定静默失效；revision 观察者必须读最新状态，避免每次 resume 误重载。"""
    fin = _s(KT / "ui/ScreensFinance.kt")
    assert "if (rev != autoBookRevision)" in fin, "revision 观察者必须读最新状态，避免每次 resume 误重载"
    assert "if (it.name == item.name)" in fin
    assert "it === item" not in fin, "金额/改名保存禁止按对象引用匹配"
    assert "assetItems.filterNot { it.name == item.name }" in fin
    assert "AssetStore.save(ctx, next); AssetStore.saveAsOf(ctx, nextAsOf)" in fin


def test_receipt_3000ms_and_eastmoney_non_trading_hours_only():
    """悬浮回执停留 3 秒；东方财富仅在 A 股非交易时段抓取，避免交易时段实时价格波动反复校准。"""
    ov = _s(AB / "AutoBookOverlay.kt")
    start = ov.find("fun showReceipt(")
    end = ov.find("fun showConfirm(", start)
    body = ov[start:end]
    assert "3_000L" in body and "10_000L" not in body and "1_500L" not in body, "回执必须 3 秒自动消失"
    assert "3 秒自动消失" in ov
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert "3 秒回执" in screen and "东方财富仅在非交易时段" in screen
    hours = _s(AB / "AutoBookMarketHours.kt")
    assert "fun isTradingHours(" in hours and "Asia/Shanghai" in hours
    assert "MORNING_OPEN = 9 * 60 + 30" in hours and "MORNING_CLOSE = 11 * 60 + 30" in hours
    assert "AFTERNOON_OPEN = 13 * 60" in hours and "AFTERNOON_CLOSE = 15 * 60" in hours
    svc = _s(AB / "AutoBookService.kt")
    assert "AutoBookMarketHours.EAST_MONEY_PKG && AutoBookMarketHours.isTradingHours()" in svc
    cap = svc.find("private fun handleCapture(")
    assert cap < svc.find("AutoBookMarketHours.isTradingHours()", cap), \
        "handleCapture 入口仍需交易时段判断"
    assert svc.find("AutoBookMarketHours.isTradingHours()") < svc.find("collectLines(focusedRoot)"), \
        "交易时段判断必须在读屏遍历之前"
    assert "交易时段暂停校准" in svc


def test_meituan_waimai_real_package_has_consumption_profile():
    """真机美团外卖包 takeoutnew 必须同时有消费规则与月付快照规则，避免只校准余额不记流水。"""
    rules = _s(AB / "AutoBookRules.kt")
    assert 'AppProfile("com.sankuai.meituan.takeoutnew", "美团外卖"' in rules
    assert '"支付成功"' in rules and '"订单已支付"' in rules
    snapshot = _s(AB / "AutoBookSnapshot.kt")
    assert 'SnapshotRule(\n            "com.sankuai.meituan.takeoutnew", "美团月付"' in snapshot
    assert '"美团月付" to "美团月付"' in rules
    # 真机支付成功页把「支付优惠」与「-¥0.01」拆成独立节点，负号优惠行不能与实付金额竞争。
    assert "NEGATIVE_AMOUNT_RX" in rules and "discountCandidates" in rules and "lastDiscountLine" in rules
    svc = _s(AB / "AutoBookService.kt")
    assert "val reason = fail ?: result.reason" in svc
    store = _s(AB / "AutoBookStore.kt")
    assert "KEY_LAST_COMMIT_SIG" in store and "lastCommitSig" in store
    assert "同页已记账" in svc and "AutoBookRules.evidenceOf(lines)" in svc


def test_expense_stats_show_percentage_and_category_details():
    """消费支出统计必须有占比百分比与按分类明细金额，餐饮商户/菜品进入流水商户字段。"""
    models = _s(AB / "AutoBookModels.kt")
    assert "val items: List<AutoTxn> = emptyList()" in models
    store = _s(AB / "AutoBookStore.kt")
    assert "active.sortedByDescending { it.ts }" in store
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert '"%.1f%%"' in screen and "stats.items.filter { it.category == cat }" in screen
    rules = _s(AB / "AutoBookRules.kt")
    assert 'classify("$joined | ${profile.label}", kind)' in rules
    assert "private fun extractDishSummary(" in rules


def test_delivery_eta_island_persistent_and_shop_dish_backfill():
    """送达时间灵动岛：A/B 双区收起态 + 深色大卡展开态，本机持久化、不监听通知栏、菜品回填流水。"""
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    assert "AFTER_ETA_KEEP_MS = 10 * 60_000L" in eta
    assert "预计\\s*(\\d{1,2})" in eta and "ORDER_STATE" in eta
    island = _s(AB / "AutoBookEtaIsland.kt")
    assert "TYPE_ACCESSIBILITY_OVERLAY" in island and "TYPE_APPLICATION_OVERLAY" in island
    assert "cornerRadii" in island and "progressFill" in island and "cardDetails" in island
    # 无按钮关闭：横向轻滑主动关闭 + 单击展开/收起，关闭后抑制同订单读屏复活
    assert "attachGesture(" in island and "dismissCurrent()" in island
    assert "MotionEvent.ACTION_MOVE" in island and "dragTarget.translationX" in island
    svc = _s(AB / "AutoBookService.kt")
    assert "etaIsland = AutoBookEtaIsland(" in svc and "onRecognize = { requestIslandMealRecognition() }" in svc
    assert "observeDeliveryEta(" in svc
    # 2026-12-30 复审P1：关闭/终态墓碑必须跨Store清缓存，不能只比较会被重新计算的etaKey。
    assert "dismissedFollow = AutoBookDeliveryEta.FollowGuard()" in svc and "dismissedFollow.suppress(" in svc and "dismissedFollow.shouldSuppress(partial, now)" in svc and "private fun etaKey(eta: DeliveryEta)" in svc
    assert "dismissedEtaKey" not in svc and "class FollowGuard" in _s(AB / "AutoBookDeliveryEta.kt")
    store = _s(AB / "AutoBookStore.kt")
    assert "KEY_ETA" in store and "attachMerchantToRecentTxn" in store
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert "送达时间灵动岛（顶部常驻）" in screen


def test_formal_island_scan_button_is_manual_only_trusted_and_never_touches_money():
    """正式灵动岛：自动ETA只画进度；金色按钮仅触发当前屏手动识别，可信才回填，不写金额余额，不猜不假绿。"""
    island = _s(AB / "AutoBookEtaIsland.kt")
    ui = _s(AB / "AutoBookIslandMealUi.kt")
    svc = _s(AB / "AutoBookService.kt")
    probe = _s(AB / "AutoBookMealProbe.kt")
    own_filter = _s(AB / "AutoBookOwnUiFilter.kt")
    quality = _s(AB / "AutoBookMerchantQuality.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert "pillB" not in island and "eta.shop.take" not in island, "收起态右区旧店名/截断文案必须彻底移除"
    render = island[island.find("private fun render(eta"):island.find("@SuppressLint(\"ClickableViewAccessibility\")", island.find("private fun render(eta"))]
    assert render and "eta.shop" not in render and "eta.dish" not in render, "正常渲染绝不读取自动ETA店菜"
    assert "mealUi.detailsText" in render and "mealUi.status" in render and "renderButton()" in render
    assert "button.text = mealUi.buttonLabel" in island, "渲染段通过同一个状态机刷新按钮文案"
    assert "card?.visibility = if (mealUi.detailsExpanded)" in render
    assert 'roundBg("#FFE7C44A", 12)' in island and 'text("识别明细", 12, "#FF211A06", true)' in island
    assert 'setCompoundDrawablesWithIntrinsicBounds(ScanGlyphDrawable()' in island and "private inner class ScanGlyphDrawable : Drawable()" in island
    assert 'setOnClickListener {' in island and 'if (!mealUi.isBusy) onRecognize()' in island
    assert "attachGesture(tb, dragTarget = pill, tapButton = true)" in island and "attachGesture(pill)" in island, "按钮独立消费点击，横滑仍拖动整个胶囊关闭"
    assert "v.performClick()" in island and "dragTarget.translationX = dx * 0.55f" in island
    assert "mealUi.toggleDetails()" in island and "dismissCurrent()" in island
    assert "fun beginRecognition(): String?" in island and "fun showRecognitionSuccess(" in island and "fun showRecognitionFailure(" in island
    assert "main.postDelayed(reset, 1_800L)" in island and "mealUi.failureExpired(key, next.buttonLabel)" in island
    assert "val next = mealUi.recognitionSucceeded(key, shop, dish, updated) ?: return@post" in island
    assert "val next = mealUi.recognitionFailed(key, label) ?: return@post" in island

    # 纯JVM状态机边界：未点击/空结果/旧代次不能推进；失败保留旧成功值；无流水不得写成已更新。
    assert "enum class IslandScanButtonState { READY, BUSY, FAILED }" in ui
    assert 'IslandScanButtonState.BUSY -> "识别中…"' in ui and 'const val EMPTY_DETAILS_HINT = "点上方「识别明细」查看店铺与菜品"' in ui
    assert 'status = if (updated) "已识别，明细已更新" else "已识别，本次未更新流水"' in ui, "无更新不得推断成不存在流水，统一诚实说明本次未更新"
    assert "if (buttonState != IslandScanButtonState.BUSY || key != orderKey || s.isBlank() || d.isBlank()) return null" in ui
    assert "if (buttonState != IslandScanButtonState.BUSY || key != orderKey || clean.isBlank()) return null" in ui
    assert "if (key == orderKey) this else AutoBookIslandMealUi(orderKey = key)" in ui
    assert 'status: String = ""' in ui
    assert "detailsExpanded: Boolean = false" in ui and "detailsExpanded = true" in ui
    assert 'shop = "", dish = ""' not in ui.split("fun recognitionSucceeded")[1].split("fun recognitionFailed")[0], "失败转移绝不能清空或改写有效店菜"
    for test_file in ("AutoBookIslandMealUiTest.kt", "AutoBookEtaIslandTest.kt", "AutoBookOcrTerminalCallbackTest.kt", "AutoBookManualTrustTest.kt", "AutoBookDeliveryEtaTest.kt"):
        jvm_test = ROOT / "app/app/src/test/java/com/example/butler/autobook" / test_file
        assert jvm_test.exists(), f"正式交互行为测试必须存在: {test_file}"
    assert "normalDeliveryRendersOnlyGoldScanButtonAndProgressPromptNeverAutoShopDish" in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookEtaIslandTest.kt")

    # 正式回调与测试模式完全独立；只有显式点击进入本通路，手动OCR请求逐条声明。
    assert "onRecognize = { requestIslandMealRecognition() }," in svc
    assert "@Volatile private var islandMealBusy = false" in svc and "@Volatile private var islandMealGeneration = 0L" in svc
    formal_start = svc.find("/** 正式灵动岛右侧点击唯一入口")
    observe_start = svc.find("/** 观察外卖订单页：记录预计送达时间")
    assert 0 < formal_start < observe_start
    formal = svc[formal_start:observe_start]
    inspect_pos = formal.find('val report = AutoBookMealProbe.inspect(lines, pkg, now, source = "当前屏", ownUiLines = ownUiLines)')
    reject_pos = formal.find('if (trusted == null) {')
    attach_pos = formal.find('val applied = AutoBookStore.attachMerchantToRecentTxn(this, pkg, trustedShop, trustedDish, now, manual = true)')
    assert 'val updated = synchronized(islandMealLock) {' in formal and 'if (!isIslandMealActive(key, gen)) return' in formal, "最终代次校验与唯一回填原子化，防取消后的迟到写"
    success_pos = formal.find('etaIsland?.showRecognitionSuccess(key, trustedShop, trustedDish, updated)')
    assert 0 < inspect_pos < reject_pos < attach_pos < success_pos, "先真实渲染上下文过滤与质量校验，再唯一回填调用，再用真实返回值展示"
    assert 'val trusted = if (report.recognized) AutoBookMerchantQuality.trustedMealDetail(report.shop, report.dish) else null' in formal[inspect_pos:reject_pos]
    assert 'val (trustedShop, trustedDish) = trusted' in formal[reject_pos:attach_pos]
    assert "probe.recognized" not in formal[reject_pos:attach_pos], "报告recognized不算可信，质量闸门拒绝时不得展示/写入"
    assert 'AutoBookStore.attachMerchantToRecentTxn(this, pkg, trustedShop, trustedDish, now, manual = true)' in formal[attach_pos:success_pos]
    assert "trustedMealDetail" in quality and 'cleanShop = cleanStoredMerchant(shop)' in quality and 'cleanShop to cleanDish' in quality
    assert "DECORATIVE_LEADERS" in quality and "trimStart(*DECORATIVE_LEADERS)" in quality, "合法【】套餐装饰只在校验探针忽略前导，不被首字符噪声规则误杀"
    assert 'val trusted = AutoBookMerchantQuality.trustedMealDetail(shop, dish) ?: return@synchronized false' in _s(AB / "AutoBookStore.kt"), "Store与正式展示共用可信规范化，不能展示已识别却不回填"
    trust_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookManualTrustTest.kt")
    assert "【招牌双拼】示例汤粉（猪肉丸｜卤蛋）" in trust_test and "【应付总额】" in trust_test
    assert "manualBracketedComboDishIsTrustedDisplayedAndBackfilledWithoutChangingMoneyOrProof" in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    assert 'val report = AutoBookMealProbe.inspect(lines, pkg, now, source = "当前屏", ownUiLines = ownUiLines)' in formal
    reject_branch = formal[reject_pos:attach_pos]
    assert 'finishIslandMealFailure(key, gen, "未识别")' in reject_branch and "return" in reject_branch and "attachMerchant" not in reject_branch
    assert 'if (updated) trace("手动菜品明细已更新"' in formal and 'else trace("手动明细已识别未更新"' in formal
    assert "val expectedPkg = key.substringBefore('|')" in formal and "pkg != expectedPkg" in formal
    assert "foregroundPackage != pkg" in formal and "AutoBookStore.mealTestMode(this)" in formal
    for forbidden in ("commit(", "commitOcrPayment", "handleResolved", "AssetStore", "HealthStore", "HealthHooks", "saveEta", "hint(", "撤销", "finishMealTest", "mealTestIsland", "requestMealTest"):
        assert forbidden not in formal, f"正式手动识别只能回填展示明细，不得走测试/金额/营养/通知旁路: {forbidden}"
    assert formal.count("AutoBookStore.attachMerchantToRecentTxn(") == 1
    assert "if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return" not in formal, "正式通路不得复用只读测试代次"
    # 自动ETA观察仍走原进度/内部营养与旧显式确认能力，但不能直接推进正式UI成功态。
    observe = svc[observe_start:svc.find("/** 购物阶段2")]
    assert "etaIsland?.show(eta)" in observe
    for forbidden in ("showRecognitionSuccess", "showRecognitionFailure", "beginRecognition", "requestIslandMealRecognition", "requestIslandMealOcr"):
        assert forbidden not in observe, "自动轮询不得冒充用户点击/识别成功"
    # 2026-12-30 状态同步：键优先稳定orderKey；无键旧缓存/测试回退pkg+ETA。历史订单键不变，新单仍分配新键。
    assert 'private fun etaKey(eta: DeliveryEta): String = eta.orderKey.ifBlank { "${eta.pkg}|${eta.etaAtMs}" }' in svc
    assert 'orderKey = saved.orderKey.ifBlank { "${saved.pkg}|${saved.etaAtMs}" }' in _s(AB / "AutoBookDeliveryEta.kt")
    assert 'val changed = prev == null || prev.orderKey != eta.orderKey || prev.phase != eta.phase' in observe
    assert "if (islandMealBusy && islandMealActiveKey != key) invalidateIslandMealRecognition()" in observe
    assert "invalidateIslandMealRecognition()" in svc[svc.find("override fun onDestroy"):svc.find("override fun onInterrupt")]
    assert "etaIsland?.cancelRecognition()" in svc[svc.find("override fun onInterrupt"):svc.find("private val pollTick")]
    # 自身文案（含上次成功卡的完整标题/骑手副标题/送达/标签）在统一识别入口剔除，不能自回读旧店菜或把推荐流当订单。
    assert "fun withoutOwnIslandUi(input: List<String>, ownUiLines: Collection<String> = emptyList())" in probe
    assert "AutoBookOwnUiFilter.withoutOwnIslandUi(input, ownUiLines)" in probe and "val lines = withoutOwnIslandUi(input, ownUiLines)" in probe
    assert 'fun withoutOwnIslandUi(input: List<String>, ownUiLines: Collection<String> = emptyList()): List<String>' in own_filter
    for own_token in ('"识别中…"', '"未识别"', '"请重试"', '"未开启"', '"已识别，明细已更新"', '"本次未更新流水"', '"店铺："', '"菜品："', '"份量："'):
        assert own_token in own_filter, f"自身UI固定反馈/标签未纳入剔除: {own_token}"
    assert 'line == "骑手正在送货"' in own_filter and 'COUNTDOWN.matches(line) || CLOCK_DELIVERY.matches(line)' in own_filter
    for variant in ('"店辅："', '"店辅:"', '"莱品："', '"莱品:"'):
        assert variant in own_filter, "真机自身卡OCR形变标签必须识别为固定自身文案"
    assert 'OCR_COUNTDOWN' not in own_filter and 'OCR_HEADLINE_PIECES' not in own_filter, '不得无上下文地删任何真实预计送达/倒计时行'
    assert 'flatMap { it.split("·", "|").map(::norm) }' in own_filter and 'echoOfContext(line, compactContext, ownMarkerSeen)' in own_filter
    # 自审新增：时间/倒计时数字不同绝不按形近删真实新单ETA；只有原始强自身标记或完整旧倒计时精确命中才可清自身动态回读。
    assert 'if (c.length != t.length) return@any false' in own_filter and 'c.indices.filter { c[it] != t[it] }.all { !c[it].isDigit() && !t[it].isDigit() }' in own_filter
    assert 'if (isTimeLikeOwnLine(line) && !ownMarkerSeen) return false' in own_filter
    assert 'if (!input.any(::isSurfaceEvidence)) return input' in own_filter and 'isExactCountdownContext(line)' in own_filter
    assert '"18:31送达"' in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'val max = if (minOf(c.length, t.length) >= 10) 2 else 1' in own_filter and 'withinEdits(c, t, max)' in own_filter, '形变容错只对真实渲染上下文长行有界编辑距离匹配，不猜外部页面'
    assert 'if (!input.any(::isSurfaceEvidence)) return input' in own_filter, '无自身表面证据时仍不改真实页面文字'
    assert "val ownMarkerSeen = input.any { isStrongOwnUi(it) }" in own_filter and "fun isSurfaceEvidence(raw: String): Boolean" in own_filter, "动态行必须有自身标记/真实渲染上下文才剔除，不无差别删真实页面"
    delivery_eta = _s(AB / "AutoBookDeliveryEta.kt")
    assert "AutoBookOwnUiFilter.withoutOwnIslandUi(lines, ownUiLines)" in delivery_eta, "所有parseOrder调用（含自动观察）都经过同一过滤入口"
    assert "val rawJoined = lines.joinToString" in delivery_eta and 'if (rawJoined.contains("预计送达·还剩")' in delivery_eta, "旧UI整帧拒绝保护保留"
    assert "@Volatile private var ownUiContext: Set<String> = emptySet()" in island
    own_fn = island[island.find("fun ownUiLines():"):island.find("private fun cancelButtonReset(")]
    assert "ownUiContext + receiptTitle" in own_fn and "if (receiptTitle.isBlank()) ownUiContext" in own_fn, "确认标题只在实测渲染时并入自回读，不误删真实页面"
    assert "own += listOf(headline, subText, pillText, mealUi.buttonLabel, mealUi.status)" in island and "own += mealUi.detailsText.split(" in island and "ownUiContext = emptySet()" in island, "真实渲染标题/骑手/胶囊/详情/状态作为上下文，关闭释放；形变自身回读不能变成流水"
    # OCR兜底可能读回自身：自动支付/ETA/明细与正式手动识别都在入口用当前渲染上下文剔除，真实行继续走原规则。
    assert "val pageLines = AutoBookOwnUiFilter.withoutOwnIslandUi(lines, etaIsland?.ownUiLines().orEmpty())" in svc
    assert "processIslandMealLines(lines, pkg, key, gen, etaIsland?.ownUiLines().orEmpty())" in formal
    assert "private fun processIslandMealLines(" in formal and "ownUiLines: Collection<String> = emptyList()" in formal
    jvm_eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert "formalIslandOwnButtonCardAndSuccessFeedbackNeverFeedRecognitionBackAsOrderData" in jvm_eta_test
    assert "formalExpandedIslandWithJdRecommendationsOrDesktopIconsNeverFeedsBackAsTrustedMeal" in jvm_eta_test
    assert 'assertEquals("示例汤粉店（测试店）", real!!.shop)' in jvm_eta_test
    assert "assertFalse(\"悬浮层旧倒计时不得抢作真实订单的预计时间\"" in jvm_eta_test
    # OCR拒绝/离页必须回调终态，正式通路另有独立8秒看门狗与代次，不依赖永不触发的onError。
    for terminal in ('onError("当前系统或页面不支持OCR")', 'onError("已离开目标页面")', 'req.onError("识别期间已离开目标页面")'):
        assert terminal in ocr, f"OCR静默返回会卡死手动按钮: {terminal}"
    assert "ISLAND_MEAL_WATCHDOG_MS = 8_000L" in svc
    assert 'captureHandler.postDelayed({ finishIslandMealFailure(key, gen, "请重试") }, ISLAND_MEAL_WATCHDOG_MS)' in formal
    jvm_ocr_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookOcrTerminalCallbackTest.kt")
    assert "unsupportedPreAndroid11ReturnsTerminalErrorInsteadOfSilentReturn" in jvm_ocr_test and "foregroundAlreadyChangedReturnsTerminalErrorAndDoesNotStartRequest" in jvm_ocr_test
    # 同包返回首页/列表或窗口ID变化也作废在途代次，不再把“包名没变”误当仍在原页；中断可复位按钮而不清旧成功结果。
    assert "private fun cancelIslandMealRecognitionForPageChange()" in svc
    event_block = svc[svc.find("override fun onAccessibilityEvent"):svc.find("private fun verifyAndCapture")]
    assert "pkg != packageName" in event_block and "if (islandMealBusy) cancelIslandMealRecognitionForPageChange()" in event_block
    poll_block = svc[svc.find("private val pollTick"):svc.find("override fun onAccessibilityEvent")]
    assert "if (islandMealBusy && lastPollWindowId != -1 && wid != lastPollWindowId) cancelIslandMealRecognitionForPageChange()" in poll_block
    assert "if (islandMealBusy) cancelIslandMealRecognitionForPageChange()" in poll_block
    cancel_helper = svc[svc.find("private fun cancelIslandMealRecognitionForPageChange()"):formal_start]
    assert "if (!islandMealBusy) false else {" in cancel_helper and "islandMealGeneration++" in cancel_helper
    assert "islandMealBusy = false" in cancel_helper and "islandMealActiveKey = \"\"" in cancel_helper
    assert "if (wasBusy) etaIsland?.cancelRecognition()" in cancel_helper, "同包离页只杀代次并复位按钮，不写数据/不清旧有效结果"
    # 设置页文案与行为一致：顶部正式入口与下方备用都说清，不再声称只点下方才更新。
    assert "不自动展示店名、菜品" in screen and "未识别不写、不猜" in screen and "金额和余额始终不变" in screen
    assert "只在用户主动点击顶部灵动岛金色「识别明细」或下方备用「识别菜品明细」后更新" in screen
    assert "只在点下方「识别菜品明细」后更新" not in screen


def test_health_contracts_prewired_local_only_and_noop():
    """饮食训练提醒 P1 预埋：独立本机存储、四个可插拔接口、自动记账只读钩子，默认零副作用。"""
    hdir = KT / "health"
    models = _s(hdir / "HealthModels.kt")
    store = _s(hdir / "HealthStore.kt")
    contracts = _s(hdir / "HealthContracts.kt")
    svc = _s(AB / "AutoBookService.kt")
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/health/HealthContractsTest.kt")
    # 全部仅存本机、不进云同步、不监听通知栏、不模拟点击
    assert 'PREF = "butler_health_v1"' in store
    assert "import com.example.butler.CloudSync" not in store
    assert "import com.example.butler.data.CloudData" not in store
    assert "NotificationListener" not in store
    assert "performAction(" not in svc and "performGlobalAction(" not in svc
    # 11 个契约 key 与统一同款键
    for k in ("body_profile", "food_library", "supplement_library", "nutrition_targets",
              "meal_entries", "estimate_cache", "supplement_logs", "workout_plans",
              "workout_logs", "device_vitals", "reminder_state"):
        assert 'KEY_' in store and f'"{k}"' in store
    assert "fun dishKey(shop: String, dish: String)" in models
    assert "NutritionPrecision" in models and "CALIBRATED" in models
    # 四个可插拔接口与默认 NO-OP
    assert "interface NutritionEstimator" in contracts and "interface WorkoutCalorieEstimator" in contracts
    assert "interface DeviceDataProvider" in contracts and "interface ReminderSink" in contracts
    assert "NoOpNutritionEstimator" in contracts and "NoOpReminderSink" in contracts
    assert "fun supplementReminderAt(etaAtMs: Long): Long = etaAtMs + 30 * 60_000L" in contracts
    # 自动记账只读钩子（默认监听器为空，零副作用）
    assert "import com.example.butler.health.HealthHooks" in svc
    assert "HealthHooks.onMealDetected(" in svc and "HealthHooks.onExpenseCommitted(" in svc
    assert "mealDetectedListener" in contracts and "expenseCommittedListener" in contracts
    assert "HealthContractsTest" in test and "calibratedMealReuseAndEstimateCache" in test


def test_structured_meal_portions_keep_counts_grams_separate_from_display_and_finance():
    """外卖份量进营养统计：展示菜名干净；数量/规格/个数/克重独立存本机，不改 AutoTxn 财务格式。"""
    hdir = KT / "health"
    models = _s(hdir / "HealthModels.kt")
    store = _s(hdir / "HealthStore.kt")
    contracts = _s(hdir / "HealthContracts.kt")
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    svc = _s(AB / "AutoBookService.kt")
    astore = _s(AB / "AutoBookStore.kt")
    rules_models = _s(AB / "AutoBookModels.kt")
    # 独立结构化字段：不得把规格/克重拼进 name/dish；AutoTxn 与财务序列化保持原样。
    for field in ("val quantity: Int?", "val specText: String", "val pieces: Int?", "val unitWeightG: Double?", "val totalWeightG: Double?"):
        assert field in models, f"MealPortion 缺字段 {field}"
    assert "data class MealPortionRecord(" in models and "val portion: MealPortion" in models
    txn_block = rules_models[rules_models.index("data class AutoTxn("):rules_models.index("/** 未落账事件诊断")]
    assert "portion" not in txn_block.lower() and "weight" not in txn_block.lower()
    assert 'KEY_MEAL_PORTIONS = "meal_portions"' in store and 'PREF = "butler_health_v1"' in store
    assert "import com.example.butler.CloudSync" not in store and "import com.example.butler.data.CloudData" not in store
    for fn in ("fun mealPortions(ctx: Context)", "fun upsertMealPortions(", "fun recordDetectedMeal(",
               "fun linkPendingMealPortions(", "fun mealPortionsForTxn("):
        assert fn in store, f"HealthStore 缺 {fn}"
    # 解析：真实校准三菜、可选份量括号、数量×N、单位/合计克重；仅展示仍只用 dish。
    for token in ("fun parseJdMealPortions(", "JD_PIECE_RX", "JD_GRAM_RX", "JD_QTY_RX", "totalWeightG",
                  "pieces = when", "肉鲜肉", "份量规格，不是菜名", "JD_CONDIMENT_ONLY", '"蘸料"', '"麻油"'):
        assert token in eta, f"AutoBookDeliveryEta 缺结构化解析 {token}"
    assert 'joinToString("、")' in eta and 'return Triple(shop, portions.map { it.name }' in eta
    # 接线：识别后写健康本机库、落账补 txnId；钩子透传份量；财务 Store 只读查交易 ID。
    assert "import com.example.butler.health.HealthStore" in svc
    assert "HealthHooks.onMealDetected(eta.shop, eta.dish, eta.etaAtMs, pkg, eta.mealPortions)" in svc
    assert "HealthStore.recordDetectedMeal(" in svc and "AutoBookStore.recentExpenseTxnId(this, pkg, now)" in svc
    assert "HealthStore.linkPendingMealPortions(this, txn.packageName, txn.id, txn.ts)" in svc
    assert "val portions: List<MealPortion> = emptyList()" in contracts
    assert "fun recentExpenseTxnId(" in astore
    # 展示/财务持久化不写份量：saveEta 仍只序列化既有 7 字段；健康表只在 butler_health_v1。
    save_eta = astore[astore.index("fun saveEta(ctx: Context, eta: DeliveryEta)"):astore.index("fun loadEta(ctx: Context)")]
    assert "mealPortions" not in save_eta and "portion" not in save_eta.lower()
    assert "KEY_MEAL_PORTIONS" not in _s(ROOT / "app/app/src/main/java/com/example/butler/autobook/AutoBookStore.kt")
    # 回归测试锁：JVM 三菜校准+后置名称/规格、Robolectric 往返/幂等/关联/财务隔离。
    jvm = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    for t in ("jdStructuredPortionsKeepCountsSpecsGramsWhileDisplayNamesStayClean",
              "jdPortionsAlsoParseWhenNameFollowsPriceLineAndPreserveSizeSpec",
              "jdPortionFieldsMergeAcrossFramesWithoutLosingRichValues"):
        assert t in jvm
    for literal in ("五香茶叶蛋、前腿肉小笼包、川味牛肉小笼包", 'specText = "30克（60克）"', '"6个 / 200克"',
                    "quantity = 2", "pieces = 2", "unitWeightG = 30.0", "totalWeightG = 60.0"):
        assert literal in jvm, f"校准例缺 {literal}"
    ht = _s(ROOT / "app/app/src/test/java/com/example/butler/health/HealthContractsTest.kt")
    assert "structuredMealPortionsPersistLocallyMergeIdempotentlyAndLinkToTxn" in ht
    assert "HealthStore.KEY_MEAL_PORTIONS" in ht and "butler_autobook_v1" in ht


def test_eastmoney_total_asset_guard_against_securities_value():
    """东方财富总资产不得被瞬态坐标或证券市值金额误配（真机 17:21:20 回归锁）。"""
    snap = _s(AB / "AutoBookSnapshot.kt")
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert "hasInterveningLabel(" in snap and "eastmoneyAssetConsistent(" in snap
    assert "证券市值" in snap and "理财资产" in snap
    assert "eastmoneyTransientLayoutDoesNotPairSecuritiesValueWithTotalAssetLabel" in test
    assert "eastmoneyTotalAssetRejectedWhenInconsistentWithComponents" in test
    assert "eastmoneyTotalAssetAcceptedWhenConsistentWithComponents" in test


def test_eastmoney_daily_profit_uses_its_own_bounded_column_not_market_value():
    """东方财富「我的资产」明细：当日盈亏与市值是并列列，不得用右侧市值充当收益。

    真机盘前当日盈亏列是 --，旧 sameRow 只看左上角 y差<=45、x右距<=320，正好命中右侧市值列；
    交易时段同列还有证券汇总/股票/场内基金多行，不能把明细当歧义或任取一值。
    锁死：采集带真实节点右边界；当日盈亏按表头横向范围判列、只认紧邻首行（占位符不跳行）；
    原旧首页/其他金融页同行收益规则保留；正/负/零/占位符/多行矩阵必须回归。
    """
    models = _s(AB / "AutoBookModels.kt")
    svc = _s(AB / "AutoBookService.kt")
    snap = _s(AB / "AutoBookSnapshot.kt")
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert "data class CaptureLine(val text: String, val x: Int, val y: Int, val right: Int = 0)" in models
    assert "out.add(CaptureLine(line, rect.left, rect.top, rect.right))" in svc
    assert "val nearestBelowOnlyAnchors: List<String> = emptyList()" in snap
    assert "nearestBelowOnlyAnchors = listOf(\"当日盈亏\")" in snap
    assert "val nearestBelowOnly = rule.nearestBelowOnlyAnchors.any { anchor.text.contains(it, true) }" in snap
    assert "val belowOnly = nearestBelowOnly || rule.belowOnlyAnchors.any { anchor.text.contains(it, true) }" in snap
    assert "private fun sharesColumnSpan(anchor: CaptureLine, candidate: CaptureLine): Boolean" in snap
    assert "return candidate.x <= anchorRight && candidateRight >= anchor.x" in snap
    assert "val ownColumn = belowRegion.filter { sharesColumnSpan(anchor, it) }" in snap
    assert "val firstRowY = ownColumn.minOfOrNull { it.y }" in snap
    assert "if (firstRowY == null) emptyList() else ownColumn.filter { it.y == firstRowY }" in snap
    assert "val below = belowCells.mapNotNull { parseAmount(it.text, allowSigned) }.distinct()" in snap
    # 防止修新表时放宽旧保护：原市值/可用等排除、遮挡歧义、跨列检查与账面恒等式仍在；旧test keep.
    for keep in ("eastmoneyHomeTotalAssetAndProfitSync", "eastmoneyTotalAssetAndDailyProfitAreParsed", "snapshotRejectsHiddenMaskedAmount", "eastmoneyTransientLayoutDoesNotPairSecuritiesValueWithTotalAssetLabel", "eastmoneyTotalAssetRejectedWhenInconsistentWithComponents", "eastmoneyTotalAssetAcceptedWhenConsistentWithComponents"):
        assert keep in test
    for name in ("eastmoneyNewAssetTablePlaceholderProfitNeverBecomesMarketValue", "eastmoneyNewAssetTableProfitReadsOwnColumnNearestSummaryRow", "eastmoneyNewAssetTableZeroProfitDoesNotFallThroughToMarketOrDetailRows"):
        assert name in test
    # 只用合成金额：真实市值/真实总资产数值不得出现在仓库夹具。
    for sensitive in ("209188", "209,188", "234372.03", "234,372.03", "209205.20", "209,205.20"):
        assert sensitive not in snap and sensitive not in test


def test_self_drawn_page_ocr_fallback_is_on_device_and_memory_only():
    """Taro 自绘页无无障碍文本时：仅无障碍截图 + 本机离线 OCR，不落盘、不录屏、不联网。"""
    xml = _s(ROOT / "app/app/src/main/res/xml/auto_book_service.xml")
    assert 'android:canTakeScreenshot="true"' in xml
    assert 'canPerformGestures="false"' in xml
    gradle = _s(ROOT / "app/app/build.gradle.kts")
    assert 'com.google.mlkit:text-recognition-chinese:16.0.1' in gradle
    ocr = _s(AB / "AutoBookOcr.kt")
    assert 'takeScreenshotOfWindow' in ocr and 'takeScreenshot(Display.DEFAULT_DISPLAY' in ocr
    assert 'ChineseTextRecognizerOptions' in ocr
    assert 'ERROR_TAKE_SCREENSHOT_INTERVAL_TIME_SHORT' in ocr
    assert 'hardwareBuffer' in ocr and 'hb.close()' in ocr
    assert '.recycle()' in ocr
    assert 'InputImage.fromBitmap' in ocr
    for banned in ("MediaProjection", "createScreenCaptureIntent", "FileOutputStream", "filesDir",
                   "cacheDir", "openFileOutput", "Bitmap.CompressFormat", ".compress(",
                   "NotificationListenerService", "performAction", "performGlobalAction",
                   "HttpURLConnection", "OkHttpClient", "Retrofit", "Socket("):
        assert banned not in ocr, f"OCR 兜底不应包含 {banned}"
    svc = _s(AB / "AutoBookService.kt")
    assert 'AutoBookOcr.isSupported(probe.pkg) &&' in svc and 'captureLines.size < 3' in svc
    assert 'AutoBookOrderDetail.needsOcr(' in svc
    assert 'requestOcrFallback(probe.pkg' in svc
    assert 'AutoBookOcr.request(' in svc
    assert 'commitOcrPayment(pageLines, pkg)' in svc and 'AutoBookRules.analyze(lines, pkg, refs, cfg.minConfidence)' in svc
    # 支付/ETA/明细共用已剔除本应用浮层的OCR行；真实页面行原样交给原规则，不改金额识别。
    assert 'AutoBookOwnUiFilter.withoutOwnIslandUi(lines, etaIsland?.ownUiLines().orEmpty())' in svc
    assert '"com.tencent.mm"' in ocr, "微信自绘支付页未纳入 OCR 兜底"




def test_duplicate_receipt_ocr_reorder_is_deduped_and_delivery_detail_requires_manual_trust():
    """真机美团午餐同单被记三次：OCR重排使有序hash不同，default60秒窗又被短时重访越过。

    根治要求：证据展示保序但去重键/同页签名用顺序无关多重集合；同源/同向/同额/同账户且带高熵回执ref相同，
    30分钟内即使促销节点抖动也拦截；不同ref真实复购、无ref普通同额超时窗仍放行。错误菜名文案由共享质量闸门拒绝，
    历史只清merchant展示字段；菜品明细只允许点击后的短时一次性请求写入，自动读屏不再动财务明细。
    """
    rules = _s(AB / "AutoBookRules.kt")
    store = _s(AB / "AutoBookStore.kt")
    svc = _s(AB / "AutoBookService.kt")
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    capture = _s(AB / "AutoBookMealCapture.kt")
    quality = _s(AB / "AutoBookMerchantQuality.kt")
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    persist = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert 'fun canonicalEvidenceOf(evidence: String)' in rules
    assert 'distinct().sorted().joinToString' in rules
    assert 'private val RECEIPT_REFERENCE_RX' in rules and '[0-9a-f]{24,}' in rules
    assert 'val raw = listOf(packageName, kind.name, String.format(Locale.US, "%.2f", amount), from, to, evidence)' not in rules
    assert 'from, to, canonicalEvidenceOf(evidence)' in rules
    assert 'canonicalEvidenceOf(AutoBookRules.evidenceOf(lines)).hashCode().toString()' in svc
    assert 'SAME_RECEIPT_REF_HOLD_MS = 30 * 60_000L' in store
    assert 'AutoBookRules.canonicalEvidenceOf(old.evidence) == proof' in store
    assert 'AutoBookRules.receiptReferences(old.evidence).any { it in receiptRefs }' in store
    assert 'now - old.ts <= SAME_RECEIPT_REF_HOLD_MS' in store
    assert 'old.fromAccount == txn.fromAccount && old.toAccount == txn.toAccount' in store
    assert 'AutoBookRules.canonicalEvidenceOf(txn.evidence).hashCode().toString()' in store
    for name in ('ocrTokenReorderAndSameHighEntropyReceiptRefNeverCommitTwice', 'sameAmountWithoutStableReceiptReferenceStillAllowedAfterConfiguredWindow'):
        assert name in persist
    for name in ('orderOnlyOcrDriftKeepsSamePaymentDedupKeyButDifferentReceiptRefDoesNot',):
        assert name in rules_test
    # 共享文本质量：同一词表同时管规则摘要、美团和京东；只清洗展示备注，不动钱。
    assert 'object AutoBookMerchantQuality' in quality and 'fun isPlausibleDishName(' in quality and 'fun cleanStoredMerchant(' in quality
    for bad in ('"应付"', '"总额"', '"已计入"', '"查看详情"', '"收录"', '"人份"', '"微微辣"', '"剁手"', '"剃手"', '"到手"'):
        assert bad in quality
    assert 'NAVIGATION_BUTTON_RX = Regex' in quality and '^去.{0,3}用$' in quality
    # 滑位后价格标签到手→剁手形变先归一，不可变成菜名；店名肉→内形变跨常见肉类在餐饮语境确定性修复。
    assert 'private fun normalizeJdPriceLabel(raw: String)' in eta and 'raw.replace("剁手", "到手").replace("剃手", "到手")' in eta
    assert 'val region = (start until stop).map { normalizeJdPriceLabel(tail[it]).trim(' in eta and 'tidy(normalizeJdPriceLabel' not in eta, '解析前不能tidy剥掉方括号结构信号，否则[菜名]大份退化成硬拼并被误拒/丢名'
    assert 'var s = normalizeJdPriceLabel(raw).trim(' in eta
    assert 'FLAVOR_OPTION_ONLY_RX' in quality and '"加辣", "少辣", "多辣"' not in quality, '口味调节须整项拒收，真实配料加辣椒油不得被加辣子串误杀'
    assert 'val meatContext = Regex' in eta and 'm.value.first() + "肉"' in eta and '牛羊肉' not in eta
    assert '[牛羊猪鸡鸭鹅][肉内]+' in eta
    assert 'if (!AutoBookMerchantQuality.isPlausibleDishName(v)) continue' in rules
    assert 'AutoBookMerchantQuality.isUiOrFeeNoise(merchant)' in eta
    assert eta.count('AutoBookMerchantQuality.isPlausibleDishName') >= 3
    assert 'AutoBookMerchantQuality.cleanStoredMerchant(raw)' in store
    assert 'val trusted = AutoBookMerchantQuality.trustedMealDetail(shop, dish) ?: return@synchronized false' in store
    # Store统一复用纯规范化：清洗/可信菜名与合并污染词典原要求不弱化；legit【】装饰仅校验探针忽略。
    assert 'val cleanShop = cleanStoredMerchant(shop)' in quality and 'val cleanDish = if (isPlausibleDishName(dish)) dish.trim() else ""' in quality
    assert 'AutoBookDeliveryEta.isOcrNoiseMerchant("$shopProbe · $dishProbe")' in quality
    assert 'sib.packageName == t.packageName' in store and 'AutoBookRules.canonicalEvidenceOf(sib.evidence) == proof' in store
    clean_block = store[store.find('val cleaned = txns.map'):store.find('val fixed = cleaned.map')]
    assert 't.copy(merchant = AutoBookMerchantQuality.cleanStoredMerchant(raw))' in clean_block
    assert 'amount' not in clean_block and 'deltas' not in clean_block and 'evidence' not in clean_block and 'dedupKey' not in clean_block
    # 手动请求是一次性、进程内、两分钟过期；服务收尾/中断清除；按钮唯一入口需服务已连接且系统启用。
    assert 'const val WINDOW_MS = 120_000L' in capture and '@Synchronized fun arm(' in capture and '@Synchronized fun finish(' in capture
    assert 'armedUntilMs > 0L && now <= armedUntilMs -> MealCaptureState.ARMED' in capture and 'armedUntilMs = 0L' in capture
    assert 'AutoBookMealCapture.clear()' in svc and 'activeScreenshotService ?: return false' in svc
    assert '识别菜品明细' in screen and '仅识别这一次，2分钟内有效。' in screen and '已准备：请切到美团/京东外卖的菜品明细页' in screen
    for name in ('feeLabelsPlatformPromptsAndModifierStringsNeverBecomeDishes', 'jdOrderPageFeeAndNavigationLinesAreNeverAcceptedAsDishes', 'manualMealCaptureIsOneShotAndExpiresWithoutArmingItself', 'jdPriceLabelReadAs剁手NeverBecomesDishWhenLayoutShiftsBelowDish', 'jdPriceLabelMisreadRemainsSafeWhenDishLineComesAfterPrice', 'obviousMeatGlyphVariantsRepairAcrossCommonMeatsOnlyInFoodContext'):
        assert name in eta_test
    for name in ('legacyDirtyDishTextIsCleanedOnLoadWithoutTouchingMoneyOrProof', 'retainedRealPaymentRecoversOnlyValidShopFromSameProofAndRevokedGarbageIsCleaned', 'manualDetailOverwriteNeedsExplicitClickRejectsJunkAndNeverChangesMoneyOrProof'):
        assert name in persist


def test_builtin_meal_test_island_is_default_off_memory_only_and_never_writes_ledger():
    """用户要求内置手动测试开关：滑位点一次只展示当前解析的店铺/菜品/份量，方便回报错例。

    默认关；只有用户显式开启且当前是支持的外卖页才出现独立胶囊。点击走manual离线OCR，
    不吞同帧/不吃生产节流，也不修改生产节流/同帧hash/失败退避；测试路径绝不落账、回滚、
    回填、写营养/ETA/截图/OCR，结果只保存在当前悬浮层内存。关闭/离页/销毁立即清除。
    """
    store = _s(AB / "AutoBookStore.kt")
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    svc = _s(AB / "AutoBookService.kt")
    probe = _s(AB / "AutoBookMealProbe.kt")
    overlay = _s(AB / "AutoBookMealTestIsland.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    persist = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'KEY_MEAL_TEST_MODE = "meal_detail_test_mode"' in store
    assert 'getBoolean(KEY_MEAL_TEST_MODE, false)' in store and 'fun setMealTestMode(' in store
    assert 'mealTestOn = AutoBookStore.mealTestMode(ctx)' in screen
    assert 'AutoBookStore.setMealTestMode(ctx, it)' in screen and 'AutoBookService.refreshMealTestOverlay()' in screen
    assert '明细识别测试模式（手动测试胶囊，默认关）' in screen and '识别测试 · 点我' in screen
    assert 'fun inspect(' in probe and 'AutoBookDeliveryEta.parseOrder(' in probe
    probe_code = probe[probe.find('object AutoBookMealProbe'):]
    for forbidden in ('AutoBookStore', 'AssetStore', 'HealthStore', 'HealthHooks', 'AutoBookOcr', 'takeScreenshot', 'java.io.', 'java.net.', 'URL(', 'Socket('):
        assert forbidden not in probe_code, f"纯测试报告不得接触落账/IO/OCR入口: {forbidden}"
    assert 'if (eta == null) return MealTestReport(false' in probe_code
    # 用户开启测试模式且处于支持外卖页才显示，独立于正式灵动岛；关闭或离页清空且不残留点击态。
    assert 'private var mealTestIsland: AutoBookMealTestIsland? = null' in svc
    assert 'val testOn = AutoBookStore.mealTestMode(this) && isEnabled(this)' in svc
    assert 'val target = testOn && pkg != null && pkg != packageName && AutoBookDeliveryEta.supports(pkg)' in svc
    assert 'etaIsland?.hide()' in svc and 'island.show(p)' in svc and 'mealTestIsland?.hide()' in svc
    assert svc.count('mealTestIsland?.hide()') >= 3
    assert 'if (!AutoBookStore.etaIslandEnabled(this) || AutoBookStore.mealTestMode(this)) return' in svc
    assert 'AutoBookStore.etaIslandEnabled(this) && !AutoBookStore.mealTestMode(this)' in svc
    assert 'fun refreshMealTestOverlay() { activeScreenshotService?.syncMealTestOverlay() }' in svc
    # 点击路径逐字隔离：不调用任何财务/营养/ETA/既有明细写入，回调只产内存报告。
    test_marker = svc.find('/** 用户点击测试胶囊')
    formal_marker = svc.find('/** 正式灵动岛右侧点击唯一入口')
    assert 0 < test_marker < formal_marker
    # 新正式入口紧邻测试区之后；测试点击路径边界只到正式通路的显式分隔注释，保证隔离检查不混入生产写路径。
    click_block = svc[test_marker:formal_marker]
    assert click_block and 'finishMealTest(AutoBookMealProbe.inspect(lines, pkg, source = "离线OCR").text(), pkg, gen)' in click_block
    assert 'AutoBookMealProbe.inspect(lines, pkg, source = "无障碍树").text(), pkg, gen' in click_block
    assert 'excludeRects = rects, fast = false, manual = true' in click_block
    assert '@Volatile private var mealTestGeneration = 0L' in svc
    assert 'if (gen != mealTestGeneration || mealTestOverlayPkg != pkg) return' in click_block
    assert 'if (pkg != null && (gen != mealTestGeneration || mealTestOverlayPkg != pkg)) return' in click_block
    for forbidden in ('AutoBookStore.commit', 'commitOcrPayment', 'handleResolved', 'attachMerchant', 'attachOrderDetail', 'saveEta', 'setEtaIslandEnabled', 'HealthHooks', 'HealthStore', 'AssetStore', 'setMealDetail', 'setMealPortions', '撤销', 'takeScreenshot'):
        assert forbidden not in click_block, f"测试胶囊点击路径不得落账或写库: {forbidden}"
    # 独立悬浮层只含UI字段，无存储/网络/文件/截图入口；结果只在内存TextView。
    assert 'TYPE_ACCESSIBILITY_OVERLAY' in overlay and 'FLAG_NOT_FOCUSABLE' in overlay and 'FLAG_NOT_TOUCH_MODAL' in overlay
    assert 'fun showMessage(text: String)' in overlay and 'result?.text = text' in overlay
    for forbidden in ('AutoBookStore', 'AssetStore', 'HealthStore', 'SharedPreferences', 'java.io.', 'java.net.', 'URL(', 'Socket(', 'takeScreenshot', 'AutoBookOcr'):
        assert forbidden not in overlay, f"测试悬浮层不得落盘/联网/绕路: {forbidden}"
    # OCR唯一兜底模块内新增仅manual点击分支：生产在active忙时仍丢弃、仍按原gap/同帧hash跳过。
    assert 'manual: Boolean = false' in ocr and 'val manual: Boolean' in ocr
    assert 'if (!manual) {' in ocr and 'onError("OCR忙"); return' in ocr
    assert 'if (!manual && now - lastShotAt < gap)' in ocr and 'if (!manual) lastShotAt = now' in ocr
    assert 'if (!req.manual && hash == lastHash && key == lastKey) return@execute' in ocr
    assert 'if (!req.manual) {\n                                lastHash = hash' in ocr
    assert 'if (!req.manual) failStreak = minOf(failStreak + 1, 3)' in ocr
    assert 'if (err == "OCR忙" && attempt < 6)' in svc and 'captureHandler.postDelayed({ requestMealTestOcr(pkg, wid, rects, attempt + 1, gen) }, 250)' in svc
    # 持久化默认关且不动账本/余额/ETA；测试文档断言覆盖正常份量与拒绝非订单页。
    assert 'mealTestModeDefaultsOffPersistsLocallyAndNeverTouchesLedgerAssetsOrEta' in persist
    assert 'manualTestReportShowsCurrentTrustedShopDishPortionsWithoutRawOcrAndIgnoresOwnTestPill' in eta_test
    assert 'manualTestReportRejectsNonOrderAndDoesNotEchoAnythingLedgerLike' in eta_test


def test_wechat_payment_success_ocr_currency_loss_still_reaches_account_supplement():
    """2026-12-28 微信医保缴费漏记：真机OCR同形态（合成脱敏）「。支付成功 | 示例市税务局 | 368.40 | 返回商家」。

    根因=结果标题带前导装饰句点未被认作标题 + 大号 ¥ 被 ML Kit 漏识后裸小数无金额层，
    规则返回未提取唯一金额，连待补付款账户都不进入。修复必须仅对确证结果页的唯一裸两位小数兜底，
    仍保留原货币/标签层、歧义拒绝、账户缺失不猜零钱/银行与跨屏唯一银行补证。
    """
    rules = _s(AB / "AutoBookRules.kt")
    svc = _s(AB / "AutoBookService.kt")
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert 'RESULT_HEADING_DECORATIONS' in rules and 'fun cleanResultHeading(' in rules
    assert 'RESULT_HEADING_RX.matches(heading)' in rules
    assert 'BARE_RESULT_AMOUNT_RX' in rules and r'^(\d{1,7}(?:,\d{3})*)\.(\d{2})$' in rules
    assert 'BARE_RESULT_AMOUNT_RX.matchEntire(l.trim())' in rules
    assert 'return bare.singleOrNull()' in rules, '多个不同裸金额必须按歧义拒绝'
    # 仍仅在已确证结果态标题后的有限行兜底；不得越过原显式实付/货币优先级。
    rp = rules[rules.find('private fun resultPayAmount('):rules.find('private fun extractAmount(')]
    assert 'lines.indexOfFirst { isResultHeading(it) }' in rp and 'idx + 1 until minOf(idx + 4' in rp
    assert rp.find('explicitPayAmount(l)') < rp.find('BARE_RESULT_AMOUNT_RX.matchEntire')
    assert 'l.contains("¥") || l.contains("￥")' in rp
    assert 'ORDER_AMOUNT_LABELS.any { l.contains(it) }' in rp and 'isNoiseLine(l)' in rp
    # 医保/税务缴费归生活缴费。
    cat = rules[rules.find('CATEGORY_RULES'):rules.find('fun evidenceOf(')]
    assert '"医保", "社保", "缴费", "税务"' in cat
    # 规则仍先因缺账户拒绝并进入原内存待补窗，不猜零钱；补证路径仍唯一银行/金额匹配。
    assert 'if (!result.ok && result.reason.startsWith("付款账户无法唯一匹配"))' in svc
    assert 'pendingWechat = PendingWechat(amt, lines, System.currentTimeMillis())' in svc
    assert 'val hint = if (pkg == "com.tencent.mm") AutoBookWechatHint.parse(lines)' in svc
    assert 'AutoBookWechatHint.resolveAccount(hint.banks, refs) ?: return false' in svc
    assert 'AutoBookRules.analyze(pending.lines + "支付方式：$account", "com.tencent.mm", refs, cfg.minConfidence)' in svc
    for name in ('wechatMedicalPaymentOcrResultStillQueuesForUniqueAccountSupplement', 'bareResultAmountOnlyTrustedOnUniqueResultPage'):
        assert name in test, f'缺真机OCR行JVM回归 {name}'


def test_wechat_transparent_lite_flight_result_uses_composited_ocr_and_tree_hint():
    """2026-12-31 微信机票支付成功页未记账：透明Lite壳整屏合成采集 + 树/OCR共同待补，不猜账户/不把截图或普通页当支付。

    真机证据仅说明当时微信树只读到加载中、支付结果由透明Lite窗承载；测试全部使用合成脱敏的航空/金额。
    既有微信OCR唯一待补、图片发送门、树优先、价格分层与去重保持；以下新增跨入口防再断链。
    """
    ocr = _s(AB / "AutoBookOcr.kt")
    hint = _s(AB / "AutoBookWechatHint.kt")
    svc = _s(AB / "AutoBookService.kt")
    rules = _s(AB / "AutoBookRules.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    hint_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookWechatHintTest.kt")
    ocr_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookOcrTerminalCallbackTest.kt")
    # 微信透明壳必须用整屏合成截图，普通包仍保留窗口定向截图及原树优先/节流/错误回退。
    assert 'internal fun windowScopedCaptureAllowed(pkg: String): Boolean = pkg != "com.tencent.mm"' in ocr
    assert 'useWindow = Build.VERSION.SDK_INT >= 34 && windowId > 0 && windowScopedCaptureAllowed(pkg)' in ocr
    assert 'takeScreenshotOfWindow(req.windowId, shotExec, cb)' in ocr and 'service.takeScreenshot(Display.DEFAULT_DISPLAY, shotExec, cb)' in ocr
    assert 'MIN_GAP_MS = 2000L' in ocr and 'TIMEOUT_MS = 2600L' in ocr
    # 待补只认微信“已失败且正是缺唯一付款账户”，金额仍走同一唯一提取；树、OCR、会话列表补证使用同一严格合同。
    pending = hint[hint.find('fun pendingAmountForMissingAccount('):hint.find('private fun compact(')]
    for required in ('packageName != "com.tencent.mm"', 'result.ok', 'startsWith("付款账户无法唯一匹配")', 'AutoBookRules.extractedAmount(lines)'):
        assert required in pending, f'微信缺账户待补门缺少约束: {required}'
    assert 'GROUPED_PAY_AMOUNT' in hint and '.replace(",", "")?.toDoubleOrNull()' in hint
    # 复审P1：真实结果页可含「微信支付」字样，必须保留独立结果标题优先，不得被聊天列表早返吞掉。
    assert 'CONFIRMED_RESULT_TITLES' in hint and 'hasConfirmedPaymentResult(lines)' in hint
    assert 'chatLike && !hasConfirmedPaymentResult(lines)' in hint
    assert 'visiblePaymentResultWithWechatPayWordNeverGetsSwallowedAsChatList' in hint_test
    handle = svc[svc.find('private fun handleCapture('):svc.find('private fun requestOcrFallback(')]
    assert 'val wechatHint = AutoBookWechatHint.parse(lines)' in handle
    assert 'if (wechatHint.isChatList)' in handle and 'commitWithChatListHint(wechatHint, refs, cfg)' in handle
    assert 'AutoBookWechatHint.pendingAmountForMissingAccount(lines, probe.pkg, result)' in handle
    assert handle.index('val result = AutoBookRules.analyze(lines, probe.pkg, refs, cfg.minConfidence)') < handle.index('AutoBookWechatHint.pendingAmountForMissingAccount(lines, probe.pkg, result)')
    # 原OCR入口待补代码保持，树路径新增同源判定；不能删原截图安全门、唯一金额/银行/金额一致/180秒内存窗。
    assert 'if (!result.ok && result.reason.startsWith("付款账户无法唯一匹配"))' in svc
    assert 'pendingWechat = PendingWechat(amt, lines, System.currentTimeMillis())' in svc
    assert 'abs(payAmount - pending.amount) > 0.005' in svc and 'WECHAT_PENDING_MS = 180_000L' in svc
    # 复审P1：补全提交也须过OCR驻留/回访闸；任一成功直付清旧pending，不能跨过Store时间窗再补一笔。
    bridge = svc[svc.find('private fun commitWithChatListHint('):svc.find('private fun syncMealTestOverlay(')]
    assert 'AutoBookRules.ocrHoldVerdict(ocrPageHold, "com.tencent.mm", txn)' in bridge
    assert 'if (blockReceiptReplay(txn))' in bridge
    assert bridge.index('AutoBookRules.ocrHoldVerdict(ocrPageHold, "com.tencent.mm", txn)') < bridge.index('handleResolved(txn, "com.tencent.mm")')
    assert bridge.count('pendingWechat = null') >= 4, '补全命中同页/回访/提交与过期/不匹配路径必须清理待补'
    assert 'if (pkg == "com.tencent.mm") pendingWechat = null' in svc
    assert 'if (probe.pkg == "com.tencent.mm") pendingWechat = null' in svc
    # 航司名称无「机票」字样也归交通出行，不按某一家航司写死。
    cat = rules[rules.find('CATEGORY_RULES'):rules.find('fun evidenceOf(')]
    for word in ('"航空"', '"航班"', '"民航"', '"航司"'):
        assert word in cat, f'航司类商户缺交通分类词 {word}'
    for name in ('wechatFlightResultWithCurrencyAmountQueuesPendingAndClassifiesTransport',):
        assert name in rules_test
    for name in ('onlyUniqueMissingAccountQueuesPendingForBothTreeAndOcr',):
        assert name in hint_test
    for name in ('wechatTransparentLiteUsesCompositedDisplayNotWindowOnlyCapture',):
        assert name in ocr_test


def test_wechat_cross_screen_account_hint_never_guesses_or_persists():
    """微信会话列表银行提醒只补唯一账户，金额与时间窗双校验，不落盘、不监听通知栏。"""
    hint = _s(AB / "AutoBookWechatHint.kt")
    svc = _s(AB / "AutoBookService.kt")
    rules = _s(AB / "AutoBookRules.kt")
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookWechatHintTest.kt")
    assert '已支付\\s*[¥￥]?\\s*(\\d+(?:\\.\\d{1,2})?)' in hint
    assert '交易成功提醒' in hint and 'singleOrNull()?.name' in hint
    for banned in ("NotificationListenerService", "FileOutputStream", "filesDir", "cacheDir",
                   "OkHttpClient", "HttpURLConnection", "MediaProjection", "performAction"):
        assert banned not in hint, f"跨屏账户提示不应包含 {banned}"
    assert 'pendingWechat' in svc and 'commitWithChatListHint' in svc
    assert 'WECHAT_PENDING_MS' in svc and 'abs(payAmount - pending.amount) > 0.005' in svc
    assert 'AutoBookWechatHint.resolveAccount(hint.banks, refs)' in svc
    assert 'fun extractedAmount(' in rules
    for name in ("readsWechatPayAmountAndBankServiceNoticeFromChatList",
                 "ambiguousOrUnknownBankNeverGuesses",
                 "paymentResultPageIsNotMistakenForChatList",
                 "combinedLinesResolveAccountWithExistingRules"):
        assert name in test, f"缺跨屏账户提示单测 {name}"


def test_wallet_credit_quota_overview_never_becomes_expense():
    """微信钱包/分付可用额度是授信展示，不是消费扣款；账户名不得充当结果页信号。"""
    rules = _s(AB / "AutoBookRules.kt")
    for bad in ("可用¥", "可用￥", "可用额度", "分付", "支付分", "收益率", "亲属卡"):
        assert f'"{bad}"' in rules, f"钱包额度负向信号缺失：{bad}"
    wechat_profile = next(l for l in rules.splitlines() if 'AppProfile("com.tencent.mm"' in l)
    assert '"零钱通"' not in wechat_profile, "账户名「零钱通」不得作为微信结果页信号"
    assert '"零钱明细"' in wechat_profile
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert "wechatWalletAndCreditQuotaOverviewNeverBecomesExpense" in test


def test_ocr_fallback_is_generic_for_future_delivery_orders():
    """不能写死这一单：多平台白名单 + 通用版式规则，生产代码不得出现该单店名/菜名/时间。"""
    ocr = _s(AB / "AutoBookOcr.kt")
    for pkg in ("com.jingdong.app.mall", "com.sankuai.meituan.takeoutnew", "me.ele"):
        assert pkg in ocr, f"OCR 白名单缺少外卖平台 {pkg}"
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    for hardcoded in ("示例面馆", "招牌烩面", "示例店", "示例配料", "示例炒面", "19:20", "18.80"):
        assert hardcoded not in eta, f"送达解析不得写死本单内容: {hardcoded}"
    assert 'extractJdShopDish(' in eta and '进店' in eta and 'JD_ANCHORS' in eta
    assert 'supports(pkg: String)' in eta


def test_expense_category_reclassified_on_ocr_merchant_backfill():
    """OCR 补回餐饮商户后，渠道名（京东等）不得压过餐饮信号；非餐饮商户保持原分类。"""
    rules = _s(AB / "AutoBookRules.kt")
    assert 'fun reclassifyWithMerchant(' in rules
    assert '"面馆"' in rules and '"牛肉面"' not in rules  # 通用业态词，不写死具体商户
    store = _s(AB / "AutoBookStore.kt")
    assert 'AutoBookRules.reclassifyWithMerchant(t, merged, fromDeliveryOrder = true)' in store
    assert 'fromDeliveryOrder' in rules and 'AutoBookDeliveryEta.supports(txn.packageName)' in rules


def test_delivery_eta_island_icon_never_degrades_to_flat_color_block():
    """灵动岛用京东官方 Joy 标志 / 系统真实图标，异常时降级平台短字圆标，绝不用摩托贴图或纯色圆块。"""
    island = _s(AB / "AutoBookEtaIsland.kt")
    assert 'AdaptiveIconDrawable' in island and 'isFlatColor(' in island
    assert 'ic_jd_logo' in island and 'letterIcon(' in island
    assert 'mopedIcon' not in island
    logo = ROOT / "app/app/src/main/res/drawable/ic_jd_logo.png"
    assert logo.exists() and logo.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
    assert not (ROOT / "app/app/src/main/res/drawable/ic_delivery_moped.xml").exists()


def test_ocr_foreground_gate_and_postprocess_prevent_desktop_and_confusable_text():
    """桌面回读不污染灵动岛菜品；OCR 前台一致性门禁 + 端侧形近字/UI 条带后处理。"""
    ocr = _s(AB / "AutoBookOcr.kt")
    svc = _s(AB / "AutoBookService.kt")
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    post = _s(AB / "AutoBookOcrPost.kt")
    assert 'isForeground: () -> Boolean' in ocr and 'if (!req.isForeground())' in ocr
    assert 'foregroundPkg()' in svc and 'isForeground = { foregroundPkg() == pkg }' in svc
    assert 'AutoBookWindowGate.isNoisePackage(rootPkg)' in svc
    assert '"预计送达·还剩"' in eta and '"店铺:"' in eta and '"菜品:"' in eta
    assert 'CONTEXT_FIXES' in post and 'dropUiBands' in post and 'AMOUNT_TOKEN' in post
    assert 'AutoBookOcrPost.fix(' in ocr and 'AutoBookOcrPost.dropUiBands(' in ocr


def test_expense_stats_color_categories_without_colored_text():
    """参照微信/Apple Card 成熟记账：类目色只用于色点/进度条/明细竖条，文字与数值保持中性色。"""
    screen = _s(KT / "ui/AutoBookSettingsScreen.kt")
    assert 'private object CategoryColors' in screen
    colors = re.findall(r'"[^"]+" to Color\(0xFF[0-9A-F]{6}\)', screen)
    assert len(colors) >= 8 and len(set(colors)) == len(colors), "类目色必须一类一色且无重复"
    assert 'background(catColor, RoundedCornerShape(t.BtnRadius))' in screen
    assert 'background(catColor, RoundedCornerShape(50))' in screen
    assert 'CategoryColors.of(tx.category)' in screen
    # 分类名与明细金额仍用中性文字色，颜色不单独传意
    assert 'Text(cat, color = t.Txt' in screen
    assert 'Text("${t.money(v)} (${String.format(Locale.CHINA, "%.1f%%", pct)})",\n                            color = t.Txt' in screen
    # 新版契约：默认不铺开 OCR 明细；餐饮只提供显式手动识别按钮，完整列表点击才展开全部（不再截前4笔）。
    assert 'var expandedCats by mutableStateOf' in screen and '识别菜品明细' in screen and '展开全部（${catItems.size} 笔）▾' in screen and '"收起明细 ▴"' in screen
    assert 'catItems.forEach { item ->' in screen and 'catItems.take(4)' not in screen and '另有 ${catItems.size - 4} 笔' not in screen
    assert 'AutoBookService.armManualMealDetail()' in screen and 'AutoBookMealCapture.state(' in screen
    assert 'item.merchant.split(" · ", limit = 2)' in screen
    assert '商户/菜品待识别' in screen and 'val unknown = shop.isBlank() && dish.isBlank()' in screen


def test_pinduoduo_real_package_in_rules_and_ocr_whitelist():
    """真机拼多多包名 com.xunmeng.pinduoduo 必须同时进规则白名单与自绘页 OCR 兜底。"""
    rules = _s(AB / "AutoBookRules.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    assert 'AppProfile("com.xunmeng.pinduoduo", "拼多多"' in rules
    assert '"com.xunmeng.pinduoduo"' in ocr


def test_merchant_backfill_requires_fresh_same_screen_evidence():
    """商户回填只用本屏证据且限支付后短窗口，营销「万抽」文案绝不落账。"""
    svc = _s(AB / "AutoBookService.kt")
    store = _s(AB / "AutoBookStore.kt")
    rules = _s(AB / "AutoBookRules.kt")
    # 自动读屏不再直接改流水明细；只有用户点击后的ARMED状态才允许 manual=true 回填，收尾/中断清一次请求。
    assert 'attachMerchantToRecentTxn(this, pkg, eta.shop, eta.dish, now)' not in svc
    assert 'AutoBookMealCapture.isArmed(now) && eta.shop.isNotBlank() && eta.dish.isNotBlank()' in svc
    assert 'attachMerchantToRecentTxn(this, pkg, eta.shop, eta.dish, now, manual = true)' in svc
    assert 'AutoBookMealCapture.finish(now)' in svc and 'AutoBookMealCapture.clear()' in svc
    assert 'fun armManualMealDetail(' in svc and 'val svc = activeScreenshotService ?: return false' in svc and 'if (!isEnabled(svc)) return false' in svc
    assert 'now - target.ts > hold' in store and 'MANUAL_MERCHANT_LOOKBACK_MS = 30 * 60_000L' in store
    quality = _s(AB / "AutoBookMerchantQuality.kt")
    assert 'val trusted = AutoBookMerchantQuality.trustedMealDetail(shop, dish) ?: return@synchronized false' in store
    assert 'cleanShop.isBlank() || cleanDish.isBlank() || cleanShop == cleanDish' in quality and 'AutoBookDeliveryEta.isOcrNoiseMerchant("$shopProbe · $dishProbe")' in quality
    assert 'if (!manual && (target.merchant.contains(" · ") && !polluted))' in store
    assert '"万抽"' in rules and '"抽¥"' in rules
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    assert 'val jdFoodBaseline = hit != null || joined.contains("打包费")' in eta and 'val jdFood = jdFoodBaseline || jdCompletedCombo' in eta
    assert 'joined.contains("商品总价") && (joined.contains("运费") || joined.contains("支付有礼"))' in eta
    assert 'JD_SELF_SELECT_EVIDENCE.containsMatchIn(joined)' in eta and 'N荤M素' in eta, "已完成外卖单可能没有打包费/配送态；普通费用词旁还须同时出现外卖自选餐计数结构才能补充状态证据"
    assert 'val jdCompletedCombo =' in eta and 'if (!jdFoodBaseline && jdCompletedCombo && !(shop.endsWith("麻辣烫") && JD_MALATANG_COMBO.matches(dish))) return null' in eta, "词法命中仅候选资格，提取后须绑定最终同店麻辣烫套餐，普通实物标题偶含N荤M素不能命中"
    assert '不锈钢保温杯3荤10素礼盒' in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt"), "整页词法误命中的复审核反例必须回归"
    assert '!listOf("包裹", "快递", "配送地址", "收货地址", "签收", "发货", "售后").any { joined.contains(it) }' in eta, "实物快递/包裹/售后订单必须排除；仅商品总价+运费/支付有礼的普通实物商品单仍拒绝"
    assert '普通实物商品单不得因通用费用词被认成已完成外卖' in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt"), "实物商品单反例须随守卫挂门禁"
    assert 'joined.contains("外卖")' not in eta
    assert '"骑手正赶往商家"' in eta and '"骑手", "赶往"' in eta


def test_douyin_pay_real_package_in_rules_ocr_and_whitelist_migration():
    """真机抖音月付支付壳包 com.larus.nova 必须进规则、OCR 白名单与既有用户迁移。"""
    rules = _s(AB / "AutoBookRules.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    store = _s(AB / "AutoBookStore.kt")
    assert 'AppProfile("com.larus.nova", "抖音"' in rules
    assert '"com.larus.nova"' in ocr
    assert '"com.larus.nova"' in store and 'KEY_SNAPSHOT_MIGRATED_V5' in store


def test_taobao_flash_eleme_confirm_only_and_runtime_migration():
    """真机me.ele：事件/规则身份缺一不可；因历史已支付详情与结果文案重叠，me.ele只允许确认后落账。"""
    rules = _s(AB / "AutoBookRules.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    store = _s(AB / "AutoBookStore.kt")
    service = _s(AB / "AutoBookService.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    store_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    service_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookServiceA11yTest.kt")
    assert 'AppProfile("me.ele", "淘宝闪购（饿了么）"' in rules
    assert '"me.ele"' in ocr and 'AutoBookOcr.isSupported(' in service
    assert 'KEY_ELEME_PAY_MIGRATED_V6' in store and 'eleme_pay_migrated_v6' in store
    assert 'pkgs = pkgs + "me.ele"' in store and 'if (pkg !in cfg.packages) return' in service
    assert '(?:可|再)?(?:得|享|送|领|赢|抽)' in rules
    # 安全交付：不保留仅凭收银台/支付宝包名到达的弱信号自动授权；me.ele只允许用户确认写账，无确认通道不自动兜底。
    assert 'val requireElemeConfirm = txn.packageName == "me.ele"' in service
    assert 'if (requireElemeConfirm && (!useOverlay || overlay == null))' in service
    assert '(AutoBookStore.confirmBeforeCommit(this) || requireElemeConfirm) && useOverlay' in service
    assert '仅允许确认后记账' in service
    for removed in ('ElemeJourneyStage', 'noteElemeForeground', 'consumeElemeJourneyForResult'):
        assert removed not in service, f"禁止把无法证明实际扣款的弱信号自动放行重新带入: {removed}"
    assert 'elemeTaobaoFlashOcrSuccessUsesExistingPaymentRulesAndMarketingPromiseIsNotResult' in rules_test
    assert 'existingInstallGainsElemeOnceWithoutOverwritingUserChoicesOrLedger' in store_test
    assert 'elemeCandidateNeverSilentlyCommitsAndWaitsForUserConfirmation' in service_test


def test_accessibility_tree_first_ocr_only_fallback_is_iron_rule():
    """铁律（用户 2026-12-25 拍板）：自动记账永远优先读无障碍树，拿不到文本才降级离线 OCR。"""
    svc = _s(AB / "AutoBookService.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    # OCR 入口唯一：树<3行/订单详情文本不足时先走树；树完整解析后仍缺结果金额/账户才允许同帧受控补读，不重排为先OCR后树。
    assert svc.count('requestOcrFallback(') == 4  # 定义 + 入口兜底1 + 树解析失败的两处返回分支
    tree_at = svc.index('val treeTexts = captureLines.map { it.text }')
    ocr_at = svc.index('val ocrAtEntry = AutoBookOcr.isSupported(probe.pkg)')
    assert tree_at < ocr_at, "先采集树文本，再决定是否OCR兜底"
    assert 'captureLines.size < 3 || AutoBookOrderDetail.needsOcr(treeTexts)' in svc
    assert 'val result = AutoBookRules.analyze(lines, probe.pkg, refs, cfg.minConfidence)' in svc
    assert 'val supplementalOcr = AutoBookRules.needsSupplementalOcr(' in svc
    assert 'lines, probe.pkg, result.reason, ocrAtEntry, AutoBookOcr.isSupported(probe.pkg)' in svc
    assert 'needsOcrAfterTreeMiss' in _s(AB / "AutoBookRules.kt") and '!ocrAtEntry && ocrSupported && needsOcrAfterTreeMiss' in _s(AB / "AutoBookRules.kt")
    assert svc.count('if (supplementalOcr) requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, lines)') == 2
    parse_at = svc.index('val result = AutoBookRules.analyze(lines, probe.pkg, refs, cfg.minConfidence)')
    assert parse_at < svc.rindex('if (supplementalOcr) requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, lines)'), "只有无障碍树已先被解析并失败后才允许补读"
    assert '仅当无障碍树读不到文本（<3 行）才走截图 OCR' in ocr


def test_purchase_success_tree_signal_and_strong_pay_amount():
    """电商「购买成功」结果页必须按无障碍树实付金额落账，不被推荐价碎片干扰。"""
    rules = _s(AB / "AutoBookRules.kt")
    assert '"购买成功"' in rules
    assert 'CHANNEL_PAY_AMOUNT_RX' in rules
    # 真机 12-27 18:57：实付与「共优惠」在同一无障碍节点，整行含优惠不得丢掉渠道直付金额。
    assert 'EXPLICIT_PAY_AMOUNT_RX' in rules and 'fun explicitPayAmount(' in rules
    assert 'val explicitPaid = explicitPayAmount(line)' in rules and 'explicit.singleOrNull()' in rules
    assert 'NEGATED_PAY_PREFIXES' in rules and '共优惠' in rules
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert 'jdPaySuccessInlineDiscountDoesNotHideChannelPaidAmount' in test
    assert '白条付款¥15.28，共优惠¥0.02' in test
    assert 'explicitPayOptionalDiscountMatrixAlwaysUsesPaidAmountNotDiscount' in test
    assert '"白条付款¥15.28", // 不优惠' in test and '"实付¥15.28",' in test


def test_no_ocr_bypass_path_anywhere_in_autobook():
    """全链路审计：任何场景都不得绕过无障碍树直接 OCR；截图与识别器仅存在于唯一兜底模块。"""
    files = {p.name: _s(p) for p in AB.glob("*.kt")}
    for name, src in files.items():
        for token in ("AutoBookOcr.request(", "takeScreenshot(", "takeScreenshotOfWindow(", "TextRecognition.getClient("):
            if token in src:
                assert name == ("AutoBookService.kt" if token == "AutoBookOcr.request(" else "AutoBookOcr.kt"), \
                    f"{name} 出现绕过无障碍树的 OCR/截图旁路: {token}"
    svc = files["AutoBookService.kt"]
    # 用户显式点击的两条独立通路：只读测试胶囊 + 正式灵动岛手动识别，二者传 manual=true；自动/支付OCR仍走原生产入口且默认manual=false。
    assert svc.count("AutoBookOcr.request(") == 3
    prod = svc[svc.find("private fun requestOcrFallback("):svc.find("private fun requestMealTestOcr(")]
    manual = svc[svc.find("private fun requestMealTestOcr("):svc.find("private fun finishMealTest(")]
    formal_start = svc.find("/** 正式灵动岛右侧点击唯一入口")
    formal = svc[svc.find("private fun requestIslandMealOcr("):svc.find("private fun processIslandMealLines(")]
    assert "AutoBookOcr.request(" in prod and "manual = true" not in prod
    assert "AutoBookOcr.request(" in manual and "manual = true" in manual
    assert formal_start > 0 and "AutoBookOcr.request(" in formal and "manual = true" in formal
    # 两条手动入口都先取无障碍树，只有树缺行或订单明细需要兜底时才请求离线OCR。
    test_capture = svc[svc.find("private fun captureMealTest("):svc.find("private fun requestMealTestOcr(")]
    formal_capture = svc[svc.find("private fun captureIslandMeal("):svc.find("private fun requestIslandMealOcr(")]
    for block in (test_capture, formal_capture):
        assert "val capture = pickRicherRoot(pkg, null)" in block and "AutoBookOrderDetail.needsOcr(lines)" in block
    for block in (manual, formal):
        assert "excludeRects = rects" in block and "manual = true" in block
    assert svc.index("val captureLines = capture.lines") < svc.index("captureLines.size < 3")


def test_focused_window_beats_stale_same_app_window():
    """同 App 多窗口并存时（如抖音支付壳包），必须优先当前焦点窗口，不被残留旧页文本盖住。"""
    svc = _s(AB / "AutoBookService.kt")
    assert 'focusedRoot' in svc and 'w.isFocused' in svc
    assert 'if (focusedWin != null && AutoBookWindowGate.sameApp(pkg, fp))' in svc
    assert 'RootCapture(focusedRoot, lines, images)' in svc and '焦点窗口优先' in svc


def test_two_stage_order_detail_backfill_never_changes_amount_or_category():
    """购物阶段2：订单页商品名只回填 merchant，金额/账户/类目/去重键不动，且不强制餐饮外卖。"""
    store = _s(AB / "AutoBookStore.kt")
    svc = _s(AB / "AutoBookService.kt")
    assert 'fun attachOrderDetailToRecentTxn(' in store
    assert 't.copy(merchant = clean)' in store
    assert 'observeOrderDetail(' in svc and 'AutoBookOrderDetail.parse(' in svc
    assert 'fromDeliveryOrder = true' not in store.split('fun attachOrderDetailToRecentTxn(')[1]


def test_payment_capture_latency_is_minimized_without_stale_retry_storm():
    """支付成功页落账延迟最小化：首帧快校验 + 并行看门狗 + 过期重试立即终止 + 单次树遍历。

    真机 12:20:59~12:21:11 轨迹出现 17 条「过期抓取丢弃 age=20~24s」与「窗口校验超时」，
    根因 = 250ms 固定延迟 + 单线程 guard 串行等待 1.5s 超时 + 过期 probe 仍重试 16 次。
    """
    svc = _s(AB / "AutoBookService.kt")
    assert 'WINDOW_RETRY_MS = 60L' in svc, '首帧窗口校验延迟必须压到 60ms'
    assert 'POLL_RECHECK_MS = 1_200L' in svc, '前台轮询复查间隔必须压到 1.2s'
    assert 'Executors.newFixedThreadPool(4)' in svc, '看门狗必须并行等待，禁止单个 1.5s 超时堵住整条队列'
    sv = svc[svc.find('private fun scheduleVerify('):svc.find('private fun probeForeground(')]
    assert 'probe.createdAt > STALE_CAPTURE_MS' in sv, '过期 probe 必须立刻终止重试，禁止堆积过期抓取'
    # 树只遍历一次：pickRicherRoot 连同 lines 一起交给 handleCapture，避免二次全树 IPC
    assert 'private data class RootCapture(' in svc
    assert 'RootCapture(focusedRoot, lines, images)' in svc
    assert 'val captureLines = capture.lines' in svc
    assert 'collectLines(root)' not in svc[svc.find('private fun handleCapture('):]


def test_payment_result_near_real_time_fast_path_preserves_all_gates():
    """2026-12-28 美团 H5 收银台 30s 延迟：加速门控必须收窄到支付上下文，且不得续期/重启。

    仅明确收银台交互首次进入开启固定支付会话加速（180s，涵盖H5密码/结果页）；普通聊天/商品/点餐
    保持 800ms/1.2s 与 2000ms OCR 原节拍。落账/离页释放预算，耗尽不续期不重启。
    2027-01-01 v278真机：美团H5收银链路从HybridCashier出现到回执绘制约25.3s，旧20s预算先耗尽；
    且OCR读到的支付上下文从未arm，只有树>=3行才可能进快速路。独立复审又抓出落账后重arm/超时后spent卡死/确认模式漏停表。
    最终只arm明确收银台交互、结果/历史单不arm；统一成功后置清预算，确认模式也走；探针在途不叠发。
    既有轮询常量、树优先/OCR 后置、AutoBookRules 与去重全部保留。
    """
    svc = _s(AB / "AutoBookService.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    assert 'POLL_INTERVAL_MS = 800L' in svc
    assert 'POLL_RECHECK_MS = 1_200L' in svc
    assert 'ACCEPT_GAP_MS = 150L' in svc
    assert 'WINDOW_RETRY_MS = 60L' in svc
    m = re.search(r'FAST_PAY_POLL_MS = (\d+)L', svc)
    assert m and int(m.group(1)) <= 150, '支付结果态加速子循环必须压到 150ms 以内'
    w = re.search(r'FAST_PAY_WINDOW_MS = ([\d_]+)L', svc)
    budget = int(w.group(1).replace('_', '')) if w else 0
    assert 120_000 <= budget <= 180_000, '固定支付会话预算须覆盖慢支付且仍有界，禁止常驻高频扫描'
    assert 'MIN_GAP_MS = 2000L' in ocr, '普通页面必须保持已验证 2000ms OCR 节拍'
    f = re.search(r'FAST_MIN_GAP_MS = (\d+)L', ocr)
    assert f and int(f.group(1)) <= 400, '加速态 OCR 兜底限频必须压到 400ms 以内'
    assert 'fast: Boolean = false' in ocr and 'baseGap = if (fast) FAST_MIN_GAP_MS else MIN_GAP_MS' in ocr
    assert 'failStreak' in ocr and 'MAX_BACKOFF_MS' in ocr, 'OCR 高频重试必须有连续失败退避'
    # 纯决策门控：仅支付上下文 arm，已在窗内不续期，预算耗尽不重启。
    assert 'fun isPaymentContext(' in svc and 'PAY_CONTEXT_TOKENS' in svc
    decision = svc[svc.find('fun shouldArmFastPay('):svc.find('private fun isFastPay(')]
    assert 'AutoBookOcr.isSupported(pkg)' in decision
    assert 'now < fastUntilMs && currentPkg == pkg' in decision, '加速窗内绝不能续期'
    assert 'spentPkg == pkg' in decision, '预算耗尽后普通轮询不得重启加速'
    assert 'isPaymentContext(lines)' in decision
    tokens_raw = svc[svc.find('private val PAY_CONTEXT_TOKENS'):svc.find('private val PAY_RESULT_VETO_TOKENS')]
    tokens = tokens_raw[:tokens_raw.find(')')]
    for banned in ('支付成功', '交易成功', '付款成功', '支付完成', '待支付', '待付款', '已支付', '实付金额', '应付金额', '支付方式', '付款方式', '付款码', '立即支付', '立即付款', '指纹支付', '面容支付', '免密支付', '扣款方式', '信贷分期付款'):
        assert f'"{banned}"' not in tokens, f'结果态/待付款列表/历史订单/钱包/支付设置词不得单独启动快速路: {banned}'
    assert 'PAY_RESULT_VETO_TOKENS' in svc and 'AutoBookRules.isPaymentResultHeading(line)' in svc and '账单详情' in svc, '已结算结果含付款渠道/营销时必须整帧否决arm'
    arm = svc[svc.find('private fun armFastPay('):svc.find('private val fastPayTick')]
    assert 'shouldArmFastPay(pkg, lines, now, fastPayUntilMs, fastPayPkg, fastPaySpentPkg)' in arm
    assert 'fastPaySpentPkg = pkg' in arm
    assert 'if (reason == "已落账") {' in arm and 'fastPaySpentPkg = ""' in arm, '落账无论预算是否已超时都释放spent'
    assert 'if (fastPayUntilMs == 0L) return@synchronized false' in arm, '只有超时/离页分支允许早退，落账不得早退'
    assert 'fastPayLock' in arm and 'synchronized(fastPayLock)' in arm, 'worker落账与IPC超时/离页必须同锁'
    assert 'armFastPay(probe.pkg, lines)' in svc[svc.find('private fun handleCapture('):]
    # H5/Taro树<3行时只能OCR读到支付上下文：必须同源arm，否则整条快速链路永远不启动。
    ocr_commit = svc[svc.find('private fun commitOcrPayment('):svc.find('private fun commitWithChatListHint(')]
    assert 'armFastPay(pkg, lines)' in ocr_commit, 'OCR支付上下文必须能启动同一固定预算加速'
    assert ocr_commit.index('armFastPay(pkg, lines)') < ocr_commit.index('AutoBookRules.analyze(')
    assert 'FAST_MIN_GAP_MS = 300L' in ocr, '加速态OCR仍为300ms，不放松普通页面2s节拍'
    # 加速子循环只增量调度 probeForeground，绝不直接落账或跳过规则/去重。
    tick = svc[svc.find('private val fastPayTick'):svc.find('private fun probeForeground(')]
    assert 'probeForeground()' in tick
    assert 'AutoBookStore.commit' not in tick and 'handleResolved' not in tick
    assert 'disarmFastPay("超时或离页")' in tick
    assert 'fastTickInFlight.compareAndSet(false, true)' in tick and 'onDone = { fastTickInFlight.set(false) }' in tick, '慢IPC期间不得每120ms叠发探针'
    guard_fn = svc[svc.find('private fun runIpcGuarded('):svc.find('private fun scheduleVerify(')]
    assert 'finally {' in guard_fn and 'onDone()' in guard_fn, '探针无论成功/失败/超时/队列拒绝都必须释放in-flight'
    fg = svc[svc.find('private fun probeForeground('):svc.find('override fun onAccessibilityEvent(')]
    assert '!isFastPay(pkg, now) && now - lastPollAt < POLL_RECHECK_MS' in fg
    assert 'AutoBookWindowGate.sameApp(fg,' in fg, '窗口发现兜底仍必须按包名校验'
    assert fg.count('clearFastPaySpentIfLeft(pkg)') >= 2, '非法包和合法白名单内别的App都须释放上一轮'
    assert 'if (pkg != fastPayPkg) {\n            disarmFastPay("前台已离开加速页")\n            clearFastPaySpentIfLeft(pkg)' in fg, '美团切到微信等合法App必须立即停本包快速探针并清spent'
    assert 'FOREGROUND_FALLBACK_MS = 1_500L' in svc, '陈旧事件包不可无限期作为OCR前台身份'
    fgp = svc[svc.find('private fun foregroundPkg():'):svc.find('private fun handleCapture(')]
    assert 'age !in 0..FOREGROUND_FALLBACK_MS' in fgp and 'w.isFocused' in fgp and 'AutoBookWindowGate.sameApp(recent,' in fgp, '回退仅限1.5秒内且系统确有聚焦同包应用窗口'
    assert 'foregroundPackage = pkg\n            foregroundPackageAt = SystemClock.elapsedRealtime()' in svc, '真实非噪声窗口状态事件必须刷新前台时间戳'
    clear = svc[svc.find('private fun clearFastPaySpentIfLeft('):svc.find('private fun armFastPay(')] if svc.find('private fun clearFastPaySpentIfLeft(') < svc.find('private fun armFastPay(') else svc[svc.find('private fun clearFastPaySpentIfLeft('):svc.find('private fun probeForeground(')]
    assert 'if (pkg.isBlank() || pkg == packageName) return' in clear
    assert 'fastPaySpentPkg != pkg' in clear
    assert 'handleCapture(pickRicherRoot(' in fg
    settled = svc[svc.find('private fun afterCommitted('):svc.find('private fun commitNow(')]
    assert 'disarmFastPay("已落账")' in settled, '统一成功后置必须清表释放预算'
    assert 'afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = true)' in svc[svc.find('private fun commitNow('):svc.find('private val SILENT_COMMIT_REASONS')]
    confirm = svc[svc.find('overlay?.showConfirm('):svc.find('private fun afterCommitted(')]
    assert 'onSettled = { committed ->' in confirm and 'if (committed) {' in confirm and 'afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = false)' in confirm, '确认模式实际提交成功也必须停表/清spent/弹顶部岛'
    assert '} else {' in confirm and 'markOcrPageCommitted(txn, holdOcrPkg)' in confirm, '确认命中去重只登记驻留，绝不复用成功岛/健康/清预算'
    assert 'if (AutoBookRules.isOcrPageDedupReason(res.reason)) onSettled?.invoke(false)' in _s(AB / 'AutoBookOverlay.kt')
    state_test = _s(ROOT / 'app/app/src/test/java/com/example/butler/autobook/AutoBookServiceA11yTest.kt')
    assert 'settledAfterExpiredBudgetClearsSpentAndResultPageNeverRearms' in state_test, '必须有真实arm/disarm状态回归，不能只测纯决策函数'
    assert 'assertFalse("普通页面误入快速路: $name", AutoBookService.shouldArmFastPay(meituan, page' in state_test
    assert 'fast = isFastPay(pkg)' in svc[svc.find('private fun requestOcrFallback('):]
    # 树优先 + OCR 后置铁律与唯一入口未动。
    hc = svc[svc.find('private fun handleCapture('):]
    ocr_at = hc.find('requestOcrFallback(')
    tree_at = hc.find('val captureLines = capture.lines')
    assert ocr_at > tree_at > 0, 'OCR 仍必须在无障碍树解析之后才触发'
    assert '仅当无障碍树读不到文本（<3 行）才走截图 OCR' in ocr
    assert 'AutoBookRules.analyze(' in hc and 'commitOcrPayment' in hc


def test_ocr_never_admits_text_baked_into_delivery_images():
    """OCR 不得把外卖图片/商品宣传图上的文字识别进记账证据。"""
    post = _s(AB / "AutoBookOcrPost.kt")
    ocr = _s(AB / "AutoBookOcr.kt")
    svc = _s(AB / "AutoBookService.kt")
    assert 'fun dropInsideImages(' in post and 'fun dropImagePromo(' in post
    assert 'fun isPromoSlogan(' in post and 'fun stripImageSlogansFromMerchant(' in post
    assert 'AutoBookOcrPost.stripImageSlogansFromMerchant(t.merchant)' in _s(AB / "AutoBookStore.kt")
    assert 'AutoBookOcrPost.dropInsideImages(' in ocr
    assert 'AutoBookOcrPost.dropImagePromo(' in ocr
    enh = _s(AB / "AutoBookOcrImageEnhance.kt")
    assert 'AutoBookOcrImageEnhance.prepareForOcr(bmp)' in ocr and 'InputImage.fromBitmap(prepared ?: bmp, 0)' in ocr, '离线OCR必须实际接入暗底反色/弱对比增强，浅底no-op仍原图'
    assert 'prepared?.recycle()' in ocr and 'bmp.recycle()' in ocr, '增强位图及原图在成功/异常路径都要回收'
    assert 'darkCount * 100L >= total * 85L' in enh and 'brightCount * 100L >= total * 80L' in enh and 'darkest > 150' in enh, '暗底须85%绝对多数、弱对比须亮底多数且全图无深色像素；正常/混合浅底不得改写'
    assert '!= 255' in enh and 'return null' in enh, '非不透明或异常输入回退原图，不能猜底色或强制不透明'
    assert 'Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)' in enh and 'catch (_: Throwable)' in enh, '像素增强失败必须降级原图'
    assert 'AutoBookOcrImageEnhanceTest' in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookOcrImageEnhanceTest.kt")
    assert 'excludeRects' in ocr and 'excludeRects' in svc
    assert 'cls.contains("Image", true)' in svc
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    assert 'AutoBookOcrPost.isPromoSlogan(s)' in eta
    assert 'MAX_JD_DISH_LEN = 32' in eta, '菜名不再按 8 字误杀；仅保留防整段文案的宽上界'
    assert 'JD_LEADING_BRACKET_TAG' in eta and 'JD_BRACKET_GROUP' in eta and 'JD_SIZE_WORD' in eta and 'JD_MARKETING_TAIL' in eta, '括号按对逐组判断：纯规格/营销才剥，真实配料与正文保留'
    assert 'JD_SIZE_ONLY_PAREN' in eta and 'if (rel >= 0) rel + 1 else -1' in eta, '前导括号先看闭括号后的正文/包装，不能凡含餐品字就吞正文'
    assert 'startsWith("国")' not in eta and 'JD_GENUINE_GUO_PREFIXES' not in eta, '禁止白名单式盲删真品牌首字；无独立角标证据保留歧义'
    assert "it == '…'" in eta and "it == '.'" in eta, 'UI 省略号截断不能冒充完整菜名入账'
    assert 'SLOGAN_FILLER' in post and 'han.length < 2' in post and '!DISH_WORD.containsMatchIn(han)' in post, '只过滤去掉营销词/语气词后无实质正文的纯口号；不用长度/词数/有限食材表拒绝真实长名与未知食材'
    assert 'hits >= 4' not in post and 's.length >= 10' not in post, '撤回会误杀4–5修饰词真实菜名及未知食材的宣传密度/长度硬阈值'
    assert 'bestPenalty' not in eta and 'promoStrength' not in eta and 'hasFoodEvidence' not in eta, '撤回会误选广告/误拒真实菜的营销分与食材字证据打分'
    assert 'for (j in maxOf(prev + 1, 0) until anchor)' in eta and 'for (j in next - 1 downTo anchor + 1)' in eta and 'if (candidate.isNotEmpty() && isJdDishName(candidate)) { firstDish = candidate; break }' in eta, '菜名候选按页面结构顺序：价格前取标题最先、重排价格后取块尾，无价格回退只取首个，不让更近/低分广告反超'
    assert '四溢|流油' in post and '锅气|十足|鲜美|可口|即化|留香|香气|軟糯|香甜|舒心|悦目' in post and 'SLOGAN_FILLER' in post, '纯口号过滤需覆盖体验/口感补语；含真实菜名残字者仍保留，不靠固定长度或词数'
    assert '店铺名后括号内的门店地址/分店信息对记账无意义，一律剥离。' in eta
    assert 'replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()' in post
    assert 'replace(Regex("""[（(][^）)]*[）)]?"""), "").trim()' in eta
    assert 'COOK_TAIL' in post, '店名尾部粘上菜品尾段时折叠烹饪动词，不写死具体商家'
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookOcrPostTest.kt")
    assert 'imageTextInsidePictureNeverEntersOcrEvidence' in test
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'imagePromoSlogansNeverBecomeJdDishNames' in eta_test


def test_ocr_navigation_noise_never_becomes_shop_or_dish():
    """导航/地图卡片文案不得进店名或菜品，且可信树结果可纠正同单 OCR 污染。"""
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    assert 'NON_ORDER_LEXICON' in eta and '"高速"' in eta and '"地图"' in eta
    assert 'fun isOcrNoiseMerchant(' in eta
    assert '!s.first().isLetterOrDigit()' in eta
    assert 'if (partial.etaAtMs > 0L) {' in eta and 'shop = partial.shop.ifBlank { saved.shop }' in eta
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'navigationCardTextNeverBecomesJdShopOrDish' in eta_test


def test_eta_island_and_receipt_overlay_never_cover_top_bar_buttons():
    """灵动岛收起态必须完整落在状态栏安全区内，宽度避开左右按键；记账回执卡不压顶栏。"""
    island = _s(AB / "AutoBookEtaIsland.kt")
    assert 'MAX_ISLAND_WIDTH_DP = 188' in island, '居中宽度须小于两侧按键间的安全区'
    assert 'COLLAPSED_HEIGHT_DP = 26' in island, '收起态高度须小于状态栏高度'
    assert '(statusBarTop() - px(COLLAPSED_HEIGHT_DP)) / 2' in island, '灵动岛垂直居中于状态栏内，不压应用顶栏'
    assert 'LinearLayout.LayoutParams(px(MAX_ISLAND_WIDTH_DP)' in island, '展开态同样受安全宽度约束'
    assert 'maxWidth = px(64)' in island, "左侧送达时间仍限宽，不挤占识别按钮"
    assert island.count('layoutParams = LinearLayout.LayoutParams(px(MAX_ISLAND_WIDTH_DP)') >= 2, "收起胶囊与展开卡均固定受188dp安全宽度约束"
    assert 'roundBg("#FFE7C44A", 12)' in island and 'setCompoundDrawablesWithIntrinsicBounds(ScanGlyphDrawable()' in island, "右侧为金色圆角扫描框识别按钮，不是被截断的店名文字"
    assert 'private fun shortEta(' in island, '收起态只保留 HH:mm 送达，避免撑宽胶囊'
    overlay = _s(AB / "AutoBookOverlay.kt")
    assert 'y = statusBarTop() + px(56)' in overlay, '记账回执卡下移到顶栏按键区之下'


def test_prepayment_cashier_never_books_and_delivery_merchant_wins_category():
    """付款前收银台/积分营销文案不得落账；真实结果页金额与餐饮商户归类须准确。"""
    rules = _s(AB / "AutoBookRules.kt")
    assert 'PRE_PAYMENT_SIGNALS' in rules and '"使用密码"' in rules
    assert 'PROMISE_RESULT_RX' in rules, '「支付成功得2积分」类积分营销文案不是结果态'
    assert 'isResultHeading(' in rules and 'resultPayAmount' in rules, '真实结果页标题金额须优先于订单总额'
    assert '木桶饭' in rules and '土豆饭' in rules, '常见主食词须能覆盖渠道名，避免外卖归入购物消费'
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert 'alipayCashierConfirmPageNeverBooksBeforePayment' in test
    assert 'alipayRealPaymentSuccessPageStillBooksExactPayAmount' in test
    assert 'deliveryMerchantOverridesChannelNameInCategory' in test


def test_meituan_order_anchor_and_recommendation_cards_never_pollute_eta_or_merchant():
    """订单页真实店名无（分店）后缀时须从「商品费用」锚点取；推荐流/月售/旧单 ETA 绝不污染灵动岛或流水。"""
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    store = _s(AB / "AutoBookStore.kt")
    svc = _s(AB / "AutoBookService.kt")
    assert 'GOODS_ANCHORS' in eta and 'shopAfterGoodsAnchor(' in eta, '店名须以订单页商品区标题为锚点，不强制（分店）后缀'
    assert 'RECOMMEND_START' in eta and '"更多推荐"' in eta and 'recIdx' in eta, '解析窗口必须在推荐流起点截断'
    assert 'parsePaidItems(' in eta and 'isPaidItemName(' in eta, '菜品须按已付价格成对提取，¥0 赠品/规格/月售不算菜品'
    assert 'PROMO_NOISE' in eta and 'fun isPollutedEta(' in eta
    # 2026-12-30 用户批准同单ETA修正跟随：时间变化不再一律视为新单；必须有同店/同菜且无冲突身份证据才继承。
    assert 'fun sameOrderContinuity(saved: DeliveryEta?, partial: DeliveryEta): Boolean' in eta
    assert 'if (ss.isNotEmpty() && ps.isNotEmpty() && ss != ps) return true' in eta and 'if (sd.isNotEmpty() && pd.isNotEmpty() && sd != pd) return true' in eta, '店铺或菜品明确冲突仍是新订单，不得套用旧单明细'
    assert 'if (conflictingOrderIdentity(saved, partial)) return partial' in eta and 'terminalIdentityMatches(saved, partial)' in eta, '同ETA不同店菜/订单号必须先判新单；终态须更强身份'
    assert 'if (!activeSaved || saved == null) return partial' in eta and 'if (saved.etaAtMs == partial.etaAtMs || sameOrderContinuity(saved, partial)) return saved.copy(' in eta, '同店菜可修正ETA并继承稳定键；无身份证据仍按新单保守处理'
    assert 'private fun detectTerminal(clean: List<String>): TerminalHit?' in eta and 'enum class DeliveryPhase { SCHEDULED, DELIVERED, COMPLETED, CANCELED }' in eta
    assert 'val stateOk = if (isJd) jdFood else (ORDER_STATE.any { joined.contains(it) } || terminal != null)' in eta, '终态不得放宽京东非餐饮识别，也仅明确状态词进入终态'
    assert 'terminalShownAtMs' not in _s(AB / "AutoBookEtaIsland.kt") and 'TERMINAL_STAY_MS = 8_000L' in _s(AB / "AutoBookEtaIsland.kt"), '终态短暂停留8秒后收起，不用到点/旧ETA制造完成'
    for marker in ('appConfirmedCompletionAndRevisedEtaUpdateSameOrderWithoutLosingTrustedDetails', 'AutoBookDeliveryEta.sameOrderContinuity(saved, oldOtherDish)', 'explicitTerminalStatusOnlyEndsMatchingTrackedOrderAndNeverResurrectsFromClock', 'parseCompletedDeliveredAndCanceledOrderPagesAsExplicitAppStatus'):
        assert marker in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    quality = _s(AB / "AutoBookMerchantQuality.kt")
    assert 'val trusted = AutoBookMerchantQuality.trustedMealDetail(shop, dish) ?: return@synchronized false' in store
    assert 'cleanShop.isBlank() || cleanDish.isBlank() || cleanShop == cleanDish' in quality and 'AutoBookDeliveryEta.isOcrNoiseMerchant("$shopProbe · $dishProbe")' in quality
    assert 'isPollutedEta(savedEta)' in svc and 'isPollutedEta(merged)' in svc and 'isPollutedEta(saved)' in svc, '启动恢复、本屏合并与终态匹配输入都要拒绝/清除污染 ETA'
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'meituanBareShopNameAfterGoodsHeadingAndPaidDishesOnly' in test
    assert 'meituanRecommendationCardsAfterMoreRecommendNeverBecomeShopOrDish' in test
    assert 'changedEtaIsANewOrderAndNeverInheritsOldShopOrDish' in test
    assert 'promoCompositeMerchantIsRecognizedAsNoiseAndCorrectMerchantIsNot' in test


def test_jd_ocr_badge_artifact_and_bracketed_dish_never_pollute_final_fields():
    """真机暗色京东订单页：外卖角标读成 e 粘店名、菜品带括注/汤面分离后缀时，最终字段仍须干净且不得用大份代菜。"""
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    for concrete in ("兰州牛肉拉面", "麻辣牛肉面", "e兰州", "中海店"):
        assert concrete not in eta, f"生产解析不得写死具体订单内容: {concrete}"
    assert 'private fun normalizeJdDish(raw: String, shopHint: String = "")' in eta
    assert 'normalizeJdDish(raw, shop)' in eta and 'normalizeJdDish(before, shop)' in eta and 'normalizeJdDish(head, shop)' in eta, "店铺语境须贯穿标题候选与价格归一，不能漏掉某些调用导致套餐/截断规则分叉"
    assert 'for (off in listOf(-1, -2))' in eta and 'val score = han * 10' in eta, "进店上方真实长店名须胜过夹在中间的短角标误读，不能取第一个合法串、也不能把下方菜品当店名"
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'val suspected = (s.startsWith("到") || s.startsWith("外") || s.startsWith("肉")) && tailHan >= 6' in eta and '"到味", "到家"' in eta and '"外焦"' in eta and '"肉食"' in eta, "角标首字启发式统一只剥长中文名，短名/中点短品牌及常见真实餐饮词素保真"
    assert '"到味·小炒店(示例店)" to "到味·小炒店"' in test and '"肉食者炭火烤肉店(示例店)" to "肉食者炭火烤肉店"' in test and '"外焦里嫩炭火烤肉店(示例店)" to "外焦里嫩炭火烤肉店"' in test, "独立复审品牌误删反例必须回归"
    assert 'val dishStart = if (anchor >= 0) anchor + 1 else shopIdx + 1' in eta, "真实店名上移时菜品区仍从进店之后开始，角标碎片不能回填成菜"
    assert '螺[蛎蠣]粉' in eta and 'canonicalJdEllipsis' in eta and 'canonicalJdComboDish' in eta and 'JD_MALATANG_COMBO' in eta, "八类真机根因：螺蛳粉形近、可见截断诚实展示、同店自选荤素组合计数归一"
    assert 'if (stem.any { it == \'…\' || it == \'⋯\' || it == \'.\' }) return false' in eta and 'if (clipped && stem.length > MAX_JD_DISH_LEN) return false' in eta, "只允许末尾单个省略号；中间残片、数字规格、超长断行仍拒绝，禁止猜隐藏尾部"
    for concrete in ("柳滋味", "刘文祥", "花小小", "大头家", "黄大妈", "示例牌"):
        assert concrete not in eta, f"修复必须是通用结构规则，不得写死真实/合成商户: {concrete}"
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'jdDarkOcrCompletedOrderPatternsMatchCalibratedShopDishAndHidePortionsOnlyInTestCard' in test, "八类已完成单回归必须随改前守卫挂门禁"
    assert 'assertEquals("只保留可见截断并统一为单个省略号，不能输出嫩滑爽口或补出隐藏的牛肉饭", "腐竹炒鲜切…", clipped.dish)' in test, "截断只保留可见部分且不得补隐藏牛肉饭"
    assert 'assertFalse("测试卡不再展示数量/规格份量行", jdReport.text().contains("份量："))' in test and 'assertTrue("隐藏展示行不删结构化数据"' in test, "测试卡只展示店铺菜品，但底层份量仍须完整保留"
    assert 'JD_SHOP_BADGE_NOISE_PREFIX' in eta and '[aAeE]' in eta and '外到' in eta, "外卖角标 OCR 的单字母(e/a/A)或外到噪声前缀须清洗，不能只处理旧版 e"
    assert "replace('｜', '|')" in eta and "trim('|', ' ', '\\u3000')" in eta, "去掉同行外卖标签后残留的竖线/空格须清洗，不能因此拒掉整间店"
    assert 'fun repairJdOcrMeatGlyphs(' in eta and "[牛羊猪鸡鸭鹅][肉内]+" in eta and "replace('內', '内')" in eta and 'm.value.first() + "肉"' in eta, "暗色订单页肉/内字形混淆及重复字须归一到所有常见肉类，不能污染最终店名菜品"
    assert 'repairJdOcrMeatGlyphs(s)' in eta and 'repairJdOcrDishGlyphs(tidy(s))' in eta, "店名与菜品清洗出口都要经过字形修复"
    assert 'val snail = fixedGrain.replace(Regex("""螺[蛎蠣]粉"""), "螺蛳粉")' in eta and 'return repairJdOcrMeatGlyphs(snail)' in eta and 'groupValues[2] + "米"' not in eta, "菜品域形近修复须经螺蛳粉固定词保护与肉类归一，但不无差别全局替换来/妙"
    assert 'grain.replace(raw) { m -> m.groupValues[1] + "米" }' in eta and '(?![金蒙脏部衣裤膜])' in eta, "仅强食材/烹饪锚点米来归一，并保护鸡内金/内蒙/内脏等真实词"
    assert '汤面分离' in eta and '汤粉分离' in eta and 'endsWith("份")' in eta, "汤面分离等包装选项和大小份规格不得进入菜品"
    assert 'val tag = JD_LEADING_BRACKET_TAG.find(s)' in eta and 'JD_BRACKET_GROUP.replace(s)' in eta and 'val after = s.substring(leadClose + 1)' in eta, "前导/中置/尾随括号须结合剩余正文与成对内容判断，不能见字就吞或删"
    assert 'if (after.isEmpty() || isJdPackagingTail(after)) s = inner' in eta and 'JD_MARKETING_TAIL.matches(inner)' in eta, "只有整道菜被括住才取内文，只有纯营销才整组剥，真实加料保留"
    assert 'replace("前腿肉鲜肉", "前腿肉")' in eta and 'replace("肉鲜肉", "肉")' not in eta, "冗余鲜肉清理不得泛化吞掉牛肉鲜肉包的真实鲜肉"
    assert 'JD_TRAILING_BRACKET_GROUP' not in eta and 'cooked.replace' not in eta, "撤回会吞多组/真实词的旧写法"
    test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    for marker in (
        "jdScreenshotDishMatrixStripsTasteTagsRepairsGlyphsAndNeverInventsEllipsizedTail",
        "jdDishNormalizationGeneralizesToUnseenLongNamesTagsAndContextualGlyphRepair",
        "jdPriceBoundNamePrefersRealDishOverCloserSloganWithMarketingWords",
        '"鸡内金炒饭" to "鸡内金炒饭"',
        '"牛肉鲜肉包" to "牛肉鲜肉包"',
        '"国华大饭店(中山路店)" to "国华大饭店"',
        '"羊内蒙涮肉馆(示例店)" to "羊内蒙涮肉馆"',
        '"猪内脏汤馆(示例店)" to "猪内脏汤馆"',
        '"香辣木耳" to "香辣木耳"',
        '"香辣蛙" to "香辣蛙"',
        '"A佳餐厅(示例店)" to "A佳餐厅"',
        '"到味餐厅(示例店)" to "到味餐厅"',
        '"牛肉面（加2片牛肉）" to "牛肉面加牛肉"',
        '"酸辣粉（加2勺辣椒油）" to "酸辣粉加辣椒油"',
        '"正宗招牌秘制香辣牛肉盖浇饭" to "正宗招牌秘制香辣牛肉盖浇饭"',
        '"牛内脏汤" to "牛内脏汤"',
        '"【麻辣牛肉面】大碗" to "麻辣牛肉面"',
        "jdRealOcrBadgeNoiseAndBracketedDishWithSoupSeparateOption",
        "jdDishSizeTokensNeverBecomeDishWhenNoRealDishIsVisible",
        "jdV253RealOcrBadgeNoiseAndMeatGlyphVariantsAllEndAtExactFinalFields",
        "jdRealBrandNamesAreNotMangledByBadgeNoiseCleanup",
        'assertEquals("兰州牛肉拉面", e.shop)',
        'assertEquals("麻辣牛肉面", e.dish)',
        'assertEquals("", e.dish)',
        '"[麻辣牛肉面<]汤面分离"',
        '"外到兰州牛肉拉面(中海店)"',
        '"a兰州牛肉内拉面(中海店)"',
        '"A兰州牛內拉面(中海店)"',
        '"兰州牛内拉面(中海)"',
        '"|外卖 |兰州牛内拉面(中海)"',
    ):
        assert marker in test, f"缺少真机形态回归断言: {marker}"


def test_tree_payment_result_missing_fields_supplements_ocr_and_wechat_images_never_book():
    """12-29 17:50 真机事故：美团支付结果未落账，随后微信发送该截图却被整图OCR误记为微信支付并污染商户。"""
    svc = _s(AB / "AutoBookService.kt")
    rules = _s(AB / "AutoBookRules.kt")
    hint = _s(AB / "AutoBookWechatHint.kt")
    own = _s(AB / "AutoBookOwnUiFilter.kt")
    island = _s(AB / "AutoBookEtaIsland.kt")
    # 钱不能被改成微信；图片里的另一笔支付截图不是微信支付凭证。门控必须在请求前和OCR回调两处生效。
    assert 'fun needsOcrAfterTreeMiss(lines: List<String>, packageName: String, reason: String): Boolean' in rules
    assert 'reason != "未提取到唯一金额" && !reason.startsWith("付款账户无法唯一匹配")' in rules
    # 补读只认树内独立支付结果标题；普通已完成订单详情的通用锚点不得触发旧单OCR重记，微信走既有入口不补读。
    assert 'fun isPaymentResultSurface(lines: List<String>, packageName: String): Boolean' in rules
    assert 'if (!clean.any { isResultHeading(it) }) return false' in rules
    assert 'TAKEOUT_OVERLAY_HOSTS' not in rules and 'return behind >= 2' not in rules
    assert 'if (profileFor(packageName) == null || packageName == "com.tencent.mm") return false' in rules
    assert '普通已完成订单详情' in rules and '普通聊天气泡' in rules
    assert 'fun isImageTransferSurface(treeLines: List<String>, ocrLines: List<String> = emptyList()): Boolean' in hint
    assert 's.contains("正在发送")' in hint and 'SEND_BUTTON.matches(s) || PREVIEW_BUTTON.matches(s)' in hint and 's.contains("最近项目")' in hint
    assert 'tree.all { it in VIEWER_CHROME_ONLY }' in hint and 'tree.any { it == "保存图片" }' in hint and 'tree.any { it == "转发给朋友" }' in hint
    assert 'if (tree.any { it in MEDIA_NODES }) return true' in hint and 'AutoBookRules.isPaymentResultHeading(it)' in hint
    assert hint.index('tree.all { it in VIEWER_CHROME_ONLY }') < hint.index('val strictHint = AutoBookWechatHint.parse(ocrLines)')
    assert hint.index('if (tree.any { it in MEDIA_NODES }) return true') < hint.index('val strictHint = AutoBookWechatHint.parse(ocrLines)')
    assert 'if (strictHint.isChatList && strictHint.payAmount != null && strictHint.banks.isNotEmpty()) return false' in hint
    assert '交易成功!¥27.36' in _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookWechatHintTest.kt")
    assert 'RESULT_HEADING_RX' in rules and '[!！:：,，、·\\-—]?' in rules, "结果标题允许OCR装饰/金额间标点，微信媒体门复用同一归一"
    assert 'if (pkg == "com.tencent.mm" && AutoBookWechatHint.isImageTransferSurface(treeLines))' in svc
    assert 'if (pkg == "com.tencent.mm" && AutoBookWechatHint.isImageTransferSurface(treeLines, lines))' in svc
    cb = svc.index('AutoBookOcr.request(this, pkg, windowId, excludeRects = imageRects')
    gate_at = svc.index('AutoBookWechatHint.isImageTransferSurface(treeLines, lines)', cb)
    filter_at = svc.index('AutoBookOwnUiFilter.withoutOwnIslandUi(lines, etaIsland?.ownUiLines().orEmpty())', cb)
    assert gate_at < filter_at, "微信图片表面门控必须看原始OCR行，不能被自身UI过滤先抹去查看器控件"
    assert 'if (pageLines.isEmpty()) return@request' in svc
    # 门控不可绕过树优先/旧规则：支付结果OCR解析后仍走同一commitOcrPayment与金额/账户/去重门禁。
    assert 'if (!commitOcrPayment(pageLines, pkg))' in svc
    assert 'AutoBookOcr.request(this, pkg, windowId, excludeRects = imageRects' in svc
    # 截图发送后仍可自动记账的前提是原生支付页成功，而不是把截图OCR转成新流水。
    assert 'observeDeliveryEta(pkg, pageLines)' in svc and 'observeOrderDetail(pkg, pageLines)' in svc
    # 自身展开卡真实渲染上下文包含详情；形变只做有界上下文匹配，绝不全局改商户/菜品字。
    assert 'own += mealUi.detailsText.split' in island
    assert 'val max = if (minOf(c.length, t.length) >= 10) 2 else 1' in own and 'withinEdits(c, t, max)' in own
    assert 'OCR_COUNTDOWN' not in own and 'OCR_HEADLINE_PIECES' not in own
    assert 'flatMap { it.split("·", "|").map(::norm) }' in own, "仅与真实渲染上下文片段近似匹配，不无差别过滤真实新订单送达行"
    quality = _s(AB / "AutoBookMerchantQuality.kt")
    assert 'private val OWN_CARD_LABEL_PREFIX' in quality and '店[铺辅舖]' in quality and '莱品' in quality
    assert 'if (OWN_CARD_LABEL_PREFIX.containsMatchIn(s)) return true' in quality
    assert 'raw.trim().replaceFirst(OWN_CARD_SHOP_PREFIX, "").trim()' in quality, "历史只剥商户前缀；菜品/份量标签整体作废，不剥成商户，不改钱/来源/证据"
    assert 'if (OWN_CARD_LABEL_PREFIX.containsMatchIn(shop.trim()) || OWN_CARD_LABEL_PREFIX.containsMatchIn(dish.trim())) return null' in quality, "可信闸须先拒原始标签，不能先洗再放行"
    assert 'OWN_CARD_SHOP_PREFIX = Regex("""^店[铺辅舖]' in quality
    # 同页驻留防重：绑定具体交易语义指纹而非整包/树hash；动态促销仍同笔，新金额/账户或完整树新结果必须放行。
    assert 'data class OcrPageHold(val pkg: String, val txnIdentity: String)' in rules and 'enum class OcrHoldVerdict { NONE, SAME_PAGE_DUPLICATE, NEW_TRANSACTION }' in rules
    assert 'fun ocrTxnIdentity(txn: AutoTxn): String' in rules and 'receiptReferences(txn.evidence).sorted().joinToString(",")' in rules
    assert 'hold.txnIdentity == ocrTxnIdentity(txn) -> OcrHoldVerdict.SAME_PAGE_DUPLICATE' in rules and 'else -> OcrHoldVerdict.NEW_TRANSACTION' in rules
    assert 'fun retainedOcrHold(held: OcrPageHold?, packageName: String, lines: List<String>): OcrPageHold?' in rules
    assert 'fun isOcrPageDedupReason(reason: String): Boolean' in rules and 'reason == "证据去重命中" || reason == "同来源同金额时间窗去重"' in rules
    assert 'retainedOcrPage' not in svc and 'supplementalOcrHandledPkg' not in svc and 'pageSignature' not in svc
    assert 'private var ocrPageHold: AutoBookRules.OcrPageHold? = null' in svc
    assert 'ocrPageHold = AutoBookRules.retainedOcrHold(ocrPageHold, probe.pkg, lines)' in svc
    # 取得驻留后绝不能早退：同包完整树解析结果必须清旧OCR锁并正常落账，不能吞掉同包新单。
    retain_at = svc.index('ocrPageHold = AutoBookRules.retainedOcrHold(ocrPageHold, probe.pkg, lines)')
    next_guard = svc.find('if (ocrPageHold', retain_at)
    complete_at = svc.find('ocrPageHold = null\n                    handleResolved(result.txn)', retain_at)
    assert 0 < retain_at < complete_at and (next_guard < 0 or next_guard > complete_at), "驻留不能在新树结果前return"
    assert 'if (result.ok && result.txn != null) {' in svc
    # OCR返回按交易身份判定：同笔复读抑制、不同笔先清旧锁再提交；不只认res.committed，历史流水判重也要登记。
    assert 'when (AutoBookRules.ocrHoldVerdict(ocrPageHold, pkg, txn)) {' in svc
    assert 'AutoBookRules.OcrHoldVerdict.SAME_PAGE_DUPLICATE -> {' in svc and 'AutoBookRules.OcrHoldVerdict.NEW_TRANSACTION -> ocrPageHold = null' in svc
    assert 'private fun markOcrPageCommitted(txn: AutoTxn, holdOcrPkg: String?)' in svc
    assert 'AutoBookRules.OcrPageHold(holdOcrPkg, AutoBookRules.ocrTxnIdentity(txn))' in svc
    assert 'if (res.committed) {\n            afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = true)' in svc
    settled_once = svc[svc.find('private fun afterCommitted('):svc.find('private fun commitNow(')]
    assert 'markOcrPageCommitted(txn, holdOcrPkg)' in settled_once and 'disarmFastPay("已落账")' in settled_once, '真实Store提交成功才统一登记驻留/停表'
    # 2026-12-30 扩充：真落账或真正命中去重才登记；暂存/恢复/配置失败不得锁死原页合法重试。
    assert 'AutoBookRules.shouldRememberPaymentReceipt(false, res.reason, holdOcrPkg, AutoBookRules.stablePaymentReceiptKey(txn))' in svc
    assert 'AutoBookRules.stablePaymentReceiptKey(txn)?.let { key ->' in svc and 'fun shouldRememberPaymentReceipt(' in rules
    assert 'committed || (isOcrPageDedupReason(reason) && (holdOcrPkg != null || stableReceiptKey != null))' in rules
    assert 'forgetOcrReceiptsOnFreshCheckout(probe.pkg, lines)' in svc and 'forgetOcrReceiptsOnFreshCheckout(pkg, pageLines)' in svc
    assert 'synchronized(ocrReceiptHolds) { ocrReceiptHolds.clear() }' in svc, '重访凭据仅进程内，不落财务账/缓存，销毁清理'
    assert 'if (blockReceiptReplay(result.txn)) return@execute' in svc and 'if (blockReceiptReplay(txn)) return true' in svc, '树和OCR必须共用重访闸'
    assert svc.index('if (blockReceiptReplay(txn)) return true') < svc.index('handleResolved(txn, pkg)', svc.index('private fun commitOcrPayment')), '重访抑制必须先于提交'
    assert 'private fun blockReceiptReplay(txn: AutoTxn): Boolean' in svc and 'if (!isReplayingOcrReceipt(txn, System.currentTimeMillis())) return false' in svc
    # 正常自动与确认点击真实提交共用afterCommitted；确认命中去重只登记驻留，不能跑成功岛/健康/清预算。
    assert svc.count('markOcrPageCommitted(txn, holdOcrPkg)') >= 3
    confirmed_cb = svc[svc.find('onSettled = { committed ->'):svc.find('private fun afterCommitted(')]
    assert 'if (committed) {' in confirmed_cb and 'afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = false)' in confirmed_cb
    assert '} else {' in confirmed_cb and 'markOcrPageCommitted(txn, holdOcrPkg)' in confirmed_cb
    assert confirmed_cb.index('afterCommitted(') < confirmed_cb.index('} else {') < confirmed_cb.index('markOcrPageCommitted(txn, holdOcrPkg)')
    assert 'AutoBookRules.shouldRememberPaymentReceipt(false, res.reason, holdOcrPkg, AutoBookRules.stablePaymentReceiptKey(txn))' in svc
    assert 'holdForTree' not in svc and 'sourcePageSig' not in svc
    # 正式OCR一律可登记（包括树为空的自绘页），不需要非空树；确认弹层命中已有流水也须回调结算锁页。
    assert 'requestOcrFallback(probe.pkg, probe.windowId, capture.imageRects, treeTexts)' in svc and 'if (captureLines.isEmpty()) {' in svc
    assert 'handleResolved(txn, pkg)' in svc and 'AutoBookRules.OcrPageHold(holdOcrPkg, AutoBookRules.ocrTxnIdentity(txn))' in svc
    overlay_src = _s(AB / "AutoBookOverlay.kt")
    assert 'fun showConfirm(title: String, detail: String, evidence: String, txn: AutoTxn, onSettled: ((committed: Boolean) -> Unit)? = null)' in overlay_src
    assert 'if (res.committed) {\n                onSettled?.invoke(true)' in overlay_src
    assert 'if (AutoBookRules.isOcrPageDedupReason(res.reason)) onSettled?.invoke(false)' in overlay_src
    assert 'setLastCommitSig(this, sourcePageSig)' not in svc and 'markOcrSourceCommitted' not in svc
    assert svc.count('ocrPageHold = null') >= 4, "新窗口事件、销毁、完整树新结果、不同交易都必须能解除/替换驻留"
    assert 'if (supplementalOcrHandledPkg' not in svc
    assert 'onSettled?.invoke(true)' in overlay_src and 'onSettled?.invoke(false)' in overlay_src and 'onCommitted' not in overlay_src
    assert 'if (!ocrAtEntry && ocrSupported && needsOcrAfterTreeMiss' not in _s(AB / "AutoBookRules.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    assert 'OcrHoldVerdict.NEW_TRANSACTION' in rules_test and 'assertEquals("同包新单新金额必须放行' in rules_test
    assert 'assertEquals("同一OCR交易重读' in rules_test and 'AutoBookRules.isOcrPageDedupReason("同来源同金额时间窗去重")' in rules_test
    assert 'treeResultWithoutAcceptedAmountOrAccountRequestsVisualFallbackOnlyOnPaymentResult' in rules_test
    assert '交易成功 ¥27.36' in rules_test and 'recovered.txn!!.fromAccount' in rules_test
    hint_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookWechatHintTest.kt")
    assert 'sentOrViewedScreenshotIsNotAWechatPaymentSurfaceButRealPayResultRemainsEligible' in hint_test
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    assert 'AutoBookMerchantQuality.cleanStoredMerchant("菜品：番茄牛肉面")' in eta_test and 'trustedMealDetail("店辅:幽灵示例店", "番茄牛肉面")' in eta_test
    assert '"18:31送达"' in eta_test and '旧倒计时而删' in eta_test
    assert 'val garbledOwn = listOf("预计18:30送达", "还利 10分钟", "店辅:幽灵示例店", "莱品:幽灵示例菜")' in eta_test
    assert '旧自身标题不能把新订单的真实预计送达行一并删掉' in eta_test
    island_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookEtaIslandTest.kt")
    assert 'renderedContext = island.ownUiLines()' in island_test

def test_autobook_dec30_misrecord_roots_and_island_state_sync_stay_guarded():
    """12-30 用户手动撤回的误记根因 + 已批准的外卖灵动岛前台同步：只锁通用契约与合成回归，不存真实流水/商户。"""
    rules = _s(AB / "AutoBookRules.kt")
    snapshot = _s(AB / "AutoBookSnapshot.kt")
    store = _s(AB / "AutoBookStore.kt")
    svc = _s(AB / "AutoBookService.kt")
    eta = _s(AB / "AutoBookDeliveryEta.kt")
    island = _s(AB / "AutoBookEtaIsland.kt")
    meal_ui = _s(AB / "AutoBookIslandMealUi.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    eta_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookDeliveryEtaTest.kt")
    island_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookEtaIslandTest.kt")
    meal_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookIslandMealUiTest.kt")
    persistence = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    # 1) 京东订单列表返现/权益句不是到账收入；只移除权益宣称，不整页拒绝真实支付结果。
    assert 'private val BENEFIT_CLAIM_RX = Regex' in rules
    assert 'val hitHint = hints.firstOrNull { hint -> hintText.split(" | ").any { line -> line.contains(hint) && !isPromisedResult(line) } }' in rules and 'val transactionText = BENEFIT_CLAIM_RX.replace(joined, " ")' in rules, '须在去营销后的整页事务文本判hint，支持营销拆行且不整页拒绝真实支付'
    assert '返现金|返现红包|现金红包|现金奖励|可取现金额|取现金额' in rules
    # 2026-12-30 复审P2：只剔待领取/待使用促销；合法补贴/奖励/工资到账仍入收入，孤立红包到账无支付标题则拒绝绝不反记支出。
    assert '待领取|侍领取|待领|可领取|去领取|立即领取|点击领取|待使用|待生效|待激活|待提现' in rules and '返现金?|返利|奖励金?|红包|补贴' in rules
    assert 'val hintText = BENEFIT_CLAIM_RX.replace(joined, " ")' in rules and 'val transactionText = BENEFIT_CLAIM_RX.replace(joined, " ")' in rules
    assert 'private fun detectKind(joined: String): TxKind?' in rules and 'val kind = detectKind(joined) ?: return ParseResult(false, "到账权益方向不明确，未记账")' in rules
    assert '!creditBenefit -> TxKind.INCOME' in rules and 'payTitle -> TxKind.EXPENSE' in rules and 'else -> null // 只剩权益到账但无独立支付结果' in rules
    assert '返现", "返利", "奖励", "补贴", "领取", "待使用", "待生效' not in rules and 'shouldRememberPaymentReceipt' in rules
    assert 'jdOrderListPendingCashbackNeverBecomesIncomeAcrossNoisyOcr' in rules_test
    assert '限时红包已到账' in rules_test and 'assertEquals(TxKind.EXPENSE, good.txn!!.kind)' in rules_test
    for marker in ('pendingBenefitSplitAcrossOcrLinesStillNeverIncomeAndLegitimateCreditsKeepDirection', 'receiptRemembersOnlyCommittedOrTrueDedupNeverTransientFailure', '补贴已到账", "奖励金已到账", "工资已到账', '红包已到账", "¥8.88'):
        assert marker in rules_test, f'缺少复审P2收入方向/拆分权益/失败重试回归: {marker}'
    # 2) 收益快照必须有账户总览上下文；下钻收益卡/两融明细列不得冒充账户总收益，真实总览正例保留。
    assert 'val profitRequiresBalanceAnchor: Boolean = true' in snapshot and 'val profitPageExcludes: List<String> = emptyList()' in snapshot
    assert '融资融券", "两融", "融资买入", "融券卖出", "担保品", "委托成交", "撤单", "股票/市值", "持仓/可用' in snapshot
    assert '(!rule.profitRequiresBalanceAnchor || balanceAnchor != null)' in snapshot and 'rule.profitPageExcludes.none { profitPageText.contains(it, true) }' in snapshot
    assert 'if (rule.profitAnchors.isNotEmpty() && profitPageAllowed) {' in snapshot
    for marker in ('alipayFundReturnsOverviewWithoutTotalAssetNeverBecomesProfit', 'eastmoneyMarginPositionColumnsNeverMasqueradeAsAccountDailyProfit'):
        assert marker in rules_test
    # 3) 京东完整结果页重访：只按稳定结果/渠道/金额/账户生成会话凭据，新收银台才解除；不扩同额财务去重窗。
    assert 'fun stablePaymentReceiptKey(txn: AutoTxn): String?' in rules and 'fun isFreshCheckoutObservation(lines: List<String>): Boolean' in rules
    assert 'if (txn.packageName != "com.jingdong.app.mall" || txn.kind != TxKind.EXPENSE) return null' in rules
    assert 'listOf(txn.packageName, "jd-ocr-result-v1", m.groupValues[1], String.format(Locale.US, "%.2f", paid), txn.fromAccount, txn.toAccount)' in rules, '凭据键必须自带包名，按包清理/跨App隔离'
    assert 'const val OCR_RECEIPT_REPLAY_MS = 2 * 60 * 60_000L' in rules
    assert 'if (clean.any { isResultHeading(it) || it.contains("支付成功") || it.contains("付款成功") || it.contains("交易成功") }) return false' in rules
    assert '"立即支付",' not in rules[rules.index('fun isFreshCheckoutObservation'):rules.index('const val OCR_RECEIPT_REPLAY_MS')], '待付款列表的立即支付入口不得列入新支付阶段令牌'
    assert 'private val ocrReceiptHolds = HashMap<String, Long>()' in svc and 'isReplayingOcrReceipt(txn, System.currentTimeMillis())' in svc
    assert 'forgetOcrReceiptsOnFreshCheckout(probe.pkg, lines)' in svc and 'forgetOcrReceiptsOnFreshCheckout(pkg, pageLines)' in svc
    assert 'private fun forgetOcrReceiptsOnFreshCheckout(pkg: String, lines: List<String>)' in svc
    assert 'val prefix = "$pkg|"' in svc and 'ocrReceiptHolds.keys.removeAll { it.startsWith(prefix) }' in svc and 'dismissedFollow.onFreshJourney(pkg)' in svc, '只清同包结果页凭据与墓碑，跨App付款不解除本包保护'
    assert 'fun onFreshJourney(pkg: String) { if (mark?.eta?.pkg == pkg) mark = null }' in eta
    assert 'jdPaidResultReplayKeepsStableReceiptAcrossLotteryNoiseAndRequiresFreshCheckoutForNewPayment' in rules_test
    wiring = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookReceiptFollowWiringTest.kt")
    assert 'treeFirstThenRevisitIsBlockedButObservedNewCheckoutAllowsRealSecondSameAmountCharge' in wiring and 'transientFailureDoesNotRememberReceiptAndSamePageRetryActuallyCommits' in wiring and 'assertEquals("真实同额同渠道复购不得被写成重复而吞掉' in wiring, '失败重试与真实同额复购必须接线级实跑落账，不只纯函数'
    assert 'assertEquals("25分钟后回看同一结果页仍同凭据", ka, AutoBookRules.stablePaymentReceiptKey(b))' in rules_test
    # 4) 外卖状态同步：明确App终态才结束；到时仅取餐提醒；同单ETA修正保稳定键/可信明细，身份冲突新单。
    assert 'enum class DeliveryPhase { SCHEDULED, DELIVERED, COMPLETED, CANCELED }' in eta
    assert 'phase = terminal?.phase ?: DeliveryPhase.SCHEDULED, phaseText = terminal?.text.orEmpty()' in eta
    assert 'const val ORDER_TRACKING_KEEP_MS = 2 * 60 * 60_000L' in eta and 'fun isTracking(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean' in eta
    assert 'val activeSaved = usable && saved != null && saved.pkg == pkg && isTracking(saved, now)' in eta and 'fun isVisible(eta: DeliveryEta, now: Long = System.currentTimeMillis()): Boolean =\n        isTracking(eta, now) && now <= eta.etaAtMs + AFTER_ETA_KEEP_MS' in eta, '显示10分钟窗与同单2小时跟踪窗必须解耦'
    assert 'AutoBookDeliveryEta.isTracking(saved, now) && AutoBookDeliveryEta.terminalIdentityMatches(saved, partial)' in svc
    assert 'fun terminalIdentityMatches(saved: DeliveryEta, partial: DeliveryEta): Boolean' in eta and 'if (so.isNotEmpty() || po.isNotEmpty()) return so.isNotEmpty() && po.isNotEmpty() && so.equals(po, true)' in eta
    assert 'val ORDER_REF_RX' in eta or 'private val ORDER_REF_RX' in eta
    assert 'enc(eta.phase.name), enc(eta.phaseText), enc(eta.orderKey), enc(eta.orderNo)' in store and 'orderNo = if (f.size > 10) dec(f[10]) else ""' in store
    assert 'val dismissedFollow = AutoBookDeliveryEta.FollowGuard()' in svc and 'etaFollowGeneration++' in svc and 'if (followGen != etaFollowGeneration || dismissedFollow.shouldSuppress(eta, now))' in svc
    assert 'fun show(eta: DeliveryEta, stillWanted: () -> Boolean = { true })' in island and 'if (!stillWanted()) return@post' in island
    assert 'else if (AutoBookDeliveryEta.isVisible(savedEta)) {' in svc and 'AutoBookDeliveryEta.isTracking(savedEta)' in svc
    assert 'if (!AutoBookDeliveryEta.isVisible(eta, now)) {' in svc and 'ETA已过展示窗仅保留同单跟踪' in svc
    assert 'dismissedFollow.shouldSuppress(partial, now)' in svc and 'dismissedFollow.suppress(ended, now, TERMINAL_FOLLOW_HOLD_MS)' in svc
    assert 'if (partial.phase != DeliveryPhase.SCHEDULED) {' in eta
    assert 'DeliveryPhase.SCHEDULED -> if (arrived) "预计时间已到 · 记得取餐"' in island and 'DeliveryPhase.COMPLETED -> eta.phaseText.ifBlank { "订单已完成" }' in island
    assert 'if (!terminalMatched || saved == null) {' in svc and 'if (saved != null && saved.phase != DeliveryPhase.SCHEDULED && saved.pkg == pkg &&' in svc
    assert 'cancelIslandMealRecognitionForPageChange()' in svc[svc.index('val terminalMatched'):svc.index('/** 购物阶段2')]
    assert 'fun forOrder(pkg: String, etaAtMs: Long, stableOrderKey: String = ""): AutoBookIslandMealUi' in meal_ui
    assert 'val key = stableOrderKey.ifBlank { "$pkg|$etaAtMs" }' in meal_ui
    assert 'enc(eta.phase.name), enc(eta.phaseText), enc(eta.orderKey)' in store and 'DeliveryPhase.valueOf(dec(f[7]))' in store
    for marker in ('appConfirmedCompletionAndRevisedEtaUpdateSameOrderWithoutLosingTrustedDetails', 'explicitTerminalStatusOnlyEndsMatchingTrackedOrderAndNeverResurrectsFromClock', 'parseCompletedDeliveredAndCanceledOrderPagesAsExplicitAppStatus', 'followGuardSuppressesSameOrderAfterStoreClearedButReleasesClearlyNewOrderAndExpires', 'orderReferenceParsedFromSameLineOrNextLineAndDistinctFromHistoricalReference', '当前单有强标识而终态页未读到时保守不关（单侧缺失）', '当前跟踪帧未读订单号但终态页读到，无法对号宁可漏终态也不猜', '京东等别App提交订单/付款的新旅程不得解除美团手关墓碑'):
        assert marker in eta_test
    assert 'oldEtaDisplayExpiryOnlyHidesIslandAndKeepsSameOrderTrackingForRevisedTime' in island_test and 'staleWorkerOfferAlreadyQueuedIsRejectedOnMainThreadAfterManualDismissGenerationChanges' in island_test
    assert 'ORDER-LOCAL-A1024' in persistence and 'legacy10' in persistence and 'assertEquals("stable-ten-field", old10.orderKey)' in persistence
    assert 'appConfirmedTerminalReplacesCountdownShowsHonestCompletionAndAutoHidesAfterEightSeconds' in island_test and 'stableOrderKeyKeepsTrustedDetailsAndBusyExpansionAcrossEtaRevisionButNewOrderStillResets' in meal_test
    assert 'etaPersistsPhaseTextAndStableOrderKeyAndReadsLegacySevenFieldsSafely' in persistence
    # 不以真实财务数据作夹具；根因回归均为合成脱敏样例。
    for concrete in ('牛百烩', '银证转账 | 全部持有', '东方财富·当日盈亏'):
        assert concrete not in rules_test


def test_autobook_dec30_asset_overview_positive_evidence_and_calibration_revoke_chain_guarded():
    """12-30 东财持仓市值误当总资产 + 撤销旧误校准后同额补偿再记：锁通用正证据、结转持久化、合成红绿矩阵与历史不改写。"""
    snapshot = _s(AB / "AutoBookSnapshot.kt")
    store = _s(AB / "AutoBookStore.kt")
    models = _s(AB / "AutoBookModels.kt")
    settings = _s(KT / "ui/AutoBookSettingsScreen.kt")
    rules_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookRulesTest.kt")
    persistence = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookPersistenceTest.kt")
    # 1) 总资产校准须有正证据；别名/带(元)变体仍识别，列出现但值缺失/歧义不得 fail-open。
    for keep in ('val securitiesLabels = listOf("证券市值", "市值")',
                 'val availableLabels = listOf("可用", "可用资金")',
                 'if (!hasSecurities && !hasAvailable && !hasWealth) return false',
                 'if (present) return out.distinct()',
                 'val securities = valuesFor(securitiesLabels).singleOrNull() ?: return false',
                 'val available = valuesFor(availableLabels).singleOrNull() ?: return false',
                 'val wealth = if (hasWealth) valuesFor(wealthLabels).singleOrNull() ?: return false else 0.0',
                 'return abs(target - (securities + available + wealth)) <= 0.02',
                 'return target > securities + 0.004'):
        assert keep in snapshot, f'东财总资产正证据合同缺失: {keep}'
    for keep in ('eastmoneyTransientLayoutDoesNotPairSecuritiesValueWithTotalAssetLabel',
                 'eastmoneyTotalAssetRejectedWhenInconsistentWithComponents', 'eastmoneyTotalAssetAcceptedWhenConsistentWithComponents',
                 'eastmoneyMarginHoldingsValueEqualToCandidateTotalWithoutCashProofIsRejected',
                 'eastmoneyTotalBelowObservedSecuritiesOrWithUnreadableComponentsIsRejected',
                 'eastmoneySecurityValueAliasesAndUnreadableAvailableCannotBypassOverviewIdentity'):
        assert keep in rules_test
    # 正例不删：完整显式可用=0、旧首页总资产严格大于持仓值、真正我的资产表右对齐列继续校准；合成脱敏。
    for keep in ('val zeroCash = cl(', 'val home = cl(', 'val full = eastmoneyAssetTable('):
        assert keep in rules_test
    # 2) 绝对校准撤销按有效锚点/实际delta语义，旧校准未回滚额结转给最近的新有效校准并随流水持久化。
    for keep in ('private fun effectiveCalibrationRollback(', 'if (target.kind != TxKind.BALANCE_SYNC || target.deltas.size != 1) return delta',
                 'val newerActive = remainingNewestFirst.withIndex().any {',
                 'if (newerActive) return 0.0', 'val recorded = target.rollbackOverride ?: delta',
                 'if (target.rollbackOverride != null) return recorded', 'if (!legacyOlderRevoked) return recorded',
                 'val expected = if (olderActive != null) {',
                 'anchoredBalance(remainingNewestFirst, account, olderActive.index)',
                 'round2(earliest.amount - balanceDeltaOf(earliest, account) +',
                 'effectiveCalibrationRollback(next, targetIndex, target, d.account, d.delta, current)',
                 'val newerActiveIndex = (targetIndex - 1 downTo 0).firstOrNull { i ->',
                 'next[targetIndex] = next[targetIndex].copy(rollbackOverride = round2(applied))',
                 'val carry = target.rollbackOverride ?: target.deltas.single().delta',
                 'val oldOverride = carrier.rollbackOverride ?: balanceDeltaOf(carrier, account)',
                 'next[newerActiveIndex] = carrier.copy(rollbackOverride = round2(oldOverride + carry))',
                 'else if (newerActiveIndex == null && applied == 0.0 && target.rollbackOverride == null &&',
                 'round2(oldOverride + target.deltas.single().delta))'):
        assert keep in store, f'校准撤销/结转合同缺失: {keep}'
    assert 'val rollbackOverride: Double? = null' in models
    assert 't.rollbackOverride?.let { String.format(Locale.US, "%.2f", it) } ?: "n"' in store
    assert 'rollbackOverride = if (f.size > 16 && f[16].isNotBlank() && f[16] != "n") f[16].toDoubleOrNull() else null' in store
    assert 'it.copy(revoked = true)' in store and 'item.copy(amount = round2(item.amount - d))' in store
    for marker in ('revokingSupersededOldAssetCalibrationKeepsNewerCorrectBalanceAndNeverTriggersSameAmountAgain',
                   'revokingNewestAssetCalibrationStillRollsBackWhenNoLegacyCorrectionDependsOnIt',
                   'revokingOldCalibrationThenNewerOneLandsOnBaselineNotSupersededTarget',
                   'revokingSupersededMiddleOfThreeCalibrationsTransfersCarryWithoutDoubleCountingLatest',
                   'revokingOldCalibrationAcrossRealExpenseThenNewerCalibrationPreservesExpense',
                   'revokingSupersededCalibrationKeepsCarryAcrossManualAdjustmentAndThenNewestRollback',
                   'revokingLegacyCompensationDuplicateNeverRecreatesDistortionAndCanCleanAllSnapshots',
                   'revokingLegacyCompensatingLatestAlsoCarriesDeltaSoEarlierCalibrationReturnsToBaseline',
                   'assertEquals("原+200结转t3的-300=-100", -100.0, t2.rollbackOverride!!, 0.001)',
                   'calibrationRevocationDoesNotWipeManualBalanceAdjustment',
                   'assertEquals("撤销旧误校准后应仍由较新的正确校准决定余额", 1000.0',
                   'assertEquals("保留原流水原delta与证据，不改写财务历史"',
                   'assertEquals(-300.0, saved.single { it.id == "cal-wrong" }.deltas.single().delta, 0.001)',
                   'assertEquals("原始delta/证据永不被改写", listOf(BalanceDelta(account, 200.0)), carried.deltas)',
                   'assertEquals("撤销两组校准后退回被校准覆盖的真实消费余额", 950.0',
                   'assertEquals("回退后保留人工+50：1000+50", 1050.0'):
        assert marker in persistence, f'缺少真实Store撤销先红/反向顺序/结转/人工调账回归: {marker}'
    assert 'AssetStore.save(ctx, listOf(AssetStore.Item(account, 1000.0, "虚拟账户")))' in persistence
    for synthetic in ('cal-legacy-compensation', 'cal-wrong', 'cal-right', 'cal-M', 'cal-T', 'cal-O'):
        assert synthetic in persistence
    # 3) UI 不把“只标撤回”的旧校准伪装成回滚余额。
    assert 'AutoBookStore.calibrationRollbackPreview(txns, tx.id, single.account, current)' in settings
    assert '撤销此记录（余额不回滚）' in settings and '撤销并回滚余额' in settings
    # 4) 新回归仅用合成金额；不把截图账户金额/脱敏尾号/原始证据抄入仓库或守卫。
    assert '135,790.00' in rules_test and '100,000.01' in rules_test


def test_commit_receipt_uses_top_island_and_yields_to_real_delivery_eta():
    """2027-01-01 v278真机：11:25:31.984绘制的是旧右上回执，正式顶部岛未出现。

    真实消费落账成功才走顶部确认；不伪造ETA、不改Store/金额/回退。真实ETA到达立即让位，
    已启用的送达岛不叠第二个确认窗；回执开关/送达岛开关/只读测试模式仍受尊重。
    """
    svc = _s(AB / "AutoBookService.kt")
    island = _s(AB / "AutoBookEtaIsland.kt")
    ui = _s(KT / "ui/AutoBookSettingsScreen.kt")
    unit_test = _s(ROOT / "app/app/src/test/java/com/example/butler/autobook/AutoBookEtaIslandTest.kt")
    committed = svc[svc.find('private fun commitNow('):svc.find('private val SILENT_COMMIT_REASONS')]
    assert 'if (res.committed)' in committed
    assert 'afterCommitted(txn, dText, useOverlay, holdOcrPkg, showLegacyReceipt = true)' in committed
    settled = svc[svc.find('private fun afterCommitted('):svc.find('private fun commitNow(')]
    assert 'overlay?.showReceipt("✓ 衡序已记账 ¥${money(txn.amount)}"' in settled, '旧回执/金额/撤销能力保留'
    assert 'txn.kind == TxKind.EXPENSE' in settled, '仅真实消费记账弹灵动岛确认，不冒用其他写账类型'
    assert 'AutoBookStore.etaIslandEnabled(this) && !AutoBookStore.mealTestMode(this)' in settled
    assert 'etaIsland?.showCommitReceipt("✓ 衡序已记账 ¥${money(txn.amount)}")' in settled
    assert 'HealthHooks.onExpenseCommitted(' in settled and 'HealthStore.linkPendingMealPortions(' in settled, '两提交路径健康钩子也不漏'
    assert 'activeScreenshotService === this' in settled, '迟到确认须核对服务仍在连接代次'
    assert 'private const val RECEIPT_STAY_MS = 3_000L' in island
    assert 'fun showCommitReceipt(title: String, stillWanted: () -> Boolean = { true })' in island
    receipt = island[island.find('fun showCommitReceipt('):island.find('fun show(eta: DeliveryEta')]
    assert 'if (!stillWanted()) return@post' in receipt, '服务销毁/开关关闭后的迟到确认不得挂载'
    assert 'if (root != null) return@post' in receipt, '已有送达岛不叠第二个浮窗'
    assert 'attach(this)' in receipt and 'if (!attach(this)) return@post' in receipt, '挂载失败不显示假成功岛'
    assert 'receiptRoot = this' in receipt and 'RECEIPT_STAY_MS' in receipt
    assert 'if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {\n                    setAutoSizeTextTypeUniformWithConfiguration(8, 13, 1' in receipt, '自动缩字仅API26+；Android7不得崩溃'
    assert 'receiptDoesNotCrashOrLeakOnAndroidSevenWithoutFrameworkAutoSize' in unit_test and '@Config(sdk = [24])' in unit_test, '必须真跑低API回执路径'
    assert 'receiptTitle = title' in receipt and 'receiptTitle = ""' in island, '确认自回读上下文随展示/收起同步'
    assert 'ownUiContext + receiptTitle' in island, '全屏OCR必须能剔除自身顶部确认文案'
    assert 'main.removeCallbacks(it)' in receipt, '连续确认须取消旧计时器，不能提前收起新回执'
    assert 'receiptRoot = null' in island[island.find('private fun detachReceipt('):island.find('fun showCommitReceipt(')]
    show_eta = island[island.find('fun show(eta: DeliveryEta'):island.find('private fun attachGesture(')]
    assert show_eta.index('detachReceipt()') < show_eta.index('current = eta'), '送达ETA到达立即让位且不能晚3秒恢复旧确认'
    assert island.count('detachReceipt()') >= 3, 'destructor/showETA/自动到期三处都必须清理确认窗计时器'
    assert 'MAX_ISLAND_WIDTH_DP = 188' in island and 'COLLAPSED_HEIGHT_DP = 26' in island, '旧顶部安全区合同不变'
    assert 'committedExpenseShowsCenteredTopReceiptWithoutEtaThenAutoHidesAfterThreeSeconds' in unit_test
    assert 'realDeliveryEtaPreemptsReceiptAndExistingIslandNeverStacksSecondWindow' in unit_test
    assert 'assertNull("记账确认不伪造送达ETA", rawField("current"))' in unit_test
    assert 'island.ownUiLines().contains(longTitle)' in unit_test and '迟到确认不得挂载' in unit_test
    assert '会让同一顶部胶囊短暂显示「✓ 衡序已记账」' in ui and '立即让位给送达胶囊。已有在途送达岛常驻时不叠第二个浮窗' in ui
