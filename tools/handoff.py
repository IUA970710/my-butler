#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""昊动 APP · 跨对话无缝对齐工具。

write: 采集本地 git / 工作区真实状态，覆盖写入台账第 0 节的「云端同步状态」权威行。
read : 读取权威行，输出精简对齐报告，并校验当前实际状态是否与记录一致。

设计原则：状态只进文件，不进对话；任何对话以文件为准，不自行推断。
"""
import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "docs" / "昊动APP路线图与进度台账.md"
CONSTRAINTS = ROOT / "docs" / "需求硬约束清单.md"
PREFIX = "| **云端同步状态（唯一权威·新对话勿自行 git 推断）** |"


def _git(*args, timeout=12):
    try:
        r = subprocess.run(
            ["git", "-C", str(ROOT), *args],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def collect():
    head = _git("rev-parse", "HEAD")[:8]
    remote = _git("rev-parse", "origin/master")[:8]
    ab = _git("rev-list", "--left-right", "--count", "origin/master...HEAD")
    parts = ab.split()
    ahead, behind = (parts[1], parts[0]) if len(parts) == 2 else ("?", "?")
    files = [line for line in _git("status", "--porcelain").splitlines() if line.strip()]
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    return {
        "ts": ts, "head": head, "remote": remote,
        "ahead": ahead, "behind": behind, "files": len(files),
    }


def render(s):
    return (
        f"截至 {s['ts']} 实测：本地 HEAD `{s['head']}` 领先 "
        f"`origin/master`（`{s['remote']}`）**{s['ahead']} 个提交未 push**；"
        f"工作区另有 **{s['files']} 个未提交/未跟踪文件**。"
        f"新对话报状态一律以本行为准，不得自行 git 查询后给出矛盾结论。"
    )


def cmd_write():
    s = collect()
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    hit = False
    for i, line in enumerate(lines):
        if line.startswith("| **云端同步状态"):
            lines[i] = f"{PREFIX} {render(s)} |"
            hit = True
            break
    if not hit:
        print("ERROR: 台账第 0 节找不到「云端同步状态」行", file=sys.stderr)
        return 1
    LEDGER.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[handoff write] {s['ts']}")
    print(f"  HEAD {s['head']} / origin {s['remote']} / 领先 {s['ahead']} / 未提交 {s['files']}")
    print("  已写入台账第 0 节权威行。")
    return 0


def _field(lines, name):
    for line in lines:
        if line.startswith(f"| **{name}**"):
            cells = line.split("|")
            return cells[2].strip() if len(cells) > 2 else ""
    return ""


def cmd_read():
    lines = LEDGER.read_text(encoding="utf-8").splitlines()
    rec = ""
    for line in lines:
        if line.startswith("| **云端同步状态"):
            cells = line.split("|")
            rec = cells[2].strip() if len(cells) > 2 else ""
            break
    s = collect()
    m = re.search(r"\*\*(\d+) 个提交未 push\*\*", rec)
    rec_ahead = m.group(1) if m else "?"
    m2 = re.search(r"\*\*(\d+) 个未提交/未跟踪文件\*\*", rec)
    rec_files = m2.group(1) if m2 else "?"

    print("=== 跨对话对齐报告 ===")
    print(f"阶段: {_field(lines, '当前阶段')}")
    print(f"步骤: {_field(lines, '阶段内步骤')}")
    print(f"权威记录: 领先 {rec_ahead} 提交 / 未提交 {rec_files} 文件")
    print(f"当前实测: 领先 {s['ahead']} 提交 / 未提交 {s['files']} 文件")
    ok = rec_ahead == s["ahead"] and rec_files == str(s["files"])
    print(f"对齐: {'OK 一致' if ok else 'WARN 状态已变化 -> 跑 handoff.py write 刷新'}")

    text = CONSTRAINTS.read_text(encoding="utf-8")
    a = len(re.findall(r"^\| A\d+ \|", text, re.M))
    b = len(re.findall(r"^\| B\d+ \|", text, re.M))
    print(f"硬约束: A1-A{a} / B1-B{b}")
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="昊动跨对话无缝对齐工具")
    ap.add_argument("mode", choices=["write", "read"])
    args = ap.parse_args()
    return cmd_write() if args.mode == "write" else cmd_read()


if __name__ == "__main__":
    sys.exit(main())
