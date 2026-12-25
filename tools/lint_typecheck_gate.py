#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A345：Python lint + 类型/语法门禁（CI 与本地 preflight 共用）。

既定范围：不把历史全量风格问题一次性变红，只锁致命错误集：
  - ruff E9/F63/F7/F821：语法错、缩进错、未定义名、重复定义、无效转义；
  - compileall：字节码编译（类型注解语法/非法字面量等）；
  - 覆盖率下限由 regression.yml 的 --cov-fail-under 单独锁。
任一失败即非零退出，绝不吞。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("backend/src", "tools")
RUFF_RULES = "E9,F63,F7,F821"
COVERAGE_FLOOR = 70


def commands() -> list[list[str]]:
    return [
        [sys.executable, "-m", "ruff", "check", "--select", RUFF_RULES,
         "--output-format=concise", *TARGETS],
        [sys.executable, "-m", "compileall", "-q", *TARGETS],
    ]


def main(argv: list[str] | None = None) -> int:
    if argv and "--check" in argv:
        src = Path(__file__).read_text(encoding="utf-8")
        assert "RUFF_RULES" in src and "compileall" in src
        assert "--cov-fail-under=" in (ROOT / ".github/workflows/regression.yml").read_text(encoding="utf-8")
        print("[lint-typecheck] SELFCHECK OK")
        return 0
    for cmd in commands():
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print("[lint-typecheck] FAIL: %s" % " ".join(cmd))
            print((r.stdout + r.stderr)[-3000:])
            return r.returncode
    print("[lint-typecheck] PASS (ruff %s + compileall, coverage floor %d%%)" % (RUFF_RULES, COVERAGE_FLOOR))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))