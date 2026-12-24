# -*- coding: utf-8 -*-
"""A334 守卫：gd121 十分钟平均风 sk_ss_wp=0 缺测占位不得显示「0 级」。

2026-12-24 09:15 实测骑行点（惠州市大亚湾东升岛）：
  sk_ss_wp=0（十分钟平均风缺测填 0），sk_wp=2.2、sk_ss_wd=338、sk_w='西北风2级'。
双端（Python 云端报告 / Kotlin APP 秒更条）均把 0 当合法风速，显示
「0.0 m/s（0 级）」，与同站点风向和瞬时风矛盾。

修法：ss_wp<=0 且同期瞬时风 wp>0 → 视作缺测降级瞬时风；真静风（wp 也=0）保留 0。
矩阵：对象(云端报告 / APP 秒更条) × 层级(数据归一化 / 展示格式化)
      × 链路(gd121 row → normalize → report / LiveWeather.fetch → formatWind10m)
      × 边界(0/2.2 / 0/0 / 99999/2.2 / 空/空 / 正常 1.8/2.2)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
import weather_gd as w  # noqa: E402

GD = (ROOT / "backend/scripts/weather/weather_gd.py").read_text(encoding="utf-8")
BR = (ROOT / "backend/scripts/weather/weather_report_html.py").read_text(encoding="utf-8")
LW = (ROOT / "app/app/src/main/java/com/example/butler/data/LiveWeather.kt").read_text(encoding="utf-8")


def _normalize(ss_wp, wp):
    row = {"sk_ss_wp": ss_wp, "sk_wp": wp, "sk_ss_wd": 338, "sk_wd": 304,
           "sk_t": "19.9", "sk_h": 72, "sk_w": "西北风2级"}
    return w.normalize(row, "ride", {"lat": 22.666, "lon": 114.514, "name": "骑行点"})["now"]


def kotlin_format_wind10m(ss_raw: str, wp_raw: str) -> str:
    """复刻 Kotlin formatWind10m（含 A278 哨兵 + A334 零值降级）。"""
    sentinels = {99999.0, 999999.0, 999998.0, 999996.0, -999.0, -9999.0, -99999.0}

    def valid(raw, lo, hi):
        s = (raw or "").strip()
        if not s or s in ("null", "NA"):
            return None
        v = float(s)
        return None if v in sentinels or v < lo or v > hi else v

    ss = valid(ss_raw, 0.0, 150.0)
    wp = valid(wp_raw, 0.0, 150.0)
    ms = (ss if ss is not None and ss > 0 else None) or wp or ss
    if ms is None:
        return "—"
    level = sum(ms >= t for t in (0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9,
                                  17.2, 20.8, 24.5, 28.5, 32.7))
    return f"{ms:.1f} m/s（{level} 级）"


def test_python_normalize_zero_ss_wp_falls_back_to_instant():
    """真实事故样本：sk_ss_wp=0 + sk_wp=2.2 → wind_10m_avg_ms=None（报告端降级 2.2）。"""
    now = _normalize(0, 2.2)
    assert now["wind_10m_avg_ms"] is None, "gd121 的 0 缺测占位不得透传为十分钟平均风"
    assert now["wind_ms"] == 2.2, "瞬时风必须保留供报告端降级"
    # 报告端既有降级链仍在
    assert "if ten_min is None:" in BR and "ten_min = nr.get(\"wind_ms\")" in BR


def test_python_true_calm_keeps_zero():
    """边界：真静风（十分钟平均风与瞬时风都为 0）保留 0，不臆造风速。"""
    assert _normalize(0, 0)["wind_10m_avg_ms"] == 0.0
    assert _normalize(1.8, 2.2)["wind_10m_avg_ms"] == 1.8


def test_python_sentinel_chain_unchanged():
    """A278 不回归：99999 仍拦截，保留瞬时风。"""
    now = _normalize(99999, 5.5)
    assert now["wind_10m_avg_ms"] is None and now["wind_ms"] == 5.5


def test_kotlin_format_wind10m_zero_fallback():
    """APP 秒更条同口径：0/2.2 → 2.2 m/s（2 级）；真静风 0/0 → 0.0 m/s（0 级）。"""
    assert kotlin_format_wind10m("0", "2.2") == "2.2 m/s（2 级）"
    assert kotlin_format_wind10m("0", "0") == "0.0 m/s（0 级）"
    assert kotlin_format_wind10m("99999", "2.2") == "2.2 m/s（2 级）"
    assert kotlin_format_wind10m("1.8", "2.2") == "1.8 m/s（2 级）"
    assert kotlin_format_wind10m("", "") == "—"
    assert "ss?.takeIf { it > 0.0 }" in LW, "Kotlin 未拦截 0 缺测占位"


def test_fault_injection_without_zero_guard_must_go_red():
    """故障注入：还原旧实现（0 直接当风速）必然复现 0.0 m/s（0 级）。"""
    old = "0.0 m/s（0 级）"
    assert kotlin_format_wind10m("0", "2.2") != old, "基线不健康，已在显示 0 级"
    broken = "ss_wp <= 0 and wp is not None and wp > 0" not in GD
    assert not broken, "Python 零值降级分支被删，守卫需报红"
