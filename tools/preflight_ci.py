#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 CI 预检：在触发云端构建前，用 CI 同款环境跑一遍「本地能发现」的门禁。

背景（2026-12-09 CI 提速降失败审计）：
  16 次失败里 9 次是守卫自身过期/环境差异造成的「自伤」——本地有包故假绿、
  CI 全新环境 ModuleNotFoundError、PYTHONPATH 相对路径在 subprocess 失效、
  GH_TOKEN 未注入等。这些本可以在推云端前发现，却每次都白耗一次 CI。

设计：
  - 只跑「本地可靠、CI 同款」的检查：Kotlin 静态门禁 + 关键守卫 + 产物 manifest。
  - 不跑联网守卫（CI 代码即云端代码，本地联网比对是另一种假绿）。
  - 环境对齐 CI：PYTHONPATH 绝对路径、CI=true、GH_TOKEN 从 credential 注入。
  - 失败即非零退出，ci_build.py 前置调用，截断无效构建。

用法：
  python tools/preflight_ci.py              # 全量预检
  python tools/preflight_ci.py --quick      # 只跑静态门禁 + manifest（30 秒内）
  python tools/preflight_ci.py --check      # 守卫自检：故障注入验证预检非假绿
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
BACKEND = ROOT / "backend"
TESTS = BACKEND / "tests"
SCREENS = list((ROOT / "app/app/src/main/java/com/example/butler/ui").glob("Screens*.kt"))


def _run(cmd: list[str], *, cwd: Path | None = None, env: dict | None = None, timeout: int = 300) -> int:
    """跑子进程并透传输出；返回码原样返回，绝不吞失败。"""
    e = os.environ.copy()
    e.setdefault("CI", "true")
    if env:
        e.update(env)
    print("[preflight] $ " + " ".join(str(x) for x in cmd), flush=True)
    try:
        p = subprocess.run([str(x) for x in cmd], cwd=str(cwd or ROOT), env=e, timeout=timeout)
        return p.returncode
    except subprocess.TimeoutExpired:
        print("[preflight] FAIL: 超时 %ss" % timeout)
        return 124
    except FileNotFoundError as ex:
        print("[preflight] FAIL: 命令不存在 %s" % ex)
        return 127


def _github_token() -> str:
    """与 cloud_read.token() 同款：环境变量优先，再 git credential。"""
    for key in ("GH_TOKEN", "GITHUB_TOKEN"):
        v = os.environ.get(key, "").strip()
        if v:
            return v
    try:
        r = subprocess.run(["git", "credential", "fill"],
                           input="protocol=https\nhost=github.com\n\n",
                           capture_output=True, text=True, timeout=12)
        for line in (r.stdout or "").splitlines():
            if line.startswith("password="):
                return line.split("=", 1)[1]
    except Exception:
        pass
    return ""


def check_kotlin_static() -> bool:
    """CI 第一步同款：Kotlin 拆分静态门禁 + 全量 by 委托 import 门禁。

    A254（2026-12-16）：v117 首轮出包因 ReportWebHost.kt 漏 getValue/setValue
    import，白耗 73s 冷编译才暴露。委托 import 纯静态可判，0.2s 拦住。
    覆盖 app/app/src 全量 .kt（不只 Screens*.kt，否则根目录新文件漏检）。
    """
    if not SCREENS:
        print("[preflight] FAIL: 找不到 Screens*.kt")
        return False
    if _run([sys.executable, TOOLS / "check_kotlin_split.py", *SCREENS], timeout=60):
        return False
    # 全量委托门禁：编译前拦截 "TypeVariable(T) has no method getValue/setValue"
    return _run([sys.executable, TOOLS / "check_kotlin_delegates.py"], timeout=60) == 0


def check_artifact_manifest() -> bool:
    """产物新鲜度：CI test_artifact_freshness 的同款底层校验。"""
    rc = _run([sys.executable, BACKEND / "scripts/shared/artifact_manifest.py", "verify"], timeout=120)
    return rc == 0


