#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build an HTML riding + home weather report and optionally email it.

数据层说明（2026-11 二次核实）
------------------------------
1. 分模型并发取数：Open-Meteo 把多个模型塞进一个请求时，服务端要串行算全部模型，
   7 模型 × 13 变量实测 37~44s。拆成单模型请求并发后，8 个请求墙钟约 6s。
2. 只有 6 个全球模型（0.25° 网格）在两站点间返回完全相同的值（实测差 0.0），
   因此只按骑行点取一次，居家中高层按气温直减率 -0.455℃（70m）换算，不再重复请求。
   但 best_match 用更细网格，两点会落到不同格点（实测温差 1.5℃、天气码差 48），
   所以 best_match 仍按站点分别取数——这是两站点间唯一的真实空间差异来源。
3. 连续量取 6 个全球模型的中位数；天气码 / 降水概率 / 紫外线 / 风向取该站点 best_match。
4. 实况校正：抓中央气象台惠阳站（VixPE）逐时观测估系统偏差，失败退回内置常量。
5. 降水与日照判断以 weather_code 为主；降水量另取 6 个全球模式，逐时统计"几个模式报雨"，
   作为降水一致度（rain_models），比单一 pop 字段可靠。
6. 台站交叉校验：nmc 的 predict.detail 给的是中央气象台本地网格的日预报（晴雨/气温/降水量）。
   全球模式对弱降水常报不出（实测 6 模式 0~0.9mm 而台站报"小雨"），因此台站报雨而模式全干时
   标记为源分歧，推荐窗口一律降级为"谨慎"，不出现"适宜"徽章。
