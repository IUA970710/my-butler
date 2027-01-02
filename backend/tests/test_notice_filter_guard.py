# -*- coding: utf-8 -*-
"""A316 守卫：通知展示层统一过滤 5 类噪音，单一真源 + 消费点全接入 + 故障注入。

用户 2026-12-22 勾选取消：执行回执（含详情弹窗）/窗口复核/巡检告警/历史测试串。
保留：机票低价/比价结论/ETF核验/失败告警/保活引导/通知渠道/Toast。

关键风险（本守卫锁定）：
1. 规则误伤——「16:00档·复核」机票比价、ETF核验、失败告警不得被窗口复核/测试串规则吃掉
2. 消费点遗漏——4 处展示路径任一处漏接，噪音仍会从该处冒出来
3. markProcessed 遗漏——过滤后不记账，PollWorker 每轮重复拉取
4. 源头被动——executor 不得加过滤逻辑（A58 云端审计链完整）

行为断言优先：Python 复刻 NoticeFilter 规则跑合同样例；静态锁定 Kotlin 接入点。
"""
import json
import re
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "backend/scripts/notice_filter_contract.json"
APP = ROOT / "app/app/src/main/java/com/example/butler"
FILTER = APP / "notify/NoticeFilter.kt"
POLL = APP / "notify/PollWorker.kt"
CLOUD = APP / "CloudSync.kt"
MAIN = APP / "MainActivity.kt"
EXECUTOR = ROOT / "backend/src/butler/executor.py"


def _read(p):
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


# ---- Python 复刻 NoticeFilter.shouldHide（与 Kotlin 同源，合同样例行为断言）----
_HIDE = json.loads(CONTRACT.read_text(encoding="utf-8"))["hide_rules"]


def _should_hide(title: str, body: str) -> bool:
    for rule in _HIDE:
        hay = body if rule["field"] == "body" else title
        if re.search(rule["regex"], hay):
            return True
    return False


def test_contract_registered_and_guard_wired():
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert c["id"] == "A316-notice-display-filter"
    assert "test_notice_filter_guard.py" in str(c["guards"])
    pre = _read(ROOT / "tools/preflight_ci.py")
    assert "test_notice_filter_guard.py" in pre, "通知过滤守卫必须挂出包门禁"


def test_filter_is_single_source_with_all_five_rules():
    """NoticeFilter 必须存在且 5 类规则齐全，消费点无各自正则。"""
    s = _read(FILTER)
    for token in ("执行成功（耗时", "窗口复核", "任务巡检", "测试|联调|自测|修复",
                  "【测试推送】", "shouldHide"):
        assert token in s, f"NoticeFilter 缺规则 {token}"
    # 消费点不得各自写回执正则（单一真源）
    for p in (CLOUD, MAIN):
        assert "执行成功（耗时" not in _read(p), f"{p.name} 私写了回执正则，违反单一真源"


# ---- 故障注入：保留项不得误伤 ----
def test_keep_flight_low_price_must_not_hide():
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    for r in c["keep_rules"]:
        if r["id"] == "flight_low_price":
            assert not _should_hide(r["example_title"], r["example_body"])
            return
    # 合同未单列时用真实样本断言
    assert not _should_hide("【机票低价】【机会分 23】 12-22 含税 ¥950（海南航空）",
                            "【机会分 23 · 常规】机会分 23 · 距除夕 45 天")


def test_keep_flight_compare_slot_review_must_not_hide():
    """「16:00档·复核」含'复核'但不含'窗口复核'，必须保留（最容易误伤）。"""
    assert not _should_hide("【16:00档·复核】机票比价 无新低 最低 ¥1070",
                            "16:00档比价完成：本档无新增达标票；当前最低含税 ¥1070")
    assert not _should_hide("【机票复核】比价完成 无新低 最低 ¥1020",
                            "本档比价完成：本档无新增达标票")


def test_keep_etf_check_must_not_hide():
    assert not _should_hide("ETF看板核验·数据截至 2026-12-17",
                            "云端状态核验完成（非数据重算），数据截至 2026-12-17")


def test_keep_weather_morning_brief_must_not_hide():
    """A333：天气早报改走 A121 NOTICE_BODY 业务正文后必须放行。

    12-23/12-24 连续两天漏通知根因：weather_daily 是唯一仍用 executor 默认
    「执行成功（耗时 Ns）」回执正文的业务任务，被 A316 回执过滤整条吞掉。
    """
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    brief = next(r for r in c["keep_rules"] if r["id"] == "weather_morning_brief")
    assert not _should_hide(brief["example_title"], brief["example_body"]), \
        "新版天气早报正文被 A316 误伤"
    # 无骑行窗口的降级早报正文同样必须保留
    assert not _should_hide("天气早报 · 12-24",
                            "今日不宜骑行，详见天气报告窗口建议；AQI 134。点通知看天气报告。")


