"""潜伏 P0 守卫：源分歧（conflict=True）分支不能因 model_mm 未定义而崩。

事故背景（2026-11-26）：
  model_mm 原本是 is_source_conflict() 的局部变量，却在 build_html() 的
  if conflict: 分支里被引用。台站报雨、模式偏干时触发 NameError，整份天气报告
  生成失败、无产物、APP 显示旧数据。前几天没爆只是因为数据恰好非 conflict。
  修复：抽公共函数 model_precip_mm()，两处共用；build_html 分支内就地重算。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "weather"))

import build_report as b


def test_model_precip_mm_is_shared_public_helper():
    """判定与文案必须用同一个公共函数，避免阈值漂移或作用域不可见。"""
    assert callable(b.model_precip_mm)
    # p[9] 为模式降水量，None 当作 0
    pts = [(13, 22.0, 60, 3, 0, 1, 5, 8, 0, 1.2),
           (14, 23.0, 58, 3, 0, 1, 5, 8, 0, None)]
    assert abs(b.model_precip_mm(pts) - 1.2) < 1e-9


def test_build_html_conflict_true_does_not_raise_nameerror():
    """用真实缓存数据强制 conflict=True 走完整 build_html，确保不抛 NameError。"""
    ride_h, home_h, bias, note = b.load_pair(True)
    dates = sorted(set(x[:10] for x in ride_h["time"]))
    if not dates:
        return  # 无数据时跳过，交给产物守卫覆盖
    date = dates[-1]

    orig = b.is_source_conflict
    b.is_source_conflict = lambda *a, **k: True
    try:
        html = b.build_html(date, ride_h, home_h, bias, note)
    finally:
        b.is_source_conflict = orig

    assert "源分歧" in html, "conflict 分支文案应生成"
    assert "6 个全球模式合计只有" in html, "model_mm 文案应渲染数值而非崩溃"


def test_vent_reason_no_longer_dead_code():
    """adv['vents'] 是 list，never None；reason 判空应改用 not。"""
    src = Path(b.__file__).read_text(encoding="utf-8")
    assert 'adv["vents"] is None' not in src, "不能用 is None 判断 list 为空"
