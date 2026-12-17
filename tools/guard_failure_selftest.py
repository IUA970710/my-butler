#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""守卫失效自测：验证关键守卫"真的会红"，而不是永远绿的摆设。

背景（2026-11-30 调研结论）：
  481→513 条源码文本断言里，很多只锁源码长什么样，不锁行为。
  它们可能在格式变化时误报（假红），也可能在约束真被破坏时仍绿（假绿）。
  omamail TESTING.md 推荐的做法：对敏感性存疑的守卫做**定向故障注入**——
  临时恢复成 pre-fix 行为，确认目标断言失败，再恢复。

本工具只做**内存级**变异：把源文件文本读进内存、替换成坏样本，
用 pytest 在临时副本上跑指定测试，绝不改动真实仓库文件。

用法：
  python tools/guard_failure_selftest.py            # 跑全部内置场景
  python tools/guard_failure_selftest.py --list     # 列出场景
  python tools/guard_failure_selftest.py --scenario NAME
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 每个场景：改坏哪个源文件的哪段文本 → 期望哪个测试失败
SCENARIOS = {
    "a58_app_sync": {
        "source": "app/app/src/main/java/com/example/butler/data/CloudTaskStore.kt",
        "bad": ("engineeringBy", "cloudOriginals"),
        "test": "backend/tests/test_cloud_notification_independence_guard.py::test_app_sync_preserves_cloud_engineering_fields",
        "why": "APP 同步不再保留云端工程字段时，守卫必须红",
    },
    "a59_mail_insurance": {
        "source": "docs/需求硬约束清单.md",
        "bad": ("取消权归用户", "取消权归 AI"),
        "test": "backend/tests/test_cloud_notification_independence_guard.py::test_mail_insurance_is_locked_to_user_decision",
        "why": "A59 取消权被改归属时，语义守卫必须红",
    },
    "a65_local_notice": {
        "source": "tools/local_morning/run_local.py",
        "bad": ("FLIGHT_NO_NOTICE='1'", "FLIGHT_NO_NOTICE='0'"),
        "test": "backend/tests/test_flight_single_notice_and_jump_refresh_guard.py::test_a65_local_igniter_disables_flight_notice",
        "why": "本机重新写机票通知（双弹复发）时，守卫必须红",
    },
}


def run_scenario(name: str, spec: dict) -> dict:
    src = ROOT / spec["source"]
    if not src.exists():
        return {"scenario": name, "ok": False, "error": "源文件不存在: %s" % spec["source"]}
    text = src.read_text(encoding="utf-8")
    needle, replacement = spec["bad"]
    if needle not in text:
        return {"scenario": name, "ok": False,
                "error": "变异锚点已失效（源码已改？）: %r" % needle[:60]}
    # 必须全量替换：同一标识符常出现多处，只换第一处会让守卫"侥幸仍绿"，
    # 那是自测工具的假阴性，不是守卫真的敏感。
    occurrences = text.count(needle)
    bad_text = text.replace(needle, replacement)

    with tempfile.TemporaryDirectory(prefix="guard-selftest-") as td:
        tmp = Path(td)
        shutil.copytree(ROOT / "backend", tmp / "backend",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (tmp / "app").mkdir()
        (tmp / "tools").mkdir()
        (tmp / "docs").mkdir()
        for rel in ("app/app/src/main/java/com/example/butler/data",
                    "tools/local_morning", ".github/workflows"):
            (tmp / rel).mkdir(parents=True, exist_ok=True)
        # 写入变异后的源文件
        target = tmp / spec["source"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(bad_text, encoding="utf-8")
        # 复制测试可能引用的其他源（整棵 app/docs/tools，但把变异文件覆盖回去）
        for sub in ("app", "docs", "tools", ".github"):
            src_sub = ROOT / sub
            if src_sub.exists():
                dst_sub = tmp / sub
                if dst_sub.exists():
                    shutil.rmtree(dst_sub)
                shutil.copytree(src_sub, dst_sub,
                                ignore=shutil.ignore_patterns("__pycache__"))
        target = tmp / spec["source"]
        target.write_text(bad_text, encoding="utf-8")
        # 各测试文件用 ROOT=parents[2]，tmp/backend/tests/x.py → parents[2]=tmp，正确

        proc = subprocess.run(
            [sys.executable, "-m", "pytest", spec["test"], "-q", "--no-header"],
            cwd=str(tmp), capture_output=True, text=True, timeout=180,
        )
    # 期望：测试失败（returncode != 0 且实际有 FAILED）
    failed = proc.returncode != 0 and ("FAILED" in proc.stdout or "failed" in proc.stdout)
    return {
        "scenario": name,
        "ok": bool(failed),
        "why": spec["why"],
        "exit_code": proc.returncode,
        "tail": (proc.stdout or "").strip().splitlines()[-3:],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="守卫失效自测（内存级故障注入）")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--scenario", choices=list(SCENARIOS))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.list:
        for name, spec in SCENARIOS.items():
            print("%-22s %s" % (name, spec["why"]))
        return 0

    names = [args.scenario] if args.scenario else list(SCENARIOS)
    results = [run_scenario(n, SCENARIOS[n]) for n in names]
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print("%-22s %s  %s" % (name_label(r), "PASS(会红)" if r["ok"] else "FAIL(未红!)",
                                   r.get("error") or r["why"]))
            if not r["ok"] and r.get("tail"):
                for line in r["tail"]:
                    print("    " + line[:160])
    return 0 if all(r["ok"] for r in results) else 2


def name_label(r: dict) -> str:
    return r.get("scenario", "?")


if __name__ == "__main__":
    raise SystemExit(main())
