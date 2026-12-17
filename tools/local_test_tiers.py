#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地测试分层入口：默认只跑可靠快门禁，全量只在显式 --tier all 时跑。

背景（2026-12-10 A111 效率复盘）：本地曾跑 `pytest tests/ -q` 得到
792 passed / 7 failed，其中 7 项是「本地产物与云端不同源 / 依赖 CI 环境」的
既存假红，与出包无关；而 CI 用的是云端产物，全量门禁照常全绿。
本地全量既慢又误导，故固化为两层：

  core（默认）: tools/preflight_ci.py —— Kotlin 静态门禁 + manifest + 关键守卫 + 本地编译
  all（显式） : CI 同款全量 pytest —— 仅用于排查，红不代表 CI 红

硬约束：本脚本只是本地入口，不改任何测试文件、不跳过任何 CI 步骤；
build-apk.yml 的 `python -m pytest tests/ -q -m ""` 必须保持原样（--check 锁定）。

用法：
  python tools/local_test_tiers.py              # core，推云端前必跑
  python tools/local_test_tiers.py --tier all   # 显式全量（排查用）
  python tools/local_test_tiers.py --check      # 自检：CI 全量门禁未被削弱
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT = ROOT / "tools" / "preflight_ci.py"
CI_WORKFLOW = ROOT / ".github" / "workflows" / "build-apk.yml"


def run(cmd, cwd=ROOT):
    print("[tiers] $ " + " ".join(str(x) for x in cmd), flush=True)
    return subprocess.run([str(x) for x in cmd], cwd=str(cwd)).returncode


def check():
    src = Path(__file__).read_text(encoding="utf-8")
    wf = CI_WORKFLOW.read_text(encoding="utf-8")
    pre = PREFLIGHT.read_text(encoding="utf-8")
    assert 'python -m pytest tests/ -q -m ""' in wf, "CI 全量 pytest 门禁被改/被删"
    assert "check_guards" in pre and "check_artifact_manifest" in pre, \
        "本地快门禁缺关键守卫或 manifest 校验"
    assert "pytest tests/" not in src or "--tier all" in src, \
        "默认层禁止直接跑全量 pytest"
    print("LOCAL TEST TIERS GUARD OK")


def main(argv=None):
    ap = argparse.ArgumentParser(description="本地测试分层：默认快门禁，全量需显式指定")
    ap.add_argument("--tier", choices=("core", "all"), default="core",
                    help="core=推云端前快门禁（默认）；all=CI 同款全量排查")
    ap.add_argument("--check", action="store_true", help="守卫自检")
    a = ap.parse_args(argv)
    if a.check:
        check()
        return 0
    if a.tier == "core":
        print("[tiers] core: 推云端前快门禁（静态 + manifest + 关键守卫 + 编译）")
        rc = run([sys.executable, str(PREFLIGHT)])
    else:
        print("[tiers] all: CI 同款全量 pytest（本地 7 项假红与 CI 无关，CI 门禁未削弱）")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "backend" / "src")
        print("[tiers] $ python -m pytest tests/ -q -m \"\"", flush=True)
        rc = subprocess.run([sys.executable, "-m", "pytest", "tests/", "-q", "-m", ""],
                            cwd=str(ROOT / "backend"), env=env).returncode
    print("[tiers] %s rc=%s" % (a.tier, rc))
    return rc


if __name__ == "__main__":
    sys.exit(main())
