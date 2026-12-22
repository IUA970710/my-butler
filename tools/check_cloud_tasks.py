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

# A315（2026-12-22）：云端任务集合的差异，一律是"用户 APP 的合法写入"，不是异常。
# 事故：12-21 用户 APP 新增 12:00 天气任务 custom-mxwserda，本工具报"云端多出任务"
# → 我误判为 APP 误写 → 用 --allow-cloud-drift 推本地 5 项覆盖云端 → 用户任务被删。
# 根因：本地副本不是权威（A78 云端才权威），集合差异不该 BLOCK，更不该逼人覆盖。
# 铁律：任务 id 以 "custom-" 开头 = APP 新建；base 任务（weather_daily/etf_daily/
# flight_*）的增删同样属用户 APP 权限——全部只警告、不 BLOCK，且必须提示"以云端为准
# 同步到本地"，禁止反向覆盖。真正的异常只有：工程字段被改 / notify 被关 / defaults 被改。
USER_CREATED_ID_PREFIX = "custom-"
BASE_TASK_IDS = ("weather_daily", "etf_daily", "flight_2330")


def _is_user_managed(tid: str) -> bool:
    """任务集合差异是否属用户 APP 合法写入（不可判为异常）。"""
    return (tid.startswith(USER_CREATED_ID_PREFIX)
            or tid in USER_MANAGED_OPTIONAL_TASKS
            or tid in BASE_TASK_IDS or tid.startswith("flight_"))


def check(local: dict, cloud: dict) -> list[str]:
    """按语义比对两份 tasks.json，返回问题列表（空=一致）。纯函数，可单测。

    A315：集合差异只警告、不 BLOCK（用户 APP 是唯一写入方 A78）；
    仅"工程字段被改 / notify 关闭 / defaults 被改"才是真异常，必须 BLOCK。
    警告用 WARN 前缀，main() 区分区分对待：BLOCK 阻塞发布，WARN 提示同步。
    """
    problems: list[str] = []
    lt = {t.get("id"): t for t in local.get("tasks", [])}
    ct = {t.get("id"): t for t in cloud.get("tasks", [])}

    # A78/A315：用户 APP 有权增删任务，云端是权威。集合差异一律不阻塞发布。
    for tid in sorted(set(lt) - set(ct)):
        if _is_user_managed(tid):
            problems.append("WARN 云端已无任务 %s（用户 APP 删除，以云端为准，勿补回）" % tid)
        else:
            problems.append("云端丢失任务: %s" % tid)
    for tid in sorted(set(ct) - set(lt)):
        if _is_user_managed(tid):
            problems.append("WARN 云端多出任务 %s（用户 APP 新增，以云端为准，同步到本地）" % tid)
        else:
            problems.append("云端多出任务: %s（来源不明，需人工确认）" % tid)

    # 工程字段校验：仅对"两边都有"的任务做。云端独有任务（用户新建）的工程字段
    # 由 APP 的预设模板生成（A58/A115），本地没有基线可比，跳过。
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
        needed = ("etf_daily.command 被改", "weather_daily.notify=false",
                  "defaults.notify 被改", "defaults.grace_min 被改")
        missing = [n for n in needed if not any(n in p for p in found)]
        # A315：丢任务只 WARN 不 BLOCK，自检必须同时验证"警告存在且非 BLOCK"
        victim = next(t["id"] for t in local["tasks"]
                      if t["id"] not in ("weather_daily", "etf_daily"))
        if not any(p.startswith("WARN ") and victim in p for p in found):
            missing.append("WARN 丢失任务: %s" % victim)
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
    blocks = [p for p in problems if not p.startswith("WARN ")]
    warns = [p for p in problems if p.startswith("WARN ")]
    for p in warns:
        print("  WARN", p)
    if blocks:
        print("CHECK_FAIL: 云端 tasks.json 工程字段被破坏（%d 处）：" % len(blocks))
        for p in blocks:
            print("  BLOCK", p)
        print("→ 工程字段（command/notify/defaults）被改属真异常；修好后发布。")
        return 2
    print("CHECK_OK: 云端 tasks.json 工程字段完整（本地 %d 项 / 云端 %d 项，集合差异 %d 条仅警告）"
          % (len(local.get("tasks", [])), len(cloud.get("tasks", [])), len(warns)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
