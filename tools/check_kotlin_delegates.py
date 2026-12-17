#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A254：Kotlin `by` 委托 import 静态门禁（编译前 0.2s 拦截，避免白耗一次冷编译）。

背景（2026-12-16 v117 首轮出包失败 73.1s 复盘）：
  新增 ReportWebHost.kt 用了 `var x by remember { mutableStateOf(...) }`，
  但漏 import androidx.compose.runtime.getValue / setValue。这个错误直到
  preflight 的 compileDebugKotlin 全量编译（~70s 冷启动）才暴露，白白浪费
  一次出包。委托 import 是纯静态可判定，源码扫描 0.2s 即可拦截。

覆盖范围：app/app/src 下**全部** .kt（含 main / test），不只 ui/Screens*.kt。
  ReportWebHost.kt 在包根目录，旧 check_kotlin_split.py 的 glob 覆盖不到——
  这正是 v117 漏检的根因。A247 铁律：同类全查，不能只锁点名文件。

规则（Compose runtime 委托）：
  by remember / mutableStateOf / derivedStateOf / ...  →  需 getValue import
  var ... by <上述委托>                                →  另需 setValue import
  import androidx.compose.runtime.*                     →  两者同时满足
  by lazy（Kotlin 标准库）不约束，避免误报。

用法：
  python tools/check_kotlin_delegates.py               # 扫描全量 .kt
  python tools/check_kotlin_delegates.py <files...>    # 只扫指定文件
  python tools/check_kotlin_delegates.py --check       # 自检（含故障注入）
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "app" / "app" / "src"

# Compose runtime 返回的 State/MutableState 委托；by 这些函数必须在作用域内有
# getValue（val/var 都要），var 还要 setValue（否则编译报
# "TypeVariable(T) has no method getValue/setValue ... cannot serve as a delegate"）。
COMPOSE_DELEGATES = (
    "remember", "mutableStateOf", "derivedStateOf", "rememberSaveable",
    "rememberLazyListState", "rememberPagerState", "rememberScrollState",
    "collectAsState", "produceState", "rememberCoroutineScope",
    "rememberUpdatedState", "animateFloatAsState", "animateColorAsState",
)
_DELEGATE_RE = r"\bby\s+(?:" + "|".join(COMPOSE_DELEGATES) + r")\b"
_VAR_DELEGATE_RE = r"\bvar\s+\w+\s+by\s+(?:" + "|".join(COMPOSE_DELEGATES) + r")\b"
_WILDCARD = "import androidx.compose.runtime.*"
_GET_VALUE = "import androidx.compose.runtime.getValue"
_SET_VALUE = "import androidx.compose.runtime.setValue"


def strip_noise(src: str) -> str:
    """去注释与字符串字面量，避免注释/文本里的 `by remember` 误触发。

    顺序：三引号（可跨行）→ 块注释 → 行注释 → 普通字符串。
    三引号必须先于普通字符串处理，否则三引号块会先被普通串正则
    切成两个空串加一个孤引号，内部文本残留导致误报（A247 边界自查）。
    """
    src = re.sub(r'""".*?"""', '""', src, flags=re.S)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    src = re.sub(r'"(?:[^"\\]|\\.)*"', '""', src)
    return src


def all_kotlin_files() -> list[Path]:
    return sorted(SRC.rglob("*.kt"))


def check_source(text: str, name: str = "<mem>") -> list[str]:
    code = strip_noise(text)
    errs: list[str] = []
    wildcard = _WILDCARD in text
    has_get = wildcard or _GET_VALUE in text
    has_set = wildcard or _SET_VALUE in text
    if re.search(_DELEGATE_RE, code) and not has_get:
        errs.append(f"{name}: 使用了 Compose `by` 委托但缺 {_GET_VALUE}（或通配 import）")
    if re.search(_VAR_DELEGATE_RE, code) and not has_set:
        errs.append(f"{name}: 使用 `var ... by` 可写委托但缺 {_SET_VALUE}（或通配 import）")
    return errs


def check_files(paths: list[Path]) -> list[str]:
    errs: list[str] = []
    for p in paths:
        errs.extend(check_source(p.read_text(encoding="utf-8", errors="replace"), str(p)))
    return errs


def check() -> None:
    """自检：真绿 + 故障注入必须红（A247 可测性铁律）。"""
    green = (
        "import androidx.compose.runtime.getValue\n"
        "import androidx.compose.runtime.setValue\n"
        "@Composable fun A() { var x by remember { mutableStateOf(false) } }\n"
    )
    assert check_source(green) == [], "正常 import 被误报"

    wildcard = (
        "import androidx.compose.runtime.*\n"
        "@Composable fun A() { val x by remember { mutableStateOf(false) } }\n"
    )
    assert check_source(wildcard) == [], "通配 import 被误报"

    lazy_only = "fun a() { val x by lazy { 1 } }\n"
    assert check_source(lazy_only) == [], "`by lazy` 不应被约束（Kotlin 标准库）"

    comment_only = "// var x by remember { mutableStateOf(0) }\n"
    assert check_source(comment_only) == [], "注释里的委托不应误触发"

    block_comment = "/*\n var x by remember { mutableStateOf(0) }\n*/\n"
    assert check_source(block_comment) == [], "块注释里的委托不应误触发"

    triple_quote = 'val s = """var x by remember { mutableStateOf(0) }"""\n'
    assert check_source(triple_quote) == [], "三引号字符串里的委托不应误触发（先去三引号）"

    no_get = "@Composable fun A() { var x by remember { mutableStateOf(0) } }\n"
    g = check_source(no_get)
    assert len(g) == 2 and "getValue" in g[0] and "setValue" in g[1], \
        f"故障注入：缺 getValue/setValue 未被拦截：{g}"

    no_set = (
        "import androidx.compose.runtime.getValue\n"
        "@Composable fun A() { var x by remember { mutableStateOf(0) } }\n"
    )
    s = check_source(no_set)
    assert len(s) == 1 and "setValue" in s[0], f"故障注入：var 缺 setValue 未被拦截：{s}"

    real = all_kotlin_files()
    assert real, "扫描不到任何 Kotlin 源文件"
    errs = check_files(real)
    assert not errs, "现有源码存在委托 import 缺失：\n" + "\n".join(errs[:10])
    print(f"KOTLIN DELEGATE CHECK SELFTEST OK: {len(real)} 文件，故障注入 2/2 拦截")


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args == ["--check"]:
        check()
        return 0
    paths = [Path(a) for a in args] if args else all_kotlin_files()
    errs = check_files(paths)
    if errs:
        print("KOTLIN DELEGATE CHECK FAIL:")
        for e in errs:
            print("  " + e)
        return 1
    print(f"KOTLIN DELEGATE CHECK OK: {len(paths)} 文件，无 by 委托 import 缺失")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
