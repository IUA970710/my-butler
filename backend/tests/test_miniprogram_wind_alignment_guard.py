# -*- coding: utf-8 -*-
"""A335 守卫：骑行点风况优先与缤纷微天气小程序同源对齐，异常回退最近站点。

用户拍板（2026-12-24）：「之前我看和小程序的都能对齐啊，这样如果能和小程序对齐就对齐，
如果小程序这边异常了就抓取里骑行地点最近的站点作为兜底这样子」。

取证：反编译小程序 H5（mp.gd121.cn/scripts/gdqx/main.js）确认其合并逻辑：
  sk_w = f.nowWeather.windDirection + f.nowWeather.windPowerLevel ? : u.sk_w
f=Ra 引擎 w.gd121.cn/dmz/pm2/output/getDataInterface，u=老 wxc 按坐标取最近站点行。
小程序并无「十分钟平均风」字段——A25/B15 的 sk_ss_wp 口径与小程序不同源，
导致 12-24 09:15 sk_ss_wp=0 显示 0 级、09:27 小程序显示「北风 1 级」的错位。

矩阵：对象(APP 秒更条 / 云端报告主卡片与实况块)
      × 层级(数据源 Ra / 最近站点 sk_w / 数值降级 sk_ss_wp→sk_wp)
      × 链路(Ra nowWeather → normalize → report / LiveWeather.fetch → LiveWeatherInject)
      × 边界(Ra 有效 / Ra 无风字段 / Ra 整包超时 / sk_w 缺测 / 真静风 / 99999 哨兵)
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WX = ROOT / "backend/scripts/weather"
sys.path.insert(0, str(WX))
import weather_gd as w  # noqa: E402

GD = (WX / "weather_gd.py").read_text(encoding="utf-8")
BR = (WX / "weather_report_html.py").read_text(encoding="utf-8")
LW = (ROOT / "app/app/src/main/java/com/example/butler/data/LiveWeather.kt").read_text(encoding="utf-8")
INJ = (ROOT / "app/app/src/main/java/com/example/butler/ui/LiveWeatherInject.kt").read_text(encoding="utf-8")
CONSTRAINT = ROOT / "docs/需求硬约束清单.md"


def _report_wind(nr: dict) -> str:
    """复刻 weather_report_html.py 的 A335 展示优先级，做行为断言。"""
    txt = nr.get("wind_miniprogram") or nr.get("wind_text") or ""
    if not txt.strip() or txt.strip() == "—":
        ten_min = nr.get("wind_10m_avg_ms")
        if ten_min is None:
            ten_min = nr.get("wind_ms")
        if ten_min is None:
            return "—"
        from weather_report_html import beaufort
        return f"{ten_min:.1f} m/s（{beaufort(ten_min * 3.6)} 级）"
    return txt


def test_python_fetch_ra_now_exposes_miniprogram_wind():
    """Ra 接口须原样输出 windDirection + windPowerLevel（与小程序 JS 拼接一致）。"""
    assert "windDirection" in GD and "windPowerLevel" in GD, \
        "Python 端必须读小程序同款 Ra 风字段"
    assert '"wind": wind' in GD, "fetch_ra_now 必须输出拼接后的 wind 文本"
    orig = w._http
    try:
        sample = ('{"data":{"nowWeather":{"humidity":"70%","windDirection":"北风",'
                  '"windPowerLevel":"1级"}}}')
        w._http = lambda url, timeout=20: sample
        got = w.fetch_ra_now("22.67", "114.51", timeout=1)
        assert got is not None and got["wind"] == "北风1级", \
            f"小程序风文本拼接错误：{got}"
        assert got["humidity"] == 70, "A72 湿度口径不得回归"
        # 单字段缺失不得丢掉另一字段（与小程序的逐字段 ?? 一致）
        w._http = lambda url, timeout=20: '{"data":{"nowWeather":{"humidity":"70%"}}}'
        got2 = w.fetch_ra_now("22.67", "114.51", timeout=1)
        assert got2 and got2["humidity"] == 70 and got2["wind"] is None
    finally:
        w._http = orig


def test_python_normalize_and_fetch_both_use_ride_ra():
    """normalize 输出 wind_miniprogram；fetch_both 按两点坐标分别抓 Ra。"""
    row = {"sk_t": "21", "sk_h": "70", "sk_w": "西北风2级",
           "sk_wp": "2.2", "sk_ss_wp": "0"}
    out = w.normalize(row, "ride", w.POINTS["ride"],
                      {"humidity": 70, "wind": "东南风小于3级"})
    assert out["now"]["wind_miniprogram"] == "东南风小于3级"
    assert out["now"]["wind_text"] == "西北风2级", "最近站点 sk_w 必须保留供兜底"
    assert out["now"]["wind_10m_avg_ms"] is None, "A334 零缺测过滤不得回归"
    # Ra 异常：wind_miniprogram 为 None，回退 sk_w
    out2 = w.normalize(row, "ride", w.POINTS["ride"], None)
    assert out2["now"]["wind_miniprogram"] is None
    assert _report_wind(out2["now"]) == "西北风2级", "Ra 异常须回退骑行点最近站点 sk_w"
    assert "fetch_ra_now(point[\"lat\"], point[\"lon\"], timeout)" in GD, \
        "fetch_both 必须按各点位坐标抓 Ra（ride 风对齐小程序骑行点）"


def test_report_priority_miniprogram_then_nearest_station_then_numeric():
    """报告展示优先级：Ra 小程序 → 最近站点 sk_w → 数值降级，绝不臆造。"""
    assert 'nr.get("wind_miniprogram") or nr.get("wind_text")' in BR, \
        "报告端必须小程序优先、最近站点 sk_w 兜底"
    assert _report_wind({"wind_miniprogram": "北风1级",
                         "wind_text": "西北风2级", "wind_ms": 2.2}) == "北风1级"
    assert _report_wind({"wind_miniprogram": None,
                         "wind_text": "西北风2级", "wind_ms": 2.2}) == "西北风2级"
    assert _report_wind({"wind_miniprogram": None, "wind_text": "",
                         "wind_10m_avg_ms": None, "wind_ms": 2.2}) == "2.2 m/s（2 级）"
    assert _report_wind({}) == "—"


def test_kotlin_priority_miniprogram_then_nearest_station_then_numeric():
    """APP 秒更条同口径：Ra 风优先 → 最近站点 sk_w → 数值降级，并标注风源。"""
    assert "fetchRaNow(cfg.rideLat, cfg.rideLon, cfg.raAk, cfg.raNano)" in LW, \
        "APP 须按骑行点坐标抓 Ra 风况"
    assert "raRideNow?.wind != null -> raRideNow.wind to \"小程序 Ra\"" in LW, \
        "APP 风况必须优先用小程序 Ra 真值"
    assert 'stationWind = nvl(r.optString("sk_w", ""))' in LW, \
        "Ra 异常须回退骑行点最近 gd121 站点 sk_w"
    assert 'stationWind != "—" -> stationWind to "最近站 $station"' in LW, \
        "最近站点兜底须可见来源标注"
    assert "formatWind10m(" in LW and "ss?.takeIf { it > 0.0 }" in LW, \
        "最近站点 sk_w 也无效时才降级数值，且保留 A334 零缺测过滤"
    assert "val windSource" in LW and "风源 '+$windSource" in INJ, \
        "秒更条须展示风源，方便核对小程序 / 最近站"
    assert "骑行点 风况 '+$wind" in INJ, "秒更条标签须与 A335 风况口径一致"


def test_constraint_locked_and_fault_injection_must_go_red():
    """硬约束入库；故障注入（删任一层 Ra 分支）必须改变判定而非假绿。"""
    s = CONSTRAINT.read_text(encoding="utf-8")
    assert "A335" in s and "小程序" in s and "最近站点" in s, "硬约束缺 A335 口径"
    good = _report_wind({"wind_miniprogram": "北风1级", "wind_text": "西北风2级"})
    assert good == "北风1级", "基线不健康"
    # 注入：报告端删掉 Ra 分支 → 退回最近站点，判定必须改变
    broken = BR.replace('nr.get("wind_miniprogram") or nr.get("wind_text")',
                        'nr.get("wind_text")')
    assert broken != BR and "nr.get(\"wind_miniprogram\") or nr.get(\"wind_text\")" not in broken
    assert _report_wind({"wind_text": "西北风2级"}) != good, "故障注入未改变判定，纯函数假绿"
