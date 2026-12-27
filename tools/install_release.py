#!/usr/bin/env python3
"""统一安装入口：adb install -r 后自动恢复并核验无障碍（A200）与后台交付权限（A352）。

HyperOS/AOSP 在覆盖安装时会 force-stop 并从 ENABLED_ACCESSIBILITY_SERVICES 移除组件，
因此任何 adb 装机都必须走本脚本收尾，不能只跑 adb install -r。
HyperOS 覆盖安装还会撤销 MIUIOP(10008) 自启动，Greeze 夜间冻结整个进程；这里一并恢复并按真值读回。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ensure_a11y
import ensure_delivery


def install_and_ensure_commands(apk: str) -> list[str]:
    """返回安装与恢复的动作清单（纯函数，供守卫断言）。"""
    return ["install", "-r", apk, "ensure_a11y.restore()", "ensure_delivery.restore()"]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="安装 APK 并自动恢复核验无障碍服务")
    p.add_argument("apk", help="APK 路径")
    p.add_argument("--adb", help="adb 路径（默认自动查找）")
    p.add_argument("--serial", help="设备序列号")
    p.add_argument("--adb-port", type=int, default=int(os.environ.get("ANDROID_ADB_SERVER_PORT") or 0) or None,
                   help="ADB 服务端口（默认读 ANDROID_ADB_SERVER_PORT）")
    a = p.parse_args(argv)
    if a.adb_port:
        os.environ["ANDROID_ADB_SERVER_PORT"] = str(a.adb_port)
    apk = Path(a.apk)
    if not apk.exists():
        print("[install-release] APK 不存在：%s" % apk, file=sys.stderr)
        return 2
    adb = ensure_a11y.find_adb(a.adb)
    if not adb:
        print("[install-release] 未找到 adb", file=sys.stderr)
        return 2
    base = [adb] + (["-s", a.serial] if a.serial else [])
    print("[install-release] 安装：%s" % apk.name, flush=True)
    proc = subprocess.run(base + ["install", "-r", str(apk)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    out = (proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")).strip()
    if proc.returncode != 0:
        print("[install-release] 安装失败：%s" % out, file=sys.stderr)
        return 1
    print("[install-release] 恢复并核验无障碍", flush=True)
    a11y_ok = ensure_a11y.restore(adb, a.serial)
    print("[install-release] 恢复并核验后台通知交付权限", flush=True)
    delivery_ok = ensure_delivery.restore(adb, a.serial, adb_port=a.adb_port)
    return 0 if (a11y_ok and delivery_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