def test_keep_exec_fail_must_not_hide():
    assert not _should_hide("机票监控", "机票监控 执行失败：exit=1")
    assert not _should_hide("天气日报", "天气日报 执行失败：exit=-2")


def test_keep_push_guide_must_not_hide():
    assert not _should_hide("保活设置提醒", "请设置电池无限制与自启动")


# ---- 故障注入：噪音必须隐藏 ----
def test_hide_exec_receipt_with_suffix_must_hide():
    """执行回执带'报告已在数据报告更新'后缀也要命中。"""
    # 旧格式天气回执（A333 前）仍按 A316 隐藏；新版天气早报业务正文见 keep_rules
    assert _should_hide("天气日报已生成", "天气日报已生成 执行成功（耗时 66.7s），报告已在「数据报告」更新。")
    assert _should_hide("ETF看板已更新", "ETF看板已更新 执行成功（耗时 142.0s）")
    assert _should_hide("机票监控", "机票监控2 执行成功（耗时 73.7s）")
    assert _should_hide("天气日报已生成", "机票监控 执行成功（耗时 8.0s）")  # title/body 不一致的旧数据


def test_hide_window_recheck_must_hide():
    assert _should_hide("【窗口复核·骑行】2026-11-25 计划有变",
                        "【窗口复核 · 骑行】2026-11-25 结论：计划有变")


def test_hide_patrol_must_hide():
    assert _should_hide("任务巡检告警", "【测试推送】检测到 1 项任务延迟，已自动补跑")
    assert _should_hide("任务巡检·测试告警", "【模拟测试】检测到 1 项任务延迟")


def test_hide_test_string_must_hide():
    for title, body in [
        ("读回核验自测", "11:05 验证 PUSH_OK 读回核验改动生效"),
        ("本地任务推送联调", "电脑端定时任务已接入手机通知通道，这条是联调消息"),
        ("报告已刷新+弹窗修复验证", "本地早报链路已修复"),
        ("云端推送测试 ①", "这条通知由云端模拟推送"),
        ("【点我测试】通知详情验收", "装好新版衡序后等这条通知弹到通知栏"),
        ("【暴力测试】第01弹 10:15:49", "本地早报链路已修复"),
        ("天气日报已生成", "【测试推送】骑行+居家天气日报已生成并发邮件"),
        ("ETF看板已更新", "【测试2】ETF 合计看板已更新至最新交易日"),
    ]:
        assert _should_hide(title, body), f"历史测试串未隐藏: {title}"


# ---- 消费点全接入 ----
def test_all_consume_points_wired():
    poll = _read(POLL)
    cloud = _read(CLOUD)
    main = _app_src_mod.activity_all()
    assert "NoticeFilter.shouldHide" in poll, "PollWorker 未接入过滤（通知栏会弹噪音）"
    assert "NoticeFilter.shouldHide" in cloud, "CloudSync 未接入过滤（执行动态/首页卡会显示噪音）"
    assert main.count("NoticeFilter.shouldHide") >= 2, \
        "MainActivity 需在 noticeFrom 与 resumeSignal 两处接入（详情弹窗+回前台镜像）"


def test_poll_marks_processed_when_hidden():
    """过滤后必须记账，否则每次轮询重复拉取（24h 窗口内）。"""
    s = _read(POLL)
    block = s[s.find("if (NoticeFilter.shouldHide"):s.find("val target = Notifier.targetForNotice")]
    assert "markProcessed" in block, "命中噪音后必须 markProcessed，否则重复拉取"


def test_source_executor_unchanged():
    """源头 executor 不得含过滤逻辑（A58 云端审计链完整）。"""
    s = _read(EXECUTOR)
    assert "NoticeFilter" not in s and "shouldHide" not in s, \
        "executor 不应过滤——源头保留完整审计，只在 APP 展示层滤"


def test_test_notice_button_unaffected():
    """用户主动「测试弹窗」按钮走 Notifier.show 直弹，不受过滤影响。"""
    s = _app_src_mod.activity_all()
    assert "onTestNotice" in s and "Notifier.show" in s, \
        "测试弹窗按钮必须保留（用户主动验证链路用）"
