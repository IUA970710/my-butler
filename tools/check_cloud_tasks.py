#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云端 tasks.json 工程字段完整性检查（A58 复发主动巡检）。

背景（2026-11-30 CI 红灯）：
  APP 同步 tasks.json 时把云端写成紧凑格式，并丢掉 watchdog 任务；
  test_weather_chart_guard 用文本断言 '"cron": "35 8 * * *"' 直接红。
  根因不是格式，而是**任务集合和工程字段被改**——但当时的守卫只能看到格式。

本工具按**解析后的 JSON 语义**比对本地权威版与云端实读版：
  - 只查真正的差异：任务丢失/新增、工程字段被改、notify 被关
  - 不因空格/缩进/键顺序不同误报（APP 写紧凑格式是合法的）
  - 可机读返回码：0=一致，2=发现差异（发布门禁阻塞）

用法：
  python tools/check_cloud_tasks.py                # 实读云端 vs 本地
  python tools/check_cloud_tasks.py --offline-selftest   # 自检：确认能抓到坏样本
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TASKS_REL = "backend/config/tasks.json"
LOCAL = ROOT / TASKS_REL

# 工程字段：APP 同步只允许改 name/enabled/cron/notify_title，这些字段被改即异常
ENGINEERING_FIELDS = (
    "command", "cwd", "expect", "kind", "timeout_sec", "retry",
    "retry_delay_sec", "grace_min", "notify", "notify_level", "tags",
)
EDITABLE_FIELDS = ("name", "enabled", "cron", "notify_title")
DEFAULT_FIELDS = ("timezone", "timeout_sec", "retry", "retry_delay_sec",
                  "grace_min", "notify", "notify_level")
# A78（2026-12-01）：云端任务唯一写入方=用户 APP。这些任务由用户自行增删启停，
# 本地权威版与云端不一致时以云端为准，工具不得报"丢失"逼 AI 补回。
# 与 A75 watchdog 同一铁律——守卫把用户删掉的任务写死成必备 = 复活 BUG。
USER_MANAGED_OPTIONAL_TASKS = ("flight_return",)


def check(local: dict, cloud: dict) -> list[str]:
    """按语义比对两份 tasks.json，返回问题列表（空=一致）。纯函数，可单测。"""
    problems: list[str] = []
    lt = {t.get("id"): t for t in local.get("tasks", [])}
    ct = {t.get("id"): t for t in cloud.get("tasks", [])}

    # A78：用户 APP 有权增删任务。被用户删除的可选任务不算"丢失"；
    # 被用户新增的任务也不算"多出"，但工程字段仍要校验（见下方交集检查）。
    optional = set(USER_MANAGED_OPTIONAL_TASKS)
    for tid in sorted((set(lt) - set(ct)) - optional):
        problems.append("云端丢失任务: %s" % tid)
    for tid in sorted((set(ct) - set(lt)) - optional):
        problems.append("云端多出任务: %s（可能是 APP 误写）" % tid)

    for tid in sorted(set(lt) & set(ct)):
        l, c = lt[tid], ct[tid]
        for field in ENGINEERING_FIELDS:
            if field in l and l[field] != c.get(field):
                problems.append("%s.%s 被改: 本地=%r 云端=%r" % (tid, field, l[field], c.get(field)))
        if c.get("notify") is False:
            problems.append("%s.notify=false（A58：云端跑完不写通知，关机后无弹窗）" % tid)

    ld, cd = local.get("defaults", {}), cloud.get("defaults", {})
    for field in DEFAULT_FIELDS:
        if field in ld and ld[field] != cd.get(field):
            problems.append("defaults.%s 被改: 本地=%r 云端=%r" % (field, ld[field], cd.get(field)))

    if local.get("version") != cloud.get("version"):
        problems.append("version 被改: 本地=%r 云端=%r" % (local.get("version"), cloud.get("version")))
    return problems


def _bad_sample(local: dict) -> dict:
    """构造一个被 APP 写坏的云端样本：丢任务 + 改 command + 关 notify。

    2026-12-01：watchdog 已按用户要求永久删除（云端空转任务），坏样本改用
    flight_0100 模拟"丢任务"，避免再用已不存在的任务当校验锚点。
    """
    bad = copy.deepcopy(local)
    # A242：坏样本删第一个非天气/ETF 任务（用户当前槽位会变，不能写死 flight_0100）
    victim = next((t["id"] for t in bad["tasks"]
                   if t["id"] not in ("weather_daily", "etf_daily")), None)
    assert victim, "坏样本构造失败：没有可删的任务"
    bad["tasks"] = [t for t in bad["tasks"] if t["id"] != victim]
    for t in bad["tasks"]:
        if t["id"] == "etf_daily":
            t["command"] = ["echo", "wrong"]
        if t["id"] == "weather_daily":
            t["notify"] = False
    # 还原 A58 事故现场：defaults 被 APP 写成 notify=false / grace_min=0
    bad["defaults"]["notify"] = False
    bad["defaults"]["grace_min"] = 0
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="云端 tasks.json 工程字段完整性检查")
    ap.add_argument("--offline-selftest", action="store_true",
                    help="用构造的坏样本自检检查器，不访问网络")
    a = ap.parse_args(argv)

    local = json.loads(LOCAL.read_text(encoding="utf-8"))
    if a.offline_selftest:
        bad = _bad_sample(local)
        found = check(local, bad)
        needed = ("云端丢失任务: flight_0100", "etf_daily.command 被改",
                  "weather_daily.notify=false", "defaults.notify 被改",
                  "defaults.grace_min 被改")
        missing = [n for n in needed if not any(n in p for p in found)]
        ok = not missing
        print("[offline-selftest] 检出 %d 项差异，必备项缺失: %s" % (len(found), missing or "无"))
        for p in found:
            print("  CATCH", p)
        print("[offline-selftest] %s" % ("PASS" if ok else "FAIL"))
        return 0 if ok else 2

    try:
        sys.path.insert(0, str(ROOT / "tools"))
        import cloud_read
        cloud = cloud_read.read_json(TASKS_REL)
    except Exception as e:
        print("CHECK_FAIL: 云端读取失败（不许当成一致）: %s" % str(e)[:200], file=sys.stderr)
        return 2

    problems = check(local, cloud)
    if problems:
        print("CHECK_FAIL: 云端 tasks.json 与本地权威版存在 %d 处实质差异：" % len(problems))
        for p in problems:
            print("  BLOCK", p)
        print("→ APP 同步或他人写入破坏了工程字段；推回本地权威版后再发布。")
        return 2
    print("CHECK_OK: 云端 tasks.json 与本地权威版语义一致（%d 个任务，工程字段完整）"
          % len(local.get("tasks", [])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
