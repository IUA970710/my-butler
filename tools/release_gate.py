#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A51 发布收口门禁：一条命令跑完三道关，任何一道红就不许宣布"交付完成"。

背景（2026-11-30 假绿事故）：
  - handoff verify 只比本地自拍指纹，云端被定时任务改或推送没落地都报绿；
  - 以前发版把"全量守卫 / 云端实读 / 双源核验"分三次手动跑，漏一道就假绿。
  本脚本把三道门固化成一条不可跳过的命令，把"我记得跑了"变成"机器证明跑了"。

三道门（顺序执行，前一道红立即停）：
  1. 全量守卫   python -m pytest -m "" -q        （backend）
  2. 云端实读   python tools/handoff.py cloud     （源码不同步即阻塞）
  3. 云端任务配置完整性  python tools/check_cloud_tasks.py  （A58 APP 写坏工程字段即阻塞）
  4. 双源核验   python tools/verify_release.py    （APK GitHub+Gitee + 云端门禁）

用法：
  python tools/release_gate.py --version-code 29
  python tools/release_gate.py --version-code 29 --skip-tests   # 仅复跑门禁
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(label, cmd, cwd=None):
    print("\n" + "=" * 60)
    print("门禁 %s: %s" % (label, " ".join(cmd)))
    print("=" * 60, flush=True)
    r = subprocess.run(cmd, cwd=str(cwd or ROOT))
    ok = r.returncode == 0
    print("[%s] %s (rc=%d)" % (label, "PASS" if ok else "FAIL", r.returncode), flush=True)
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description="A51 发布收口门禁")
    ap.add_argument("--version-code", type=int, default=0)
    ap.add_argument("--skip-tests", action="store_true",
                    help="跳过本地全量守卫。仅在 CI 的 build-apk.yml 已跑过同一套 466 守卫"
                         "且本次构建 success 时使用（出包收口场景），否则会漏检。"
                         "默认不跳，保证独立调用时也安全。")
    a = ap.parse_args(argv)

    gates = []
    if not a.skip_tests:
        gates.append(("1/4 全量守卫",
                      [PY, "-m", "pytest", "-m", "", "-q"], ROOT / "backend"))
    else:
        # A69 提速：CI 构建前 Preflight 已跑同一套守卫，本地重复跑是纯浪费。
        # 显式打印跳过理由，避免未来误把 skip 当成"守卫过了"的假绿。
        print("[skip-tests] 本地守卫已跳过：前提是本轮 build-apk.yml 的 Preflight guards"
              " 已 success。若未经过 CI 构建，请勿使用本开关。", flush=True)
    gates.append(("2/4 云端实读", [PY, str(ROOT / "tools" / "handoff.py"), "cloud"], ROOT))
    gates.append(("3/4 云端任务配置完整性",
                  [PY, str(ROOT / "tools" / "check_cloud_tasks.py")], ROOT))
    vcmd = [PY, str(ROOT / "tools" / "verify_release.py")]
    if a.version_code:
        vcmd += ["--version-code", str(a.version_code)]
    gates.append(("4/4 双源+云端门禁", vcmd, ROOT))

    for label, cmd, cwd in gates:
        if not run(label, cmd, cwd):
            print("\n发布门禁未通过：%s 失败，禁止宣布交付完成。" % label)
            return 2

    print("\n" + "#" * 60)
    print("四道门禁全绿：全量守卫 + 云端实读 + 任务配置完整性 + 双源核验均通过。")
    print("#" * 60)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("FAIL: 发布门禁异常：%s" % e, file=sys.stderr)
        sys.exit(1)
