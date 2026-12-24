#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广东应急气象（gd121.cn / 缤纷微天气同款）数据适配器。

设计原则（只读、可降级、零侵入）：
1. 只依赖标准库；抓两个数位点（骑行点、居家点；真坐标由 Secrets/本机文件注入），按经纬度取 JSONP。
2. 归一化输出统一结构，缓存到 C:/tmp/gd121_cache.json。
3. 任何失败都返回 None 或空结构，调用方据此降级到原有 Open-Meteo 链路，
   绝不因为本适配器异常而中断日报/提醒。

字段能力（实测 2026-11-25）：
- 实况 sk_*: 气温 sk_t、体感 sk_t_feel、湿度 sk_h、风 sk_w/sk_wp(m/s)/sk_wd(度)、
  气压 sk_p、站点 sk_name、距站点 sk_to_you_meter、分钟降水 sk_r5m/sk_r1h。
- 湿度口径（A72 2026-12-01 认知翻转）：反编译小程序同款 H5（wxc.gd121.cn）确认——
  小程序湿度 = Ra 引擎 nowWeather.humidity（去掉 %）优先，失败才回退老 sk_h，
  **根本不做露点反算**。A32 历史"露点反算≈小程序"只是两次巧合吻合，
  2026-12-01 sk_V12310=sk_t=22.5 → 反算必然 100% 暴露错误。
  Ra 接口：w.gd121.cn/dmz/pm2/output/getDataInterface（ak/nano/encrypted=0）。
  归一化到 now.rh_miniprogram（Ra 真值优先，sk_h 兜底），rh 保留老 sk_h 供排查。
- 逐小时 g[]: dt/t(℃)/h(%)/r(mm)/c(码)/s(文本)/aqi_v/w(风文本)。约 38 小时。
- 分钟降水 qpf6min[]: dt/r(mm)。未来约 2 小时。
- 空气质量 pm_*: aqi/pm25/pm10/co/no2/o3/so2 + 等级 pm_q。两点同格。
- 紫外线：接口全字段扫描确认【没有】，需由 Open-Meteo 提供。

