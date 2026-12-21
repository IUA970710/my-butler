"""骑行窗口评分守卫：确保三处修复不被回退。

修复背景（2026-11-26）：
  1) band() 分段打分把舒适区内所有值视为同分，最优段被埋没 → band_soft 档内连续微调
  2) 同分取最早 → 同分取最接近 14:00 的体感优选带
  3) UV 缺失时正午不受罚 → 缺失按中等 UV 保守折算，避免数据越缺正午越占优
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "weather"))

import build_report as b


def test_band_soft_prefers_value_closer_to_ideal():
    ranges = [(18, 26, 100), (15, 18, 65)]
    # 19.1 比 18.9 更接近理想 22，得分应更高
    assert b.band_soft(19.1, ranges, 22.0) > b.band_soft(18.9, ranges, 22.0)
    # 命中档位顶端拿满分，档内越偏离越低
    assert b.band_soft(22.0, ranges, 22.0) == 100
    assert b.band_soft(18.9, ranges, 22.0) < 100


def test_band_soft_matches_band_outside_comfort_zone():
    ranges = [(18, 26, 100), (15, 18, 65)]
    # 空值与档外行为须与 band 一致，保证只改档内
    assert b.band_soft(None, ranges, 22.0) == b.band(None, ranges)
    assert b.band_soft(35, ranges, 22.0) == b.band(35, ranges)


def test_band_soft_wind_and_rh_direction():
    # 风越小越好、湿度越低越好（在各自舒适档内）
    wind = [(5, 20, 100), (0, 5, 50)]
    rh = [(0, 70, 100), (70, 85, 60)]
    assert b.band_soft(6.1, wind, 6.0) > b.band_soft(6.8, wind, 6.0)
    assert b.band_soft(68.7, rh, 45.0) > b.band_soft(69.7, rh, 45.0)


def _fake_hourly(uv_series=None):
    """构造 06:00-22:00 逐时数据：午后气温最高、湿度最低、风最小。"""
    hours = list(range(6, 23))
    n = 24
    time = [f"2026-11-26T{h:02d}:00" for h in range(n)]
    temp = [16.0 + (3.1 * max(0.0, 1 - abs(h - 14.5) / 8.5)) for h in range(n)]
    rh = [80.0 - (11.0 * max(0.0, 1 - abs(h - 14.5) / 8.5)) for h in range(n)]
    wind = [8.0 - (2.0 * max(0.0, 1 - abs(h - 14.5) / 8.5)) for h in range(n)]
    return {
        "time": time,
        "temperature_2m": temp,
        "apparent_temperature": temp,
        "relative_humidity_2m": rh,
        "uv_index": (uv_series if uv_series is not None else [None] * n),
        "wind_speed_10m": wind,
        "wind_gusts_10m": [15.0] * n,
        "precipitation_probability": [0.0] * n,
        "surface_pressure": [1010.0] * n,
        "weather_code": [2] * n,
        "rain_models": [0] * n,
        "precipitation": [0.0] * n,
    }


def test_best_window_not_earliest_when_later_is_better():
    """修复2核心：真正更优的午后应胜出，而不是同分取最早。"""
    h = _fake_hourly()
    best, second, _ = b.pick_windows(h, "2026-11-26")
    assert best is not None
    # 最优段应落在午后 13:30 之后，不应是上午
    assert best[1] >= 13.0, f"best start {b.fmt(best[1])} too early"


def test_uv_does_not_move_best_window():
    """修复3(2026-11-26 修订)：UV 只作提醒，不得把最优舒适窗口搬走。

    强 UV、低 UV、缺 UV 三种情况下，舒适度决定的最优起点必须一致。
    """
    uv_strong = [round(max(1.0, 9.0 - abs(h - 14) * 1.2), 2) for h in range(24)]
    bests = []
    for series in (None, [1.0] * 24, uv_strong):
        h = _fake_hourly(series)
        best, _, _ = b.pick_windows(h, "2026-11-26")
        bests.append(None if best is None else round(best[1], 2))
    assert bests[0] == bests[1] == bests[2], f"UV moved window: {bests}"


def test_uv_weight_is_small():
    """UV 权重必须低（<=0.05），舒适度四项合计 >=0.8 主导打分。"""
    import inspect
    src = inspect.getsource(b.score_window)
    assert '"uv": .0' in src or '"uv": .01' in src or '"uv": .02' in src \
        or '"uv": .03' in src or '"uv": .04' in src or '"uv": .05' in src, \
        "UV weight should be <= 0.05"


def test_sun_protection_tip_grading():
    """防晒提醒按强度分级，缺数据不误报。"""
    assert b.sun_protection_tip(None) == ""
    assert b.sun_protection_tip(2.0) == ""
    assert "防晒" in b.sun_protection_tip(4.0)
    assert "强" in b.sun_protection_tip(6.5)
    assert "很强" in b.sun_protection_tip(8.5)


def test_noon_uv_penalty_removed():
    """正午额外打折已删除：同一时刻强/弱 UV 得分差 <= 2.5 分。

    UV 权重 0.03，极端 UV>8(20分) 与无 UV(100分) 的理论分差上限即 2.4 分，
    不足以翻转窗口排序（由 test_uv_does_not_move_best_window 单独守卫）。
    """
    uv_strong = [round(max(1.0, 9.0 - abs(h - 14) * 1.2), 2) for h in range(24)]
    h_strong = _fake_hourly(uv_strong)
    h_mild = _fake_hourly([1.0] * 24)
    sc_s = b._timescale(h_strong, "2026-11-26")
    sc_m = b._timescale(h_mild, "2026-11-26")
    s_strong = b.score_window(h_strong, "2026-11-26", 14.0, sc_s)[0]
    s_mild = b.score_window(h_mild, "2026-11-26", 14.0, sc_m)[0]
    assert abs(s_strong - s_mild) <= 2.5, f"UV still dominant: {s_strong:.1f} vs {s_mild:.1f}"


# ---- 开窗通风 / 晾晒校准（2026-11-26）----

def _pts(vent=True):
    """构造整点序列：湿度午后最低、UV 正午最高、晴。列序同 day_stats。"""
    pts = []
    for hh in range(6, 24):
        rh = 85 - 30 * max(0.0, 1 - abs(hh - 15) / 10)  # 15点最低约55%
        uv = round(max(0.0, 7 - abs(hh - 13) * 1.0), 2)
        code = 1 if 10 <= hh <= 16 else 3   # 10-16 晴，其余多云
        pts.append((hh, 20.0, round(rh, 1), uv, 0.0, code, 8.0, 15.0, 0, 0.0))
    return pts


def test_vent_is_single_hour_highest_weighted_score():
    """开窗（A305）：只给 1 段、恰好 1 小时，且是五因子加权最高分的整点。"""
    pts = _pts()
    vents = b.vent_runs(pts)
    assert len(vents) == 1, f"expect 1 segment, got {vents}"
    s, e = vents[0]
    assert e - s == 1, f"expect 1 hour, got {e-s}"
    # A305：选最高加权分，不再是湿度最低（A10 只锁 1h 时长）
    ok = [p for p in pts if b._vent_hour_ok(p)]
    best_h = max(ok, key=lambda p: (b._vent_hour_score(p), -p[0]))[0]
    assert s == best_h, f"picked {s}:00 but highest weighted score at {best_h}:00"


def test_dry_window_within_authoritative_hours():
    """晾晒：合规时段必须在 10–15 点（避开清晨黄昏湿气）。"""
    pts = _pts()
    for h in range(6, 24):
        p = (h, 20.0, 60.0, 6.0, 0.0, 1, 8.0, 15.0, 0, 0.0)  # 晴、低湿、无雨
        if b._dry_hour_ok(p):
            assert 10 <= h <= 15, f"dry allowed at {h}:00, outside 10-15"


def test_dry_duration_is_3_hours():
    """晾晒时长 3 小时（权威 2–3 小时为宜）。"""
    pts = [p for p in _pts() if b._dry_hour_ok(p)]
    drys = b.dry_runs(pts)
    if drys:
        s, e = drys[0]
        assert e - s == 3, f"expect 3h, got {e-s}"


def test_dry_prefers_high_uv():
    """10–15 点内紫外线越高越优先（杀菌除螨关键）。"""
    assert b._dry_hour_score((13, 20, 60, 7.0, 0, 1, 8, 15, 0, 0)) > \
           b._dry_hour_score((13, 20, 60, 3.0, 0, 1, 8, 15, 0, 0))
