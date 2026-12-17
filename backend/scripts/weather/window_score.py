#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""窗口评分层（骑行 / 开窗 / 晾晒）。

从 build_report.py 拆出（2026-12-01），只移动代码、不改业务逻辑。
"""
import datetime
import weather_data as wd
from weather_data import (MEALS, BUFFER, CHART_HOURS, RAIN_CODE, SUNNY_CODES,
                          POP_MID, POP_HIGH, MODELS_WET, CMA_RAIN_WORDS)

# ---------- 评分 ----------
def _timescale(h, date):
    """返回 [(小时浮点, 索引)]，跨日到次日 03:00，便于窗口跨越午夜。"""
    d2 = (datetime.date.fromisoformat(date) + datetime.timedelta(days=1)).isoformat()
    ts = []
    for i, x in enumerate(h["time"]):
        if x.startswith(date):
            ts.append((int(x[11:13]) + int(x[14:16]) / 60.0, i))
        elif x.startswith(d2) and int(x[11:13]) < 3:
            ts.append((24 + int(x[11:13]) + int(x[14:16]) / 60.0, i))
    return ts


def interp(h, date, tstr, key, scale=None):
    hh, mm = map(int, tstr.split(":"))
    t = hh + mm / 60.0
    ts = scale if scale is not None else _timescale(h, date)
    pts = [(a, h[key][i]) for a, i in ts if h[key][i] is not None]
    pts.sort()
    if not pts:
        return None
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t0 <= t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def band(v, ranges):
    if v is None:
        return 40
    for lo, hi, s in ranges:
        if lo <= v <= hi:
            return s
    return 20


def band_soft(v, ranges, ideal, span=6.0):
    """分段打分 + 档内连续微调。

    band() 把整个舒适档视为同分（例如 18.9℃ 与 19.1℃ 都是 100），
    导致真正更优的时段被"同分取早"规则埋没。此函数在命中档位内，
    按 v 距理想值 ideal 的远近做线性微调：越接近 ideal 越接近满分，
    档内最多回调 span 分；跨档或空值行为与 band() 完全一致。
    """
    if v is None:
        return 40
    for lo, hi, s in ranges:
        if lo <= v <= hi:
            half = (hi - lo) / 2.0
            if half <= 0:
                return s
            proximity = 1.0 - min(1.0, abs(v - ideal) / half)
            return s - span * (1.0 - proximity)
    return 20


def score_window(h, date, start_float, scale=None):
    keys = ["temperature_2m", "apparent_temperature", "relative_humidity_2m", "uv_index",
            "wind_speed_10m", "wind_gusts_10m", "precipitation_probability", "surface_pressure"]
    samples = []
    for k in range(4):
        tt = start_float + k * 0.5
        sh = int(tt)
        sm = int(round((tt - sh) * 60))
        lbl = f"{sh:02d}:{sm:02d}"
        samples.append({key: interp(h, date, lbl, key, scale) for key in keys})
    avg = {}
    for key in samples[0]:
        vals = [s[key] for s in samples if s[key] is not None]
        avg[key] = sum(vals) / len(vals) if vals else None

    # 档内连续微调：舒适区内也区分"更优"与"够好"，避免整段同分把最优窗口埋没。
    # ideal 取各档内对骑行最舒适的目标值（气温偏暖、湿度偏低、风偏小）。
    s_temp = band_soft(avg["temperature_2m"], [(18, 26, 100), (15, 18, 65), (26, 30, 65)], 22.0)
    s_feel = band_soft(avg["apparent_temperature"], [(15, 28, 100), (12, 15, 55), (28, 32, 55)], 21.0)
    s_rh = band_soft(avg["relative_humidity_2m"], [(0, 70, 100), (70, 85, 60), (85, 101, 20)], 45.0)
    # UV 只作防晒提醒、不主导窗口：舒适时段（气温/湿度/风）当天不可复得，
    # 而紫外线可用防晒霜/帽子/防晒服对冲。故 2026-11-26 取消"正午额外打折"
    # 与"缺失保守折算"，仅保留极小权重做兜底（强 UV 略有偏好，绝不搬走窗口）。
    s_uv = band_soft(avg["uv_index"], [(0, 3, 100), (3, 5, 70), (5, 8, 40)], 1.0)
    # 骑行风阻随风速上升，微风最佳：舒适档(5-20)内理想值取偏低端 6.0
    s_wind = band_soft(avg["wind_speed_10m"], [(5, 20, 100), (0, 5, 50), (20, 25, 70), (25, 200, 20)], 6.0)
    if avg["wind_gusts_10m"] is not None and avg["wind_gusts_10m"] > 40:
        s_wind = min(s_wind, 35)
    # 概率用连续扣分，避免"19% 和 39% 同分"这种台阶式失真
    pop = avg["precipitation_probability"]
    s_pop = 100.0 if pop is None else max(0.0, 100.0 - 1.6 * pop)
    p0, p1 = samples[0]["surface_pressure"], samples[-1]["surface_pressure"]
    dp = abs(p1 - p0) if (p0 is not None and p1 is not None) else 0
    s_press = 100 if dp <= 1 else (70 if dp <= 3 else 30)

    # 舒适度四项（temp/feel/rh/wind）合计 0.81 主导；UV 降至 0.03 仅兜底。
    weights = {"temp": .24, "feel": .18, "rh": .18, "uv": .03, "wind": .21, "pop": .13, "press": .03}
    comps = {"temp": s_temp, "feel": s_feel, "rh": s_rh, "uv": s_uv,
             "wind": s_wind, "pop": s_pop, "press": s_press}
    return sum(weights[k] * comps[k] for k in weights), avg


def meal_ok(start_float):
    e = start_float + 1.5
    for ms, me in MEALS:
        if start_float < me and e > ms:
            return False
        if me <= start_float < me + BUFFER:
            return False
    return True


def fmt(sf):
    hh = int(sf)
    mm = int(round((sf - hh) * 60))
    if mm == 60:
        hh, mm = hh + 1, 0
    return f"{hh:02d}:{mm:02d}"


def cma_for(date):
    """中央气象台惠阳站对该日的站预报（晴雨文本、气温、日降水量）。"""
    for d in (wd.LAST_CMA or {}).get("detail") or []:
        if d.get("date") != date:
            continue
        day = ((d.get("day") or {}).get("weather")) or {}
        night = ((d.get("night") or {}).get("weather")) or {}
        dt, nt = day.get("info") or "", night.get("info") or ""
        try:
            precip = float(d.get("precipitation") or 0)
        except (TypeError, ValueError):
            precip = 0.0
        return {"day": dt, "night": nt,
                "rain": any(w in dt + nt for w in CMA_RAIN_WORDS),
                "precip": precip, "tmax": day.get("temperature"),
                "tmin": night.get("temperature"),
                "publish": (wd.LAST_CMA or {}).get("publish", "")}
    return None


def model_precip_mm(pts):
    """6 个全球模式合计降水量（mm）。源分歧判定与正文文案共用，避免两处各自漂移。"""
    return sum(p[9] or 0 for p in pts if p[9] is not None)


def is_source_conflict(cma, pts, nmod_max):
    """台站报雨但多数模式报干时判为源分歧（阈值与日报/提醒共用）。

    抽成公共函数，避免日报与出发提醒两处阈值各自漂移。
    """
    model_mm = model_precip_mm(pts)
    return bool(cma and cma["rain"] and model_mm < 2.0 and (nmod_max or 0) <= 1)


def window_risk(h, date, start_float):
    """窗口降水风险：天气码 / 报雨模式数 / 降水概率 / 模式降水量，四项取最坏值。

    只看天气码会漏掉两类情况：模式一致报干但概率仍高、以及零星小雨。
    因此概率和"几个模式报雨"都要进判定，而不是只当一个小权重加分项。
    """
    idx = {t: i for i, t in enumerate(h["time"])}
    n = len(h["time"])
    pop = h.get("precipitation_probability") or [None] * n
    mods = h.get("rain_models") or [0] * n
    mm = h.get("precipitation") or [None] * n
    codes = h.get("weather_code") or [None] * n
    wet, pop_max, nmod, mm_max = False, 0.0, 0, 0.0
    for k in range(4):
        hh = int(start_float + k * 0.5)
        i = idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        c = codes[i]
        if c is not None and c >= RAIN_CODE:
            wet = True
        if pop[i] is not None:
            pop_max = max(pop_max, float(pop[i]))
        nmod = max(nmod, mods[i] or 0)
        if mm[i] is not None:
            mm_max = max(mm_max, float(mm[i]))
    if wet or pop_max >= POP_HIGH or nmod >= 2 or mm_max >= 0.5:
        level = "high"
    elif pop_max >= POP_MID or nmod == 1 or mm_max >= MODELS_WET:
        level = "mid"
    else:
        level = "low"
    return {"wet": wet, "pop": pop_max, "nmod": nmod, "mm": mm_max, "level": level}


RISK_PENALTY = {"high": 40.0, "mid": 12.0, "low": 0.0}


def pick_windows(h, date):
    scale = _timescale(h, date)
    cands = []
    start = 5.5
    while start <= 21.5:
        if meal_ok(start):
            sc, avg = score_window(h, date, start, scale)
            risk = window_risk(h, date, start)
            sc -= RISK_PENALTY[risk["level"]]
            cands.append((sc, start, start + 1.5, avg, risk["wet"], risk))
        start += 0.5
    # 分数优先；完全同分时取更接近午后体感优选带（14:00）的窗口，而不是一味取更早。
    #  Secondary key = -|start-14|: 14:00 优先，依次向两侧展开，结果仍可复现。
    cands.sort(key=lambda x: (-x[0], -abs(x[1] - 14.0), x[1]))
    if not cands:
        return None, None, None

    # 低风险窗口优先；一个都没有时才退到中风险，并在卡片上标出降水概率
    clean = [c for c in cands if c[5]["level"] == "low"]
    pool = clean or [c for c in cands if c[5]["level"] == "mid"] or cands
    best = pool[0]
    # 次选要跟最佳明显错开，且不能是同级别里更差的高风险时段
    sec_pool = [c for c in cands if c[1] != best[1] and c[5]["level"] != "high"] \
        or [c for c in cands if c[1] != best[1]]
    second = None
    for gap in (3.0, 2.0, 1.5):
        for c in sec_pool:
            if abs(c[1] - best[1]) >= gap:
                second = c
                break
        if second:
            break
    return best, second, cands


def day_stats(h, date):
    """[(hour, temp, rh, uv, pop, code, wind, gust, nmod, mm)]，空值已滤除。

    nmod = 该小时有几个全球模式报雨；mm = 六模式降水量中位数。
    """
    idx = {t: i for i, t in enumerate(h["time"])}
    pts = []
    for hh in CHART_HOURS:
        i = idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        row = [hh] + [h[k][i] for k in
                      ("temperature_2m", "relative_humidity_2m", "uv_index",
                       "precipitation_probability", "weather_code",
                       "wind_speed_10m", "wind_gusts_10m")]
        row += [h.get("rain_models", [0] * len(h["time"]))[i],
                h.get("precipitation", [None] * len(h["time"]))[i]]
        if row[1] is None:
            continue
        pts.append(tuple(row))
    return pts


def avg_range(pts, a, b, col):
    vals = [p[col] for p in pts if a <= p[0] < b and p[col] is not None]
    return sum(vals) / len(vals) if vals else None


def hour_runs(pts, pred, min_len=2):
    """把满足条件的连续整点合并为 [(起, 止+1), ...]。"""
    runs, cur = [], None
    for p in pts:
        if pred(p):
            if cur is None:
                cur = [p[0], p[0] + 1]
            elif p[0] == cur[1]:
                cur[1] = p[0] + 1
            else:
                runs.append(tuple(cur))
                cur = [p[0], p[0] + 1]
        else:
            if cur:
                runs.append(tuple(cur))
                cur = None
    if cur:
        runs.append(tuple(cur))
    return [(a, b) for a, b in runs if b - a >= min_len]


def _trim_run(pts, a, b, score, length):
    """在连续合规段 [a,b) 内裁出得分最高的 length 小时子段。"""
    byhour = {p[0]: p for p in pts}
    L = min(length, b - a)
    best = None
    for s in range(a, b - L + 1):
        blk = [byhour.get(h) for h in range(s, s + L)]
        if any(x is None for x in blk):
            continue
        sc = sum(score(p) for p in blk) / L
        if best is None or sc > best[0]:
            best = (sc, s, s + L)
    return best


def _pick_segments(pts, ok, score, length, want=2):
    out = []
    for a, b in hour_runs(pts, ok, 2):
        t = _trim_run(pts, a, b, score, length)
        if t:
            out.append(t)
    out.sort(key=lambda x: -x[0])
    return [(s, e) for _, s, e in out[:want]]


def _vent_hour_ok(p):
    return (p[2] is not None and p[2] < 85
            and (p[5] is None or p[5] < RAIN_CODE)
            and (p[4] or 0) < 40 and 7 <= p[0] <= 23)


def _vent_hour_score(p):
    """只按湿度排序：面积小、只需短时换气，取当日湿度最低的那一刻。

    风/UV/时段奖励全部移除——用户明确不需要长时间通风，只要最低湿度 1 小时。
    """
    rh = p[2] if p[2] is not None else 100
    return 100.0 - rh


def _dry_hour_ok(p):
    # 权威：清晨/黄昏湿气大，越晒越潮；只在 10–15 点有日照时晾晒
    return (p[5] in SUNNY_CODES and p[2] is not None and p[2] < 78
            and (p[4] or 0) < 30 and 10 <= p[0] <= 15)


def _dry_hour_score(p):
    """10–15 点内紫外线是杀菌除螨关键，权重高于湿度（该窗口湿度差异很小）。"""
    rh = p[2] if p[2] is not None else 90
    uv = p[3] if p[3] is not None else 0
    return (60 - rh) + 4.0 * min(uv, 9)


def vent_runs(pts):
    """开窗通风：只取当日湿度最低的 1 小时（面积小，无需长时间换气）。

    权威共识：通风换气不必长时间，低湿度时段短时开窗即可完成空气交换。
    返回最多 1 段、每段恰好 1 小时。
    """
    return _pick_segments(pts, _vent_hour_ok, _vent_hour_score, 1, want=1)


def dry_runs(pts):
    """晾晒棉被：权威建议 10:30–14:30 阳光足、湿度低时段晒 2–3 小时。

    央视网科普 / 光明网 / 科普中国 / 甘肃疾控共识：清晨黄昏湿气大越晒越潮；
    时长 2–3 小时为宜，超过 4 小时纤维断裂、保暖性下降；晒完先放凉再收纳。
    `_dry_hour_ok` 已限 10–15 点有日照，`length=3` 取最优连续 3 小时。
    """
    return _pick_segments(pts, _dry_hour_ok, _dry_hour_score, 3, want=1)


def rain_runs(pts):
    """有降水的连续整点，返回 [(起, 止+1), ...]。"""
    runs, cur = [], None
    for p in pts:
        wet = p[5] is not None and p[5] >= RAIN_CODE
        if wet:
            if cur is None:
                cur = [p[0], p[0] + 1]
            elif p[0] == cur[1]:
                cur[1] = p[0] + 1
            else:
                runs.append(tuple(cur))
                cur = [p[0], p[0] + 1]
        elif cur:
            runs.append(tuple(cur))
            cur = None
    if cur:
        runs.append(tuple(cur))
    return runs

def build_advice(pts):
    day_rh = avg_range(pts, 7, 19, 2)
    day_pop = avg_range(pts, 7, 19, 4)
    uv_max = max([p[3] for p in pts if p[3] is not None] or [0])
    rh_noon = avg_range(pts, 11, 16, 2)
    codes = [p[5] for p in pts if 10 <= p[0] <= 15 and p[5] is not None]
    sunny = any(c in SUNNY_CODES for c in codes)
    overcast = bool(codes) and all(c == 3 for c in codes)
    rain_hours = sum(1 for p in pts if p[5] is not None and p[5] >= RAIN_CODE and 7 <= p[0] < 19)
    dark_wet = any(p[5] is not None and p[5] >= RAIN_CODE and 10 <= p[0] <= 16 for p in pts)
    nmod_max = max([p[8] or 0 for p in pts if 7 <= p[0] < 19] or [0])

    vents = vent_runs(pts)
    drys = dry_runs(pts)
    # 有雨时段多、概率高、或半数以上模式报雨，都判为整体不宜
    ride_ok = not (rain_hours >= 4 or (day_pop is not None and day_pop >= 60) or nmod_max >= 3)
    return {"open_ok": bool(vents), "dry_ok": bool(drys), "ride_ok": ride_ok,
            "uv_max": uv_max, "sunny": sunny, "overcast": overcast,
            "day_rh": day_rh, "day_pop": day_pop, "rh_noon": rh_noon,
            "rain_hours": rain_hours, "dark_wet": dark_wet, "nmod_max": nmod_max,
            "vents": vents, "drys": drys, "rain_runs": rain_runs(pts)}


