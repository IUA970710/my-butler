#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A94：Kotlin 文件拆分的本地静态自检（无 JVM 时的编译前门禁）。

背景：本地无 kotlinc/JDK，A94 拆分 Screens.kt 时连续 2 次 CI 构建因编译错误失败，
根因都是"按 fun 行号切片"切掉了 @Composable 注解、或在段边界留下悬空的
doc-comment 片段。本脚本在本地拦截这一整类错误，避免再用 CI 试错。

检查项：
  1. 括号平衡（去注释/字符串后逐字符扫描，栈匹配）
  2. 每个 @Composable 后（允许空行/其它注解）必须是 fun，不许悬空
  3. 文件头/尾不许有孤立的 */ 或 /**（切在 doc-comment 中间）
  4. 顶层定义不许重复（同一符号在多个拆分文件里定义）
  5. internal/private 变化后，跨文件调用的符号必须可见

用法：
  python tools/check_kotlin_split.py app/app/src/main/java/com/example/butler/ui/Screens*.kt
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def strip_noise(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    src = re.sub(r'"(?:[^"\\]|\\.)*"', '""', src)
    return src


def check_file(path: Path) -> list[str]:
    errs: list[str] = []
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    # 1. 括号平衡（栈，报首个失配）
    code = strip_noise(text)
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[tuple[str, int]] = []
    for ln, line in enumerate(code.splitlines(), 1):
        for ch in line:
            if ch in "([{":
                stack.append((ch, ln))
            elif ch in ")]}":
                if not stack or stack[-1][0] != pairs[ch]:
                    errs.append(f"{path}: 括号失配 {ch} @line {ln}")
                    break
                stack.pop()
    if stack:
        errs.append(f"{path}: 未闭合括号 {stack[:3]}")

    # 2. @Composable 必须紧跟 fun
    for i, line in enumerate(lines):
        if line.strip() == "@Composable":
            j = i + 1
            while j < len(lines) and lines[j].strip() in ("", "@OptIn(ExperimentalFoundationApi::class)"):
                j += 1
            if j >= len(lines) or not re.match(r"^(internal |private )?fun\s", lines[j].strip()):
                errs.append(f"{path}:{i+1} @Composable 悬空（后无 fun）")

    # 3. 头尾悬空 doc-comment 片段
    for i, line in enumerate(lines[:60]):
        if line.strip() in ("*/", " */", "**/"):
            errs.append(f"{path}:{i+1} 头部孤立注释结束符（切在 doc-comment 中间）")
            break
    for i, line in enumerate(lines[-3:], len(lines) - 2):
        s = line.strip()
        if s in ("@Composable", "@OptIn(ExperimentalFoundationApi::class)") or s.startswith("/**"):
            errs.append(f"{path}:{i} 尾部悬空注解/注释起始")

    return errs


def check_duplicates(paths: list[Path]) -> list[str]:
    seen: dict[str, str] = {}
    errs = []
    for p in paths:
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"^(?:internal |private )?(?:fun|val|var|class|object)\s+(\w+)", text, re.M):
            name = m.group(1)
            if name in seen:
                errs.append(f"重复顶层定义 {name}: {seen[name]} 与 {p.name}")
            else:
                seen[name] = p.name
    return errs


# 顶层定义（行首无缩进）：可见性 + 符号名。data/sealed/enum class 一并覆盖。
_TOP_DEF = re.compile(
    r"^(?:(?P<vis>private|internal|public)\s+)?"
    r"(?:fun|val|var|(?:data|sealed|enum|value)?\s*class|object|interface)\s+"
    r"(?P<name>\w+)",
    re.M,
)
# 可见度排序：默认 public == public > internal > private。同名取最可见者，避免误报。
_VIS_RANK = {None: 2, "public": 2, "internal": 1, "private": 0}


def _top_defs(text: str) -> dict[str, str | None]:
    """返回 {顶层符号名: 可见性}（None 表示无修饰符=public）。"""
    out: dict[str, str | None] = {}
    for m in _TOP_DEF.finditer(strip_noise(text)):
        name, vis = m.group("name"), m.group("vis")
        if name not in out or _VIS_RANK[vis] > _VIS_RANK[out[name]]:
            out[name] = vis
    return out


def check_visibility(paths: list[Path]) -> list[str]:
    """第5项：顶层 private 符号不得被其他拆分文件引用。

    Kotlin 顶层 private 只在本文件可见；A94 拆分时若把跨文件调用的符号留在
    原文件当 private，CI 必然编译失败。本检查在本地无 kotlinc 时提前拦住这一类。

    零误报约束：
      - 只看顶层定义（行首无缩进），忽略成员函数/局部变量；
      - 其他文件若也定义了同名符号，视为各自私有，跳过；
      - 单文件（未拆分）直接返回空。
    """
    if len(paths) < 2:
        return []
    errs: list[str] = []
    texts = {p: p.read_text(encoding="utf-8") for p in paths}
    defs = {p: _top_defs(t) for p, t in texts.items()}
    codes = {p: strip_noise(t) for p, t in texts.items()}
    for p, d in defs.items():
        for name, vis in d.items():
            if vis != "private":
                continue
            others = [q for q in paths if q != p]
            # 其他文件有同名顶层定义 → 各自私有，不算跨文件引用
            if any(name in defs[q] for q in others):
                continue
            for q in others:
                if re.search(r"\b" + re.escape(name) + r"\b", codes[q]):
                    errs.append(
                        f"跨文件可见性: {q.name} 引用了 {p.name} 的 private 顶层符号 "
                        f"{name}（应改 internal）"
                    )
                    break
    return errs


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv[1:]]
    if not paths:
        print("用法: python tools/check_kotlin_split.py <kotlin files>")
        return 2
    errs: list[str] = []
    for p in paths:
        errs.extend(check_file(p))
    errs.extend(check_duplicates(paths))
    errs.extend(check_visibility(paths))
    if errs:
        print("KOTLIN SPLIT CHECK FAIL:")
        for e in errs:
            print("  " + e)
        return 1
    print(f"KOTLIN SPLIT CHECK OK: {len(paths)} 文件，无悬空注解/括号失配/重复定义/跨文件 private 引用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
