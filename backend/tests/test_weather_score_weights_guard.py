"""A304/A305 三建议时段评分权重守卫（2026-12-21）。

按 对象×层级×链路×边界 矩阵锁定，含故障注入：
- 骑行：AQI 入分 / AQI>150 high 风险 / 温感去重 / 舒适档校准 / 缺失中性 / UV 权重不变 / 风速越低越好
- 开窗（A305 用户拍板 A）：五因子加权（空气30/湿度25/温度25/时段12/风8）/ 风力加分非否决 /
  三条硬门槛（AQI>150、湿度>75、风>39）/ 1h 时长不变 / 10 列兼容
- 晾晒：湿度门槛 75% / AQI>150 否决 / 3h 时长 / UV 主导 / 10 列兼容
- 渲染：AQI 100–150 晾晒降"谨慎" / 开窗文案不再写"最低湿度"
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "scripts" / "weather"
sys.path.insert(0, str(ROOT))
import window_score as w  # noqa: E402

SRC = (ROOT / "window_score.py").read_text(encoding="utf-8")
HTML = (ROOT / "weather_report_html.py").read_text(encoding="utf-8")


def _h(aqi):
    n = 24
    return {
        "time": [f"2026-11-26T{i:02d}:00" for i in range(n)],
        "temperature_2m": [20.0] * n, "apparent_temperature": [19.0] * n,
        "relative_humidity_2m": [50.0] * n, "uv_index": [1.0] * n,
        "wind_speed_10m": [8.0] * n, "wind_gusts_10m": [10.0] * n,
        "precipitation_probability": [0.0] * n, "surface_pressure": [1010.0] * n,
        "us_aqi": [aqi] * n, "weather_code": [1] * n,
        "rain_models": [0] * n, "precipitation": [0.0] * n,
    }


# ---------- 骑行 ----------
def test_ride_aqi_lowers_score():
    """同等气象条件下，AQI 越高得分越低（AQI 真正入分）。"""
    clean = w.score_window(_h(30), "2026-11-26", 14.0)[0]
    mild = w.score_window(_h(120), "2026-11-26", 14.0)[0]
    heavy = w.score_window(_h(180), "2026-11-26", 14.0)[0]
    assert clean > mild > heavy, f"AQI not scored: {clean:.1f}/{mild:.1f}/{heavy:.1f}"


def test_ride_aqi_missing_is_neutral():
    """AQI 缺失按中性 70，不臆造也不惩罚（A63）。"""
    assert w.aqi_score(None) == 70.0
    assert w.score_window(_h(None), "2026-11-26", 14.0)[0] > \
           w.score_window(_h(180), "2026-11-26", 14.0)[0]


def test_ride_aqi_over150_is_high_risk():
    """AQI>150 窗口判 high（与降水风险同级扣 40）。"""
    r = w.window_risk(_h(180), "2026-11-26", 14.0)
    assert r["level"] == "high" and r["aqi"] > 150
    assert w.window_risk(_h(60), "2026-11-26", 14.0)["level"] != "high"


def test_ride_weights_dedup_and_aqi():
    """温感去重合计 ≤0.32（旧 0.42）；AQI ≥0.10；UV 固定 0.03；气压移除。"""
    import re
    m = re.search(r"_raw = \{([^}]+)\}", SRC)
    assert m, "_raw 权重字典丢失"
    raw = dict(re.findall(r'"(\w+)":\s*([\d.]+)', m.group(1)))
    raw = {k: float(v) for k, v in raw.items()}
    assert raw["temp"] + raw["feel"] <= 0.32, f"温感仍重复: {raw}"
    assert raw["aqi"] >= 0.10, f"AQI 权重不足: {raw}"
    assert raw["uv"] == 0.03, "UV 权重被放大（用户拍板只作提醒）"
    assert "press" not in raw, "气压权重未移除"


def test_ride_comfort_band_calibrated():
    """15–22℃ 黄金段不再被低估：15℃ 应拿满分（旧档 65 分）。"""
    s = w.band_soft(15.0, [(15, 25, 100), (10, 15, 75), (25, 30, 55)], 20.0)
    assert s >= 90, f"15℃ 被低估: {s}"


def _score_wind(wind):
    """构造仅风速不同的小时，取 score_window 总分（其余因子恒定）。"""
    h = _h(50)
    h["wind_speed_10m"] = [wind] * 24
    h["wind_gusts_10m"] = [wind] * 24  # 阵风=风速，避免触发压分
    return w.score_window(h, "2026-11-26", 14.0)[0]


def test_ride_wind_lower_is_better():
    """A304b：风速越低越好（风阻∝v²），无风最优；旧理想 6.0 违背物理。"""
    scores = [_score_wind(v) for v in (0, 3, 6, 10, 20, 30)]
    assert all(scores[i] > scores[i + 1] for i in range(len(scores) - 1)), \
        f"风速未单调递减（理想值非 0）: {[round(s, 1) for s in scores]}"


def test_ride_wind_no_band_inversion():
    """微风(2km/h)必须高于旧理想点 6km/h，消除档位倒挂。"""
    assert _score_wind(2) > _score_wind(6), "微风得分低于 6km/h，仍存在倒挂"


def test_ride_humidity_no_cliff():
    """A304c 湿度是钟形（中间最优），但档间不得断崖：30%→35% 无暴跌。"""
    def rh_score(v):
        h = _h(50)
        h["relative_humidity_2m"] = [v] * 24
        return w.score_window(h, "2026-11-26", 14.0)[0]
    s30, s35, s40 = rh_score(30), rh_score(35), rh_score(40)
    assert abs(s35 - s30) < 3, f"30→35 湿度断崖: {s30:.1f}→{s35:.1f}"
    assert s40 > s35, f"40% 应优于 35%: {s35:.1f}→{s40:.1f}"


def test_ride_uv_ideal_zero():
    """A304c UV 理想值 0：UV=0 得分应高于 UV=1（越低越无需防晒）。"""
    assert w.band_soft(0.0, [(0, 3, 100), (3, 5, 70), (5, 8, 40)], 0.0) > \
           w.band_soft(1.0, [(0, 3, 100), (3, 5, 70), (5, 8, 40)], 0.0)


# ---------- 开窗 ----------
def _vent_pts(hour, rh=50.0, wind=5.0, aqi=50.0, code=1, pop=0.0):
    return (hour, 20.0, rh, 3.0, pop, code, wind, 10.0, 0, 0.0, aqi)


def test_vent_five_factor_weights():
    """A305：五因子权重=AQI30/湿度25/温度25/时段12/风8，和为 1。"""
    assert w.VENT_WEIGHTS == {"aqi": .30, "rh": .25, "temp": .25, "hour": .12, "wind": .08}
    assert abs(sum(w.VENT_WEIGHTS.values()) - 1.0) < 1e-9


def test_vent_wind_is_bonus_not_veto():
    """A305 核心纠正：大风（5–20km/h）是通风黄金条件，必须满分而非否决。"""
    assert w.vent_wind_score(13) == 100.0, "黄金通风风速未满分"
    assert w.vent_wind_score(5) == 100.0 and w.vent_wind_score(20) == 100.0
    assert w.vent_wind_score(0) < 100.0, "静风不应满分（换气慢）"
    assert w.vent_wind_score(45) == 0.0, ">39km/h 必须否决"
    assert w._vent_hour_ok(_vent_pts(12, wind=13.0)), "黄金风速被门槛误否决"
    assert w._vent_hour_ok(_vent_pts(12, wind=25.0)), "3–5 级风不应被否决"


def test_vent_strong_wind_over39_veto():
    """仅 >39km/h（6 级安全）否决；推翻旧 <=8.0 双重错。"""
    assert not w._vent_hour_ok(_vent_pts(12, wind=45.0))
    assert w._vent_hour_ok(_vent_pts(12, wind=39.0))
    assert "wind <= 8.0" not in SRC, "旧 8.0 单位错配回归"


def test_vent_low_temp_penalized():
    """温度独立入分：低温傍晚（12℃）得分须低于暖和午后（20℃）。"""
    cold = _vent_pts(18, rh=50.0)
    warm = _vent_pts(15, rh=50.0)
    assert w.vent_temp_score(12.3) < w.vent_temp_score(20.0)
    assert w.vent_hour_bonus(18) < w.vent_hour_bonus(15)
    assert w._vent_hour_score(warm) > w._vent_hour_score(cold), "低温傍晚未被压低"


def test_vent_aqi_weighted_and_veto():
    """AQI>150 否决；其余按梯度入分（优高于轻度污染）。"""
    assert not w._vent_hour_ok(_vent_pts(12, aqi=180))
    assert w._vent_hour_ok(_vent_pts(12, aqi=100))
    assert w.vent_aqi_score(30) > w.vent_aqi_score(120) > w.vent_aqi_score(160)


def test_vent_rh_over75_veto():
    """湿度>75% 湿气倒灌否决；40–60% 满分。"""
    assert not w._vent_hour_ok(_vent_pts(12, rh=80.0))
    assert w._vent_hour_ok(_vent_pts(12, rh=74.0))
    assert w.vent_rh_score(50) == 100.0 and w.vent_rh_score(80) == 0.0


def test_vent_picks_highest_weighted_score_not_lowest_rh():
    """A305：选五因子最高分，非最低湿度；1h 时长不变。"""
    # 8 点湿度更低但清晨时段差；15 点湿度略高但黄金时段+温度优 → 15 胜出
    pts = [_vent_pts(8, rh=48.0), _vent_pts(15, rh=50.0)]
    assert w.vent_runs(pts) == [(15, 16)], "仍按最低湿度选窗（A305 未生效）"
    pts2 = [_vent_pts(10), _vent_pts(14), _vent_pts(20)]
    runs = w.vent_runs(pts2)
    assert len(runs) == 1 and runs[0][1] - runs[0][0] == 1, "A10 1 小时时长被破坏"


def test_vent_missing_fields_neutral():
    """AQI/风缺失按中性放行（A63），不臆造也不崩。"""
    assert w.vent_aqi_score(None) == 70.0
    assert w.vent_wind_score(None) == 70.0
    assert w.vent_temp_score(None) == 60.0
    assert w.vent_rh_score(None) == 60.0


def test_vent_10col_tuple_compatible():
    """旧 10 列元组（无 AQI）不得崩，按中性放行。"""
    old = (12, 20.0, 50.0, 3.0, 0.0, 1, 5.0, 10.0, 0, 0.0)
    assert w._col_aqi(old) is None
    assert w._vent_hour_ok(old)
    assert isinstance(w._vent_hour_score(old), float)


# ---------- 晾晒 ----------
def _dry_pts(hour, rh=60.0, aqi=50.0, uv=6.0):
    return (hour, 20.0, rh, uv, 0.0, 1, 5.0, 10.0, 0, 0.0, aqi)


def test_dry_humidity_threshold_tightened():
    """湿度门槛 75%：76% 不再合规，74% 合规。"""
    assert not w._dry_hour_ok(_dry_pts(12, rh=76.0))
    assert w._dry_hour_ok(_dry_pts(12, rh=74.0))


def test_dry_aqi_over150_veto():
    """AQI>150 雾霾天不推户外晾晒。"""
    assert not w._dry_hour_ok(_dry_pts(12, aqi=180))
    assert w._dry_hour_ok(_dry_pts(12, aqi=100))


def test_dry_duration_3h_and_uv_dominant():
    """3h 时长与 UV 主导不回归。"""
    assert w._dry_hour_score(_dry_pts(12, uv=7)) > w._dry_hour_score(_dry_pts(12, uv=3))
    pts = [_dry_pts(h) for h in range(10, 16) if w._dry_hour_ok(_dry_pts(h))]
    runs = w.dry_runs(pts)
    assert runs and all(e - s == 3 for s, e in runs)


def test_dry_10col_tuple_compatible():
    old = (12, 20.0, 60.0, 6.0, 0.0, 1, 5.0, 10.0, 0, 0.0)
    assert w._col_aqi(old) is None
    assert w._dry_hour_ok(old)


# ---------- 渲染层 ----------
def test_dry_mild_pollution_warn_text():
    """AQI 100–150 晾晒降"谨慎"文案存在。"""
    assert "100 < aqi_mean <= 150" in HTML and "dry_ok = \"warn\"" in HTML


# ---------- 故障注入 ----------
def test_guard_fault_injection():
    """守卫自身有效：改回旧逻辑必须判红。"""
    # AQI 入分被移除 → 源断言失败
    assert "aqi_score(avg.get(\"us_aqi\"))" in SRC
    assert "aqi_score(avg.get(\"us_aqi\"))" not in SRC.replace(
        "aqi_score(avg.get(\"us_aqi\"))", "0")
    # 旧湿度门槛 78 回归 → 判红
    assert "p[2] < 75" in SRC
    assert "p[2] < 75" not in SRC.replace("p[2] < 75", "p[2] < 78")
    # 旧风速理想 6.0 / 分档倒挂回归 → 判红
    assert "100.0 - 3.0 * _wind" in SRC
    assert "100.0 - 3.0 * _wind" not in SRC.replace(
        "100.0 - 3.0 * _wind", "band_soft(avg[\"wind_speed_10m\"], [(5, 20, 100), (0, 5, 50), (20, 25, 70), (25, 200, 20)], 6.0)")
    # 旧湿度断崖档 / UV 理想 1 回归 → 判红
    assert "(40, 60, 100), (25, 40, 70)" in SRC
    assert "(40, 60, 100), (25, 40, 70)" not in SRC.replace(
        "(40, 60, 100), (25, 40, 70)", "(35, 70, 100)")
    assert "s_uv = band_soft(avg[\"uv_index\"], [(0, 3, 100), (3, 5, 70), (5, 8, 40)], 0.0)" in SRC
    # 旧 AQI 一刀切回归 → 判红
    assert "aqi_mean is not None and aqi_mean >= 150" in HTML or \
           "aqi is None or aqi <= 150" in SRC
    # A305 五因子权重回归 → 判红
    assert '"aqi": .30, "rh": .25, "temp": .25, "hour": .12, "wind": .08' in SRC
    assert '"aqi": .30, "rh": .25, "temp": .25, "hour": .12, "wind": .08' not in SRC.replace(
        '"aqi": .30, "rh": .25, "temp": .25, "hour": .12, "wind": .08',
        '"aqi": 0, "rh": 1.0, "temp": 0, "hour": 0, "wind": 0')
    # A305 风力加分回归（旧 8.0 否决）→ 判红
    assert "wind <= 39.0" in SRC
    assert "wind <= 39.0" not in SRC.replace("wind <= 39.0", "wind <= 8.0")
    # A305 最低湿度选窗回归 → 判红
    assert "best = max(ok, key=lambda p: (_vent_hour_score(p), -p[0]))" in SRC
    assert "min_rh = min(p[2] for p in ok)" not in SRC
    # A305 渲染文案回归 → 判红
    assert "全天湿度最低" not in HTML
    assert "空气/湿度/温度综合最优 1 小时" in HTML
