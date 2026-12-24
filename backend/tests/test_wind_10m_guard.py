# -*- coding: utf-8 -*-
"""锁定 2026-11-28 用户口径（风显示部分由 A335 覆盖）：
- 风况取骑行点(ride)，A335 起优先对齐小程序 Ra 风文本，Ra 异常回退最近站点 sk_w，
  再降级 sk_ss_wp → sk_wp（A278/A334 过滤链不动）；
- 气温/湿度等其余实况取居家点(home)。
防止后续改动把来源点搞反或把数值降级链删掉。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
GD = (ROOT / "backend/scripts/weather/weather_gd.py").read_text(encoding="utf-8")


def _sources(*names):
    """2026-12-01 拆模块后，源码断言须同时看主文件与全部子模块（断言本身不变）。"""
    return "\n".join((ROOT / "backend/scripts/weather" / n).read_text(encoding="utf-8")
                     for n in names)


BR = _sources("build_report.py", "weather_report_html.py", "weather_data.py", "window_score.py")


def _body(src, start, end):
    a = src.index(start)
    b = src.index(end, a) if end else len(src)
    return src[a:b]


def test_normalize_exposes_ten_min_avg_wind():
    body = _body(GD, "def normalize(", "def fetch_both(")
    # A278：必须抓 sk_ss_wp 且带物理边界（0~150 m/s），缺测哨兵由 _num 全局拦截。
    assert 'ss_wp = _bounded(row.get("sk_ss_wp"), 0, 150)' in body, \
        "normalize 必须抓 sk_ss_wp（十分钟平均风）并做物理边界检查"
    assert '"wind_10m_avg_ms": ss_wp' in body, \
        "归一化结构必须暴露 wind_10m_avg_ms 供报告取用"
    assert '"wind_10m_avg_kmh"' in body, "必须同时给出 km/h 供风级换算"


def test_report_uses_home_for_temp_rh():
    body = _body(BR, "# 2026-11-28 用户口径", "minute = gd.get")
    assert 'nh.get("temp")' in body and 'nh.get("rh")' in body, \
        "气温/湿度必须取 home（居家点）"
    assert 'home_feel = _fv(nh.get("feel")' in body, "体感温度也取 home"


def test_report_ten_min_wind_from_ride():
    body = _body(BR, "# 2026-11-28 用户口径", "minute = gd.get")
    assert 'nr.get("wind_10m_avg_ms")' in body, \
        "十分钟平均风必须取 ride（骑行点）的 wind_10m_avg_ms"
    assert 'nr.get("wind_ms")' in body, "瞬时风必须作为降级兜底，不能显示空"
    assert "beaufort(ten_min_kmh)" in body, "十分钟平均风须换算风级展示"


def test_report_card_and_badge_labels():
    assert "十分钟平均风" in BR, "主卡片必须保留「十分钟平均风」标签（A335 用户拍板保留）"
    assert "居家点" in BR and "骑行点" in BR, "实况卡片须标注两个泛化来源点"
    # 主卡片的风力位展示 ten_min_txt（小程序 Ra / 最近站点 / 数值降级），不能退回预报峰值
    assert "{ten_min_txt}" in BR, "主卡片风力位必须展示 ten_min_txt"


# [GUARD-REMOVED 2026-11-29 A46]
# 删了什么：test_actual_report_renders_ten_min_wind（读死路径 C:/Users/.../Temp/wx_preview.html 的恒跳过守卫）
# 为什么：CI 上该路径不存在，测试直接 return，永远跳过、零价值（僵尸守卫）
# 谁覆盖：test_bundled_report_guard.py / test_artifact_freshness.py 对真实产物的落地检查
# 自验：python tools/audit_selfcheck.py --pattern 'test_actual_report_renders_ten_min_wind' --glob '*.py' → 仅本注释留痕
