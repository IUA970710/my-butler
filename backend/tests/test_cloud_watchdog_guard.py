# -*- coding: utf-8 -*-
"""A77 守卫：云端 watchdog 只读真实执行记录、正常零 dispatch、假绿禁止。

锁定：
  1. 健康任务（最后成功在阈值内）→ action=none、due 空，零 dispatch
  2. 真超期任务（超出 cron 间隔×1.5+grace）→ action=dispatch、列出 task_id
  3. 一次性/调试任务（smoke/*_1630/*return*）不纳入，防误报
  4. 读取失败 → action=error（workflow 红灯），不许当健康（A51）
  5. workflow 每 2h、dispatch 仅在 action=dispatch、不写 tasks.json（A78）
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import cloud_watchdog as cw  # noqa: E402

WF = ROOT / ".github" / "workflows" / "watchdog.yml"

NOW = datetime(2026, 12, 1, 23, 55, tzinfo=timezone(timedelta(hours=8)))


def _fixture(tmp_path, monkeypatch):
    """造临时 data 目录：config/tasks.json + runs/*.jsonl。"""
    data = tmp_path / "backend" / "data"
    runs = data / "runs"
    runs.mkdir(parents=True)
    cfg_dir = tmp_path / "backend" / "config"
    cfg_dir.mkdir(parents=True)
    tasks = [
        {"id": "etf_daily", "cron": "30 8 * * *", "enabled": True, "tags": ["etf"]},
        {"id": "flight_2330", "cron": "30 23 * * *", "enabled": True, "tags": ["flight"]},
        {"id": "smoke", "cron": "0 0 * * *", "enabled": True},
        {"id": "flight_1630", "cron": "30 16 30 11 *", "enabled": True, "tags": ["flight"]},
    ]
    (cfg_dir / "tasks.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    # A104：报告戳新鲜度也必须核对。默认造新鲜戳，避免旧用例被新检查误伤。
    reports = data / "reports"
    reports.mkdir(parents=True)
    fresh = NOW.strftime("%Y-%m-%d %H:%M")
    for name in ("etf.html", "weather.html", "flight.html"):
        (reports / name).write_text("更新时间：%s" % fresh, encoding="utf-8")
    monkeypatch.setattr(cw, "LOCAL_DATA", data)
    return runs, data


def _write_run(runs, tid, finished, status="ok"):
    row = {"task_id": tid, "status": status,
           "finished_at": finished.isoformat(), "started_at": finished.isoformat()}
    with (runs / f"{tid}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def test_healthy_tasks_produce_no_dispatch(tmp_path, monkeypatch):
    """刚跑过的任务 → action=none、零 dispatch（防空转核心）。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    _write_run(runs, "etf_daily", NOW - timedelta(hours=2))
    _write_run(runs, "flight_2330", NOW - timedelta(minutes=10))
    r = cw.check(now=NOW, local=True)
    assert r["action"] == "none", r
    assert r["due"] == [], r
    assert {x["task_id"] for x in r["healthy"]} == {"etf_daily", "flight_2330"}


def test_overdue_task_is_dispatched(tmp_path, monkeypatch):
    """超过 cron 间隔×1.5+grace 的任务 → action=dispatch 且列出 task_id。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    _write_run(runs, "etf_daily", NOW - timedelta(hours=40))  # 日频 36h+2h=38h
    _write_run(runs, "flight_2330", NOW - timedelta(minutes=5))
    r = cw.check(now=NOW, local=True)
    assert r["action"] == "dispatch", r
    assert [x["task_id"] for x in r["due"]] == ["etf_daily"], r


def test_oneoff_and_smoke_tasks_ignored(tmp_path, monkeypatch):
    """一次性 1630 / smoke 任务超期也不报，防 A67 那种验收任务误触发。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    _write_run(runs, "smoke", NOW - timedelta(days=10))
    _write_run(runs, "flight_1630", NOW - timedelta(days=10))
    r = cw.check(now=NOW, local=True)
    assert r["due"] == [], r
    assert r["action"] == "none", r


def test_no_success_record_is_unknown_not_healthy(tmp_path, monkeypatch):
    """没有成功记录的任务列 unknown，不静默当健康（防假绿）。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    _write_run(runs, "etf_daily", NOW - timedelta(hours=1), status="fail")
    r = cw.check(now=NOW, local=True)
    assert any(x["task_id"] == "etf_daily" for x in r["unknown"]), r


def test_workflow_guards_against_spin_and_task_write():
    """workflow 必须 2h 轮询、仅 dispatch 时补跑、不写 tasks.json（A78）。"""
    wf = WF.read_text(encoding="utf-8")
    assert "'0 */2 * * *'" in wf, "watchdog 必须每 2 小时核对"
    assert "if: steps.check.outputs.action == 'dispatch'" in wf, \
        "只有真超期才 dispatch，否则空转"
    assert "gh workflow run scheduled.yml" in wf, "补跑必须走 scheduled.yml"
    # A78：不得出现对 tasks.json 的写操作（注释里提到无所谓）
    for line in wf.splitlines():
        code = line.split("#", 1)[0]
        assert "tasks.json" not in code, f"watchdog 不得写任务配置（A78）: {line}"
    assert "read error" in wf and "A51" in wf, "读取失败必须红灯，不许假绿"


