# -*- coding: utf-8 -*-
"""A67 一次性验收任务清理守卫。

2026-11-30 16:30 一次性机票验收任务（flight_1630）已真机验收通过：
通知栏按时弹、APP 报告戳更新。按用户要求"测完删除，不留残余"，
任务与配对的日期限定 cron 均已删除。本守卫锁定清理结果，防止回归。

教训：GitHub Actions schedule 对带 day-of-month 的一次性 cron
（'30 7 30 11 *'）实际不调度，一次性验收必须走 workflow_dispatch。
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
TASKS = ROOT / "backend" / "config" / "tasks.json"
SCHED = ROOT / ".github" / "workflows" / "scheduled.yml"


def _tasks():
    return json.loads(TASKS.read_text(encoding="utf-8"))["tasks"]


def test_oneoff_task_removed():
    """验收通过后不留一次性任务。"""
    assert all(t["id"] != "flight_1630" for t in _tasks()), "flight_1630 应已删除"


def test_oneoff_cron_removed():
    """被证明不生效的日期限定 cron 不得残留。"""
    text = SCHED.read_text(encoding="utf-8")
    assert not re.search(r"cron:\s*'30 7 30 11 \*'", text), "一次性 cron 应已删除"
    assert "flight_1630" not in text


def test_six_regular_tasks_intact():
    """清理一次性任务时不得误删常规任务；用户有权在 APP 增删任务，守卫不许补回。

    2026-12-01 两次同类事故：
      ① watchdog 被写死成"必备任务"，用户删多次 CI 红后 AI 反复补回 → 永久移除。
      ② A78（18:50 用户拍板）：返程任务同样被本守卫写死成"必备"，用户在 APP
         关启用/删除 → CI 红 → AI 补回，表现为"保存失败/删除失败又复活"。
         用户拍板：云端任务唯一写入方是用户 APP，AI 禁止自行添加；守卫必须
         接受用户对返程任务的删除/停用结果，绝不再把它当必备项。
    本守卫只锁定：一次性任务已清理、watchdog 不复活、核心三报告任务没被误删。
    返程任务（flight_return）存在与否由用户 APP 决定，两种状态都合法。
    """
    ids = {t["id"] for t in _tasks()}
    assert "flight_1630" not in ids, "一次性验收任务已删，不得复活"
    assert "watchdog" not in ids, "watchdog 已按用户要求删除，不得再补回"
    # A242：核心报告任务只锁两类不可删的（天气/ETF/机票至少留一个），
    # 机票具体槽位由用户 APP 决定，删掉的不许被守卫复活。
    for core in ("weather_daily", "etf_daily"):
        assert core in ids, "核心任务 %s 不得被误删" % core
    assert any(t.startswith("custom-") or t == "flight_2330" for t in ids), \
        "机票监控任务被全部误删"
