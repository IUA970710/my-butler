#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气数据获取与处理层。

从 build_report.py 拆出（2026-12-01），只移动代码、不改业务逻辑。
站点 / 模型 / 缓存等常量在此定义，由 build_report.py re-export 兼容旧调用方。
"""
import os
import json
import time
import ssl
import statistics
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

BASE = os.path.dirname(os.path.abspath(__file__))
import sys  # noqa: E402
sys.path.insert(0, BASE)
import weather_gd  # noqa: E402  广东应急气象基准适配器（只读、可降级）
import weather_secrets  # noqa: E402  A261 真值注入层（真坐标从 secrets 读，缺省用脱敏值）

# ---------- 站点 ----------
# A261：公开仓库只放脱敏占位；真坐标由 weather_secrets.json 运行时注入（不入 git）。
# 报告显示名默认泛化（骑行点/居家点），避免暴露住址小区楼栋。
# A262：公开版只留城市级占位（明显非真值）；真坐标由 Secrets/本机文件注入。
RIDE = weather_secrets.point("ride", {"lat": 23.1100, "lon": 114.4200, "elev": 0, "name": "骑行点"})
HOME = weather_secrets.point("home", {"lat": 23.1100, "lon": 114.4200, "elev": 10, "name": "居家点"})
RIDE["name"] = weather_secrets.display_name("ride", RIDE["name"])
HOME["name"] = weather_secrets.display_name("home", HOME["name"])
# 居家两个逻辑点位：开窗在 高处 A（开窗点），晾晒在 高处 B（晾晒点）。
# 两者经纬度相同（广东气象按经纬度取数，只有 1 份），垂直订正分开。
# A262：公开版不写死真实楼层高度；高处 A 按高处 B 海拔的比例折算（真值由 secrets 注入）。
HOME_VENT_ELEV = max(1.0, HOME["elev"] * 0.386)

# 6 个全球模式（同一 0.25° 网格，两站点同格，只需取一次）
GLOBAL_MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless",
                 "jma_seamless", "ukmo_seamless", "meteofrance_seamless"]
# 全球模式提供的连续量（取中位数）；precipitation 额外用于"几个模式报雨"的一致度
GLOBAL_VARS = ["temperature_2m", "relative_humidity_2m", "apparent_temperature",
               "surface_pressure", "wind_speed_10m", "wind_gusts_10m", "precipitation"]
# 仅 best_match 提供、且需要按站点分别取的量
BM_VARS = ["weather_code", "precipitation_probability", "uv_index", "wind_direction_10m"]
# A314 时间轴契约：只有日内周期量允许跨日按「小时-of-day」兜底；
# 天气码/风向由逐日天气系统决定，跨日套用旧日期会把昨天阴天贴成今天（A314 事故）。
HOUR_FALLBACK_VARS = frozenset({"uv_index", "precipitation_probability"})
NON_HOUR_FALLBACK_VARS = tuple(v for v in BM_VARS if v not in HOUR_FALLBACK_VARS)
# 空气质量（独立接口，两地同格只取一次）
AQ_VARS = ["us_aqi", "pm2_5", "ozone"]

# 高层相对海拔的气温直减率订正：0.0065 K/m
LAPSE = 0.0065
HOME_DZ = HOME["elev"] - RIDE["elev"]       # 高处 B（晾晒点）相对骑行点高差
DZ_TEMP = -LAPSE * HOME_DZ
DZ_PRESS = -0.12 * HOME_DZ                  # 压差按高差线性折算（约 -0.12 hPa/m）
VENT_DZ = HOME_VENT_ELEV - RIDE["elev"]     # 高处 A（开窗点）相对骑行点高差
VENT_DZ_TEMP = -LAPSE * VENT_DZ
VENT_DZ_PRESS = -8.4 * VENT_DZ / max(HOME_DZ, 1.0)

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

# 路线朝向：公开版不保留真实村落/路段信息；该段仅描述整体走向，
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


def _align_series(doc, times, key, hour_fallback=True):
    """把 doc['hourly'][key] 按时间字符串对齐到 times，缺失填 None。

    A302（2026-12-21 UV 全天 0）：入库基线 wx_cache.baseline.json 是固定旧日期
    （11-28~12-02），运行日全新 checkout 后精确时间字符串永远对不上 → 补洞全 None
    → UV 柱状图全天 0。精确对齐仍优先；仅当整列精确命中 0 条且 hour_fallback=True 时，
    按「小时-of-day」兜底取缓存里同小时的最近一个非空值。A314：仅日内周期量
    （HOUR_FALLBACK_VARS）可用该兜底，天气码/风向必须传 hour_fallback=False；
    本次已抓到的列绝不进入兜底路径（上面 any() 提前返回）。
    """
    if not doc:
        return [None] * len(times)
    h = doc.get("hourly", {}) or {}
    src_t, src_v = h.get("time") or [], h.get(key)
    if not src_t or not src_v:
        return [None] * len(times)
    m = {t: v for t, v in zip(src_t, src_v)}
    aligned = [m.get(t) for t in times]
    if any(x is not None for x in aligned) or not hour_fallback:
        return aligned
    # A302 兜底：后写覆盖先写 → 取缓存里最近日期的同小时值
    by_hour = {}
    for t, v in zip(src_t, src_v):
        if v is None or len(t) < 13:
            continue
        by_hour[t[11:13]] = v
    if not by_hour:
        return aligned
    return [by_hour.get(t[11:13]) if len(t) >= 13 else None for t in times]


def _reference_times(raw, cache, times=None):
    """确定本次运行的唯一时间轴：本次成功抓取优先，绝不采信旧日期基线时间轴。"""
    if times:
        return list(times)
    for k in ("bm:ride", "bm:home"):
        d = raw.get(k) or {}
        t = (d.get("hourly") or {}).get("time")
        if t:
            return list(t)
    for k, d in raw.items():
        if k.startswith("g:") and d:
            t = (d.get("hourly") or {}).get("time")
            if t:
                return list(t)
    for k in ("bm:ride", "bm:home"):
        d = cache.get(k) or {}
        t = (d.get("hourly") or {}).get("time")
        if t:
            return list(t)
    return []


def fill_bm_gaps_from_cache(raw, cache_path, times=None):
    """A63 + A314：best_match 单源字段缺失时按时间字符串对齐补洞。

    A314（2026-12-22「全天阴天」与 UV 柱冲突根因）：旧实现在 bm:home 抓取失败时
    直接 `raw[slot] = cached`，把 11-28~12-02 旧日期基线整份塞进 bm:home，随后
    build_hourly 按列拷贝 → 12-22 拿到 11-28 天气码 [3]*6。新实现：
      1) 唯一时间轴 = 本次成功抓取的 bm:ride / bm:home / g:*；
      2) 任一 bm 槽缺失或时间轴不符时，优先借用本次同日另一 bm 槽（两点同坐标）；
      3) 否则以时间轴空壳起步逐列对齐补洞，禁止整份旧日期 doc 顶替；
      4) 仅 HOUR_FALLBACK_VARS 允许跨日按小时兜底，天气码/风向只认精确时间。
    """
    if not raw:
        return
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:  # noqa
        cache = {}
    times = _reference_times(raw, cache, times)
    if not times:
        return

    # 同日同坐标同源优先：任一 bm 槽成功即可覆盖另一槽，绝不退回旧日期缓存
    peers = {}
    for slot in ("bm:ride", "bm:home"):
        d = raw.get(slot) or {}
        h = d.get("hourly") or {}
        if h.get("time") == times:
            peers[slot] = h
    peer = peers.get("bm:ride") or peers.get("bm:home")

    for slot in ("bm:ride", "bm:home"):
        cached = cache.get(slot) or (cache.get("bm:ride") if slot == "bm:home" else None)
        doc = raw.get(slot)
        h = doc.get("hourly") if isinstance(doc, dict) else None
        if peer and (not h or h.get("time") != times):
            # 本次同日另一 bm 槽（同坐标）优先于任何旧缓存
            raw[slot] = {"hourly": {"time": list(times),
                                    **{v: list(peer.get(v) or []) for v in BM_VARS}}}
            continue
        if not h or h.get("time") != times:
            # 时间轴不同（含旧日期基线）：禁止整份顶替，重建同时间轴空壳再逐列对齐
            h = {"time": list(times)}
            doc = {"hourly": h}
            raw[slot] = doc
        changed = False
        for v in BM_VARS:
            col = h.get(v)
            if col and any(x is not None for x in col):
                continue
            if v in HOUR_FALLBACK_VARS:
                aligned = _align_series(cached, times, v)
            else:
                aligned = _align_series(cached, times, v, hour_fallback=False)
            if any(x is not None for x in aligned):
                h[v] = aligned
                changed = True
        if changed:
            raw[slot] = doc
    # 对称兜底：仅一侧成功时另一侧已由 peer 构造，无需再读缓存


def build_hourly(raw, need_home):
    """把并发结果折叠成骑行的 hourly 字典，并按高程推导居家点。

    A314 时间轴契约：所有进入折叠层的列必须按时间字符串精确对齐到唯一 times，
    禁止按索引裸拷（旧实现把不同日期的 bm:home 列直接贴到今天，造成错日结论）。
    """
    g = {k[2:]: v for k, v in raw.items() if k.startswith("g:") and v}
    bm_ride = raw.get("bm:ride")
    if not g and not bm_ride:
        raise RuntimeError("all model fetches failed")

    ref = bm_ride if (bm_ride and (bm_ride.get("hourly") or {}).get("time")) \
        else next(iter(g.values()), None)
    times = list(ref["hourly"]["time"])
    n = len(times)

    # 每个全球模型先对齐到 times，再取中位数 / 统计报雨模式数
    g_aligned = {name: {v: _align_series(m, times, v, hour_fallback=False)
                        for v in GLOBAL_VARS}
                 for name, m in g.items()}
    ride = {"time": times}
    for v in GLOBAL_VARS:
        cols = [g_aligned[name][v] for name in g_aligned]
        ride[v] = _median_series(cols, n) if cols else [None] * n
    # 逐时统计"几个全球模式报雨"，作为降水一致度；比 best_match 的单一 pop 字段可靠
    pcols = [g_aligned[name]["precipitation"] for name in g_aligned]
    ride["rain_models"] = (
        [sum(1 for c in pcols if c[i] is not None and c[i] > MODELS_WET) for i in range(n)]
        if pcols else [0] * n)
    for v in BM_VARS:
        ride[v] = _align_series(bm_ride, times, v, hour_fallback=False)
    for v in AQ_VARS:
        ride[v] = _align_series(raw.get("aq"), times, v, hour_fallback=False)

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
        home[v] = _align_series(bm_home, times, v, hour_fallback=False)
    for v in AQ_VARS:          # 空气质量网格约 40km，两点同格
        home[v] = list(ride[v])
    home["rain_models"] = list(ride["rain_models"])

    # 早失败契约：任何列长度 != 时间轴长度立即报错，禁止静默错位进入评分/渲染
    for tag, h in (("ride", ride), ("home", home)):
        for k, col in h.items():
            if k != "time" and isinstance(col, list) and len(col) != n:
                raise RuntimeError(f"{tag}.{k} length {len(col)} != time axis {n}")
    return ride, home, len(g)


def reconcile_bm_sources(ride_h, home_h):
    """A314 第二层防线：同坐标 bm:ride / bm:home 语义交叉纠偏。

    两点经纬度相同（同网格），若某日 10–15 点居家全报阴(code=3)而骑行点
    UV 峰值 >=2 且有晴/多云天气码，说明居家 BM_VARS 来自陈旧或错位源 →
    以本次同日 bm:ride 覆盖对应日的居家 BM_VARS，保证报告/窗口计划/通知同源一致。
    """
    rt, ht = ride_h.get("time") or [], home_h.get("time") or []
    if rt != ht:
        return False
    changed = False
    for day in sorted({t[:10] for t in rt}):
        idx = [i for i, t in enumerate(rt)
               if t.startswith(day) and 10 <= int(t[11:13]) <= 15]
        rc = [ride_h["weather_code"][i] for i in idx] if idx else []
        hc = [home_h["weather_code"][i] for i in idx] if idx else []
        ruv = [ride_h["uv_index"][i] for i in idx] if idx else []
        if not rc or len(rc) != len(hc):
            continue
        if (all(c == 3 for c in hc)
                and any(c in SUNNY_CODES for c in rc)
                and any(u is not None and u >= 2.0 for u in ruv)):
            for v in BM_VARS:
                col = ride_h.get(v)
                if col and len(col) == len(rt):
                    home_h[v] = list(col)
            print(f"[A314] reconciled bm:home from bm:ride on {day} "
                  "(overcast vs uv conflict)")
            changed = True
    return changed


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
    # 防止地点差异（ 内陆站 vs 海边）被当成模型误差放大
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

    # A63：单源字段抓取失败整列 None 时从缓存补洞（UV 全天 0 根因），补洞后再折叠。
    fill_bm_gaps_from_cache(raw, CACHE)
    ride_h, home_h, nmodel = build_hourly(raw, need_home)
    # A314 第二层防线：同源同坐标交叉纠偏，杜绝「全天阴天」vs UV 柱自相矛盾
    if need_home:
        reconcile_bm_sources(ride_h, home_h)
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
