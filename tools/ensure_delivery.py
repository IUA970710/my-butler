#!/usr/bin/env python3
"""覆盖安装后恢复并核验云端通知交付所需的后台权限（A352）。

2026-12-27 三订阅再次同时延迟的根因不在云端、也不是 AlarmManager 没有排程：
HyperOS 的私有 AppOps `MIUIOP(10008)`（自启动）为 ignore，v251/v252 覆盖安装后
Greeze 在夜间把整个 UID 标成 iso=true / 内核 cgroup.freeze=1。AOSP deviceidle
白名单、POST_NOTIFICATION、SCHEDULE_EXACT_ALARM 都仍是 allow；只查这些会假绿。
系统更新可以重置 OEM 私有授权，因此在同一安装出口重新授权并读回验证。

用法：
    python tools/ensure_delivery.py              # 恢复并核验
    python tools/ensure_delivery.py --check-only # 只检查，不写系统设置
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ensure_a11y  # noqa: E402

PKG = "com.example.butler"
# 小米/红米私有操作码，来源：HyperOS 真机 `cmd appops get` 与公开 XiaomiUtilities 常量。
MIUI_AUTO_START_OP = "10008"
# 依赖的后台交付标准权限；普通 allow 模式，不允许 foreground/ignore。
REQUIRED_PLAIN = ("RUN_ANY_IN_BACKGROUND", "WAKE_LOCK")


def parse_appops(text: str) -> dict[str, str]:
    """归一化 `cmd appops get`，返回有效模式（allow; time=... 取 allow）。

    真机输出分两段：开头 `Uid mode: ...` 是 UID 级覆盖，其后为包级。A352 故障注入
    实测只改包级 allow 而 UID 级仍 ignore 时会假绿，因此 UID 级必须覆盖包级。
    """
    package: dict[str, str] = {}
    uid: dict[str, str] = {}
    in_uid = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if line.startswith("Uid mode:"):
            in_uid = True
            line = line[len("Uid mode:"):].strip()
        m = re.match(r"MIUIOP\((\d+)\)\s*:\s*([a-z_]+)", line)
        if m:
            key = "MIUIOP(%s)" % m.group(1)
        else:
            m = re.match(r"([A-Z][A-Z0-9_]+)\s*:\s*([a-z_]+)", line)
            if not m:
                continue
            key = m.group(1)
        if in_uid and key in uid:
            # UID 段没有结束标记；首个重复 op 标志包级段开始（此前独有的 uid 项值不变）。
            in_uid = False
        (uid if in_uid else package)[key] = m.group(2)
    return {**package, **uid}


def missing_authorizations(text: str, is_miui: bool) -> list[str]:
    """返回未放行的交付权限。非 MIUI 不要求私有 op；MIUI 缺自启动即判失败。"""
    modes = parse_appops(text)
    need = list(REQUIRED_PLAIN)
    if is_miui:
        need.insert(0, "MIUIOP(%s)" % MIUI_AUTO_START_OP)
    return [op for op in need if modes.get(op) != "allow"]


def idle_whitelisted(text: str, pkg: str = PKG) -> bool:
    """只认 deviceidle whitelist 的真实包行（user,pkg,uid）。"""
    for raw in (text or "").splitlines():
        parts = [p.strip() for p in raw.strip().split(",")]
        if len(parts) == 3 and parts[1] == pkg and parts[2].isdigit():
            return True
    return False


def restore_commands(is_miui: bool = True) -> list[str]:
    """返回可重复执行的恢复动作（纯函数，供守卫与故障注入断言）。

    每个权限同时写包级与 `--uid` 级：只修包级时，残留的 UID 级 ignore 仍会冻结应用。
    """
    ops = list(REQUIRED_PLAIN)
    if is_miui:
        ops.insert(0, MIUI_AUTO_START_OP)
    cmds: list[str] = []
    for op in ops:
        cmds.append("cmd appops set %s %s allow" % (PKG, op))
        cmds.append("cmd appops set --uid %s %s allow" % (PKG, op))
    cmds += ["cmd deviceidle whitelist +%s" % PKG, "cmd appops get %s" % PKG,
             "cmd deviceidle whitelist"]
    return cmds


def _read_state(base: list[str]) -> tuple[bool, str, str]:
    miui = ensure_a11y.adb_call(base, ["shell", "getprop", "ro.miui.ui.version.name"])
    ops = ensure_a11y.adb_call(base, ["shell", "cmd", "appops", "get", PKG])
    idle = ensure_a11y.adb_call(base, ["shell", "cmd", "deviceidle", "whitelist"])
    return bool(miui.strip()), ops, idle


def restore(adb: str, serial: str | None = None, check_only: bool = False,
            adb_port: int | None = None) -> bool:
    """幂等恢复并读回核验；返回当前是否已具备后台交付权限。

    adb_port 对应 ApkStart/衡序回归专用服务端口（如 5044）；不传则使用 adb 默认。
    """
    base = [adb] + (["-P", str(adb_port)] if adb_port else []) + (["-s", serial] if serial else [])
    is_miui, ops, idle = _read_state(base)
    missing = missing_authorizations(ops, is_miui)
    whitelisted = idle_whitelisted(idle)
    if not missing and whitelisted:
        print("[ensure-delivery] 后台交付权限已就绪：miui=%s / ops=%s / deviceidle=allow" %
              (is_miui, "allow"))
        return True
    if check_only:
        print("[ensure-delivery] 未就绪：missing=%s / deviceidle=%s" % (missing, whitelisted))
        return False
    for cmd in restore_commands(is_miui):
        if cmd in ("cmd appops get %s" % PKG, "cmd deviceidle whitelist"):
            continue
        ensure_a11y.adb_call(base, ["shell"] + cmd.split())
    for _ in range(4):
        is_miui, ops, idle = _read_state(base)
        missing = missing_authorizations(ops, is_miui)
        whitelisted = idle_whitelisted(idle)
        if not missing and whitelisted:
            break
        time.sleep(0.4)
    ok = not missing and whitelisted
    print("[ensure-delivery] %s：miui=%s / missing=%s / deviceidle=%s" %
          ("已恢复" if ok else "恢复失败", is_miui, missing, whitelisted))
    if ok and is_miui:
        print("[ensure-delivery] HyperOS 自启动已放行；装机后仍须在电池供电灭屏状态核验 cgroup.freeze=0")
    return ok


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="恢复并核验衡序后台通知交付权限")
    p.add_argument("--adb", help="adb 路径（默认自动查找）")
    p.add_argument("--serial", help="设备序列号")
    p.add_argument("--adb-port", type=int, default=int(os.environ.get("ANDROID_ADB_SERVER_PORT") or 0) or None,
                   help="ADB 服务端口（默认读 ANDROID_ADB_SERVER_PORT；真机回归常为 5044）")
    p.add_argument("--check-only", action="store_true", help="只检查，不写系统设置")
    a = p.parse_args(argv)
    adb = ensure_a11y.find_adb(a.adb)
    if not adb:
        print("[ensure-delivery] 未找到 adb", file=sys.stderr)
        return 2
    try:
        return 0 if restore(adb, a.serial, a.check_only, adb_port=a.adb_port) else 1
    except Exception as exc:
        print("[ensure-delivery] 异常：%s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
