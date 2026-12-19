#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""凭证形状扫描（A273）：本地 pre-commit 闸，纯标准库、零外部依赖。

与两道现有门禁的分工：
  - tools/pii_enforce.py（真值黑名单）：本人真实邮箱/坐标/财务 → 本机 _review/ 私有
  - 本脚本（凭证形状）：AWS key / GitHub PAT / 私钥头 / 高熵 token → 任何人都不该入库
  - CI gitleaks（gitleaks-action）：全树权威扫描，新 clone 也受保护

本脚本故意只做「形状」不做熵阈值全扫（避免误报普通 hash），覆盖 gitleaks 最核心的
高置信规则；CI 的 gitleaks 是完整版。两道闸同时存在时任何一道命中都拒绝提交。

用法：
    python tools/secret_shape_scan.py            # 扫暂存区（pre-commit）
    python tools/secret_shape_scan.py --all      # 扫全树
    python tools/secret_shape_scan.py --self-test  # 自检：确认能识别测试串
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 高置信凭证形状。每条标注规则名，命中时输出规则名+文件+行号（不回显命中值）。
PATTERNS = [
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-pat-classic", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,255}\b")),
    ("github-pat-fine", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,255}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private-key-header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
]

# 允许出现的假值标识（测试夹具/文档示例），与 .gitleaks.toml 的 allowlist 同口径。
FAKE_MARK = re.compile(r"(FAKE|EXAMPLE|TEST|SAMPLE|PLACEHOLDER|YOUR_[A-Z_]+)", re.I)

# 不扫描的目录（构建产物 / 本机私有区 / 报告数据）
# 注意：build/ 与 release_local_v*.log 含 -P 传入的真实 token，但已被 .gitignore 排除、
# 从不入库；扫它们只会误报，且与 .gitleaks.toml allowlist 同口径。
SKIP_DIRS = {".git", "_review", ".workbuddy", "__pycache__", "node_modules", ".pytest_cache",
             "build", "gradle", ".gradle", ".pytest_cache"}
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".apk", ".jar", ".pdf", ".woff", ".woff2", ".ttf", ".otf"}
SKIP_NAME_RE = re.compile(r"^(release_local_v[0-9]+.*\.log|.*\.log)$", re.I)


def _gitignored(rel: str) -> bool:
    """已入库的才扫；被 gitignore 的本地日志/构建产物跳过（与 gitleaks 默认行为一致）。"""
    try:
        r = subprocess.run(["git", "check-ignore", "-q", rel], cwd=ROOT,
                           capture_output=True)
        return r.returncode == 0
    except Exception:
        return False


def scan_bytes(raw: bytes, source: str) -> list[str]:
    """返回命中列表（不含命中值本体），供 hook 阻断。"""
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:  # pragma: no cover
        return []
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if FAKE_MARK.search(line):
            continue
        for name, pat in PATTERNS:
            if pat.search(line):
                hits.append(f"{source}:{lineno} [{name}]")
                break  # 一行只报一次，避免刷屏
    return hits


def staged_files() -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"],
        text=True, capture_output=True, cwd=ROOT,
    ).stdout
    return [f for f in out.splitlines() if f.strip()]


def all_files() -> list[str]:
    found = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            p = os.path.join(base, f)
            rel = os.path.relpath(p, ROOT).replace("\\", "/")
            if os.path.splitext(f)[1].lower() in SKIP_EXT:
                continue
            if SKIP_NAME_RE.match(f) or _gitignored(rel):
                continue
            found.append(rel)
    return found


def collect(files: list[str]) -> tuple[list[str], int]:
    hits, scanned = [], 0
    for rel in files:
        p = os.path.join(ROOT, rel)
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "rb") as fh:
                raw = fh.read()
        except OSError:
            continue
        scanned += 1
        hits.extend(scan_bytes(raw, rel))
    return hits, scanned


def self_test() -> int:
    fake = "ghp_" + "A" * 36
    hits = scan_bytes(fake.encode(), "selftest")
    # 不写死 fake 标识在行内（会被 FAKE_MARK 放行），用测试串自检
    probe = scan_bytes(("aws=" + "AKIA" + "B" * 16).encode(), "selftest")
    ok = bool(probe) and "aws-access-key" in probe[0]
    print("SELFTEST_OK" if ok else "SELFTEST_FAIL: 形状规则未生效")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="扫全树（默认扫暂存区）")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    files = all_files() if a.all else staged_files()
    hits, scanned = collect(files)
    if hits:
        print("[SECRET-GUARD] 已阻止：检测到凭证形状（%d 处）" % len(hits))
        for h in hits[:8]:
            print("  " + h)
        print("  真凭证先轮换再改历史；测试夹具请带 FAKE/EXAMPLE/TEST 标识。")
        return 1
    print("[SECRET-GUARD] 通过：%d 文件零命中" % scanned)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
