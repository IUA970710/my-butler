#!/usr/bin/env python3
"""覆盖安装/真机验证后恢复并核验自动记账无障碍服务（A195）。

根因：HyperOS/AOSP 在覆盖安装后冷启或 force-stop 时会把组件从
Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES 移除，且全局开关归零。
本脚本只做本机 adb 恢复与核验，不上传、不模拟点击、不监听通知栏。

用法：
    python tools/ensure_a11y.py              # 恢复并核验
    python tools/ensure_a11y.py --check-only # 只检查，不写系统设置
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import time
import sys
from pathlib import Path

COMPONENT = "com.example.butler/.autobook.AutoBookService"
KEY_SERVICES = "enabled_accessibility_services"
KEY_ENABLED = "accessibility_enabled"


def restore_commands() -> list[str]:
    """返回恢复与核验所用的 adb shell 命令（纯函数，便于守卫断言）。"""
    return [
        f"settings put secure {KEY_SERVICES} {COMPONENT}",
        f"settings put secure {KEY_ENABLED} 1",
        "dumpsys accessibility",
    ]


def bound_contains_service(dumpsys_text: str) -> bool:
    """只认 Bound services 块中的真实服务绑定，不认 Enabled services 或设置页 UI。"""
    for line in dumpsys_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("Bound services:"):
            return "Service[" in stripped
    return False


def needs_restore(enabled_raw: str, enabled_flag: str, bound_ok: bool) -> bool:
    """组件列表、全局开关、真实绑定三者任一不满足即需要恢复。"""
    comps = [c.strip() for c in (enabled_raw or "").split(":")]
    return COMPONENT not in comps or str(enabled_flag).strip() != "1" or not bound_ok


def find_adb(explicit: str | None = None) -> str | None:
    if explicit:
        return explicit if Path(explicit).exists() else None
    found = shutil.which("adb")
    if found:
        return found
    for env in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        base = os.environ.get(env)
        if base:
            candidate = Path(base) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
            if candidate.exists():
                return str(candidate)
    exe = "adb.exe" if os.name == "nt" else "adb"
    for candidate in (
        Path.home() / ".workbuddy/toolchain/android/sdk/platform-tools" / exe,
        Path.home() / "AppData/Local/Android/Sdk/platform-tools" / exe,
    ):
        if candidate.exists():
            return str(candidate)
    return None


def adb_call(base: list[str], args: list[str], timeout: int = 30) -> str:
    proc = subprocess.run(base + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return proc.stdout.decode("utf-8", "replace").strip()


def read_state(base: list[str]) -> tuple[str, str, str]:
    enabled_raw = adb_call(base, ["shell", "settings", "get", "secure", KEY_SERVICES])
    enabled_flag = adb_call(base, ["shell", "settings", "get", "secure", KEY_ENABLED])
    dumpsys = adb_call(base, ["shell", "dumpsys", "accessibility"], timeout=45)
    return enabled_raw, enabled_flag, dumpsys


def restore(adb: str, serial: str | None = None, check_only: bool = False) -> bool:
    """幂等恢复并核验；返回是否已处于可用状态。供冒烟脚本及本脚本共用。"""
    base = [adb] + (["-s", serial] if serial else [])
    enabled_raw, enabled_flag, dumpsys = read_state(base)
    bound = bound_contains_service(dumpsys)
    if not needs_restore(enabled_raw, enabled_flag, bound):
        print("[ensure-a11y] 无障碍服务已绑定：%s / %s / Bound" % (enabled_raw, enabled_flag))
        return True
    if check_only:
        print("[ensure-a11y] 未绑定：%s / %s / Bound=%s" % (enabled_raw, enabled_flag, bound))
        return False
    for cmd in restore_commands()[:2]:
        adb_call(base, ["shell", cmd])
    # 覆盖安装 force-stop 后 Bound services 会延迟就绪，短暂轮询避免一次读即误判失败。
    bound = False
    for _ in range(5):
        enabled_raw, enabled_flag, dumpsys = read_state(base)
        bound = bound_contains_service(dumpsys)
        if not needs_restore(enabled_raw, enabled_flag, bound):
            break
        time.sleep(0.6)
    ok = not needs_restore(enabled_raw, enabled_flag, bound)
    print("[ensure-a11y] %s：%s / %s / Bound=%s" % ("已恢复" if ok else "恢复失败", enabled_raw, enabled_flag, bound))
    return ok


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="恢复并核验自动记账无障碍服务")
    p.add_argument("--adb", help="adb 路径（默认自动查找）")
    p.add_argument("--serial", help="设备序列号")
    p.add_argument("--check-only", action="store_true", help="只检查，不写系统设置")
    a = p.parse_args(argv)
    adb = find_adb(a.adb)
    if not adb:
        print("[ensure-a11y] 未找到 adb", file=sys.stderr)
        return 2
    try:
        return 0 if restore(adb, a.serial, a.check_only) else 1
    except Exception as exc:
        print("[ensure-a11y] 异常：%s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
