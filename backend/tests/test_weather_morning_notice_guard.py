# -*- coding: utf-8 -*-
"""A333 守卫：天气早报不得被 A316「执行回执」过滤吞掉（连续两天漏通知根治）。

根因链：
  executor._make_notice 对成功任务默认生成「XX 执行成功（耗时 Ns）」回执；
  A316 用户勾选取消执行回执，APP 展示层按 body 正则统一隐藏；
  weather_daily / custom-mxy6j68l 是唯一仍走默认回执正文的业务任务
  （ETF 早在 A121 改 NOTICE_BODY，机票有比价正文）→ 12-23/12-24 早报全被静默丢弃。

修法：build_report.py 复用 A121 NOTICE_TITLE/NOTICE_BODY 契约输出真实窗口摘要，
正文天然不含回执特征；NoticeFilter 单一真源与 4 处消费点零改动，全链路自动放行。

矩阵：对象(weather_daily / custom-mxy6j68l) × 层级(生产→executor→合同→展示→跳转)
      × 链路(stdout 标记→_make_notice→NoticeFilter→targetForNotice) × 边界(降级/失败/故障注入)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "weather"))

import build_report as br  # noqa: E402
from butler.executor import _make_notice  # noqa: E402
from butler.models import RunResult, TaskSpec  # noqa: E402

BUILD = (ROOT / "backend/scripts/weather/build_report.py").read_text(encoding="utf-8")
TASKS = ROOT / "backend/config/tasks.json"
PLAN = ROOT / "backend/data/reports/weather_plan.json"
CONTRACT = ROOT / "backend/scripts/notice_filter_contract.json"
NOTIFIER = (ROOT / "app/app/src/main/java/com/example/butler/notify/Notifier.kt").read_text(encoding="utf-8")
FILTER = (ROOT / "app/app/src/main/java/com/example/butler/notify/NoticeFilter.kt").read_text(encoding="utf-8")
HIDE = json.loads(CONTRACT.read_text(encoding="utf-8"))["hide_rules"]


def should_hide(title: str, body: str) -> bool:
    """复刻 NoticeFilter.shouldHide（与 Kotlin 单一真源同规则）。"""
    for rule in HIDE:
        hay = body if rule["field"] == "body" else title
        if re.search(rule["regex"], hay):
            return True
    return False


def _notice(title: str, body: str, task_id: str = "weather_daily") -> dict:
    stdout = f"HTML written: /tmp/weather.html\nNOTICE_TITLE={title}\nNOTICE_BODY={body}\n"
    spec = TaskSpec(id=task_id, name="骑行+居家天气日报", enabled=True,
                    cron="35 8 * * *", notify_title="天气日报已生成")
    res = RunResult(task_id=task_id, decision_id="A333-test", status="ok",
                    started_at="2026-12-24T08:36:08+08:00", duration_sec=4.9,
                    stdout_tail=stdout)
    n = _make_notice(spec, res)
    return {"title": n.title, "body": n.body, "task_id": n.task_id}


def test_real_plan_produces_informative_brief_visible_to_filter():
    """真实 weather_plan.json 生成真实窗口摘要，且完全通过 A316 展示层过滤。"""
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    title, body = br.morning_notice(plan)
    assert "天气" in title and plan["date"][5:] in title
    assert "最佳骑行窗口" in body or "不宜骑行" in body
    assert "点通知看天气报告" in body
    assert not should_hide(title, body), f"天气早报被噪音过滤误杀: {title} / {body}"
    n = _notice(title, body)
    assert n["title"] == title and n["body"] == body
    assert not should_hide(n["title"], n["body"])


def test_degraded_plan_still_delivers_notice():
    """边界：plan 缺失/落盘失败时降级文案也不得被回执规则误杀。"""
    title, body = br.morning_notice(None)
    assert "天气" in title and "点通知看天气报告" in body
    assert not should_hide(title, body)


def test_build_report_emits_markers_at_stdout_tail():
    """生产链必须在 stdout 末尾输出 A121 标记，executor 的 stdout_tail 才能提取。"""
    assert "print(\"NOTICE_TITLE=\" + notice_title)" in BUILD
    assert "print(\"NOTICE_BODY=\" + notice_body)" in BUILD
    assert "morning_notice(plan)" in BUILD
    tail = BUILD[BUILD.index("print(\"NOTICE_TITLE=\""):]
    assert tail.index("NOTICE_TITLE=") < tail.index("NOTICE_BODY=")


def test_both_weather_tasks_share_the_same_producer():
    """同类穷举：weather_daily 与 custom-mxy6j68l 都调用 build_report.py。"""
    cfg = json.loads(TASKS.read_text(encoding="utf-8"))
    weather = [t for t in cfg["tasks"] if "weather" in t.get("tags", []) and t.get("enabled")]
    assert {t["id"] for t in weather} == {"weather_daily", "custom-mxy6j68l"}
    for t in weather:
        assert "build_report.py" in " ".join(t["command"]), f"{t['id']} 未走修复后的生产脚本"
        assert "NOTICE_TITLE=" not in " ".join(t["command"])
        # 两个任务的正文都应通过展示层过滤
        n = _notice(*br.morning_notice({"date": "2026-12-24", "ride": {"ok": False}, "aqi": 100}),
                    task_id=t["id"])
        assert not should_hide(n["title"], n["body"])


def test_notice_jumps_to_weather_report():
    """跳转链：天气早报点击必须落到天气报告页（不被标题改写带偏）。"""
    assert 'title.contains("天气")' in NOTIFIER, "标题跳转映射丢失"
    assert 'taskId == "weather" || taskId.startsWith("weather_") -> "weather"' in NOTIFIER
    title, _ = br.morning_notice({"date": "2026-12-24", "ride": {"ok": False}})
    assert "天气" in title


def test_fault_injection_old_receipt_must_still_be_hidden():
    """故障注入：旧格式回执仍应被 A316 隐藏（证明不是放宽过滤规则放行天气）。"""
    n = _notice("天气日报已生成", "骑行+居家天气日报 执行成功（耗时 4.9s）")
    assert should_hide(n["title"], n["body"]), "回执规则被误放宽，A316 噪音会复发"


def test_failure_notice_never_overridden_by_marker():
    """边界：执行失败时 _make_notice 不得被脚本标记覆盖，红色告警照常投递。"""
    spec = TaskSpec(id="weather_daily", name="骑行+居家天气日报", enabled=True, cron="35 8 * * *")
    res = RunResult(task_id="weather_daily", decision_id="A333-fail", status="fail",
                    started_at="2026-12-24T08:36:08+08:00", duration_sec=1.0,
                    stderr_tail="boom", exit_code=1,
                    stdout_tail="NOTICE_TITLE=天气早报\nNOTICE_BODY=今日骑行适宜\n")
    n = _make_notice(spec, res)
    assert "执行失败" in n.body and not should_hide(n.title, n.body), "失败告警丢失"
