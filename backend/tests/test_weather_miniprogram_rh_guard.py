# -*- coding: utf-8 -*-
"""守卫 A72（2026-12-01 认知翻转）：实况湿度必须真正和缤纷微天气小程序一致。

事故：2026-12-01 08:56 用户抓到 APP 湿度 96%（曾 100%）vs 小程序 89%。
反编译小程序同款 H5（wxc.gd121.cn 的 main.js）确认其合并逻辑：
  sk_h = f.nowWeather?.humidity ? 去掉"%" : u.sk_h
f=Ra 引擎（w.gd121.cn/dmz/pm2/output/getDataInterface），u=老 wxc 接口。
**小程序直接读 Ra 的 nowWeather.humidity 百分比字段，根本不做露点反算。**

A32（2026-11-28）"露点反算≈小程序（69%≈69%）"只是两次巧合吻合，方向从一开始就错。
2026-12-01 sk_V12310=sk_t=22.5 → Magnus 反算必然 100%（卡在 A37 的 >100 边界没触发），
物理不可能值漏到 APP，漏洞暴露。

A72 正解：APP 与报告都直接读 Ra nowWeather.humidity；Ra 失败回退老 sk_h。
禁止再用 sk_V12310 露点反算冒充小程序口径。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
LW = APP / "data" / "LiveWeather.kt"
WX = ROOT / "backend" / "scripts" / "weather" / "weather_gd.py"
CONSTRAINT = ROOT / "docs" / "需求硬约束清单.md"


def _sources(*names):
    """2026-12-01 拆模块后，源码断言须同时看主文件与全部子模块（断言本身不变）。"""
    return "\n".join((ROOT / "backend/scripts/weather" / n).read_text(encoding="utf-8")
                     for n in names)


BUILD = _sources("build_report.py", "weather_report_html.py", "weather_data.py", "window_score.py")


def test_android_reads_ra_humidity_miniprogram_true_value():
    """APP 必须读小程序同款 Ra humidity，不再露点反算。"""
    s = LW.read_text(encoding="utf-8")
    assert "RA_BASE" in s and "w.gd121.cn/dmz/pm2/output/getDataInterface" in s, \
        "APP 必须接入小程序同款 Ra 引擎接口"
    # A262：ak/nano 从本机导入配置传入，公开源码不得再出现真 key 常量
    assert "cfg.raAk" in s and "cfg.raNano" in s, "Ra 接口必须带本机导入的 ak/nano"
    assert "ak=$ak" in s and "nano=$nano" in s, "Ra URL 必须使用传入参数"
    assert "encrypted=0" in s, "Ra 接口必须明文取数"
    assert "nowWeather" in s and 'optString("humidity"' in s, \
        "APP 必须直接读 nowWeather.humidity（小程序真值）"
    # A278：回退 sk_h 仍须 Ra 优先，但改走 validText 过滤缺测哨兵（防 99999% 湿度）。
    assert 'homeRh = rhFromRa ?: validText(h.optString("sk_h"' in s, \
        "homeRh 必须 Ra 优先、失败回退 sk_h 且经有效值过滤（与小程序 ?? u.sk_h 一致）"
    # 禁止露点反算再冒充小程序口径（历史 A32 手段已证伪）
    assert "17.625" not in s, "禁止 Magnus 露点反算系数残留"
    assert "243.04" not in s, "禁止 Magnus 露点反算系数残留"
    assert "formatRhMiniProgram" not in s, "formatRhMiniProgram（露点反算）必须删除"
    assert "fetchRaNow" in s, "必须提供 Ra 实况（湿度+风况）抓取函数"
    assert "try {" in s and "catch (e: Exception)" in s, "Ra 抓取必须 try-catch 不崩主线程（P0）"


def test_python_normalize_uses_ra_not_dewpoint():
    """Python 归一化必须输出 Ra 真值，而非露点反算。"""
    s = WX.read_text(encoding="utf-8")
    assert "RA_BASE" in s and "w.gd121.cn/dmz/pm2/output/getDataInterface" in s, \
        "Python 端必须接入 Ra 接口"
    assert "RA_AK" in s and "RA_NANO" in s and "encrypted" in s
    assert "fetch_ra_now" in s and "nowWeather" in s and "humidity" in s
    assert "rh_miniprogram" in s, "归一化必须输出小程序口径湿度字段"
    assert "17.625" not in s and "243.04" not in s, \
        "Python 端必须删除露点反算（A72 证伪）"
    sys.path.insert(0, str(WX.parent))
    import weather_gd as w
    row = {"sk_t": "22.5", "sk_h": "74", "sk_V12310": "22.5"}
    # Ra 真值优先：给 89 就输出 89，不受 sk_V12310=sk_t 影响（旧口径会算出 100）
    out = w.normalize(row, "home", w.POINTS["home"], {"humidity": 89})
    assert out["now"]["rh_miniprogram"] == 89, \
        f"Ra 真值 89 必须原样透传，实际 {out['now']['rh_miniprogram']}"
    assert out["now"]["rh"] == 74, "sk_h 保留为 rh 兼容字段，便于排查口径差异"
    # Ra 缺失/非法回退 sk_h（绝不显示"—"）
    for bad in (None, {}, {"humidity": None}, {"humidity": 101}, {"humidity": -1}):
        got = w.normalize(row, "home", w.POINTS["home"], bad)["now"]["rh_miniprogram"]
        assert got == 74, f"Ra 异常 {bad} 应回退 sk_h=74，实际 {got}"


def test_ra_humidity_strips_percent_sign():
    """Ra humidity 带 %（如 '75%'），必须去掉后取整。"""
    sys.path.insert(0, str(WX.parent))
    import weather_gd as w
    # 直接测字段解析：'75%' -> 75
    # 通过 monkeypatch _http 走 fetch_ra_now 全链路，验证去 %
    orig = w._http
    try:
        w._http = lambda url, timeout=20: '{"data":{"nowWeather":{"humidity":"76%","temperature":23}}}'
        got = w.fetch_ra_now("22.71", "114.53", timeout=1)
        assert got is not None and got["humidity"] == 76, \
            f"'76%' 应解析为 76，实际 {got}"
    finally:
        w._http = orig


def test_dewpoint_equals_temp_no_longer_yields_100():
    """回归锁死本次事故：sk_V12310 == sk_t 时旧口径会算 100%，新口径必须读 Ra。"""
    sys.path.insert(0, str(WX.parent))
    import weather_gd as w
    row = {"sk_t": "22.5", "sk_h": "74", "sk_V12310": "22.5"}
    # Ra 给 89 → 必须 89（旧露点反算会给 100）
    out = w.normalize(row, "home", w.POINTS["home"], {"humidity": 89})
    assert out["now"]["rh_miniprogram"] != 100, \
        "sk_V12310=sk_t 时不得再出现旧口径的 100%"


def test_build_report_prefers_miniprogram_rh():
    s = BUILD
    assert 'nh.get("rh_miniprogram")' in s and "is not None" in s, \
        "云端报告湿度必须优先小程序口径（含 0 值），sk_h 只作兜底"
    assert "A72" in s, "build_report 必须标注 A72 口径依据"


def test_constraint_locked():
    s = CONSTRAINT.read_text(encoding="utf-8")
    assert "A32" in s and "以缤纷微天气小程序为准" in s, "硬约束必须保留 A32 目标"
    assert "A72" in s, "硬约束必须锁定 A72（Ra humidity 真值口径）"
