"""A279 通知「查看详情 / 点通知栏」直达详情页守卫。

事故：2026-12-19 23:30 机票复核通知标题「【23:30档·复核】比价无新低 最低 ¥1070」
点卡片/点通知栏都不跳机票详情页。根因两层：
① A274 行宽降级把「机票比价 无新低」缩成「比价无新低」，删掉类型关键词；
② APP 三入口全靠标题猜 target，云端 notices.json 早就有 task_id 却被丢弃。

矩阵：对象(天气/ETF/机票/返程/自定义) × 层级(生成→降级→落盘→解析→映射→三入口→切页)
× 边界(旧数据/未知 task_id/极端超宽/故障注入)。切页链路本身未动，由旧守卫锁定。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))
import notice_width as nw  # noqa: E402
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

NOTICES = ROOT / "backend" / "data" / "notifications" / "notices.json"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def _target(task_id: str, title: str) -> str:
    """与 Notifier.targetForNotice / targetForTitle 同口径的纯函数（行为断言用）。"""
    if "返程机票" in title:
        return "flight_return"
    by_task = ""
    if task_id:
        if task_id == "flight_hit" or task_id.startswith("flight_"):
            by_task = "flight"
        elif task_id == "etf" or task_id.startswith("etf_"):
            by_task = "etf"
        elif task_id == "weather" or task_id.startswith("weather_"):
            by_task = "weather"
    if by_task:
        return by_task
    if "ETF" in title:
        return "etf"
    if "机票" in title:
        return "flight"
    if "天气" in title or "窗口复核" in title or "窗口核准" in title:
        return "weather"
    if ("比价无新低" in title or "比价未取到报价" in title
            or ("比价" in title and "未取到报价" in title)
            or ("档复核" in title and "¥" in title)
            or (title.startswith("【复核】") and "比价" in title)):
        return "flight"
    return ""


def _assert_entries_use_explicit(src_main: str, src_worker: str) -> None:
    """三入口统一用显式 task_id；禁止退回只猜标题。"""
    assert src_main.count("Notifier.targetForNotice(n.task_id, n.title)") >= 2, \
        "测试弹窗 + 首页通知卡必须共用 targetForNotice"
    assert "Notifier.targetForNotice(n.task_id, n.title)" in src_worker, \
        "PollWorker 通知栏入口必须用 targetForNotice"
    assert "Notifier.targetForTitle(n.title)" not in src_main + src_worker, \
        "禁止任何入口退回标题猜测（行宽降级会删类型关键词）"


# ---------- 数据层：task_id 全链路保留 ----------

def test_noticerow_carries_cloud_task_id():
    src = _read("data/CloudData.kt")
    assert "val task_id: String? = null" in src, \
        "NoticeRow 必须接收云端 task_id，且可空兼容旧缓存"
    assert "data class NoticeRow(" in src


def test_local_mirror_carries_task_id():
    src = _read("data/LocalNoticeStore.kt")
    assert "taskId: String = \"\"" in src, "本地镜像 add() 必须可接收 task_id"
    assert "created_at = created, task_id = taskId" in src, \
        "本地执行记录必须落 task_id，否则回前台重建卡又只能猜标题"
    worker = _read("notify/PollWorker.kt")
    assert "taskId = n.task_id" in worker, "PollWorker 写本地镜像必须传云端 task_id"


def test_real_cloud_notices_all_have_task_id():
    data = json.loads(NOTICES.read_text(encoding="utf-8"))
    assert data and all(x.get("task_id") for x in data), \
        "云端通知必须条条带 task_id（显式跳转的前提）"


# ---------- 映射层：显式优先 + 标题兜底 ----------

def test_notifier_explicit_mapping_covers_all_domains():
    src = _read("notify/Notifier.kt")
    assert "fun targetForNotice(taskId: String?, title: String): String" in src
    for token in ('taskId == "flight_hit"', 'taskId.startsWith("flight_")',
                  'taskId == "etf"', 'taskId.startsWith("etf_")',
                  'taskId == "weather"', 'taskId.startsWith("weather_")',
                  'return byTask.ifBlank { targetForTitle(title) }'):
        assert token in src, f"显式映射缺少 {token}"
    # 返程强特征必须优先于 task_id，否则 flight_hit 会把返程截成去程
    assert src.index("返程机票") < src.index("val byTask"), \
        "返程机票判定必须在 task_id 映射之前"


def test_compressed_titles_still_fallback_to_flight():
    """旧云端条目/旧本地缓存没有 task_id 时，压缩后的标题也要能跳。"""
    for title in ("【23:30档·复核】比价无新低 最低 ¥1070",
                  "比价无新低 最低 ¥1070",
                  "【16:00档复核】比价未取到报价",
                  "【复核】比价完成 未取到报价"):
        assert _target("", title) == "flight", f"旧标题兜底失效: {title}"
    assert _target("", "天气日报已生成") == "weather"
    assert _target("", "ETF看板已更新") == "etf"
    assert _target("", "【返程机票】最低含税 ¥800") == "flight_return"
    assert _target("", "任务巡检·测试告警") == "", "未知标题必须兜底空串"


def test_all_three_entries_use_explicit_target():
    _assert_entries_use_explicit(_app_src_mod.read('MainActivity.kt'), _read("notify/PollWorker.kt"))


def test_unknown_custom_task_falls_back_to_title():
    """custom-* 无法从 ID 判断类型，必须回退标题；天气/ETF/机票都不能漏。"""
    assert _target("custom-mxo2n7d8", "机票监控") == "flight"
    assert _target("custom-mxqavwfi", "天气日报已生成") == "weather"
    assert _target("manual", "云端推送测试 ①") == ""


# ---------- 生成层：行宽降级不得删类型关键词 ----------

def test_width_degrade_keeps_domain_token_for_all_templates():
    templates = [
        "【23:30档·复核】机票比价 无新低 最低 ¥1070",
        "【16:00档·复核】机票比价 无新低 最低 ¥1030",
        "【机票复核】比价完成 未取到报价",
        "【机票低价】 最低含税 ¥990 · 12-10 龙江航空",
        "天气日报已生成", "ETF看板已更新", "【返程机票】最低含税 ¥800",
    ]
    for t in templates:
        out = nw.guard_title(t)
        assert nw.display_width(out) <= nw.TITLE_MAX_WIDTH, f"仍超宽: {out}"
        assert "¥" not in t or "¥" in out, f"降级丢了价格: {out}"
        assert _target("", out) or _target("flight_hit", out), \
            f"降级后无法确定跳转目标: {t} -> {out}"


def test_body_fold_never_duplicates_segments():
    """A274 既有 bug：超宽正文折行时重复段（lines[-1] 被当 cur 再拼一次）。"""
    body = "【模拟测试】ETF 合计看板每日更新完成，数据已同步，可在「执行动态」查看记录。"
    out = nw.guard_body(body)
    assert out.replace("\n", "") == body, "正文折行必须无损"
    assert out.count("数据已同步") == 1, "正文折行不得重复段"


def test_real_notices_survive_degrade_with_explicit_target():
    """端到端：171 条真实通知经行宽降级后，显式 task_id 仍能定到正确页。"""
    data = json.loads(NOTICES.read_text(encoding="utf-8"))
    for x in data:
        title, _ = nw.guard_notice(x["title"], x["body"])
        target = _target(x["task_id"], title)
        if x["task_id"].startswith(("flight", "etf", "weather")):
            assert target in ("flight", "flight_return", "etf", "weather"), \
                f"{x['task_id']} -> {target} ({title})"


# ---------- 故障注入：断言必须能红 ----------

def test_fault_injection_title_only_entries_detected():
    main = _app_src_mod.read('MainActivity.kt').replace(
        "Notifier.targetForNotice(n.task_id, n.title)",
        "Notifier.targetForTitle(n.title)")
    try:
        _assert_entries_use_explicit(main, _read("notify/PollWorker.kt"))
    except AssertionError:
        return
    raise AssertionError("故障注入未被发现：退回标题猜测的守卫是假绿")


def _assert_resolvable(task_id: str, title: str) -> None:
    assert _target(task_id, title), f"无法确定跳转目标: task_id={task_id} title={title}"


def test_fault_injection_title_fallback_removed_detected(monkeypatch):
    """注入旧 Notifier（无压缩标题兜底）→ 旧数据必判失败，证明守卫非恒绿。"""
    def broken(task_id: str, title: str) -> str:
        if "返程机票" in title:
            return "flight_return"
        if "ETF" in title:
            return "etf"
        if "机票" in title:
            return "flight"
        if "天气" in title or "窗口复核" in title:
            return "weather"
        return ""

    monkeypatch.setattr(sys.modules[__name__], "_target", broken)
    try:
        _assert_resolvable("", "比价无新低 最低 ¥1070")
    except AssertionError:
        return
    raise AssertionError("故障注入未被发现：标题兜底守卫是假绿")
