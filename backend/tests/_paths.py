# -*- coding: utf-8 -*-
"""守卫测试公共路径与断言基建（2026-11-28）。

新写守卫从本模块 import，不再每个文件重复：
    HERE = os.path.dirname(os.path.abspath(__file__))
    ROOT = Path(__file__).resolve().parents[2]
    def _src(): with open(...) as f: return f.read()

现有 244 项守卫保持原样（纯机械替换收益低、回归面大），
本模块只服务后续新增的守卫。
"""
import os
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
BACKEND = TESTS.parent
ROOT = BACKEND.parent
APP = ROOT / "app" / "app"
TOOLS = ROOT / "tools"
WORKFLOWS = ROOT / ".github" / "workflows"
DATA = BACKEND / "data"
REPORTS = DATA / "reports"


def read_src(rel_or_abs_path, encoding="utf-8"):
    """读取源码文本；路径不存在时给出明确断言信息。"""
    p = Path(rel_or_abs_path)
    if not p.is_absolute():
        p = ROOT / p
    assert p.is_file(), "守卫读取的源码不存在: %s" % p
    with open(p, encoding=encoding) as f:
        return f.read()


def assert_tokens(src, tokens, label="源码"):
    """统一多 token 断言，失败信息一致，省去每个守卫重复 for 循环。"""
    for token in tokens:
        assert token in src, "%s缺少: %s" % (label, token)


def enable_module(path):
    """把脚本目录加入 sys.path 并去重，供 import 工具模块用。"""
    d = str(Path(path).resolve().parent) if Path(path).is_file() else str(Path(path).resolve())
    if d not in sys.path:
        sys.path.insert(0, d)
