"""A324（2026-12-23 用户反馈「APP 内加蓝框内的这个窗口干嘛，直接取消掉，
不管什么任务都不用弹这个窗口，我还要多点一下我知道了。多此一举」）。

闭环约束：
  1) APP 内不再存在任何通知详情弹窗（NoticeDetailDialog /「知道了」中间窗）；
     覆盖全部任务类型（天气/ETF/机票去程/返程/自定义/自动记账）与全部入口。
  2) 四条入口全禁弹：通知栏点击 onCreate/onNewIntent、冷启动未读通知、
     首页未读通知卡 onOpenNotice、LaunchedEffect(incomingNotice) 兜底。
  3) 有 target 的通知直达报告页链路不变（A321/A180/A66），系统通知栏推送不变。
  4) 故障注入：任一入口恢复弹窗必须红灯。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = _app_src_mod.activity_all()
THEME = (APP / "MainTheme.kt").read_text(encoding="utf-8")
ALL_KT = "\n".join(p.read_text(encoding="utf-8") for p in APP.rglob("*.kt"))


def _detail_dialog_present(src: str) -> bool:
    """纯函数：源码中出现通知详情弹窗定义/调用，或冷启动未读通知弹窗构造即判违规。"""
    return "NoticeDetailDialog" in src or "notices.first().title" in src


def test_no_notice_detail_dialog_anywhere():
    assert not _detail_dialog_present(ALL_KT), \
        "A324：APP 内禁止任何通知详情弹窗（覆盖全部任务类型与入口）"
    assert "知道了" not in MAIN and "知道了" not in THEME, \
        "通知详情弹窗「知道了」按钮须一并移除（AutoBook 3s 浮层独立，不属本约束）"
    assert "AlertDialog(" not in THEME, "MainTheme 不得保留通知详情 AlertDialog"


def test_no_cold_start_unread_notice_dialog():
    assert "startupDialogShown" not in MAIN, "冷启动未读通知弹窗状态须删除"
    assert "notices.first().title" not in MAIN, "冷启动不得再取最新通知弹详情窗"


def test_all_entry_paths_never_show_detail():
    # 1) onCreate/onNewIntent -> noticeFrom 只解析 target，不弹窗（由调用方判断）
    assert "NoticeFilter.shouldHide" in MAIN, "A316 展示层过滤不得回潮"
    # 2) LaunchedEffect(incomingNotice.value)：target 为空时直接消费清空，不弹兜底窗
    eff = _app_src_mod.approuter_effect()
    assert "incomingNotice.value = null" in eff, "无 target 通知必须消费清空，避免状态残留阻塞 PushGuide"
    assert "NoticeDetailDialog" not in eff, "跳转 effect 不得弹详情窗"
    # 3) 首页未读通知卡：仅 target 非空才进入跳转链，空则不弹
    card = _app_src_mod.approuter_card()
    assert "target.isNotBlank()" in card, "首页通知卡无 target 时不得弹详情窗"


def test_target_jump_chain_unchanged():
    eff = _app_src_mod.approuter_effect()
    assert "showGold = false; showLocalConfig = false" in eff, "A321 顶层互斥页关闭不得回潮"
    assert "requestResultsPage(" in eff and "resultsPagerState.requestScrollToPage(page)" in MAIN, "直达报告页滚动不得回潮"
    assert "jumpToken++" in eff, "结果页已打开时强制切页不得回潮"
    assert "CloudData.loadReportHtml" in eff, "A66 通知直达强制重拉不得回潮"


def test_fault_injection_any_entry_restore_turns_red():
    injected = [
        MAIN + "\nNoticeDetailDialog(detail) { incomingNotice.value = null }",
        MAIN.replace("incomingNotice.value = null", "NoticeDetailDialog(d) { incomingNotice.value = null }", 1),
        MAIN.replace("if (target.isNotBlank())", "if (true) { NoticeDetailDialog(d) {}"),
        MAIN + '\nIncomingNotice(title = notices.first().title, body = notices.first().body)',
    ]
    for src in injected:
        assert _detail_dialog_present(src), "故障注入：恢复任一弹窗入口必须判违规"