7. 降水概率必须显式展示在推荐窗口上，且高概率窗口不得入选"干窗口"。
"""
import os
import json
import math
import time
import ssl
import argparse
import datetime
import statistics
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

BASE = os.path.dirname(os.path.abspath(__file__))
import sys  # noqa: E402
sys.path.insert(0, BASE)
import send_mail  # noqa: E402
import weather_gd  # noqa: E402  广东应急气象基准适配器（只读、可降级）

# ---------- 站点 ----------
RIDE = {"lat": 23.1100, "lon": 114.4200, "elev": 0, "name": "骑行点"}
HOME = {"lat": 23.1100, "lon": 114.4200, "elev": 70, "name": "居家点"}
# 居家两个逻辑点位：开窗在 高处 A（开窗点）（约 27m），晾晒在 高处 B（晾晒点）（70m）。
# 两者经纬度相同（广东气象按经纬度取数，只有 1 份），垂直订正分开。
HOME_VENT_ELEV = 27   # 高处 A（开窗点）中心约 27m（每层约 3m）

# 6 个全球模式（同一 0.25° 网格，两站点同格，只需取一次）
GLOBAL_MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless",
                 "jma_seamless", "ukmo_seamless", "meteofrance_seamless"]
# 全球模式提供的连续量（取中位数）；precipitation 额外用于"几个模式报雨"的一致度
GLOBAL_VARS = ["temperature_2m", "relative_humidity_2m", "apparent_temperature",
               "surface_pressure", "wind_speed_10m", "wind_gusts_10m", "precipitation"]
# 仅 best_match 提供、且需要按站点分别取的量
BM_VARS = ["weather_code", "precipitation_probability", "uv_index", "wind_direction_10m"]
# 空气质量（独立接口，两地同格只取一次）
AQ_VARS = ["us_aqi", "pm2_5", "ozone"]

# 高层相对海拔的气温直减率订正：0.0065 K/m
LAPSE = 0.0065
HOME_DZ = HOME["elev"] - RIDE["elev"]       # 高处 B（晾晒点） 70m（晾晒用）
DZ_TEMP = -LAPSE * HOME_DZ                  # ≈ -0.455℃
DZ_PRESS = -8.4                             # 70m 高度压差，约 -8.4 hPa
VENT_DZ = HOME_VENT_ELEV - RIDE["elev"]     # 高处 A（开窗点） 27m（开窗用）
VENT_DZ_TEMP = -LAPSE * VENT_DZ             # ≈ -0.176℃
VENT_DZ_PRESS = -8.4 * VENT_DZ / HOME_DZ    # 约 -3.2 hPa

_TMP = os.environ.get("WB_TMP_DIR") or "C:/tmp"
CACHE = os.path.join(_TMP, "wx_cache.json")
# 到点复核：早报生成后落一份"窗口计划快照"，复核脚本据此对比计划是否有变
PLAN_PATH = os.path.join(_TMP, "window_plan_{date}.json")

MEALS = [(11.0, 12.0), (18.0, 19.0)]
BUFFER = 1.0
CHART_HOURS = list(range(6, 23))
WEEK = ["一", "二", "三", "四", "五", "六", "日"]

# 预报天数：多取 1 天冗余，保证"未来 3 天窗口一览"在跨日/补跑时仍有 3 行数据
FORECAST_DAYS = 5

# 路线朝向：公开版不保留真实路段。该段沿海绿道整体呈西行走向，但两端村落精确坐标无法可靠核实，
# 故按"去程西行 / 返程东行"近似，并要求夹角余弦 |cos|>=0.5 才判顺风/顶风，其余一律归为侧风。
# 这样即便实际走向偏西南或偏西北 30~40°，结论也不会由顺风翻转成顶风。
ROUTE_OUT = 270.0
ROUTE_BACK = 90.0
WIND_AXIS_COS = 0.5
DIRS = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]

# 空气质量（CAMS 全球模式，网格约 40km，两点同格故只取一次）
AQ_URL = ("https://air-quality-api.open-meteo.com/v1/air-quality?"
          f"latitude={RIDE['lat']}&longitude={RIDE['lon']}"
          "&hourly=us_aqi,pm2_5,ozone&timezone=Asia%2FShanghai"
          f"&forecast_days={FORECAST_DAYS}")

# 实况校正默认值（惠阳站实测得出，抓取失败时使用）
DEFAULT_BIAS = {"temp": -1.2, "wind": 1.2}

# 不确定度
ERR_TEMP = 1.5
ERR_RH = 8
ERR_UV = 1.0

WMO = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
       51: "毛毛雨", 53: "小雨", 55: "中雨", 61: "小雨", 63: "中雨", 65: "大雨",
       80: "阵雨", 81: "阵雨", 82: "强阵雨", 95: "雷阵雨", 96: "雷阵雨", 99: "强雷暴"}
# 有直射日照的天气码（晾晒需要）
SUNNY_CODES = {0, 1, 2}
RAIN_CODE = 51

# 降水风险门槛：pop 与"几个模式报雨"任一超线即视为有雨风险
POP_MID = 40       # 概率 >= 40% 不能再当"干窗口"
POP_HIGH = 60      # 概率 >= 60% 直接高风险
MODELS_WET = 0.1   # 单模式单小时降水量超过该值算"该模式报雨"
CMA_RAIN_WORDS = ("雨", "雷", "雪", "冰雹", "阵性")


# ---------- 取数 ----------
def build_url(site, hourly, model):
    return ("https://api.open-meteo.com/v1/forecast?"
            f"latitude={site['lat']}&longitude={site['lon']}&elevation={site['elev']}"
            f"&hourly={','.join(hourly)}&models={model}"
            f"&timezone=Asia%2FShanghai&forecast_days={FORECAST_DAYS}")


def http_json(url, tries=1, timeout=12):
    ctx = ssl.create_default_context()
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa
            last = e
            time.sleep(1)
    raise last


def fetch_cma():
    """中央气象台惠阳站（VixPE）：逐时实况 + 7 日站预报文本；失败返回 None。

    实况用于偏差校正；predict.detail 是本地网格的日预报（晴雨 / 气温 / 降水量），
    要与全球模式做交叉校验——这是唯一能发现"模式偏干"的信号。
    """
    try:
        raw = http_json("http://www.nmc.cn/rest/weather?stationid=VixPE", timeout=8)
        d = raw["data"]
        return {"passed": d.get("passedchart") or [],
                "detail": d.get("predict", {}).get("detail") or [],
                "real": d.get("real") or {},
                "publish": d.get("predict", {}).get("publish_time") or ""}
    except Exception:  # noqa
        return None


def fetch_all(need_home=True, budget=22.0):
    """并发抓取，带总时长上限。单个请求超时不拖累整批，缺失的模型由剩余模型兜底。

    Open-Meteo 把多模型塞进一个请求要 37~44s（服务端串行计算），拆成单模型并发后
    正常网络下墙钟约 6s；但公网偶发握手超时，故设总预算，超出即用已有数据出报告。
    """
    tasks = [(f"g:{m}", build_url(RIDE, GLOBAL_VARS, m)) for m in GLOBAL_MODELS]
    tasks.append(("bm:ride", build_url(RIDE, BM_VARS, "best_match")))
    if need_home:
        tasks.append(("bm:home", build_url(HOME, BM_VARS, "best_match")))
    tasks.append(("aq", AQ_URL))    # 空气质量：独立接口，失败不影响主报告

    def run(item):
        key, url = item
        try:
            return key, http_json(url)
        except Exception as e:  # noqa
            print(f"fetch {key} failed: {type(e).__name__}")
            return key, None

    out = {}
    deadline = time.time() + budget
    ex = ThreadPoolExecutor(max_workers=len(tasks) + 1)
    try:
        futs = {ex.submit(run, t): t[0] for t in tasks}
        obs_f = ex.submit(fetch_cma)

        pending = set(futs)
        while pending:
            left = deadline - time.time()
            if left <= 0:
                break
            done, pending = wait(pending, timeout=left)
            for f in done:
                k, v = f.result()
                if v is not None:
                    out[k] = v

        # 第二轮：若有整轮掉队的模型且仍有余量，补拉一次
        missing = [t for t in tasks if t[0] not in out and t[0].startswith("g:")]
        if missing and time.time() < deadline - 2:
            futs2 = {ex.submit(run, t): t[0] for t in missing}
            done, _ = wait(set(futs2), timeout=max(1.0, deadline - time.time()))
            for f in done:
                k, v = f.result()
                if v is not None:
                    out[k] = v

        try:
            cma = obs_f.result(timeout=3)
        except Exception:  # noqa
            cma = None
        out["cma"] = cma
        out["obs"] = (cma or {}).get("passed", [])[:10] or None
    finally:
        ex.shutdown(wait=False)
    return out


def _median_series(cols, n):
    out = []
    for i in range(n):
        vals = [c[i] for c in cols if c[i] is not None]
        out.append(statistics.median(vals) if vals else None)
    return out


def _align_series(doc, times, key):
    """把 doc['hourly'][key] 按时间字符串对齐到 times，缺失填 None。"""
    if not doc:
        return [None] * len(times)
    h = doc.get("hourly", {}) or {}
    src_t, src_v = h.get("time") or [], h.get(key)
    if not src_t or not src_v:
        return [None] * len(times)
    m = {t: v for t, v in zip(src_t, src_v)}
    return [m.get(t) for t in times]


def build_hourly(raw, need_home):
    """把并发结果折叠成骑行的 hourly 字典，并按高程推导居家点。"""
    g = {k[2:]: v for k, v in raw.items() if k.startswith("g:") and v}
    bm_ride = raw.get("bm:ride")
    if not g and not bm_ride:
        raise RuntimeError("all model fetches failed")

    ref = next(iter(g.values()), None) or bm_ride
    times = list(ref["hourly"]["time"])
    n = len(times)

    ride = {"time": times}
    for v in GLOBAL_VARS:
        cols = [m["hourly"][v] for m in g.values() if v in m["hourly"]]
        ride[v] = _median_series(cols, n) if cols else [None] * n
    # 逐时统计"几个全球模式报雨"，作为降水一致度；比 best_match 的单一 pop 字段可靠
    pcols = [m["hourly"]["precipitation"] for m in g.values() if "precipitation" in m["hourly"]]
    ride["rain_models"] = (
        [sum(1 for c in pcols if c[i] is not None and c[i] > MODELS_WET) for i in range(n)]
        if pcols else [0] * n)
    for v in BM_VARS:
        col = (bm_ride or {}).get("hourly", {}).get(v)
        ride[v] = list(col) if col else [None] * n
    for v in AQ_VARS:
        ride[v] = _align_series(raw.get("aq"), times, v)

    home = {"time": times}
    for v in GLOBAL_VARS:
        if v in ("temperature_2m", "apparent_temperature"):
            home[v] = [(x + DZ_TEMP) if x is not None else None for x in ride[v]]
        elif v == "surface_pressure":
            home[v] = [(x + DZ_PRESS) if x is not None else None for x in ride[v]]
        else:
            home[v] = list(ride[v])
    bm_home = raw.get("bm:home") or bm_ride
    for v in BM_VARS:
        col = (bm_home or {}).get("hourly", {}).get(v)
        home[v] = list(col) if col else list(ride[v])
    for v in AQ_VARS:          # 空气质量网格约 40km，两点同格
        home[v] = list(ride[v])
    home["rain_models"] = list(ride["rain_models"])

    return ride, home, len(g)


# ---------- 实况偏差校正 ----------
def estimate_bias(ride_h, obs):
    """用实况对比同期预报估计系统偏差。返回 (bias_dict, 说明文本)。"""
    if not obs:
        return dict(DEFAULT_BIAS), "内置校正"

    tk = {t.replace("T", " ")[:13]: i for i, t in enumerate(ride_h["time"])}
    dts, wrs = [], []
    for p in obs:
        i = tk.get(p["time"][:13])
        if i is None:
            continue
        t_pred = ride_h["temperature_2m"][i]
        w_pred = ride_h["wind_speed_10m"][i]
        if t_pred is None:
            continue
        # bias = 实测 - 预报（即需要加上的修正量）
        dts.append(p["temperature"] - t_pred)
        if p.get("windSpeed") and w_pred and w_pred > 0.5:
            wrs.append(p["windSpeed"] * 3.6 / w_pred)

    if not dts:
        return dict(DEFAULT_BIAS), "内置校正"

    temp_bias = statistics.mean(dts)
    # 防止地点差异（淡水站 vs 海边）被当成模型误差放大
    temp_bias = max(-1.5, min(0.2, temp_bias))
    wind_f = statistics.mean(wrs) if wrs else DEFAULT_BIAS["wind"]
    wind_f = max(1.0, min(1.45, wind_f))
    return {"temp": temp_bias, "wind": wind_f}, f"惠阳站实况({len(dts)}h)"


def apply_bias(h, bias):
    for i in range(len(h["time"])):
        for k in ("temperature_2m", "apparent_temperature"):
            if h[k][i] is not None:
                h[k][i] += bias["temp"]
        for k in ("wind_speed_10m", "wind_gusts_10m"):
            if h[k][i] is not None:
                h[k][i] *= bias["wind"]


def nowcast(h, obs, date, now_f):
    """用最近一次实测锚定"现在"，返回 (温度残差, 现况说明)。

    日偏差已由 estimate_bias 按 10 小时均值校正过，这里只叠加"最近 1~2 小时"的
    实时残差（实测 - 已校正预报），并随时间线性衰减，避免与日均校正重复计数。
    """
    if not obs:
        return 0.0, None
    idx = {t.replace("T", " ")[:13]: i for i, t in enumerate(h["time"])}
    cand = []
    for p in obs:
        key = p["time"][:13]
        if not key.startswith(date):
            continue
        i = idx.get(key)
        if i is None:
            continue
        tp = h["temperature_2m"][i]
        if tp is None:
            continue
        age = now_f - int(key[11:13])
        if age < -0.5 or age > 3.5:
            continue
        cand.append((age, i, p, tp))
    if not cand:
        return 0.0, None

    cand.sort(key=lambda x: x[0])
    age, i, p, tp = cand[0]
    resid = max(-2.5, min(2.5, p["temperature"] - tp))
    decay = max(0.0, 1.0 - max(age, 0.0) / 4.0)   # 4 小时后不再采信
    hh = int(p["time"][11:13])
    rh = p.get("humidity")
    txt = f"惠阳站 {hh:02d} 时实测 {p['temperature']:.1f}℃"
    if rh is not None:
        txt += f"、湿度 {rh:.0f}%"
    return resid * decay, txt


# ---------- 取数入口 ----------
LAST_OBS = None      # 最近一次抓到的惠阳站逐时实况，供提醒做临近修正
LAST_CMA = None      # 中央气象台站预报（predict.detail），供源交叉校验
LAST_GD = None       # 广东应急气象基准（实况/AQI/分钟降水/逐时交叉验证）


def load_pair(offline=False, need_home=True):
    """返回 (ride_h, home_h, bias, note)。在线失败时回落到本地缓存。

    广东气象基准单独加载，失败不影响主链路；结果放 LAST_GD 供展示层交叉验证。
    """
    global LAST_OBS, LAST_CMA, LAST_GD
    try:
        LAST_GD = weather_gd.load(offline=offline, timeout=12)
    except Exception:  # noqa - 基准适配器永不中断主流程
        LAST_GD = None
    raw = None
    if not offline:
        try:
            raw = fetch_all(need_home)
            if not any(k.startswith("g:") and v for k, v in raw.items()) and not raw.get("bm:ride"):
                raw = None
        except Exception as e:  # noqa
            print("fetch failed, fallback cache:", e)
            raw = None

    if raw is None:
        if not os.path.exists(CACHE):
            raise SystemExit("无网络且无本地缓存，无法生成报告")
        with open(CACHE, "r", encoding="utf-8") as f:
            raw = json.load(f)

    ride_h, home_h, nmodel = build_hourly(raw, need_home)
    LAST_OBS = raw.get("obs")
    LAST_CMA = raw.get("cma")
    bias, note = estimate_bias(ride_h, raw.get("obs"))
    if nmodel < len(GLOBAL_MODELS):
        note = f"{note}·{nmodel}/{len(GLOBAL_MODELS)}模型"
    apply_bias(ride_h, bias)
    if need_home:
        apply_bias(home_h, bias)

    # 写缓存（保存未校正值，校正每次按最新实况重算）；离线调试不必回写
    if not offline:
        try:
            with open(CACHE, "w", encoding="utf-8") as f:
                json.dump(raw, f)
        except Exception:  # noqa
            pass
    if not need_home:
        home_h = ride_h
    return ride_h, home_h, bias, note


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
    for d in (LAST_CMA or {}).get("detail") or []:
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
                "publish": (LAST_CMA or {}).get("publish", "")}
    return None


def is_source_conflict(cma, pts, nmod_max):
    """台站报雨但多数模式报干时判为源分歧（阈值与日报/提醒共用）。

    抽成公共函数，避免日报与出发提醒两处阈值各自漂移。
    """
    model_mm = sum(p[9] or 0 for p in pts if p[9] is not None)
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


# ---------- 图表 ----------
def _lerp(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


def temp_color(v):
    t = max(0.0, min(1.0, (v - 12) / 10.0))
    if t < 0.6:
        return _hex(_lerp((96, 165, 250), (249, 115, 22), t / 0.6))
    return _hex(_lerp((249, 115, 22), (239, 68, 68), (t - 0.6) / 0.4))


def rh_color(v):
    t = max(0.0, min(1.0, (v - 45) / 25.0))
    return _hex(_lerp((186, 230, 253), (2, 132, 199), t))


def uv_color(v):
    t = max(0.0, min(1.0, v / 8.0))
    if t < 0.4:
        return _hex(_lerp((163, 230, 53), (250, 204, 21), t / 0.4))
    if t < 0.75:
        return _hex(_lerp((250, 204, 21), (249, 115, 22), (t - 0.4) / 0.35))
    return _hex(_lerp((249, 115, 22), (168, 85, 247), (t - 0.75) / 0.25))


def wind_color(v):
    t = max(0.0, min(1.0, v / 30.0))
    return _hex(_lerp((165, 243, 252), (8, 145, 178), t))


def pop_color(v):
    t = max(0.0, min(1.0, v / 100.0))
    return _hex(_lerp((226, 232, 240), (79, 70, 229), t))


def beaufort(kmh):
    th = [1, 6, 12, 20, 29, 39, 50, 62, 75, 89, 103, 118]
    for i, t in enumerate(th):
        if kmh < t:
            return i
    return 12


def bar_chart(pairs, vmin, vmax, colorfn, hmax=96, show_every=2):
    """pairs: [(hour, value)]，用行内高度画柱状图（QQ 邮箱会过滤 SVG）。"""
    if not pairs:
        return ""
    span = max(vmax - vmin, 1e-6)
    cells = []
    for hour, v in pairs:
        h = int(round((v - vmin) / span * (hmax - 10) + 10))
        h = max(10, min(hmax, h))
        lbl = f"{hour:02d}" if hour % show_every == 0 else ""
        cells.append(
            '<td valign="bottom" align="center" style="padding:0 1px;vertical-align:bottom;">'
            f'<div style="height:{h}px;background:{colorfn(v)};border-radius:3px 3px 0 0;"></div>'
            f'<div style="font-size:9px;color:#9aa7b8;height:13px;line-height:13px;">{lbl}</div>'
            '</td>')
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'style="table-layout:fixed;border-collapse:collapse;">'
            f'<tr>{"".join(cells)}</tr></table>')


def card(state, icon, title, main_txt, sub_txt):
    """单列两栏建议卡（邮件客户端唯一可靠布局：inline style + table）。

    2026-11-26 事故根因：旧版把三张卡做成 <td width="33.33%"> 三等分并排，
    手机窄屏上图标/标题/徽章全挤在左侧 1/3、右侧大片空白。昨天所谓"修好"
    只是往 <style> 里写了 grid 两栏规则 —— 但 QQ 邮箱/微信会整段剥离 <style>，
    所以邮件里从未生效，用户今天再次反馈。治本：模板本身用内联样式直接输出
    "整行卡片 + 左图标列 + 右内容列"，不依赖任何 <style>/媒体查询，邮件必现。
    返回 <tr>，三张卡由调用方逐行拼装，各自占满宽度。
    """
    if state == "warn":
        bg, tx, badge = "#fff7e6", "#b45309", "谨慎"
    elif state:
        bg, tx, badge = "#e7f8f0", "#0b9d6d", "适宜"
    else:
        bg, tx, badge = "#fdecec", "#d94848", "不建议"
    return (
        '<tr><td style="padding:0 0 10px;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="border-collapse:separate;border:1px solid #edf1f6;border-radius:12px;'
        'background:#fbfdff;">'
        '<tr>'
        # 左列：图标（固定窄列，避免内容被挤）
        '<td width="46" valign="top" style="padding:14px 0 14px 14px;">'
        f'<div style="font-size:22px;line-height:1.1;">{icon}</div>'
        '</td>'
        # 右列：标题+徽章一行，主文案、说明依次往下，铺满整行右侧
        '<td valign="top" style="padding:13px 14px 14px 0;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        f'<td align="left" style="font-size:13px;font-weight:700;color:#1f2a37;">{title}</td>'
        f'<td align="right" style="text-align:right;">'
        f'<span style="display:inline-block;padding:2px 8px;border-radius:999px;background:{bg};'
        f'color:{tx};font-size:11px;font-weight:700;white-space:nowrap;">{badge}</span>'
        '</td></tr></table>'
        f'<div style="font-size:14px;font-weight:700;color:#0f172a;margin-top:8px;'
        f'line-height:1.4;word-break:break-word;">{main_txt}</div>'
        f'<div style="font-size:11px;color:#7b8794;margin-top:4px;line-height:1.5;'
        f'word-break:break-word;">{sub_txt}</div>'
        '</td></tr></table></td></tr>'
    )


def wind_chill_offset(wind):
    """骑行自身产生约 15-20 km/h 相对风速，环境风越大体感越低。"""
    if wind is None:
        return 0.0
    if wind >= 28:
        return 3.5
    if wind >= 22:
        return 2.5
    if wind >= 16:
        return 1.5
    if wind >= 10:
        return 0.8
    return 0.0


def clothing(feel, night, wind=None):
    if feel is None:
        return "短裤", "白色长袖透气", "起步穿着，骑热可脱", "半指透气手套", "白色（无灯）"
    eff = feel - wind_chill_offset(wind)
    if eff < 12:
        pants, jersey, glove, coat = "加绒长裤", "白色长袖透气", "保暖手套", "全程穿着"
    elif eff < 16:
        pants, jersey, glove, coat = "加绒长裤", "白色长袖透气", "保暖手套", "全程穿着（骑热可敞开）"
    elif eff < 20:
        pants, jersey, glove, coat = "短裤", "白色长袖透气", "半指透气手套", "起步穿着，骑热可脱"
    elif eff < 24:
        pants, jersey, glove, coat = "短裤", "白色短袖", "半指透气手套", "可脱，备着防凉"
    else:
        pants, jersey, glove, coat = "短裤", "白色短袖", "半指透气手套", "可不带"
    helmet = "黑色（带夜灯）" if night else "白色（无灯）"
    return pants, jersey, coat, glove, helmet


def rng(v, err, unit="", digits=1):
    """把点估计变成区间文本。"""
    if v is None:
        return "-"
    return f"{v - err:.{digits}f}~{v + err:.{digits}f}{unit}"


def run_label(r):
    return f"{r[0]:02d}:00–{r[1]:02d}:00"


def pop_text(risk):
    """推荐窗口必须自带降水概率，不能再出现"推荐了却完全不提概率"。"""
    if not risk:
        return "降水概率 —"
    bits = []
    if risk.get("pop") is not None:
        bits.append(f"降水概率 {risk['pop']:.0f}%")
    if risk.get("nmod"):
        bits.append(f"{risk['nmod']}/{len(GLOBAL_MODELS)} 模式报雨")
    if risk["level"] == "high":
        bits.append("风险高")
    elif risk["level"] == "mid":
        bits.append("有风险")
    return " · ".join(bits) if bits else "降水概率 —"


# ---------- 风向 / 空气质量 / 降水时段 ----------
def dir_name(d):
    if d is None:
        return "-"
    return DIRS[int(((d + 22.5) % 360) // 45) % 8]


def wind_route(wind_dir, spd):
    """返回 (去程, 返程, 建议)；偏离主轴向的归为侧风。"""
    if wind_dir is None or spd is None:
        return None

    def tag(bearing):
        c = math.cos(math.radians(bearing - wind_dir))
        if c >= WIND_AXIS_COS:
            return "顶风"
        if c <= -WIND_AXIS_COS:
            return "顺风"
        return "侧风"

    o, b = tag(ROUTE_OUT), tag(ROUTE_BACK)
    if o == "顶风":
        advice = "先顶风出去、回程顺风，体力分配更合理"
    elif o == "顺风":
        advice = "去程轻松，回程顶风，注意预留体力"
    else:
        advice = "以侧风为主，沿海路段留神阵风扰动"
    return o, b, advice


def aqi_level(v):
    """US AQI 分级（阈值与国内 AQI 分级一致）。"""
    if v is None:
        return "-", "#7b8794"
    if v <= 50:
        return "优", "#0b9d6d"
    if v <= 100:
        return "良", "#2f6fb3"
    if v <= 150:
        return "轻度污染", "#b45309"
    if v <= 200:
        return "中度污染", "#c2410c"
    return "重度污染", "#991b1b"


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


def rain_text(pts):
    runs = rain_runs(pts)
    if not runs:
        return "全天无降水"
    names = {p[5] for p in pts if p[5] is not None and p[5] >= RAIN_CODE}
    txt = "、".join(f"{a:02d}–{b:02d} 时" for a, b in runs)
    label = WMO.get(max(names), "") if names else ""
    return f"{txt}（{label}）" if label else txt


def sun_protection_tip(uv):
    """紫外线只作防晒提醒，不影响窗口选择。缺数据不误报；按强度分级给可行动建议。"""
    if uv is None:
        return ""
    if uv >= 8:
        return "紫外线很强，涂防晒+遮阳帽，避开直晒"
    if uv >= 6:
        return "紫外线强，建议涂防晒"
    if uv >= 3:
        return "紫外线中等，可涂防晒"
    return ""


def headline(wdesc, ride_ok, best, drys, vents, conflict=False):
    """置顶一句话结论。"""
    parts = []
    if ride_ok and best:
        parts.append(f"{wdesc}，{fmt(best[1])}–{fmt(best[2])} 最适合骑行")
        if conflict:
            parts.append("但台站报雨，出发前先看雷达")
        elif best[5]["level"] != "low":
            parts.append(f"该窗口降水概率 {best[5]['pop']:.0f}%")
    else:
        parts.append("今天不宜骑行")
    if drys:
        parts.append("被子谨慎，台站报雨" if conflict else "被子可晒")
    else:
        parts.append("被子别晒")
    if vents:
        parts.append(f"{run_label(vents[0])} 可开窗")
    else:
        parts.append("不开窗")
    return "；".join(parts)


def aqi_stats(h, date):
    """返回 (白天均值, 峰值, 峰值对应小时)；无数据返回 (None, None, None)。"""
    idx = {t: i for i, t in enumerate(h["time"])}
    vals = []
    for hh in range(7, 21):
        i = idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        v = h.get("us_aqi", [None] * len(h["time"]))[i]
        if v is not None:
            vals.append((hh, v))
    if not vals:
        return None, None, None
    peak = max(vals, key=lambda x: x[1])
    return sum(v for _, v in vals) / len(vals), peak[1], peak[0]


def outlook_rows(ride_h, date):
    """未来 3 天窗口一览：[(日期, 周几, 天气, 最佳窗口, 气温, 风, 是否可行), ...]"""
    out = []
    d0 = datetime.date.fromisoformat(date)
    for k in (1, 2, 3):
        d = (d0 + datetime.timedelta(days=k)).isoformat()
        pts = day_stats(ride_h, d)
        if not pts:
            continue
        adv = build_advice(pts)
        best, _second, _c = pick_windows(ride_h, d)
        near = min(pts, key=lambda p: abs(p[0] - 13))
        ok = adv["ride_ok"] and best is not None
        win = f"{fmt(best[1])}–{fmt(best[2])}" if ok else "不宜"
        if ok and best[5]["level"] != "low":
            win += f"·{best[5]['pop']:.0f}%"
        temps = [p[1] for p in pts]
        winds = [p[6] for p in pts]
        out.append({
            "date": d,
            "week": WEEK[datetime.date.fromisoformat(d).weekday()],
            "desc": WMO.get(near[5], "多云"),
            "win": win,
            "temp": f"{min(temps):.0f}–{max(temps):.0f}℃",
            "wind": f"{max(winds):.0f} km/h",
            "ok": ok,
        })
    return out


def gd_display(date, ride_h, home_h):
    """整理广东气象基准的展示数据；无基准时返回 None。

    只做展示与交叉验证，不参与任何评分（评分算法是红线，保持不动）。
    返回的 aqi 优先取 GD121（实测与小程序逐字一致），逐时对照供人工观察。
    """
    gd = LAST_GD
    if not gd or not (gd.get("ride") or gd.get("home")):
        return None
    ride = gd.get("ride") or {}
    home = gd.get("home") or {}
    aqi = home.get("aqi") or ride.get("aqi") or {}
    if aqi.get("us_aqi") is None:
        aqi = None
    minute_summary = (home.get("minute_summary") or ride.get("minute_summary") or "")

    # 逐时对照：当天 06-22 时，GD121 逐时 vs 本模型（Open-Meteo）同小时
    om_idx = {t: i for i, t in enumerate(ride_h["time"])}
    gd_map = {}
    for src in (ride, home):
        for x in src.get("hourly") or []:
            if x.get("time") and x["time"].startswith(date):
                hh = int(x["time"][11:13])
                # 骑行点优先用 ride，居家对照用 home 分开存
                gd_map.setdefault("ride" if src is ride else "home", {})[hh] = x
    rows = []
    for hh in CHART_HOURS:
        i = om_idx.get(f"{date}T{hh:02d}:00")
        if i is None:
            continue
        g = (gd_map.get("ride") or {}).get(hh)
        if not g or g.get("temp") is None:
            continue
        rows.append({
            "h": hh,
            "gd_t": g.get("temp"), "om_t": ride_h["temperature_2m"][i],
            "gd_rh": g.get("rh"), "om_rh": ride_h["relative_humidity_2m"][i],
            "gd_aqi": g.get("aqi"), "om_aqi": ride_h.get("us_aqi", [None] * len(ride_h["time"]))[i],
            "gd_code": g.get("code_text"),
        })
    return {
        "aqi": aqi, "minute_summary": minute_summary,
        "now_ride": ride.get("now") or {}, "now_home": home.get("now") or {},
        "rows": rows,
        "station_ride": (ride.get("now") or {}).get("station", ""),
        "station_home": (home.get("now") or {}).get("station", ""),
        "fetched_at": gd.get("fetched_at", ""),
    }


def outlook_html(rows):
    """未来 3 天窗口：手机优先，改成"每天一块"竖排，不再用 5 列表格。

    原来 5 列在 390px 手机上每列只有 ~60px，"16:30–18:00" 会被折成三行。
    现在每天两块信息：左日期+天气、右窗口（加粗），第二行小字给气温与风。
    """
    if not rows:
        return ""
    blocks = ""
    for i, r in enumerate(rows):
        d = datetime.date.fromisoformat(r["date"])
        color = "#0f172a" if r["ok"] else "#b44040"
        border = "" if i == len(rows) - 1 else "border-bottom:1px solid #eef2f7;"
        blocks += (
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="border-collapse:collapse;"><tr>'
            f'<td style="padding:10px 0;{border}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td valign="top" style="font-size:13px;color:#7b8794;">'
            f'{d.month}月{d.day}日 周{r["week"]}'
            f'<span style="color:#b6c2d0;"> · </span>{r["desc"]}</td>'
            f'<td valign="top" align="right" style="font-size:14px;font-weight:700;'
            f'color:{color};white-space:nowrap;">{r["win"]}</td>'
            f'</tr></table>'
            f'<div style="font-size:12px;color:#9aa7b8;margin-top:3px;">'
            f'气温 {r["temp"]} · 风 {r["wind"]}</div>'
            f'</td></tr></table>')
    return (
        '<tr><td style="padding:20px 30px 0;">'
        '<div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:8px;">'
        '未来 3 天窗口 <span style="font-size:12px;color:#9aa7b8;font-weight:400;">'
        '· 同样排除餐后 60 分钟缓冲</span></div>'
        '<div style="border:1px solid #edf1f6;border-radius:12px;padding:2px 14px;">'
        + blocks + '</div></td></tr>')


def build_html(date, ride_h, home_h, bias, bias_note, gd=None):
    pts = day_stats(ride_h, date)
    hpts = day_stats(home_h, date)
    if not pts or not hpts:
        raise SystemExit("no data for " + date)

    adv = build_advice(hpts)      # 居家：开窗 / 晾晒
    radv = build_advice(pts)      # 骑行点：骑行可行性
    best, second, cands = pick_windows(ride_h, date)

    temps = [p[1] for p in pts]
    rhs = [p[2] for p in pts]
    uvs = [p[3] if p[3] is not None else 0 for p in pts]
    winds = [p[6] for p in pts]
    gusts = [p[7] if p[7] is not None else 0 for p in pts]
    # 天气描述取最接近 13:00 的可用整点
    near = min(pts, key=lambda p: abs(p[0] - 13))
    wdesc = WMO.get(near[5], "多云")
    d = datetime.date.fromisoformat(date)
    title_date = f"{d.year}年{d.month}月{d.day}日 周{WEEK[d.weekday()]}"

    # 风向（取最佳窗口起始整点）与空气质量
    idx_all = {t: i for i, t in enumerate(ride_h["time"])}
    wdir = wspd = None
    if best:
        hi = idx_all.get(f"{date}T{int(best[1]):02d}:00")
        if hi is not None:
            wdir = ride_h["wind_direction_10m"][hi]
            wspd = ride_h["wind_speed_10m"][hi]
    wroute = wind_route(wdir, wspd)
    aqi_mean, aqi_peak, aqi_hour = aqi_stats(ride_h, date)
    # 空气质量以广东气象为基准（实测与小程序逐字一致）；Open-Meteo 作交叉验证
    aqi_basis = "Open-Meteo CAMS"
    if gd and gd.get("aqi") and gd["aqi"].get("us_aqi") is not None:
        aqi_peak = gd["aqi"]["us_aqi"]
        aqi_mean = aqi_peak            # 基准为实况值，无日内均值概念
        aqi_hour = None
        aqi_basis = "广东气象基准"

    # 台站交叉校验：全球模式对弱降水常漏报，台站报雨而模式全干时必须降级
    cma = cma_for(date)
    conflict = is_source_conflict(cma, pts, radv.get("nmod_max"))
    wdesc_show = f"{wdesc}（台站：{cma['day']}）" if conflict else wdesc

    # 骑行窗口
    if radv["ride_ok"] and best:
        bs, be, bavg, risk = best[1], best[2], best[3], best[5]
        ride_main = f"{fmt(bs)}–{fmt(be)}"
        ride_ok = "warn" if (risk["level"] != "low" or conflict) else True
        parts = [pop_text(risk)]
        if conflict:
            parts.append(f"台站报{cma['day']}，模式偏干")
        if second:
            sec_txt = f"次选 {fmt(second[1])}–{fmt(second[2])}"
            if second[5].get("pop") is not None:
                sec_txt += f"（{second[5]['pop']:.0f}%）"
            parts.append(sec_txt)
        # UV 只作提醒：取最佳窗口内的紫外线均值，按强度给防晒建议，不参与选窗口
        sun_tip = sun_protection_tip(bavg.get("uv_index"))
        if sun_tip:
            parts.append(sun_tip)
        ride_sub = " · ".join(parts)
        night = be >= 17.7
        b_feel = bavg["apparent_temperature"]
        b_temp = bavg["temperature_2m"]
        b_wind = bavg["wind_speed_10m"]
    else:
        ride_main, ride_sub, ride_ok, night = "不建议骑行", "多雨或风况差", False, False
        b_feel = b_temp = b_wind = None

    # 开窗通风
    if adv["vents"]:
        v = adv["vents"]
        vr = avg_range(hpts, v[0][0], v[0][1], 2) or 0
        vw = avg_range(hpts, v[0][0], v[0][1], 6) or 0
        vpop = avg_range(hpts, v[0][0], v[0][1], 4) or 0
        open_main = " · ".join(run_label(r) for r in v)
        open_sub = f"全天湿度最低的 1 小时 · 湿度 {vr:.0f}%、降水概率 {vpop:.0f}%，短时换气即可"
        open_ok = True
    else:
        open_ok = False
        if adv["rain_hours"] > 0 or (adv["day_pop"] or 0) >= 40:
            open_main, open_sub = "不建议开窗", "有降水，通风意义不大"
        else:
            open_main = "不建议开窗"
            open_sub = f"湿度偏高（{adv['day_rh']:.0f}%），开窗易返潮" if adv["day_rh"] else "湿度偏高"

    # 空气污染时压过湿度判断：开窗只会把污染引进来
    if open_ok and aqi_mean is not None and aqi_mean >= 150:
        open_ok = False
        open_main = "不建议开窗"
        open_sub = f"空气污染（AQI 均值 {aqi_mean:.0f}），开窗引入污染"

    # 晾晒被子
    if adv["drys"]:
        r = adv["drys"][0]
        drh = avg_range(hpts, r[0], r[1], 2) or 0
        dpop = avg_range(hpts, r[0], r[1], 4) or 0
        dry_main = run_label(r)
        dry_sub = f"有日照、湿度 {drh:.0f}%、降水概率 {dpop:.0f}% · 晒完放凉再收，别马上叠"
        if conflict:      # 台站报雨时晾在外面的风险是实打实的，不能给"适宜"
            dry_ok = "warn"
            dry_sub += "，台站报雨，留意突然转雨"
        else:
            dry_ok = True
    else:
        dry_ok = False
        dry_main = "不建议晾晒"
        if adv["overcast"]:
            dry_sub = "全天阴天，无直射日照"
        elif adv["dark_wet"] or adv["rain_hours"] > 0:
            dry_sub = "白天有降水，容易返潮"
        elif not adv["sunny"]:
            dry_sub = "云量偏多，日照不足"
        else:
            dry_sub = "湿度偏高，不易晾干"

    # 置顶结论与现场要点
    head_line = headline(wdesc, ride_ok, best, adv["drys"], adv["vents"], conflict)
    ride_rain = rain_text(pts)        # 骑行点（骑行点）
    home_rain = rain_text(hpts)       # 居家点
    # 两点天气码可能不同（best_match 分属不同格点），必须标明各自归属，否则
    # "降水 16–18 时" 与 "开窗 14–17 时" 摆在一起会自相矛盾
    rain_line = (ride_rain if ride_rain == home_rain
                 else f"骑行点 {ride_rain}；居家点 {home_rain}")
    if aqi_peak is not None:
        aqi_txt, aqi_color = aqi_level(aqi_peak)
        aqi_line = f"{aqi_peak:.0f} {aqi_txt}"
        if aqi_hour is not None:
            aqi_sub = f"（07–20 时均值 {aqi_mean:.0f}，峰值 {aqi_hour:02d} 时 · {aqi_basis}）"
        else:
            aqi_sub = f"（实况 · {aqi_basis}）"
        if aqi_peak >= 150:
            aqi_sub += "，污染偏重，建议缩短户外时长"
    else:
        aqi_txt, aqi_color, aqi_line, aqi_sub = "-", "#7b8794", "暂无数据", ""
    if wroute:
        o, b, adv_txt = wroute
        axis = f"全程{o}" if o == b else f"去程{o}、返程{b}"
        wind_line = f"{dir_name(wdir)}风 {wspd:.0f} km/h · {axis}"
        wind_sub = adv_txt
    else:
        wind_line, wind_sub = "风向数据缺失", ""

    # 台站口径单列，避免读者以为"阴"就等于"不下雨"
    if cma:
        cma_line = f"白天 {cma['day'] or '-'} / 夜间 {cma['night'] or '-'}，日降水 {cma['precip']:.1f} mm"
        pub = (cma.get("publish") or "")[11:16]
        cma_sub = f"（惠阳站 {pub} 发布，非模式推算）" if pub else "（惠阳站发布）"
        cma_color = "#b45309" if conflict else "#1f2a37"
    else:
        cma_line, cma_sub, cma_color = "暂无台站预报", "", "#1f2a37"

    def bullet(label, main_txt, sub_txt, color="#1f2a37"):
        sub_html = (f'<span style="font-weight:400;color:#9aa7b8;"> {sub_txt}</span>'
                    if sub_txt else "")
        return (f'<div style="font-size:12px;color:#7b8794;line-height:1.6;">'
                f'<span style="color:#9aa7b8;">{label}</span> '
                f'<span style="font-weight:700;color:{color};">{main_txt}</span>{sub_html}</div>')

    # 广东气象基准展示（实况直接作基准；9 楼开窗 / 高处 B（晾晒点）分别订正）
    gd_html = ""
    if gd:
        nr = gd.get("now_ride") or {}
        nh = gd.get("now_home") or {}

        def _fv(v, unit="", digits=1):
            return f"{v:.{digits}f}{unit}" if v is not None else "—"

        ride_now = _fv(nr.get("temp"), "℃")
        feel_now = _fv(nr.get("feel"), "℃")
        rh_now = _fv(nr.get("rh"), "%", 0)
        wind_now = _fv(nr.get("wind_kmh"), " km/h", 0)
        # 居家地面实况 -> 高处 A（开窗点） / 高处 B（晾晒点）垂直订正
        home_base = nh.get("temp")
        home_9f = _fv(home_base + VENT_DZ_TEMP, "℃") if home_base is not None else "—"
        home_22f = _fv(home_base + DZ_TEMP, "℃") if home_base is not None else "—"
        minute = gd.get("minute_summary") or ""

        # 逐时交叉验证：气温/湿度差值（GD121 基准 - Open-Meteo 模型），只展示不评分
        rows = gd.get("rows") or []
        dts = [r["gd_t"] - r["om_t"] for r in rows
               if r.get("gd_t") is not None and r.get("om_t") is not None]
        drh = [r["gd_rh"] - r["om_rh"] for r in rows
               if r.get("gd_rh") is not None and r.get("om_rh") is not None]
        diff_txt = ""
        if dts:
            md = sum(dts) / len(dts)
            mr = sum(drh) / len(drh) if drh else None
            diff_txt = (f"白天 {len(dts)} 个整点：气温基准 − 模型 均值 {md:+.1f}℃"
                        + (f"，湿度 {mr:+.0f}%" if mr is not None else ""))
        station = gd.get("station_ride") or "广东气象自动站"

        gd_now_line = (
            f"<b style='color:#0f766e;'>骑行点</b> {ride_now}（体感 {feel_now}）· 湿度 {rh_now} · 风 {wind_now}<br>"
            f"<b style='color:#0f766e;'>居家</b> 地面 {_fv(home_base, '℃')} → 高处 A（开窗点） {home_9f} / 高处 B（晾晒点） {home_22f}"
        )
        gd_html = (
            '<tr><td style="padding:12px 30px 0;">'
            '<div style="border:1px solid #cdeee8;border-radius:12px;padding:10px 14px;background:#f2fbf9;">'
            '<div style="font-size:12px;font-weight:700;color:#0f766e;margin-bottom:5px;">'
            '广东应急气象 · 实况基准 <span style="font-weight:400;color:#7b8794;">（小程序同款）</span></div>'
            f'<div style="font-size:12px;color:#1f2a37;line-height:1.7;">{gd_now_line}</div>'
            + (f'<div style="font-size:11px;color:#7b8794;margin-top:3px;">分钟降水：{minute}</div>' if minute else "")
            + (f'<div style="font-size:11px;color:#7b8794;margin-top:3px;">交叉验证：{diff_txt}</div>' if diff_txt else "")
            + f'<div style="font-size:10px;color:#9aa7b8;margin-top:4px;">最近站 {station} · 该源无紫外线，紫外线仍取 Open-Meteo</div>'
            '</div></td></tr>')

    points_html = (
        '<tr><td style="padding:14px 30px 0;">'
        '<div style="border:1px solid #edf1f6;border-radius:12px;padding:10px 14px;background:#fbfdff;">'
        + bullet("降水", rain_line, "（模式天气码）")
        + bullet("台站", cma_line, cma_sub, cma_color)
        + bullet("风向", wind_line, wind_sub)
        + bullet("空气质量", aqi_line, aqi_sub, aqi_color)
        + '</div></td></tr>')

    # 源分歧：必须写明"为什么模式说没雨、台站说有雨"
    conflict_html = ""
    if conflict:
        conflict_html = (
            '<tr><td style="padding:10px 30px 0;">'
            '<div style="background:#fff7e6;border-left:4px solid #f0a020;border-radius:0 10px 10px 0;'
            'padding:10px 14px;font-size:12px;color:#8a5300;line-height:1.6;">'
            f'<b>源分歧：</b>中央气象台惠阳站报今天{cma["day"]}（日降水 {cma["precip"]:.1f} mm），'
            f'而 6 个全球模式合计只有 {model_mm:.1f} mm。全球模式对零星小雨常报不出来，'
            '所以今天的窗口只能算"模式认为大概率不雨"，出门前请再看雷达回波。</div></td></tr>')

    bar_t = bar_chart([(p[0], p[1]) for p in pts], 12, 24, temp_color)
    bar_h = bar_chart([(p[0], p[2]) for p in pts if p[2] is not None], 45, 80, rh_color)
    uv_axis = max(6.5, (max(uvs) // 1) + 1)
    bar_u = bar_chart([(p[0], p[3] if p[3] is not None else 0) for p in pts], 0, uv_axis, uv_color)
    wind_axis = max(25, int(max(winds)) + 4)
    bar_w = bar_chart([(p[0], p[6]) for p in pts], 0, wind_axis, wind_color)
    bar_p = bar_chart([(p[0], p[4] if p[4] is not None else 0) for p in pts], 0, 100, pop_color)
    wmax = max(winds)
    gmax = max(gusts)
    wind_note = f"峰值 {wmax:.0f} km/h · 约 {beaufort(wmax)} 级 · 阵风 {gmax:.0f}"

    # 装备
    if b_feel is not None:
        pants, jersey, coat, glove, helmet = clothing(b_feel, night, b_wind)
        items = [
            ("👖", "骑行裤", pants, ""),
            ("👕", "骑行服", jersey, ""),
            ("🧥", "外套", "防风保暖外套", coat),
            ("🧤", "手套", glove, ""),
            ("🪖", "头盔", helmet, ""),
        ]
        cloth_html = ""
        for icon, name, val, sub in items:
            sub_html = (f'<div style="font-size:11px;color:#9aa7b8;margin-top:3px;">{sub}</div>'
                        if sub else "")
            cloth_html += (
                '<tr><td style="padding:0 0 8px;">'
                '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                'style="background:#f7fafd;border:1px solid #eaf1f8;border-radius:10px;">'
                '<tr>'
                f'<td width="44" align="center" style="padding:9px 0;font-size:17px;">{icon}</td>'
                '<td style="padding:9px 12px 9px 0;">'
                f'<div style="font-size:11px;color:#9aa7b8;">{name}</div>'
                f'<div style="font-size:14px;font-weight:700;color:#1f2a37;">{val}</div>'
                f'{sub_html}'
                '</td></tr></table></td></tr>')
        chill = wind_chill_offset(b_wind)
        chill_txt = f"（骑行相对风再降约 {chill:.0f}℃）" if chill > 0 else ""
        feel_line = (f'<div style="font-size:12px;color:#7b8794;margin-top:2px;">'
                     f'窗口内 体感 {rng(b_feel, ERR_TEMP, "℃")} · 气温 {rng(b_temp, ERR_TEMP, "℃")} '
                     f'· 风 {b_wind:.0f} km/h{chill_txt}</div>')
    else:
        cloth_html = ('<tr><td style="padding:8px 12px;background:#f7fafd;border-radius:10px;'
                      'color:#7b8794;font-size:13px;">今日不建议骑行，无需搭配</td></tr>')
        feel_line = ""

    rain_note = ""
    if not radv["ride_ok"]:
        rain_note = ('<div style="margin:12px 0 0;padding:11px 13px;border-radius:10px;background:#fdecec;'
                     'color:#b44040;font-size:12px;line-height:1.6;">今日降水概率高、路面湿滑，'
                     '骑行风险较大，建议改日或室内活动。</div>')
    elif any(p[5] is not None and p[5] >= RAIN_CODE for p in pts):
        rain_note = ('<div style="margin:12px 0 0;padding:11px 13px;border-radius:10px;background:#fff7ed;'
                     'color:#b45309;font-size:12px;line-height:1.6;">今日部分时段有弱降水，'
                     '装备中无雨具，出发前留意路面湿滑与溅水。</div>')

    bias_txt = f"气温 {bias['temp']:+.1f}℃ / 风速 ×{bias['wind']:.2f}（{bias_note}）"
    out_html = outlook_html(outlook_rows(ride_h, date))

    html = f'''<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>骑行点骑行 · 居家天气日报</title></head>
<body style="margin:0;padding:0;background:#eef2f7;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f7;padding:22px 10px;">
<tr><td align="center">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#ffffff;border-radius:18px;overflow:hidden;box-shadow:0 8px 30px rgba(15,23,42,0.08);font-family:-apple-system,'PingFang SC','Microsoft YaHei',Arial,sans-serif;">
  <tr><td bgcolor="#0ea5e9" style="background-color:#0ea5e9;background-image:linear-gradient(135deg,#0ea5e9 0%,#10b981 100%);padding:26px 30px 22px;color:#ffffff;">
    <div style="font-size:11px;letter-spacing:3px;opacity:.85;">RIDING &amp; HOME WEATHER</div>
    <div style="font-size:23px;font-weight:800;margin-top:8px;">骑行点骑行 · 居家天气日报</div>
    <div style="font-size:13px;opacity:.95;margin-top:10px;">{title_date} &nbsp;·&nbsp; 骑行点 / 居家点 &nbsp;·&nbsp; {wdesc_show}</div>
  </td></tr>
  <tr><td style="padding:16px 30px 0;">
    <div style="background:#eff6ff;border-left:4px solid #0ea5e9;border-radius:0 10px 10px 0;padding:11px 14px;font-size:13px;font-weight:700;color:#0f172a;line-height:1.55;">{head_line}</div>
  </td></tr>
  {conflict_html}
  <tr><td style="padding:14px 30px 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f9fc;border-radius:12px;">
      <tr>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">气温<br><b style="font-size:14px;color:#1f2a37;">{min(temps):.0f}–{max(temps):.0f}℃</b></td>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">湿度<br><b style="font-size:14px;color:#1f2a37;">{min(rhs):.0f}–{max(rhs):.0f}%</b></td>
        <td align="center" style="padding:11px 1px 6px;font-size:12px;color:#7b8794;">紫外线<br><b style="font-size:14px;color:#1f2a37;">{adv['uv_max']:.1f}</b></td>
      </tr>
      <tr>
        <td align="center" style="padding:2px 1px 11px;font-size:12px;color:#7b8794;">风力<br><b style="font-size:14px;color:#1f2a37;">{beaufort(wmax)} 级</b></td>
        <td align="center" colspan="2" style="padding:2px 1px 11px;font-size:12px;color:#7b8794;">空气<br><b style="font-size:14px;color:{aqi_color};">{aqi_line.split(" ")[0]}</b> <span style="font-size:12px;color:{aqi_color};">{aqi_line.split(" ", 1)[1] if " " in aqi_line else ""}</span></td>
      </tr>
    </table>
  </td></tr>
  <tr><td style="padding:16px 25px 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
      {card(ride_ok, "🚴", "骑行", ride_main, ride_sub)}
      {card(open_ok, "🪟", "开窗通风", open_main, open_sub)}
      {card(dry_ok, "☀️", "晾晒被子", dry_main, dry_sub)}
    </table>
  </td></tr>
  {points_html}
  {gd_html}
  <tr><td style="padding:22px 30px 0;">
    <div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:4px;">全天趋势（06:00–22:00）</div>
    <div style="font-size:11px;color:#9aa7b8;margin-bottom:10px;">六模型中位数 · 已按惠阳站实况校正</div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#f97316;margin-bottom:2px;">气温 ℃ <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_TEMP}℃</span></div>{bar_t}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#0284c7;margin-bottom:2px;">相对湿度 % <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_RH}%</span></div>{bar_h}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-bottom:11px;">
      <div style="font-size:12px;font-weight:700;color:#a855f7;margin-bottom:2px;">紫外线指数 <span style="font-weight:400;color:#9aa7b8;">· 误差 ±{ERR_UV:.0f}</span></div>{bar_u}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;">
      <div style="font-size:12px;font-weight:700;color:#0e7490;margin-bottom:2px;">风速 km/h <span style="font-weight:400;color:#9aa7b8;">· {wind_note} · 误差 ±25%</span></div>{bar_w}
    </div>
    <div style="border:1px solid #edf1f6;border-radius:12px;padding:12px 12px 4px;margin-top:11px;">
      <div style="font-size:12px;font-weight:700;color:#4f46e5;margin-bottom:2px;">降水概率 % <span style="font-weight:400;color:#9aa7b8;">· ≥{POP_HIGH}% 视为高风险 · 台站报雨而模式全干时会提示源分歧</span></div>{bar_p}
    </div>
  </td></tr>
  <tr><td style="padding:20px 30px 0;">
    <div style="font-size:14px;font-weight:800;color:#0f172a;margin-bottom:10px;">骑行装备 <span style="font-size:11px;color:#9aa7b8;font-weight:400;">· 按最佳窗口体感搭配</span></div>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cloth_html}</table>
    {feel_line}
    {rain_note}
  </td></tr>
  {out_html}
  <tr><td style="padding:18px 30px 26px;">
    <div style="border-top:1px solid #eef2f7;padding-top:13px;font-size:11px;color:#9aa7b8;line-height:1.7;">
      基准数据：广东应急气象（gd121.cn，缤纷微天气同款）——实况、空气质量与分钟降水以其为准；
      该源无紫外线，紫外线取 Open-Meteo。数据归广东应急气象所有，详情见 gd121.cn<br>
      交叉验证：Open-Meteo 集合预报，6 个全球模式（ECMWF / GFS / ICON / JMA / UKMO / Météo-France）取中位数；
      骑行点与居家点分别按 best_match 取天气码、降水概率、紫外线与风向<br>
      台站校验：中央气象台惠阳站（VixPE）日预报与逐时实况；其报雨而模式全干时标为"源分歧"，推荐降级为谨慎<br>
      空气质量：{aqi_basis}；若为广东气象则为自动站实况（与小程序一致），若为 CAMS 则为模式值（网格约 40 km）<br>
      校正：{bias_txt}；居家气温按直减率订正——高处 A（开窗点）下调 {-VENT_DZ_TEMP:.2f}℃（{VENT_DZ} m）、高处 B（晾晒点）下调 {-DZ_TEMP:.2f}℃（{HOME_DZ} m）；日照判断依据天气码<br>
      去程/返程按路线西行/东行近似判定，夹角不足 60° 归为侧风，实际走向偏差可能影响该判定<br>
      精度：气温 ±{ERR_TEMP}℃、湿度 ±{ERR_RH}%、风速 ±25%、紫外线 ±{ERR_UV:.0f}；
      全球模式网格约 {26} km，对零星小雨易漏报，降水以台站预报为准<br>
      每日 08:30 自动推送 · WorkBuddy
    </div>
  </td></tr>
</table>
</td></tr></table>
</body></html>'''
    return html


def save_plan(date, ride_h, home_h, gd=None):
    """把当天三类窗口判定结果落盘为快照，供到点复核对比。

    口径与 build_html 完全一致：骑行看 ride_h，开窗/晾晒看 home_h。
    写入失败不影响日报主流程（复核脚本会据 absence 自行降级）。
    """
    try:
        pts = day_stats(ride_h, date)
        hpts = day_stats(home_h, date)
        if not pts or not hpts:
            return None
        radv = build_advice(pts)      # 骑行可行性
        adv = build_advice(hpts)      # 居家：开窗 / 晾晒
        best, second, cands = pick_windows(ride_h, date)

        # 空气质量：以广东气象为基准，与报告展示口径一致
        aqi = None
        if gd and gd.get("aqi") and gd["aqi"].get("us_aqi") is not None:
            aqi = gd["aqi"]["us_aqi"]
        else:
            _am, _ap, _ah = aqi_stats(ride_h, date)
            aqi = _ap

        def ride_win(w):
            if not w:
                return None
            return {"start": round(w[1], 2), "end": round(w[2], 2),
                    "risk": w[5].get("level"), "pop": w[5].get("pop"),
                    "feel": round(w[3].get("apparent_temperature") or 0, 1),
                    "temp": round(w[3].get("temperature_2m") or 0, 1),
                    "wind": round(w[3].get("wind_speed_10m") or 0, 1)}

        plan = {
            "date": date,
            "created_at": datetime.datetime.now(
                datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds"),
            "aqi": aqi,
            "ride": {
                "ok": bool(radv["ride_ok"] and best),
                "best": ride_win(best),
                "second": ride_win(second),
                "reason": "多雨或风况差" if not (radv["ride_ok"] and best) else "",
            },
            "vent": {
                "ok": bool(adv["vents"]),
                "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["vents"]],
                "day_rh": round(adv["day_rh"], 1) if adv["day_rh"] is not None else None,
                "reason": ("有降水或湿度偏高" if adv["vents"] is None else ""),
            },
            "dry": {
                "ok": bool(adv["drys"]),
                "windows": [{"start": round(a, 2), "end": round(b, 2)} for a, b in adv["drys"]],
                "sunny": adv["sunny"],
                "reason": ("全天阴天或湿度高" if not adv["drys"] else ""),
            },
        }
        path = PLAN_PATH.format(date=date)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=1)
        print("plan saved:", path)
        # 同步一份到仓库供 APP 读取，用于设置"窗口临近核准"本地闹钟。
        try:
            reports = os.environ.get("REPORTS_DIR")
            if reports:
                os.makedirs(reports, exist_ok=True)
                with open(os.path.join(reports, "weather_plan.json"), "w", encoding="utf-8") as f:
                    json.dump(plan, f, ensure_ascii=False, indent=1)
                print("APP plan written:", os.path.join(reports, "weather_plan.json"))
        except Exception as e:
            print("APP plan skip:", str(e)[:120])
        return plan
    except Exception as e:
        print("plan save skipped:", e)
        return None


def register_wake(date):
    """快照生成后注册当天的一次性唤醒任务；失败不影响早报主流程。"""
    ps1 = os.path.join(BASE, "register_wake.ps1")
    if not os.path.exists(ps1):
        return
    try:
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-File", ps1, "-Date", date]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        out = (r.stdout or "").strip()
        print("wake registered:", out.replace("\n", " | ") if out else "(no output)")
        if r.returncode != 0:
            print("wake register rc:", r.returncode, (r.stderr or "")[:200])
    except Exception as e:
        print("wake register skipped:", e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--out", default=os.path.join(_TMP, "report_preview.html"))
    args = ap.parse_args()
    CST = datetime.timezone(datetime.timedelta(hours=8))
    date = args.date or datetime.datetime.now(CST).date().isoformat()
    t0 = time.time()
    ride_h, home_h, bias, note = load_pair(args.offline)
    gd = gd_display(date, ride_h, home_h)   # 广东气象基准（失败不影响主流程）
    print(f"data ready in {time.time() - t0:.2f}s  bias={bias} ({note})  gd_base={'ON' if gd else 'OFF'}")
    html = build_html(date, ride_h, home_h, bias, note, gd=gd)
    # 方案2终版：APP 落地 + 邮件正文同源，首帧即深墨青绿（治本白闪/白边/隐形字）。
    # 复用 shared/report_theme.finalize：inline 换色（首帧生效）+ 手机排版 CSS 固化。
    sys.path.insert(0, os.path.join(os.path.dirname(BASE), "shared"))
    try:
        import report_theme
        final_html = report_theme.finalize(html)
    except Exception as e:
        print("finalize skip (fallback raw):", str(e)[:120])
        final_html = html
    # --out 预览必须与真正发信的正文同源，否则审核看到的是换肤前的浅色版。
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(final_html)
    print("HTML written:", args.out, len(final_html), "bytes")
    # 同步一份到 APP 报告目录，供昊动 WebView 查看（失败不影响主流程）。
    try:
        reports = os.environ.get("REPORTS_DIR")
        if reports:
            os.makedirs(reports, exist_ok=True)
            with open(os.path.join(reports, "weather.html"), "w", encoding="utf-8") as f:
                f.write(final_html)
            print("APP report written:", os.path.join(reports, "weather.html"))
    except Exception as e:
        print("APP report skip:", str(e)[:120])
    plan = save_plan(date, ride_h, home_h, gd=gd)   # 窗口计划快照（到点复核用）
    if plan and not args.offline:
        register_wake(date)                          # 真实取数时才注册一次性唤醒
    if args.send:
        rcpt = send_mail.send(f"骑行点骑行+居家天气 {date}", final_html, subtype="html")
        print("SENT to", ", ".join(rcpt))


if __name__ == "__main__":
    main()
