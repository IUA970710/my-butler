# -*- coding: utf-8 -*-
"""A121 守卫：ETF 通知不得谎报「已更新」，数据日期必须锚定报告字段。

2026-12-05 事故：08:30 通知写「ETF看板已更新」但只是 0.03s 状态核验；
stdout 又报 data_date=2026-11-28（抓了注释里的日期），真实数据日期是 12-03。
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

SCRIPT = ROOT / "backend" / "scripts" / "rebuild" / "etf_cloud_notice.py"
TASKS_CFG = ROOT / "backend" / "config" / "tasks.json"

_spec = importlib.util.spec_from_file_location("etf_cloud_notice_guard", SCRIPT)
etf_notice = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(etf_notice)

from butler.executor import _make_notice  # noqa: E402
from butler.models import RunResult, TaskSpec  # noqa: E402


# 复现用的报告片段：页头注释里的日期在前面，真实数据字段在后面。
DECOY_REPORT = """<!-- A58：2026-11-28 用户复现：境外 runner 抓数超时 -->
<span class="badge">行情/份额截至 2026-12-03</span>
<span class="badge">净申赎截至 2026-12-03</span>
"""


def _spec_for_notice() -> TaskSpec:
    return TaskSpec(
        id="etf_daily", name="ETF合计看板每日更新", enabled=True,
        cron="30 8 * * *", notify_title="ETF看板核验",
    )


def _result(status: str, stdout: str = "") -> RunResult:
    return RunResult(
        task_id="etf_daily", decision_id="decision-1", status=status,
        started_at="2026-12-05T08:30:00+08:00", duration_sec=0.03,
        stdout_tail=stdout,
    )


def test_a121_parser_anchors_to_real_date_field():
    """锚定「行情/份额截至」，取 12-03，不被页头注释的 11-28 骗到。"""
    assert etf_notice.extract_data_date(DECOY_REPORT) == "2026-12-03"
    missing = etf_notice.extract_data_date("无日期字段的报告")
    assert missing == "unknown", "解析不到必须返回 unknown，不许猜一个日期"


def test_a121_fault_injection_naive_parser_goes_red():
    """故障注入：旧写法（取第一个任意日期）在同一份报告上必须拿到错误日期。"""
    naive = re.search(r"20\d{2}-\d{2}-\d{2}", DECOY_REPORT[:30000])
    assert naive is not None and naive.group(0) == "2026-11-28", (
        "注入样本失效：旧写法已无法复现误报，守卫失去辨别力"
    )
    assert naive.group(0) != etf_notice.extract_data_date(DECOY_REPORT)


def test_a121_script_emits_honest_title_and_date_marker(tmp_path, capsys):
    """脚本 stdout 必须带真实数据日期的动态标题，且不再说「已更新」。"""
    report = tmp_path / "etf.html"
    report.write_text(DECOY_REPORT, encoding="utf-8")
    etf_notice.REPORT = report
    try:
        assert etf_notice.main() == 0
    finally:
        etf_notice.REPORT = SCRIPT.parent.parent.parent / "data" / "reports" / "etf.html"
    out = capsys.readouterr().out
    assert "ETF_CLOUD_NOTICE data_date=2026-12-03" in out
    assert "NOTICE_TITLE=ETF看板核验·数据截至 2026-12-03" in out
    assert "NOTICE_BODY=" in out and "非数据重算" in out
    assert "08:25 重建槽" in out, "A124：核验通知须指向提前后的重建槽，不许让用户再等 08:40"
    assert "已更新" not in out, "通知不得再谎报数据已更新"


def test_a121_executor_applies_marker_only_on_success():
    """executor 只认 NOTICE_TITLE=/NOTICE_BODY= 两个前缀，失败通知保持原告警。"""
    marker = (
        "ETF_CLOUD_NOTICE data_date=2026-12-03\n"
        "NOTICE_TITLE=ETF看板核验·数据截至 2026-12-03\n"
        "NOTICE_BODY=云端状态核验完成（非数据重算），数据截至 2026-12-03。\n"
    )
    ok = _make_notice(_spec_for_notice(), _result("ok", marker))
    assert ok.title == "ETF看板核验·数据截至 2026-12-03"
    assert "非数据重算" in ok.body and "数据截至 2026-12-03" in ok.body

    no_marker = _make_notice(_spec_for_notice(), _result("ok", "HELLO_TEST\n"))
    assert no_marker.title == "ETF看板核验", "无标记任务必须沿用原标题"
    assert "执行成功" in no_marker.body

    fail = _make_notice(_spec_for_notice(), _result("fail", marker))
    assert fail.title == "ETF看板核验", "失败通知不许被脚本标记覆盖"
    assert "执行失败" in fail.body


def test_a121_task_config_never_claims_updated():
    """任务配置静态标题也不许再写「已更新」（动态标记才带数据日期）。"""
    cfg = json.loads(TASKS_CFG.read_text(encoding="utf-8"))
    etf = next(t for t in cfg["tasks"] if t["id"] == "etf_daily")
    assert "已更新" not in etf["notify_title"]
    assert "核验" in etf["notify_title"]
    assert "etf_cloud_notice.py" in " ".join(etf["command"])
    assert "ETF_CLOUD_NOTICE" in etf["expect"], "核验成功标记必须保留"
