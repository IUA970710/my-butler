# -*- coding: utf-8 -*-
"""A366 首页“最新提醒 → 查看详情”根治守卫（2026-12-28真机v263复现）。

真证：首页最新提醒=本地20:00医保，内容仅标题/两行正文/时间，UI可点整卡；真实点“查看详情”
后仍首页。根因：首页卡只对报告 target(weather/etf/flight)写 incomingNotice，医保/房租等
通用通知 target 为空被静默丢弃；系统通知栏通用提醒同样进 effect 后只清空、无落地页。
修法不改A324（禁止任何通知详情弹窗）：通用提醒一律进独立全屏只读提醒详情页（返回箭头），
报告通知仍直达原报告；首页卡与系统通知栏共用非空通用目标，空target只留给无通知/过滤兜底。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"
MAIN = (APP / "MainActivity.kt").read_text(encoding="utf-8")
NOTIFIER = (APP / "notify/Notifier.kt").read_text(encoding="utf-8")
DETAIL = APP / "ui/NoticeDetailScreen.kt"


def _card():
    return MAIN[MAIN.index("onOpenNotice = {"):MAIN.index("onRefresh = {")]


def _effect():
    return MAIN[MAIN.index("LaunchedEffect(incomingNotice.value) {"):MAIN.index("// 启动即加载")]


def _route_is_not_dropped(src: str) -> bool:
    """纯判定：首页卡通用提醒必须被赋予非空落地目标并写入 incomingNotice。"""
    c = src[src.index("onOpenNotice = {"):src.index("onRefresh = {")]
    return (".ifBlank { Notifier.TARGET_NOTICE }" in c and
            "incomingNotice.value = IncomingNotice(n.title, n.body, n.created_at, target = target)" in c)


def test_home_generic_notice_has_real_destination_not_silent_drop():
    card = _card()
    assert _route_is_not_dropped(MAIN), "医保/房租等通用提醒target空时又被静默丢弃"
    assert "target.isNotBlank()" in card and "incomingNotice.value = IncomingNotice(n.title" in card
    assert "Notifier.targetForNotice(n.task_id, n.title).ifBlank { Notifier.TARGET_NOTICE }" in card


def test_system_notification_generic_blank_target_is_normalized_to_detail_page():
    assert "const val TARGET_NOTICE" in NOTIFIER
    show = NOTIFIER[NOTIFIER.index("fun show("):NOTIFIER.index("val piFlags", NOTIFIER.index("fun show("))]
    assert "putExtra(EXTRA_TARGET, target.ifBlank { TARGET_NOTICE })" in show,         "本地医保/通用云端提醒点系统通知仍传空target，会只清空不展示"
    nf = MAIN[MAIN.index("private fun noticeFrom("):MAIN.index("override fun onNewIntent(")]
    assert 'intent.getStringExtra(Notifier.EXTRA_TARGET).orEmpty().ifBlank { Notifier.TARGET_NOTICE }' in nf, "升级前已发出的通用通知PendingIntent没有target，也必须归一详情而非被静默吞掉"
    # 报告目标不能经通用页绕行；旧单一映射保持，不为医保乱映射成天气。
    assert 'taskId == "weather" || taskId.startsWith("weather_") -> "weather"' in NOTIFIER
    assert 'else -> ""' in NOTIFIER


def test_incoming_effect_keeps_generic_sentinel_and_still_clears_truly_blank_unknown():
    eff = _effect()
    assert "if (d.target.isNotBlank() && d.target != Notifier.TARGET_NOTICE) {" in eff,         "通用目标不得被误当报告或提前消费清空"
    assert "} else if (d.target.isBlank()) {" in eff, "真正空target兜底仍须清空，保持A324/PushGuide"
    assert "incomingNotice.value = null" in eff and "NoticeDetailDialog" not in eff
    # 报告分支保留互斥页清理和非阻塞直达。
    for token in ("showResults = true", "resultsPagerState.requestScrollToPage", "jumpToken++", "CloudData.loadReportHtml"):
        assert token in eff
    # 状态机：报告->报告；通用->保留给详情屏；空->清空。
    def settle(target):
        if target and target != "NOTICE":
            return "report"
        if target == "NOTICE":
            return "detail"
        return "clear"
    assert settle("weather") == "report" and settle("NOTICE") == "detail" and settle("") == "clear"


def test_top_level_shows_fullscreen_page_for_generic_sentinel_before_other_overlays():
    branch = "incomingNotice.value?.target == Notifier.TARGET_NOTICE -> incomingNotice.value?.let { d -> NoticeDetailScreen(d, onBack = { incomingNotice.value = null }) }"
    assert branch in MAIN, "通用提醒未接入顶层全屏详情页"
    when_pos = MAIN.index("when {", MAIN.index("Box(Modifier.fillMaxSize())"))
    assert MAIN.index(branch, when_pos) < MAIN.index("showGold ->", when_pos), "提醒详情应优先覆盖旧叠加页"
    assert len(MAIN.splitlines()) <= 650, "MainActivity超650行硬上限，详情实现须下沉"


def test_detail_screen_is_fullscreen_readonly_no_dialog_and_shows_full_content():
    assert DETAIL.is_file(), "缺独立全屏提醒详情页"
    s = DETAIL.read_text(encoding="utf-8")
    assert "internal fun NoticeDetailScreen(d: IncomingNotice, onBack: () -> Unit)" in s
    for token in ("AppBackButton(onBack = onBack)", "verticalScroll(rememberScrollState())",
                  "d.title", "d.body", "d.createdAt", "提醒详情"):
        assert token in s, f"提醒详情页缺少 {token}"
    code_only = "\n".join(line for line in s.splitlines() if not line.lstrip().startswith(("*", "/*", "//")))
    assert "AlertDialog" not in code_only and "Dialog(" not in code_only and "知道了" not in code_only, "A324：必须是全屏页，不得复活通知详情弹窗或中间确认"
    assert "SharedPreferences" not in code_only and "File(" not in code_only and "NotificationManager" not in code_only, "查看详情只读展示，不写业务/通知状态"


def test_fault_injection_reverting_generic_fallback_turns_red():
    old = MAIN.replace("Notifier.targetForNotice(n.task_id, n.title).ifBlank { Notifier.TARGET_NOTICE }",
                       "Notifier.targetForNotice(n.task_id, n.title)")
    assert old != MAIN and not _route_is_not_dropped(old)
    no_show_fallback = NOTIFIER.replace("target.ifBlank { TARGET_NOTICE }", "target")
    assert no_show_fallback != NOTIFIER and "putExtra(EXTRA_TARGET, target.ifBlank { TARGET_NOTICE })" not in no_show_fallback
    clobber = MAIN.replace("} else if (d.target.isBlank()) {", "} else {")
    assert clobber != MAIN and "} else if (d.target.isBlank()) {" not in clobber
