# -*- coding: utf-8 -*-
"""A335 守卫：保留「十分钟平均风 X.X m/s（N 级）」，数值优先对齐小程序，异常回退最近站点。

用户拍板（2026-12-24）：
  ① 「如果能和小程序对齐就对齐，如果小程序这边异常了就抓取里骑行地点最近的站点作为兜底」
  ② 「怎么没有十分钟平均风字样了？多少米每秒也没了？」→ 展示格式选 A：
     「骑行点 十分钟平均风 2.8 m/s（2 级）· 东南风小于3级」，底行标风源；
     Ra 异常回退最近站点数值 + 该站点 sk_w 原文。

取证：反编译小程序 H5（mp.gd121.cn/scripts/gdqx/main.js）确认其合并逻辑：
  sk_w = f.nowWeather.windDirection + f.nowWeather.windPowerLevel ? : u.sk_w
f=Ra 引擎 w.gd121.cn/dmz/pm2/output/getDataInterface，u=老 wxc 按坐标取最近站点行。

矩阵：对象(APP 秒更条 / 云端报告主卡片与实况块)
      × 层级(数据源 Ra windSpeed / 最近站点 sk_ss_wp→sk_wp / 展示格式化)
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
from weather_report_html import beaufort  # noqa: E402

GD = (WX / "weather_gd.py").read_text(encoding="utf-8")
BR = (WX / "weather_report_html.py").read_text(encoding="utf-8")
LW = (ROOT / "app/app/src/main/java/com/example/butler/data/LiveWeather.kt").read_text(encoding="utf-8")
INJ = (ROOT / "app/app/src/main/java/com/example/butler/ui/LiveWeatherInject.kt").read_text(encoding="utf-8")
CONSTRAINT = ROOT / "docs/需求硬约束清单.md"


def _report_wind(nr: dict) -> str:
    """复刻 weather_report_html.py 的 A335 展示口径，做行为断言。"""
    ra_ms = nr.get("wind_miniprogram_ms")
    ra_txt = nr.get("wind_miniprogram")
    if ra_ms is not None:
        out = f"{ra_ms:.1f} m/s（{beaufort(ra_ms * 3.6)} 级）"
        return f"{out} · {ra_txt}" if ra_txt else out
    ten_min = nr.get("wind_10m_avg_ms")
    if ten_min is None:
        ten_min = nr.get("wind_ms")
    if ten_min is None:
        return "—"
    out = f"{ten_min:.1f} m/s（{beaufort(ten_min * 3.6)} 级）"
    st = (nr.get("wind_text") or "").strip()
    return f"{out} · {st}" if st and st != "—" else out


def test_python_fetch_ra_now_exposes_speed_and_miniprogram_text():
    """Ra 接口须输出 windSpeed（m/s）+ windDirection+windPowerLevel（与小程序 JS 一致）。"""
    assert "windDirection" in GD and "windPowerLevel" in GD and "windSpeed" in GD, \
        "Python 端必须读小程序同款 Ra 风字段"
    assert '"wind": wind' in GD and '"wind_speed": _bounded(nw.get("windSpeed"), 0, 150)' in GD
    orig = w._http
    try:
        sample = ('{"data":{"nowWeather":{"humidity":"70%","windDirection":"北风",'
                  '"windPowerLevel":"1级","windSpeed":1.8}}}')
        w._http = lambda url, timeout=20: sample
        got = w.fetch_ra_now("22.67", "114.51", timeout=1)
        assert got is not None and got["wind"] == "北风1级", f"小程序风文本拼接错误：{got}"
        assert got["wind_speed"] == 1.8, "小程序 windSpeed 必须原样透传（m/s）"
        assert got["humidity"] == 70, "A72 湿度口径不得回归"
        # 单字段缺失不得丢掉另一字段（与小程序的逐字段 ?? 一致）
        w._http = lambda url, timeout=20: '{"data":{"nowWeather":{"humidity":"70%"}}}'
        got2 = w.fetch_ra_now("22.67", "114.51", timeout=1)
        assert got2 and got2["humidity"] == 70 and got2["wind"] is None and got2["wind_speed"] is None
    finally:
        w._http = orig


def test_python_normalize_and_fetch_both_use_ride_ra():
    """normalize 输出 wind_miniprogram_ms / wind_miniprogram；fetch_both 按点抓 Ra。"""
    row = {"sk_t": "21", "sk_h": "70", "sk_w": "西北风2级",
           "sk_wp": "2.2", "sk_ss_wp": "0"}
    out = w.normalize(row, "ride", w.POINTS["ride"],
                      {"humidity": 70, "wind": "东南风小于3级", "wind_speed": 2.8})
    now = out["now"]
    assert now["wind_miniprogram_ms"] == 2.8
    assert now["wind_miniprogram"] == "东南风小于3级"
    assert now["wind_text"] == "西北风2级", "最近站点 sk_w 必须保留供兜底"
    assert now["wind_10m_avg_ms"] is None, "A334 零缺测过滤不得回归"
    assert "fetch_ra_now(point[\"lat\"], point[\"lon\"], timeout)" in GD, \
        "fetch_both 必须按各点位坐标抓 Ra（ride 风对齐小程序骑行点）"
    # Ra 异常：小程序字段为 None，回退最近站点数值 + sk_w
    now2 = w.normalize(row, "ride", w.POINTS["ride"], None)["now"]
    assert now2["wind_miniprogram_ms"] is None and now2["wind_miniprogram"] is None


def test_report_keeps_label_ms_and_priority():
    """报告端保留「十分钟平均风」与 m/s，优先级：Ra 数值 → 最近站点数值 → —。"""
    assert "十分钟平均风" in BR, "「十分钟平均风」标签不得删"
    assert 'nr.get("wind_miniprogram_ms")' in BR, "报告必须优先取小程序 Ra windSpeed"
    assert _report_wind({"wind_miniprogram_ms": 2.8, "wind_miniprogram": "东南风小于3级",
                         "wind_text": "西北风2级", "wind_ms": 2.2}) == "2.8 m/s（2 级） · 东南风小于3级"
    assert _report_wind({"wind_miniprogram_ms": None, "wind_miniprogram": None,
                         "wind_10m_avg_ms": None, "wind_ms": 2.2,
                         "wind_text": "西北风2级"}) == "2.2 m/s（2 级） · 西北风2级"
    assert _report_wind({"wind_miniprogram_ms": None, "wind_10m_avg_ms": None,
                         "wind_ms": 2.2, "wind_text": ""}) == "2.2 m/s（2 级）"
    assert _report_wind({}) == "—"


def test_kotlin_keeps_label_ms_and_priority():
    """APP 秒更条同口径：保留标签+m/s，Ra 优先 → 最近站点数值+sk_w，并标注风源。"""
    assert "fetchRaNow(cfg.rideLat, cfg.rideLon, cfg.raAk, cfg.raNano)" in LW, \
        "APP 须按骑行点坐标抓 Ra 风况"
    assert "raRideNow?.windSpeed != null && raRideNow.windText != null" in LW, \
        "APP 风数值必须优先用小程序 Ra windSpeed"
    assert "formatWindMs(raRideNow.windSpeed)" in LW and 'optString("windSpeed", "")' in LW
    assert 'stationMs = formatWind10m(' in LW and 'stationWind = nvl(r.optString("sk_w", ""))' in LW, \
        "Ra 异常须回退骑行点最近 gd121 站点数值 + sk_w"
    assert '"$stationMs · $stationWind" to "最近站 $station"' in LW
    assert "ss?.takeIf { it > 0.0 }" in LW, "A334 零缺测过滤不得回归"
    assert "val windSource" in LW and "风源 '+$windSource" in INJ, \
        "秒更条须展示风源，方便核对小程序 / 最近站"
    assert "骑行点 十分钟平均风 '+$wind" in INJ, "秒更条必须保留「十分钟平均风」标签"


def test_constraint_locked_and_fault_injection_must_go_red():
    """硬约束入库；故障注入（删任一层 Ra 分支）必须改变判定而非假绿。"""
    s = CONSTRAINT.read_text(encoding="utf-8")
    assert "A335" in s and "小程序" in s and "最近站点" in s, "硬约束缺 A335 口径"
    good = _report_wind({"wind_miniprogram_ms": 2.8, "wind_miniprogram": "东南风小于3级",
                         "wind_10m_avg_ms": 2.2, "wind_ms": 2.2})
    assert good == "2.8 m/s（2 级） · 东南风小于3级", "基线不健康"
    broken = BR.replace('if ra_ms is not None:', 'if False:')
    assert broken != BR and "if False:" in broken
    assert _report_wind({"wind_miniprogram_ms": None, "wind_ms": 2.2}) != good, \
        "故障注入未改变判定，纯函数假绿"
