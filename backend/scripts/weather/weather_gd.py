#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""广东应急气象（gd121.cn / 缤纷微天气同款）数据适配器。

设计原则（只读、可降级、零侵入）：
1. 只依赖标准库；抓两个数位点（小桂绿道、启航新时代2栋），按经纬度取 JSONP。
2. 归一化输出统一结构，缓存到 C:/tmp/gd121_cache.json。
3. 任何失败都返回 None 或空结构，调用方据此降级到原有 Open-Meteo 链路，
   绝不因为本适配器异常而中断日报/提醒。

字段能力（实测 2026-11-25）：
- 实况 sk_*: 气温 sk_t、体感 sk_t_feel、湿度 sk_h、风 sk_w/sk_wp(m/s)/sk_wd(度)、
  气压 sk_p、站点 sk_name、距站点 sk_to_you_meter、分钟降水 sk_r5m/sk_r1h。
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
import time
import urllib.parse
import urllib.request

BASE_URL = "https://wxc.gd121.cn/gdecloud/servlet/servletcityweatherall4"
DISTRICT = "441300"
CACHE = os.path.join(os.environ.get("WB_TMP_DIR") or "C:/tmp", "gd121_cache.json")

# 站点：与 build_report.py 保持一致
POINTS = {
    "ride": {"lat": 22.666103, "lon": 114.514066, "name": "澳头—小桂绿道"},
    "home": {"lat": 22.71262, "lon": 114.532656, "name": "启航新时代2栋"},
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


def _num(v, default=None, cast=float):
    try:
        if v is None or v == "" or v == "NA":
            return default
        return cast(v)
    except (TypeError, ValueError):
        return default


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


def fetch_point(key, point=None, timeout=20):
    """抓单个点位，返回归一化 dict；失败返回 None。"""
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
        return normalize(rows[0], key, point)
    except Exception:  # noqa - 适配器永不中断主流程
        return None


def normalize(row, key, point):
    """把接口 row 归一化为统一结构。"""
    # ---- 实况 ----
    t = _num(row.get("sk_t"))
    feel = _num(row.get("sk_t_feel"))
    rh = _num(row.get("sk_h"))
    wp = _num(row.get("sk_wp"))          # m/s
    wd = _num(row.get("sk_wd"))          # 风向度数
    press = _num(row.get("sk_p"))        # hPa
    now = {
        "temp": t, "feel": feel, "rh": rh,
        "wind_kmh": wp * 3.6 if wp is not None else None,
        "wind_ms": wp, "wind_dir": wd,
        "wind_text": row.get("sk_w") or "",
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
    aqi = {
        "us_aqi": _num(row.get("pm_aqi")),
        "pm2_5": _num(row.get("pm_pm25")),
        "pm10": _num(row.get("pm_pm10")),
        "co": _num(row.get("pm_co")),
        "no2": _num(row.get("pm_no2")),
        "o3": _num(row.get("pm_o3")),
        "so2": _num(row.get("pm_so2")),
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
    """抓两个点位。返回 {"ride":..., "home":..., "fetched_at":...}；任一点失败记 None。"""
    out = {"ride": None, "home": None,
           "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    for key, point in POINTS.items():
        out[key] = fetch_point(key, point, timeout)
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
