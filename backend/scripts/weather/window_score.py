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
    # A304/A63：us_aqi 等新增字段在旧缓存/测试 fake hourly 中可能缺失，
    # 按 None 中性处理，不抛 KeyError（有值时行为完全不变）。
    series = h.get(key)
    if series is None:
        return None
    pts = [(a, series[i]) for a, i in ts if series[i] is not None]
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


def aqi_score(v):
    """空气质量分档（A304 新增）：骑行通气量大，污染天呼吸暴露显著更高。

    权威口径：AQI≤50 优 / 50–100 良 / 100–150 轻度污染 / >150 不宜户外运动。
    AQI 缺失（A63）按中性 70 处理，不臆造也不惩罚。
    """
    if v is None:
        return 70.0
    if v <= 50:
        return 100.0
    if v <= 100:
        return 100.0 - (v - 50) * 0.6          # 50→100, 100→70
    if v <= 150:
        return 70.0 - (v - 100) * 0.8          # 100→70, 150→30
    return 20.0                                 # >150 重度污染，窗口另行按 high 风险扣 40


def score_window(h, date, start_float, scale=None):
    keys = ["temperature_2m", "apparent_temperature", "relative_humidity_2m", "uv_index",
            "wind_speed_10m", "wind_gusts_10m", "precipitation_probability", "surface_pressure",
            "us_aqi"]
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
    # A304 舒适档校准：权威骑行舒适 10–22℃，旧档 18–26℃ 偏暖、把 15–18℃ 黄金段打成 65 分。
    s_temp = band_soft(avg["temperature_2m"], [(15, 25, 100), (10, 15, 75), (25, 30, 55)], 20.0)
    # 体感已含气温+风+湿度，与气温高度相关；旧版二者合计 0.42 重复计分，A304 降为辅助。
    s_feel = band_soft(avg["apparent_temperature"], [(12, 26, 100), (8, 12, 60), (26, 30, 60)], 18.0)
    # 湿度：权威（中国气象局/百度健康）40–60% 最佳，<30% 黏膜干燥呼吸不适、
    # >70% 汗蒸发受阻——是钟形（中间最优），不是越低越好。
    # A304c：旧档 35–70 满分区 + 35 以下直接 20 分，造成 30%(20分)→35%(95分)断崖。
    # 补 25–35 渐变档 70 分（偏干但仍可接受），消除断崖；理想 50 不变。
    s_rh = band_soft(avg["relative_humidity_2m"],
                     [(40, 60, 100), (25, 40, 70), (60, 70, 85), (70, 85, 55), (85, 101, 20)], 50.0)
    # UV 只作防晒提醒、不主导窗口：舒适时段（气温/湿度/风）当天不可复得，
    # 而紫外线可用防晒霜/帽子/防晒服对冲。故 2026-11-26 取消"正午额外打折"
    # 与"缺失保守折算"，仅保留极小权重做兜底（强 UV 略有偏好，绝不搬走窗口）。
    # A304c：理想值 1.0→0.0（UV 越低越无需防晒，0 应满分；旧值让 1 比 0 高 4 分，
    # 方向反了）。权重仍 0.03，分差 ≤0.12 不搬窗口。
    s_uv = band_soft(avg["uv_index"], [(0, 3, 100), (3, 5, 70), (5, 8, 40)], 0.0)
    # 骑行风阻 ∝ 相对风速²，逆风伤害远大于顺风收益（A304b 用户纠正）：
    # 风速越低越好——Beaufort 0 级无风最优，1 级微风(1–5km/h)逆风损失仅 ≤3km/h，
    # 5 级(29–38km/h)已是 hard work。旧代码理想值 6.0 违背此物理事实。
    # 用连续单调递减（不用 band_soft 分档，避免档间基准分倒挂）：
    # 每 1km/h 扣 3 分，0→100 / 5→85 / 10→70 / 20→40 / 30→10 / ≥34→0。
    _wind = avg["wind_speed_10m"]
    s_wind = 100.0 if _wind is None else max(0.0, 100.0 - 3.0 * _wind)
    if avg["wind_gusts_10m"] is not None and avg["wind_gusts_10m"] > 40:
        s_wind = min(s_wind, 35)
    # 概率用连续扣分，避免"19% 和 39% 同分"这种台阶式失真
    pop = avg["precipitation_probability"]
    s_pop = 100.0 if pop is None else max(0.0, 100.0 - 1.6 * pop)
    # AQI（A304 新增）：逐小时预报 AQI 入分；>150 另在 window_risk 判 high 扣 40。
    s_aqi = aqi_score(avg.get("us_aqi"))

    # A304 权重：温感去重（temp .24→.19 / feel .18→.08，合计 .42→.27），
    # 气压 .03 移除（1.5h 压差对骑行体感影响微弱），释放额度给 AQI .10。
    # 归一化到 1.00：UV 固定 .03（守卫锁 ≤2.5 分差，绝不放大），
    # 其余六项 .19+.08+.16+.21+.13+.10=.87 按比例缩放至 .97。
    _raw = {"temp": .19, "feel": .08, "rh": .16, "uv": .03,
            "wind": .21, "pop": .13, "aqi": .10}
    _scale = 0.97 / sum(v for k, v in _raw.items() if k != "uv")
    weights = {k: (v if k == "uv" else round(v * _scale, 4)) for k, v in _raw.items()}
    comps = {"temp": s_temp, "feel": s_feel, "rh": s_rh, "uv": s_uv,
             "wind": s_wind, "pop": s_pop, "aqi": s_aqi}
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
    aqi = h.get("us_aqi") or [None] * n
    wet, pop_max, nmod, mm_max, aqi_max = False, 0.0, 0, 0.0, None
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
        if aqi[i] is not None:
            aqi_max = max(aqi_max or 0, float(aqi[i]))
    # A304：AQI>150 重度污染直接判 high（与权威"雾霾天不宜户外运动"一致）。
    if wet or (aqi_max is not None and aqi_max > 150) \
            or pop_max >= POP_HIGH or nmod >= 2 or mm_max >= 0.5:
        level = "high"
    elif pop_max >= POP_MID or nmod == 1 or mm_max >= MODELS_WET:
        level = "mid"
    else:
        level = "low"
    return {"wet": wet, "pop": pop_max, "nmod": nmod, "mm": mm_max,
            "aqi": aqi_max, "level": level}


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
    """[(hour, temp, rh, uv, pop, code, wind, gust, nmod, mm, aqi)]，空值已滤除。

    nmod = 该小时有几个全球模式报雨；mm = 六模式降水量中位数。
    aqi = 逐小时 US AQI（A304 新增，col10）；缺失为 None，评分层中性处理。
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
                h.get("precipitation", [None] * len(h["time"]))[i],
                h.get("us_aqi", [None] * len(h["time"]))[i]]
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


def _col_aqi(p):
    """AQI 列（col10）安全读取；旧 10 列元组视为无数据（A63 中性不臆造）。"""
    return p[10] if len(p) > 10 else None


# ---- A305 开窗五因子权重（用户 2026-12-21 拍板 A：空气/湿度/温度都要考虑）----
# 权威 9 条校验：空气/湿度/温度为主决策（25–30%），时段/风力为加分项（12/8%）。
# 关键纠正：风力从"否决项"改"加分项"——3–5 级风（12–29km/h）正是通风黄金条件
# （铜梁疾控：利扩散、雨雪后大风清洁空气；气象局：>6–7m/s 1 小时全换气）；
# 仅 >39km/h（6 级安全）才否决。A304 的 wind<=8.0 双重错（单位错+方向错）已废。
VENT_WEIGHTS = {"aqi": .30, "rh": .25, "temp": .25, "hour": .12, "wind": .08}


def vent_aqi_score(aqi):
    """空气质量为首要门槛：优满分、轻度降、>150 由门槛否决。缺失中性 70（A63）。"""
    if aqi is None:
        return 70.0
    if aqi <= 50:
        return 100.0
    if aqi <= 100:
        return 100.0 - (aqi - 50) * 0.6
    if aqi <= 150:
        return 70.0 - (aqi - 100) * 1.0
    return max(0.0, 20.0 - (aqi - 150) * 0.5)


def vent_rh_score(rh):
    """湿度钟形：40–60% 最优，>75% 湿气倒灌否决。缺失中性 60（A63）。"""
    if rh is None:
        return 60.0
    if 40 <= rh <= 60:
        return 100.0
    if 60 < rh <= 70:
        return 100.0 - (rh - 60) * 3
    if 70 < rh <= 75:
        return 70.0 - (rh - 70) * 6
    if rh > 75:
        return 0.0
    if 30 <= rh < 40:
        return 70.0 + (rh - 30) * 3
    return max(0.0, 40.0 - (30 - rh) * 3)


def vent_temp_score(t):
    """温度：18–26℃ 舒适，<5℃ 极低（避低温傍晚/夜间）。缺失中性 60（A63）。"""
    if t is None:
        return 60.0
    if 18 <= t <= 26:
        return 100.0
    if 15 <= t < 18:
        return 85.0 + (t - 15) * 5
    if 10 <= t < 15:
        return 60.0 + (t - 10) * 5
    if 5 <= t < 10:
        return 30.0 + (t - 5) * 6
    if 0 <= t < 5:
        return max(0.0, t * 6)
    if 26 < t <= 32:
        return 100.0 - (t - 26) * 5
    return max(0.0, 70.0 - (t - 32) * 5)


def vent_hour_bonus(h):
    """时段加分：10/15 点黄金(100)、8–11/13–16 优(90)、18 后骤降(20)、清晨逆温(30)。"""
    if h in (10, 15):
        return 100.0
    if 8 <= h <= 11 or 13 <= h <= 16:
        return 90.0
    if 11 < h < 13:
        return 70.0
    if 6 <= h < 8:
        return 30.0
    if 16 < h <= 18:
        return 50.0
    if 18 < h <= 23:
        return 20.0
    return 0.0


def vent_wind_score(w):
    """风力加分：5–20km/h 黄金通风(100)、静风换气慢、29–39 低分。缺失中性 70（A63）。"""
    if w is None:
        return 70.0
    if 5 <= w <= 20:
        return 100.0
    if 20 < w <= 29:
        return 100.0 - (w - 20) * 2.2
    if 0 <= w < 5:
        return 60.0 + w * 8
    if 29 < w <= 39:
        return max(0.0, 30.0 - (w - 29) * 2)
    return 0.0


def _vent_hour_ok(p):
    """A305 硬门槛：湿度>75（湿气倒灌）/AQI>150（污染）/风>39（6级安全）/有雨/概率≥40。

    A10 的 1 小时时长不变；但"只按最低湿度"的排序口径被用户拍板 A 的五因子取代。
    """
    aqi = _col_aqi(p)
    wind = p[6] if len(p) > 6 else None
    return (p[2] is not None and p[2] <= 75
            and (p[5] is None or p[5] < RAIN_CODE)
            and (p[4] or 0) < 40 and 7 <= p[0] <= 23
            and (aqi is None or aqi <= 150)
            and (wind is None or wind <= 39.0))


def _vent_hour_score(p):
    """A305 五因子加权：空气30% + 湿度25% + 温度25% + 时段12% + 风力8%。"""
    aqi = _col_aqi(p)
    wind = p[6] if len(p) > 6 else None
    return (VENT_WEIGHTS["aqi"] * vent_aqi_score(aqi)
            + VENT_WEIGHTS["rh"] * vent_rh_score(p[2] if len(p) > 2 else None)
            + VENT_WEIGHTS["temp"] * vent_temp_score(p[1] if len(p) > 1 else None)
            + VENT_WEIGHTS["hour"] * vent_hour_bonus(p[0])
            + VENT_WEIGHTS["wind"] * vent_wind_score(wind))


def _dry_hour_ok(p):
    # 权威：螨虫适宜湿度 70–75%，>75% 越晒越潮；雾霾天污染物附着被褥不宜晾晒。
    # 只在 10–15 点有日照时晾晒；AQI>150 否决（缺失中性放行）。
    aqi = _col_aqi(p)
    return (p[5] in SUNNY_CODES and p[2] is not None and p[2] < 75
            and (p[4] or 0) < 30 and 10 <= p[0] <= 15
            and (aqi is None or aqi <= 150))


def _dry_hour_score(p):
    """10–15 点内紫外线是杀菌除螨关键，权重高于湿度（该窗口湿度差异很小）。"""
    rh = p[2] if p[2] is not None else 90
    uv = p[3] if p[3] is not None else 0
    return (60 - rh) + 4.0 * min(uv, 9)


# ---- 不建议原因必须取真实未达标门槛，不得把任意失败一律写成“湿度偏高” ----
# 2026-12-29 实报：AQI 161、日均 RH 51.1%、白天 10–16 时 RH 46–50%，卡片却写
# “湿度偏高（51%）返潮 / 湿度偏高不易晾干”。51% 在骑行/运动理想 40–60% 内，
# 也远低于既有 75% 通风/晾晒上限。评分门槛不改，只把说明改成实际失败项。
def _vent_hour_blockers(p):
    """开窗单小时未过哪些硬门槛；代码与 _vent_hour_ok 一一对应。"""
    out = set()
    rh = p[2] if len(p) > 2 else None
    if rh is None:
        out.add("data")
    elif rh > 75:
        out.add("humidity")
    code = p[5] if len(p) > 5 else None
    if code is not None and code >= RAIN_CODE:
        out.add("rain")
    if (p[4] or 0) >= 40:
        out.add("rain_risk")
    if not 7 <= p[0] <= 23:
        out.add("time")
    aqi = _col_aqi(p)
    if aqi is not None and aqi > 150:
        out.add("pollution")
    wind = p[6] if len(p) > 6 else None
    if wind is not None and wind > 39.0:
        out.add("wind")
    return out


def vent_block_code(pts, observed_aqi=None):
    """返回不建议开窗的首个真实阻塞码；有可用小时且无实况污染时返回 None。

    展示基准的实况 AQI>=150 与原有报告覆写一致，优先于逐时模型（避免报告顶部
    已写161中度污染，却仍说可开窗）。其余只读逐时门槛，不改评分/权重/门槛。
    """
    if observed_aqi is not None and observed_aqi >= 150:
        return "pollution"
    cand = [p for p in pts if 7 <= p[0] <= 23]
    if not cand:
        return "data"
    blocked = []
    for p in cand:
        why = _vent_hour_blockers(p)
        if not why:
            return None
        blocked.append(why)
    common = set.intersection(*blocked)
    for key, label in (("rain", "rain"), ("rain_risk", "rain_risk"), ("pollution", "pollution"),
                       ("humidity", "humidity"), ("wind", "wind"), ("time", "time"), ("data", "data")):
        if key in common:
            return label
    if all(rs & {"rain", "rain_risk"} for rs in blocked):
        return "rain"
    if all(rs == {"data"} for rs in blocked):
        return "data"
    return "mixed"


def _dry_hour_blockers(p):
    """晾晒单小时未过哪些硬门槛；代码与 _dry_hour_ok 一一对应。"""
    out = set()
    if not 10 <= p[0] <= 15:
        out.add("time")
    code = p[5] if len(p) > 5 else None
    if code is None or code not in SUNNY_CODES:
        out.add("sun")
    rh = p[2] if len(p) > 2 else None
    if rh is None:
        out.add("data")
    elif rh >= 75:
        out.add("humidity")
    if (p[4] or 0) >= 30:
        out.add("rain_risk")
    aqi = _col_aqi(p)
    if aqi is not None and aqi > 150:
        out.add("pollution")
    return out


def dry_block_code(pts, observed_aqi=None):
    """返回不建议晾晒的首个真实阻塞码；有连续3小时合格窗口时返回 None。"""
    if observed_aqi is not None and observed_aqi > 150:
        return "pollution"
    cand = [p for p in pts if 10 <= p[0] <= 15]
    if not cand:
        return "data"
    ok_hours, blocked = set(), []
    for p in cand:
        why = _dry_hour_blockers(p)
        if why:
            blocked.append(why)
        else:
            ok_hours.add(p[0])
    if any({h, h + 1, h + 2} <= ok_hours for h in range(10, 14)):
        return None
    if ok_hours and blocked:
        return "persistence"
    common = set.intersection(*blocked)
    for key, label in (("rain_risk", "rain_risk"), ("rain", "rain"), ("pollution", "pollution"),
                       ("humidity", "humidity"), ("sun", "sun"), ("time", "time"), ("data", "data")):
        if key in common:
            return label
    return "mixed"


def vent_runs(pts):
    """开窗通风：A305 五因子加权取最高分的 1 小时（A10 时长 1h 不变）。

    空气30/湿度25/温度25/时段12/风力8；风力是加分项不是否决项。
    同分取较早小时（确定性，便于复现）。返回恰好 1 段、每段 1 小时。
    """
    ok = [p for p in pts if _vent_hour_ok(p)]
    if not ok:
        return []
    best = max(ok, key=lambda p: (_vent_hour_score(p), -p[0]))
    return [(best[0], best[0] + 1)]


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

def ride_thermal(temp, feel, wind):
    """A317 骑行冷热分级：气温 + 气象体感 + NWS 骑行风寒，三因子取最冷者。

    权威依据（2026-12-22 全网检索）：
      - 中国气象局：骑行风寒效应使体感低于气温；5–15℃ 长袖抓绒，-5℃ 以下不建议长途。
      - NWS/加拿大风寒指数：Tuc = 13.12 + 0.6215T − 11.37V^0.16 + 0.3965·T·V^0.16
        （V km/h）；骑行自身产生约 20km/h 相对风，故有效风速 = 环境风 + 20。
      - Steadman 体感公式：时速每 +10km 体感再降约 2℃。
    气温一票否决：min(气温, 气象体感, NWS风寒) 保证低温不被湿度/防晒抬分稀释。
    分级：<8 不建议 / 8–12 谨慎 / ≥12 适宜；<17 附「偏凉」提示。
    任一输入缺失时退化为 min(可用项)，全缺返回 None（由调用方按无处理）。
    """
    vals = [v for v in (temp, feel) if v is not None]
    if temp is not None and wind is not None:
        v = max(0.0, float(wind)) + 20.0
        vals.append(13.12 + 0.6215 * temp - 11.37 * (v ** 0.16)
                    + 0.3965 * temp * (v ** 0.16))
    if not vals:
        return None
    eff = min(vals)
    level = 0 if eff < 8 else (1 if eff < 12 else 2)   # 0 不建议 / 1 谨慎 / 2 适宜
    return {"effective": round(eff, 1), "level": level,
            "cool_tip": eff < 17.0, "wind_chill": round(vals[-1], 1) if len(vals) > len([v for v in (temp, feel) if v is not None]) else None}


def build_advice(pts):
    day_rh = avg_range(pts, 7, 19, 2)
    day_pop = avg_range(pts, 7, 19, 4)
    # A347（2026-12-26 v250 发布门禁实测）：先量化到报告/计划展示的 1 位小数，
    # 再用同一个 uv_max 做阴天否决。旧逻辑用原始 float 判 <2.0，计划再 round(…,1)：
    # 原始 1.96 会落盘成 2.0 却仍判 overcast=True，计划层守卫与用户看到的摘要自相矛盾。
    raw_uv_max = max([p[3] for p in pts if p[3] is not None] or [0])
    uv_max = round(raw_uv_max, 1)
    rh_noon = avg_range(pts, 11, 16, 2)
    codes = [p[5] for p in pts if 10 <= p[0] <= 15 and p[5] is not None]
    sunny = any(c in SUNNY_CODES for c in codes)
    # A314b（2026-12-22 复发）：UV>=2 是直射日照的硬证据（A314 已确立）。
    # 天气码两源同为 3 时 reconcile 的「骑行有晴码」前提不成立 → 旧逻辑仍判
    # overcast=True → 文案「全天阴天，无直射日照」与 UV 柱冲突。判定层必须
    # 用 UV 否决 overcast，不能只靠同源纠偏（纠偏只覆盖两源不一致的场景）。
    overcast = bool(codes) and all(c == 3 for c in codes) and uv_max < 2.0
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