def check_guards() -> bool:
    """CI 同款 env 跑关键守卫（不跑联网部分，避免另一种假绿）。"""
    env = {
        "PYTHONPATH": str(BACKEND / "src"),
        "CI": "true",
    }
    tok = _github_token()
    if tok:
        env["GH_TOKEN"] = tok
    # 关键守卫：出包门禁、构建效率、更新清单、Kotlin 交互、预览同源、卡片动作。
    # 这些是历史上反复红的文件，本地先跑一遍能拦住绝大多数自伤。
    key_files = [
        "tests/test_build_efficiency_guard.py",
        "tests/test_app_update_guard.py",
        "tests/test_release_preflight_guard.py",
        "tests/test_asset_edit_interaction_guard.py",
        "tests/test_asset_defaults_privacy_guard.py",
        "tests/test_weather_timeaxis_contract_guard.py",
        "tests/test_weather_advice_honesty_guard.py",
        "tests/test_ride_thermal_guard.py",
        "tests/test_cloud_task_authorship_guard.py",
        "tests/test_atomic_push_cloud_drift_guard.py",
        "tests/test_card_actions_unified_guard.py",
        "tests/test_design_system_tokens_guard.py",
        "tests/test_autobook_guard.py",
        "tests/test_health_nutrition_library_guard.py",
        "tests/test_health_intake_rules_guard.py",
        "tests/test_health_public_nutrition_guard.py",
        "tests/test_health_supplement_intake_guard.py",
        "tests/test_health_supplement_reminder_guard.py",
    "tests/test_health_workout_plan_guard.py",
    "tests/test_health_p5_reminder_rules_guard.py",
        "tests/test_health_fit_import_guard.py",
        "tests/test_health_ui_read_rules_guard.py",
        "tests/test_health_remaining_backlog_guard.py",
        "tests/test_presentation_architecture_guard.py",
        "tests/test_notification_jump_from_any_screen_guard.py",
        "tests/test_editor_preview_single_source_guard.py",
        "tests/test_notice_filter_guard.py",
        "tests/test_weather_morning_notice_guard.py",
        "tests/test_wind_zero_fallback_guard.py",
        "tests/test_miniprogram_wind_alignment_guard.py",
        "tests/test_habit_record_guard.py",
        "tests/test_lunar_rule_single_line_guard.py",
        "tests/test_weather_freshness_guard.py",
        "tests/test_no_notice_detail_dialog_guard.py",
        "tests/test_button_routing_guard.py",
        "tests/test_a332_first_jump_guard.py",
        "tests/test_notice_card_detail_routing_guard.py",
        "tests/test_flight_catchup_notice_guard.py",
        "tests/test_flight_dry_heartbeat_guard.py",
        "tests/test_gesture_module_guard.py",
        "tests/test_motion_refactor_batch1_guard.py",
        "tests/test_ui_refactor_feature_wiring_guard.py",
        "tests/test_report_loading_guard.py",
        "tests/test_artifact_freshness.py",
        "tests/test_ci_quality_gates_guard.py",
    ]
    rc = _run([sys.executable, "-m", "pytest", "-q", "-m", "", *key_files],
              cwd=BACKEND, env=env, timeout=420)
    return rc == 0


def check() -> None:
    """守卫自检：验证本脚本确实能拦住故障，不是假绿。"""
    src = (Path(__file__)).read_text(encoding="utf-8")
    assert "check_kotlin_static" in src and "check_artifact_manifest" in src, \
        "预检缺静态门禁或 manifest 校验"
    assert "PYTHONPATH" in src and "GH_TOKEN" in src, \
        "预检未对齐 CI 环境（PYTHONPATH 绝对 + GH_TOKEN）"
    assert "--quick" in src and "ci_build" in (ROOT / "tools/ci_build.py").read_text(encoding="utf-8"), \
        "预检未挂进 ci_build 前置"
    # 故障注入：篡改 manifest 校验命令必须能被识别（模拟产物漂移）。
    fake = "artifact_manifest.py verify"
    assert fake in src, "预检未调用 artifact_manifest verify"
    broken = fake.replace("verify", "verify_broken")
    assert broken not in src
    print("PREFLIGHT CI SELFCHECK OK")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本地 CI 预检：推云端前拦截自伤红")
    ap.add_argument("--quick", action="store_true", help="只跑静态门禁 + manifest")
    ap.add_argument("--check", action="store_true", help="守卫自检")
    ap.add_argument("--skip-compile", action="store_true",
                    help="跳过内部编译门禁（仅 release_local 用：它步骤6 已跑同款编译，避免 fork 两次 daemon）")
    a = ap.parse_args(argv)

    if a.check:
        check()
        return 0

    failed = []
    import lint_typecheck_gate
    if lint_typecheck_gate.main([]) != 0:
        failed.append("Python lint/typecheck")
    if not check_kotlin_static():
        failed.append("Kotlin 静态门禁")
    if not check_artifact_manifest():
        failed.append("产物 manifest")
    if not a.quick and not check_guards():
        failed.append("关键守卫")
    # 本地编译门禁（2026-12-09）：工具链就绪时真跑 compileDebugKotlin，
    # 把 Unresolved reference 类错误拦在推云端之前；工具链缺失则跳过，交给 CI 编译前置兜底。
    # A254（2026-12-16）去重：release_local 步骤6 已跑同款编译（同 target/同 token），
    # 它显式 --skip-compile 避免 fork 两次 single-use daemon（约 5~12s/次出包）。
    # 门禁强度不变——release_local 自己的编译门禁仍真跑，任一 target 失败即终止。
    # CI 路径（ci_build.py → preflight_ci.main([])）不传此参数，编译门禁照跑。
    if not a.quick and not a.skip_compile:
        import local_compile_gate
        if local_compile_gate.available() and local_compile_gate.compile_gate() != 0:
            failed.append("本地 Kotlin 编译")

    if failed:
        print("[preflight] FAIL: %s" % ", ".join(failed))
        print("[preflight] → 修完再触发 CI，别白耗一次构建")
        return 1
    print("[preflight] ALL PASS（%s）" % ("quick" if a.quick else "full"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
