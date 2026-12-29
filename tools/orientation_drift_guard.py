#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方向锁定漂移归因监测（只读 ADB 采样与本地追加日志，绝不写手机方向设置）。

背景：用户要求方向设置只由本人控制，并要求留意何种我方动作紧邻导致解锁。
用法（ADB 动作必须经 run 包裹；其他桌面动作在前后手动 record）：
  python tools/orientation_drift_guard.py record --serial DEV --phase before --action "打开X" --log LOG
  python tools/orientation_drift_guard.py run --serial DEV --action "打开X" --log LOG -- shell am start ...
  python tools/orientation_drift_guard.py run --serial DEV --action "点按钮" --log LOG -- shell input tap 1 2
run 在任何手机命令之前先只读采样并写日志；若相对用户锁定基线 0 / 0 / lock 0 已漂移，拒绝执行并 exit 2。
执行后再次只读采样；如漂移 exit 4 并打印紧邻的本次 action，保留原现场供用户决定，不恢复/不重试。
record 只读三值并写 JSONL；漂移 exit 2。日志只存本机私有路径，可追溯时间/动作/三值，不上传。
"""
from __future__ import annotations
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

LOCKED_BASELINE = {"accelerometer_rotation": "0", "user_rotation": "0", "wm_user_rotation": "lock 0"}
READ_ONLY_QUERIES = (
    ("accelerometer_rotation", ["settings", "get", "system", "accelerometer_rotation"]),
    ("user_rotation", ["settings", "get", "system", "user_rotation"]),
    ("wm_user_rotation", ["wm", "user-rotation"]),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def normalize_wm(value: str) -> str:
    return " ".join(value.replace("\r", " ").replace("\n", " ").split())


def read_state(adb: str, serial: str, timeout: float = 8.0) -> dict[str, str]:
    state: dict[str, str] = {}
    for key, query in READ_ONLY_QUERIES:
        proc = subprocess.run([adb, "-s", serial, "shell", *query], capture_output=True, text=True, timeout=timeout)
        raw = (proc.stdout or "").strip()
        if proc.returncode != 0 or not raw:
            raise RuntimeError(f"只读方向采样失败 {key} rc={proc.returncode}: {(proc.stderr or raw).strip()}")
        state[key] = normalize_wm(raw) if key == "wm_user_rotation" else raw
    return state


def drift_fields(state: dict[str, str], baseline: dict[str, str] | None = None) -> list[dict[str, str]]:
    base = baseline or LOCKED_BASELINE
    return [{"field": k, "expected": base[k], "actual": state.get(k, "")} for k in LOCKED_BASELINE if state.get(k) != base[k]]


def append_journal(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        fh.flush()


def sample_and_log(adb: str, serial: str, phase: str, action: str, log: Path, action_id: str,
                   extra: dict | None = None, baseline: dict[str, str] | None = None) -> tuple[dict, list[dict]]:
    state = read_state(adb, serial)
    drift = drift_fields(state, baseline)
    entry = {"time": now_iso(), "serial": serial, "action_id": action_id, "action": action, "phase": phase,
             "state": state, "drift": drift, "read_only": True}
    if extra:
        entry.update(extra)
    append_journal(log, entry)
    verdict = "DRIFT " + json.dumps(drift, ensure_ascii=False) if drift else "LOCKED"
    print(f"ORIENTATION {phase} {verdict} action={action!r}", flush=True)
    return state, drift


def run_guarded(adb: str, serial: str, action: str, log: Path, command: list[str], *,
                action_id: str | None = None, baseline: dict[str, str] | None = None,
                sampler=read_state, executor=subprocess.run) -> int:
    """先采样再执行原 ADB 命令一次，然后采样。sampler/executor仅用于隔离单测。"""
    aid = action_id or f"{now_iso()}-{Path(adb).name}"
    before = sampler(adb, serial)
    bdrift = drift_fields(before, baseline)
    append_journal(log, {"time": now_iso(), "serial": serial, "action_id": aid, "action": action, "phase": "before",
                         "state": before, "drift": bdrift, "read_only": True})
    if bdrift:
        print("ORIENTATION REFUSED before-action drift=" + json.dumps(bdrift, ensure_ascii=False), flush=True)
        return 2
    proc = executor([adb, "-s", serial, *command])
    rc = int(proc.returncode)
    after = sampler(adb, serial)
    adrift = drift_fields(after, baseline)
    append_journal(log, {"time": now_iso(), "serial": serial, "action_id": aid, "action": action, "phase": "after",
                         "state": after, "drift": adrift, "read_only": True, "command_rc": rc})
    if adrift:
        print("ORIENTATION DRIFT adjacent-action=" + action + " fields=" + json.dumps(adrift, ensure_ascii=False), flush=True)
        return 4
    print("ORIENTATION LOCKED before+after action=" + action, flush=True)
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["record", "run"])
    ap.add_argument("--adb", default="adb")
    ap.add_argument("--serial", required=True)
    ap.add_argument("--action", required=True)
    ap.add_argument("--log", type=Path, default=Path.home() / ".workbuddy" / "orientation_drift_journal.jsonl")
    ap.add_argument("--action-id", default="")
    ap.add_argument("--phase", choices=["before", "after"])
    ap.add_argument("command", nargs=argparse.REMAINDER, help="run: -- 后接要随 adb -s SERIAL 执行的参数")
    args = ap.parse_args(argv)
    try:
        if args.mode == "record":
            if not args.phase:
                ap.error("record 需要 --phase before|after")
            _state, drift = sample_and_log(args.adb, args.serial, args.phase, args.action, args.log,
                                           args.action_id or now_iso())
            return 2 if drift else 0
        cmd = list(args.command)
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            ap.error("run 需要 -- 后接 adb 命令参数，例如 -- shell input tap 100 200")
        return run_guarded(args.adb, args.serial, args.action, args.log, cmd, action_id=args.action_id or None)
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
        print("ORIENTATION ERROR " + str(exc), file=sys.stderr, flush=True)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