# ---- A104：runs 成功不等于数据更新，报告戳必须独立兜底 ----

def test_report_stamp_is_parsed_from_html():
    """能从报告 HTML 顶部读入 CST 更新时间戳。"""
    import re
    text = "<html>更新时间：2026-12-01 08:40</html>"
    m = cw.STAMP_RE.search(text)
    assert m and m.group(1) == "2026-12-01 08:40", "报告戳正则失效"


def test_stale_report_triggers_refresh_even_when_runs_healthy(tmp_path, monkeypatch):
    """通知任务全绿但报告停在两天前 -> 必须 dispatch 重建，不再假绿。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    _write_run(runs, "etf_daily", NOW - timedelta(hours=2))
    _write_run(runs, "flight_2330", NOW - timedelta(minutes=10))
    (data / "reports" / "etf.html").write_text("更新时间：2026-11-30 08:40", encoding="utf-8")
    r = cw.check(now=NOW, local=True)
    assert r["action"] == "dispatch", r
    assert r["due"] == [], "任务本身没超期，不应误报任务"
    assert [x["kind"] for x in r["stale_reports"]] == ["etf"], r


def test_new_task_with_etf_tag_auto_inherits_freshness_check(tmp_path, monkeypatch):
    """APP 新增带 etf tag 的任务 -> 自动纳入报告新鲜度核对，无需改 watchdog。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    cfg = data.parent / "config" / "tasks.json"
    cfg.write_text(json.dumps({"tasks": [
        {"id": "brand_new_etf", "cron": "0 20 * * *", "enabled": True, "tags": ["etf"]}
    ]}), encoding="utf-8")
    (data / "reports" / "etf.html").write_text("更新时间：2026-11-20 08:40", encoding="utf-8")
    r = cw.check(now=NOW, local=True)
    assert any(x["kind"] == "etf" for x in r["stale_reports"]), \
        "新增任务没有继承数据新鲜度防护（A104 违规）"


def test_missing_stamp_is_stale_not_healthy(tmp_path, monkeypatch):
    """报告没有更新时间戳 -> 标 stale 触发重建，不许当健康。"""
    runs, data = _fixture(tmp_path, monkeypatch)
    (data / "reports" / "etf.html").write_text("<html>no stamp</html>", encoding="utf-8")
    r = cw.check(now=NOW, local=True)
    assert any(x.get("reason") == "no_stamp" for x in r["stale_reports"]), r


def test_workflow_dispatches_refresh_for_stale_reports():
    """workflow 必须把过期报告 dispatch 到 refresh-report.yml，否则只报不修。"""
    wf = WF.read_text(encoding="utf-8")
    assert "gh workflow run refresh-report.yml" in wf, \
        "报告过期只告警不补跑，用户数据仍断更"
    assert "-f dedupe_key=" in wf, "补跑未与准点重建共用并发组，会双跑双写"
    assert "echo \"stale=$STALE\"" in wf, "未把 stale_reports 传给 dispatch 步骤"
