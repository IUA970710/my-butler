"""潜伏 P0 守卫：源分歧（conflict=True）分支不能因 model_mm 未定义而崩。

事故背景（2026-11-26）：
  model_mm 原本是 is_source_conflict() 的局部变量，却在 build_html() 的
  if conflict: 分支里被引用。台站报雨、模式偏干时触发 NameError，整份天气报告
  生成失败、无产物、APP 显示旧数据。前几天没爆只是因为数据恰好非 conflict。
  修复：抽公共函数 model_precip_mm()，两处共用；build_html 分支内就地重算。
"""
import ast
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "weather"))

import build_report as b
import weather_report_html as rh


def _sources(*names):
    """2026-12-01 拆模块后，源码断言须同时看主文件与全部子模块（断言本身不变）。"""
    root = Path(__file__).resolve().parents[2]
    return "\n".join((root / "backend/scripts/weather" / n).read_text(encoding="utf-8")
                     for n in names)


SRC = _sources("build_report.py", "weather_report_html.py", "weather_data.py", "window_score.py")


def test_model_precip_mm_is_shared_public_helper():
    """判定与文案必须用同一个公共函数，避免阈值漂移或作用域不可见。"""
    assert callable(b.model_precip_mm)
    # p[9] 为模式降水量，None 当作 0
    pts = [(13, 22.0, 60, 3, 0, 1, 5, 8, 0, 1.2),
           (14, 23.0, 58, 3, 0, 1, 5, 8, 0, None)]
    assert abs(b.model_precip_mm(pts) - 1.2) < 1e-9


def test_build_html_conflict_branch_defines_model_mm():
    """静态守卫（CI 无天气缓存时也能跑）：build_html 的 conflict 分支必须就地定义 model_mm。"""
    tree = ast.parse(SRC)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build_html")
    # 找到 if conflict 分支
    conflict_branch = None
    for node in ast.walk(fn):
        if isinstance(node, ast.If):
            test_src = ast.unparse(node.test) if hasattr(ast, "unparse") else ""
            if "conflict" in test_src:
                conflict_branch = node
                break
    assert conflict_branch is not None, "找不到 if conflict 分支"
    assigned = {t.id for n in ast.walk(conflict_branch) if isinstance(n, ast.Assign)
                for t in n.targets if isinstance(t, ast.Name)}
    assert "model_mm" in assigned, "conflict 分支必须就地计算 model_mm（否则 NameError）"


def test_build_html_conflict_true_does_not_raise_nameerror():
    """用真实缓存数据强制 conflict=True 走完整 build_html，确保不抛 NameError。

    CI 无本地天气缓存且无网络时跳过（由上面的 AST 守卫覆盖），本地有缓存时实测。
    """
    if not os.path.exists(b.CACHE):
        pytest.skip("天气缓存不在仓库，CI 环境跳过完整实测（AST 守卫已覆盖）")
    try:
        ride_h, home_h, bias, note = b.load_pair(True)
    except SystemExit:
        pytest.skip("天气缓存不可用，跳过完整实测（AST 守卫已覆盖）")
    dates = sorted(set(x[:10] for x in ride_h["time"]))
    if not dates:
        return  # 无数据时跳过，交给产物守卫覆盖
    date = dates[-1]

    orig = b.is_source_conflict
    # build_html 已拆到 weather_report_html：它用的是那个模块的全局函数，
    # 故两处都要打桩，才能真正强制走 conflict 分支。
    forced = lambda *a, **k: True
    b.is_source_conflict = forced
    rh.is_source_conflict = forced
    try:
        html = b.build_html(date, ride_h, home_h, bias, note)
    finally:
        b.is_source_conflict = orig
        rh.is_source_conflict = orig

    assert "源分歧" in html, "conflict 分支文案应生成"
    assert "6 个全球模式合计只有" in html, "model_mm 文案应渲染数值而非崩溃"


def test_vent_reason_no_longer_dead_code():
    """adv['vents'] 是 list，never None；reason 判空应改用 not。"""
    assert 'adv["vents"] is None' not in SRC, "不能用 is None 判断 list 为空"