官方来源标注：广东应急气象（gd121.cn）；访问量限制 15000 次/天。
本机 Python 需忽略证书校验（证书链问题），已在 http_json 内处理。
"""
import os
import re
import ssl
import json
import math
import time
import urllib.parse
import urllib.request

import weather_secrets  # noqa: E402  A261 真值注入层

BASE_URL = "https://wxc.gd121.cn/gdecloud/servlet/servletcityweatherall4"
DISTRICT = "441300"
CACHE = os.path.join(os.environ.get("WB_TMP_DIR") or "C:/tmp", "gd121_cache.json")

# A72：缤纷微天气小程序同款 Ra 引擎（反编译 wxc.gd121.cn 的 main.js 得到）。
# 小程序湿度直接取 nowWeather.humidity（带 %），不是露点反算。
RA_BASE = "https://w.gd121.cn/dmz/pm2/output/getDataInterface"
RA_AK, RA_NANO = weather_secrets.ra_keys("YOUR_QWEATHER_KEY", "YOUR_QWEATHER_NANO_ID")

# 站点：与 build_report.py 保持一致（A261：真坐标从 secrets 读，缺省用脱敏值）
POINTS = {
    "ride": weather_secrets.point("ride", {"lat": 23.1100, "lon": 114.4200, "name": "骑行点"}),
    "home": weather_secrets.point("home", {"lat": 23.1100, "lon": 114.4200, "name": "居家点"}),
}

# 中文天气描述 -> WMO 码（与主脚本 WMO 表对齐，用于"天气码"交叉验证展示）
TEXT_TO_WMO = {
    "晴": 0, "晴间多云": 1, "多云": 2, "阴": 3,
    "雾": 45, "轻雾": 45, "霾": 45,
    "毛毛雨": 51, "小雨": 53, "中雨": 63, "大雨": 65, "暴雨": 65,
    "阵雨": 80, "强阵雨": 82, "雷阵雨": 95, "雷雨": 95,
}
# 广东气象内部码 c -> 中文（实测 c 取值 3/3.1/3.3/7/10，映射以 s 文本为准，此处仅兜底）
CODE_TO_WMO = {3: 2, 7: 2, 10: 3}


# A278：气象缺测哨兵值。gd121 实测 5 位 99999（本次事故根因）；
# 国标 QX/T 515-2019 通用特征值 999999（缺测）/999998（不观测）/999996（无数据）同样拦截。
# 这些值一旦漏过就会被当成真值展示（99999 m/s → 12 级），必须全局过滤。
_MISSING_SENTINELS = frozenset((99999.0, 999999.0, 999998.0, 999996.0,
                                -999.0, -9999.0, -99999.0))


def _num(v, default=None, cast=float):
    """数值解析：空/NA/缺测哨兵一律返回 default。A278 全局生效，覆盖所有字段。"""
    try:
        if v is None or v == "" or v == "NA":
            return default
        n = cast(v)
        if n in _MISSING_SENTINELS:
            return default
        return n
    except (TypeError, ValueError):
        return default


def _bounded(v, lo, hi, default=None):
    """A278：物理边界检查。缺测哨兵由 _num 拦截；此处再拦截越界值。"""
    n = _num(v, default=default)
    if n is None or n < lo or n > hi:
        return default
    return n


def _parse_jsonp(raw):
    """JSONP: getdata({...}) -> dict。"""
    s = (raw or "").strip()
    m = re.search(r"[^(]+\((.*)\)\s*;?\s*$", s, re.S)
    body = m.group(1) if m else s.strip().rstrip(";")
    return json.loads(body)


def _http(url, timeout=20):
    ctx = ssl._create_unverified_context()   # 该域名证书链不完整
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return r.read().decode("utf-8", "ignore")


def fetch_ra_now(lat, lon, timeout=20):
    """A72 / A335：抓小程序同款 Ra 引擎 nowWeather（湿度 + 风况真值来源）。

    返回 {"humidity": int|None, "wind": str|None, ...}；失败返回 None。
    走过的接口：w.gd121.cn/dmz/pm2/output/getDataInterface（encrypted=0 明文）。
    注意 Ra 用两位小数经纬度；与小程序 JS 的 Number(i).toFixed(2) 一致。
    A335：小程序 H5 合并逻辑 sk_w = windDirection + windPowerLevel（两字段均有时）。
    """
    try:
        q = urllib.parse.urlencode({
            "ak": RA_AK, "nano": RA_NANO, "encrypted": "0",
            "longitude": "%.2f" % float(lon), "latitude": "%.2f" % float(lat),
        })
        raw = _http(RA_BASE + "?" + q, timeout)
        obj = json.loads(raw)
        data = obj.get("data")
        nw = data.get("nowWeather") if isinstance(data, dict) else None
        if not isinstance(nw, dict):
            return None
        hum_raw = nw.get("humidity")
        hum = None
        if hum_raw is not None:
            v = _num(str(hum_raw).replace("%", "").strip())
            if v is not None and 0.0 <= v <= 100.0:
                hum = int(math.floor(v + 0.5))  # 与 Kotlin roundToInt 一致
        d = str(nw.get("windDirection") or "").strip()
        p = str(nw.get("windPowerLevel") or "").strip()
        wind = (d + p) if (d and p and d != "None" and p != "None") else None
        return {
            "humidity": hum,
            "wind": wind,
            "wind_speed": _bounded(nw.get("windSpeed"), 0, 150),
            "temperature": nw.get("temperature"),
            "weather": nw.get("weather"),
            "weatherTime": nw.get("weatherTime"),
        }
    except Exception:  # noqa - 适配器永不中断主流程
        return None


def fetch_point(key, point=None, timeout=20, ra_now=None):
    """抓单个点位，返回归一化 dict；失败返回 None。

    ra_now 可外部注入（fetch_both 并发抓 Ra 一次复用两点的湿度）；不注入则内部抓。
    """
    point = point or POINTS[key]
    q = urllib.parse.urlencode({
        "DISTRICTCODE": DISTRICT,
        "FROM": "gd121_" + DISTRICT,
        "LNG": point["lon"], "LAT": point["lat"],
        "jsoncallback": "jsonp",
    })
    try:
        obj = _parse_jsonp(_http(BASE_URL + "?" + q, timeout))
        rows = obj.get("rows") or []
        if not rows:
            return None
        ra = ra_now if ra_now is not None else fetch_ra_now(point["lat"], point["lon"], timeout)
        return normalize(rows[0], key, point, ra)
    except Exception:  # noqa - 适配器永不中断主流程
        return None


def normalize(row, key, point, ra_now=None):
    """把接口 row 归一化为统一结构。

    A72：湿度以小程序同款 Ra nowWeather.humidity 为准；Ra 缺失/非法回退老 sk_h。
    """
    # ---- 实况 ----
    # A278：物理边界（气温 -90~60℃ / 湿度 0~100% / 风 0~150m/s / 气压 800~1100hPa）。
    t = _bounded(row.get("sk_t"), -90, 60)
    feel = _bounded(row.get("sk_t_feel"), -90, 60)
    rh = _bounded(row.get("sk_h"), 0, 100)
    # A72：小程序湿度 = Ra nowWeather.humidity（反编译小程序 H5 确认，直接读百分比字段，
    # 不露点反算）。Ra 缺失/非法时回退老 sk_h，绝不显示"—"（A37 精神延续）。
    rh_mini = None
    if isinstance(ra_now, dict):
        cand = ra_now.get("humidity")
        if cand is not None and 0 <= cand <= 100:
            rh_mini = int(cand)
    if rh_mini is None:
        rh_mini = rh  # Ra 失败回退老 sk_h（与小程序 JS 的 ?? u.sk_h 兜底一致）
    wp = _bounded(row.get("sk_wp"), 0, 150)        # m/s（瞬时风）
    # A278：缺测哨兵由 _num 全局拦截；此处再加物理上界。降级到瞬时风由报告端
    # weather_report_html.ten_min_txt 处理，保持 normalize 数据语义不变。
    ss_wp = _bounded(row.get("sk_ss_wp"), 0, 150)  # m/s（十分钟平均风）
    # A334（2026-12-24 实测骑行点 sk_ss_wp=0 而 sk_wp=2.2、sk_w=西北风2级）：
    # gd121 十分钟平均风偶发填 0 作缺测占位，与同期有效瞬时风矛盾。
    # 此处置 None 交给报告端既有降级链取瞬时风；真静风（wp 也=0）保留 0。
    if ss_wp is not None and ss_wp <= 0 and wp is not None and wp > 0:
        ss_wp = None
    # A335：小程序同款风文本（Ra windDirection + windPowerLevel），Ra 异常时报告端
    # 回退 sk_w（骑行点最近站点），与小程序 JS 的 : u.sk_w 同链。
    wind_mini = None
    wind_mini_ms = None
    if isinstance(ra_now, dict):
        cand = ra_now.get("wind")
        if isinstance(cand, str) and cand.strip() and cand.strip() != "None":
            wind_mini = cand.strip()
        cand_ms = _bounded(ra_now.get("wind_speed"), 0, 150)
        if cand_ms is not None:
            wind_mini_ms = cand_ms
    ss_wd = _bounded(row.get("sk_ss_wd"), 0, 360)  # 十分钟平均风向度数
    wd = _bounded(row.get("sk_wd"), 0, 360)        # 瞬时风向度数
    press = _bounded(row.get("sk_p"), 800, 1100)   # hPa
    now = {
        "temp": t, "feel": feel, "rh": rh, "rh_miniprogram": rh_mini,
        "wind_miniprogram": wind_mini,
        "wind_miniprogram_ms": wind_mini_ms,
        "wind_kmh": wp * 3.6 if wp is not None else None,
        "wind_ms": wp, "wind_dir": wd,
        "wind_text": row.get("sk_w") or "",
        # 十分钟平均风：用户要求骑行点展示此值，区别于瞬时风。
        "wind_10m_avg_ms": ss_wp,
        "wind_10m_avg_kmh": ss_wp * 3.6 if ss_wp is not None else None,
        "wind_10m_avg_dir": ss_wd,
        "press": press,
        "station": row.get("sk_name") or "",
        "dist_m": _num(row.get("sk_to_you_meter")),
        "time": row.get("sk_time") or "",
        "weather_text": row.get("sk_s") or "",
        "visi": _num(row.get("sk_visi")),
        "rain_5m": _num(row.get("sk_r5m")),
        "rain_1h": _num(row.get("sk_r1h")),
    }

    # ---- 空气质量（两点同格，取到即为基准）----
    # A278：AQI 0~1000、污染物浓度非负且给物理上界，缺测哨兵由 _num 拦截。
    aqi = {
        "us_aqi": _bounded(row.get("pm_aqi"), 0, 1000),
        "pm2_5": _bounded(row.get("pm_pm25"), 0, 5000),
        "pm10": _bounded(row.get("pm_pm10"), 0, 10000),
        "co": _bounded(row.get("pm_co"), 0, 50000),
        "no2": _bounded(row.get("pm_no2"), 0, 5000),
        "o3": _bounded(row.get("pm_o3"), 0, 5000),
        "so2": _bounded(row.get("pm_so2"), 0, 5000),
        "grade": row.get("pm_q") or "",
        "time": row.get("pm_time") or "",
    }

    # ---- 逐小时 g[] ----
    hourly = []
    for x in row.get("g") or []:
        dt = x.get("dt") or ""
        # "2026-11-25 18:00:00" -> "2026-11-25T18:00:00"
        iso = dt.replace(" ", "T")[:16] + ":00" if dt else ""
        s = x.get("s") or ""
        c = _num(x.get("c"))
        wmo = TEXT_TO_WMO.get(s)
        if wmo is None and c is not None:
            wmo = CODE_TO_WMO.get(int(c))
        hourly.append({
            "time": iso,
            "temp": _num(x.get("t")),
            "rh": _num(x.get("h")),
            "precip": _num(x.get("r")),
            "code": wmo,
            "code_text": s,
            "aqi": _num(x.get("aqi_v")),
            "wind_text": x.get("w") or "",
        })

    # ---- 分钟降水 qpf6min[] ----
    minute = []
    for x in row.get("qpf6min") or []:
        dt = x.get("dt") or ""
        iso = dt.replace(" ", "T")[:19] if dt else ""
        minute.append({"time": iso, "precip": _num(x.get("r"))})
    minute_summary = row.get("qpf6min_summary") or ""

    return {
        "key": key,
        "name": point.get("name", key),
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "now": now, "aqi": aqi,
        "hourly": hourly, "minute": minute,
        "minute_summary": minute_summary,
        "release": row.get("f_release") or "",
    }


def fetch_both(timeout=20):
    """抓两个点位。返回 {"ride":..., "home":..., "fetched_at":...}；任一点失败记 None。

    A72：home 湿度按 home 坐标抓 Ra（小程序实况条展示的就是 home 点）；
    A335：ride 风况按 ride 坐标抓 Ra（小程序展示的骑行点风况）。
    """
    out = {"ride": None, "home": None,
           "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    for key, point in POINTS.items():
        ra = fetch_ra_now(point["lat"], point["lon"], timeout)
        out[key] = fetch_point(key, point, timeout, ra_now=ra)
    return out


def load_cache():
    if not os.path.exists(CACHE):
        return None
    try:
        with open(CACHE, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if (d.get("ride") or d.get("home")) else None
    except Exception:  # noqa
        return None


def save_cache(data):
    try:
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        return True
    except Exception:  # noqa
        return False


def load(offline=False, timeout=20):
    """统一入口：在线先抓，失败回落缓存；离线只读缓存。

    返回 data 或 None。调用方据此决定是否启用基准。
    """
    if not offline:
        data = fetch_both(timeout)
        if data.get("ride") or data.get("home"):
            if data.get("ride") and data.get("home"):
                save_cache(data)
            return data
    return load_cache()


def aqi_baseline(data):
    """返回可直接替换报告 AQI 的基准 dict（优先 home，两点同格）。"""
    if not data:
        return None
    p = data.get("home") or data.get("ride")
    if not p:
        return None
    return p.get("aqi")


def now_baseline(data, key):
    if not data:
        return None
    p = data.get(key) or data.get("home") or data.get("ride")
    return p.get("now") if p else None


def nearest_hour(data, key, date, hour, tol=2):
    """在 GD121 逐小时里取最接近 date+hour 的一条，返回 dict 或 None。"""
    if not data:
        return None
    p = data.get(key) or {}
    target = f"{date}T{hour:02d}:00"
    best, bestd = None, 1e9
    for x in p.get("hourly") or []:
        if not x.get("time"):
            continue
        try:
            d = abs((int(x["time"][11:13]) + int(date[:4]) * 0) - hour)
        except (ValueError, IndexError):
            continue
        if not x["time"].startswith(date):
            continue
        if d < bestd:
            best, bestd = x, d
    return best if bestd <= tol else None
