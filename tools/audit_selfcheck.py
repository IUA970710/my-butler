#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""A48 审计结论自验 + A49 守卫删除注释模板（2026-11-29 用户拍板固化）。

背景：A46 外部审计报告只点名 v19 的"内置版与云端 etf.html 逐字节一致"有害断言，
我自查才发现 v20 也有一条同款。教训：审计清单不能当完整事实，删除前必须自己按
同一模式把全仓库扫一遍，逐条判读命中，才能动手。

用法：
    python tools/audit_selfcheck.py --pattern '逐字节一致'
    python tools/audit_selfcheck.py --pattern 'pytest\.mark\.p2' --glob '*.py'
    python tools/audit_selfcheck.py --template      # 打印 A49 守卫删除注释模板

纯标准库，只读，不改任何文件。命中输出格式 file:line: 文本，末尾给总数，
便于把"自验命令 + 命中数"直接抄进删除注释。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

# A49 唯一定义源：守卫测试与本文都读这个常量，禁止另写一份模板字符串。
GUARD_REMOVAL_TEMPLATE = """# [GUARD-REMOVED YYYY-MM-DD Axx]
# 删了什么：<原守卫名 / 断言 / 文件，写具体>
# 为什么：<根因一句话——它为何有害 / 僵尸 / 冗余>
# 谁覆盖：<现有守卫或工具，写具体文件:函数或命令>
# 自验：<python tools/audit_selfcheck.py --pattern '<正则>' → N 命中，逐条判读>"""

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv"}
SKIP_SUFFIX = {".pyc", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".apk", ".p12", ".zip"}


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def iter_files(root: Path, patterns: list[str]):
    """遍历仓库下所有文本候选文件；--glob 命中文件名或相对路径结尾即可。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if Path(name).suffix.lower() in SKIP_SUFFIX:
                continue
            rel = str((Path(dirpath) / name).relative_to(root)).replace("\\", "/")
            if patterns and not any(
                fnmatch_path(rel, p) or fnmatch_path(name, p) for p in patterns
            ):
                continue
            yield Path(dirpath) / name, rel


def fnmatch_path(path: str, pattern: str) -> bool:
    """只支持 * 与 ? 的最小实现，避免引入平台相关行为。"""
    rx = re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")
    return re.fullmatch(rx, path) is not None


def scan(pattern: str, root: Path, patterns: list[str]) -> tuple[int, int, list[str]]:
    rx = re.compile(pattern)
    hits: list[str] = []
    files = 0
    for path, rel in iter_files(root, patterns):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except (OSError, UnicodeError):
            continue
        matched = False
        for lineno, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                matched = True
                hits.append(f"{rel}:{lineno}: {line.strip()[:200]}")
        if matched:
            files += 1
    return len(hits), files, hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="审计结论自验：按正则全仓库扫描，逐条判读后再删")
    ap.add_argument("--pattern", help="自检正则（审计点名的同类模式）")
    ap.add_argument("--path", help="扫描根目录，默认仓库根")
    ap.add_argument("--glob", action="append", default=[], help="只扫匹配的文件名/相对路径，可重复")
    ap.add_argument("--template", action="store_true", help="打印 A49 守卫删除注释模板")
    args = ap.parse_args(argv)

    if args.template:
        print(GUARD_REMOVAL_TEMPLATE)
        return 0
    if not args.pattern:
        ap.error("必须给 --pattern（或用 --template 打印模板）")

    root = Path(args.path).resolve() if args.path else project_root()
    if not root.is_dir():
        ap.error(f"目录不存在：{root}")
    total, files, hits = scan(args.pattern, root, args.glob)
    for line in hits:
        print(line)
    print(f"命中 {total} 处 / {files} 个文件（pattern={args.pattern!r}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
