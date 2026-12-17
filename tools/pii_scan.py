#!/usr/bin/env python3
"""PII 泄露扫描器（A260）。

从本地黑名单文件（_review/pii_blocklist.txt，含脱敏前的真实值，绝不入库/推云）
读取敏感值，扫描指定文本，命中即判定为「真实个人信息正在外流」，返回非零。

用法：
    python tools/pii_scan.py --file <文件> [<文件>...]
    python tools/pii_scan.py --stdin          # 从 stdin 读（git hook 用）
    python tools/pii_scan.py --self-test      # 自检：确认扫描器能识别测试串

设计铁律：
    1. 本文件与黑名单分离——脚本本身不含任何真实值，可安全入库/推云；
    2. 黑名单只在本地 _review/ 下（.gitignore 排除），永不推云；
    3. 纯数字项自动加边界，避免误伤（如脱敏后假值里的子串）；
    4. 黑名单不存在时直接放行并返回 0（云端/他人 clone 环境无黑名单）。
"""

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLACKLIST = os.path.join(ROOT, "_review", "pii_blocklist.txt")
# 自检用的假串（绝不代表真实信息，仅验证扫描逻辑可用）
SELFTEST_VALUE = "PII_SCAN_SELFTEST_9F3A7C"
SELFTEST_LINE = "pii scan self-test token " + SELFTEST_VALUE + " end"


def _load_values(path):
    if not os.path.isfile(path):
        return None
    vals = []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            vals.append(s)
    return vals


def _compile(value):
    """纯数字/金额项加边界，避免把脱敏后假值的子串误判为泄露。"""
    esc = re.escape(value)
    if re.fullmatch(r"[0-9.,\-]+", value):
        return re.compile(r"(?<![0-9.,\-])" + esc + r"(?![0-9.,\-])")
    return re.compile(esc)


def scan_lines(lines, values, source="<stdin>"):
    hits = []
    pats = [(v, _compile(v)) for v in values]
    for lineno, line in enumerate(lines, 1):
        for value, pat in pats:
            if pat.search(line):
                hits.append((source, lineno, value, line.strip()[:160]))
    return hits


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", nargs="*", default=[])
    ap.add_argument("--stdin", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)

    if a.self_test:
        vals = [SELFTEST_VALUE]
        hits = scan_lines([SELFTEST_LINE], vals, "selftest")
        print("SELFTEST_OK" if hits else "SELFTEST_FAILED")
        return 0 if hits else 1

    values = _load_values(BLACKLIST)
    if values is None:
        # 无黑名单（云端/CI/他人 clone）：交给上层守卫，此处放行
        print("PII_SCAN: no local blocklist, skip")
        return 0

    hits = []
    if a.stdin:
        hits += scan_lines(sys.stdin.read().splitlines(), values)
    for path in a.file:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                hits += scan_lines(f.read().splitlines(), values, path)
        except Exception:
            continue

    if hits:
        print("PII_SCAN: BLOCKED — 检出 %d 处脱敏前真实信息：" % len(hits))
        for src, ln, value, line in hits[:20]:
            print("  %s:%d  命中[%s]  %s" % (src, ln, value[:6] + "…", line))
        print("  这些值只允许留在本地真实数据/本机，禁止进入公开仓库。")
        return 1
    print("PII_SCAN: CLEAN（扫描 %d 项黑名单，零命中）" % len(values))
    return 0


if __name__ == "__main__":
    sys.exit(main())
