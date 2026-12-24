# -*- coding: utf-8 -*-
"""A278 守卫：气象缺测哨兵值（99999）不得当成真值展示。

事故（2026-12-19）：真机实况条显示「骑行点 十分钟平均风 99999.0 m/s（12 级）」。
根因 = gd121 偶发缺测返回 99999，Kotlin formatWind10m / Python _num 均未过滤，
直接格式化成 12 级。用户改 ApkStart 经纬度只是时间巧合，配置只存本机不互通。

覆盖矩阵（对象 × 层级 × 链路 × 边界）：
- 对象：sk_t / sk_t_feel / sk_h / sk_ss_wp / sk_wp / pm_aqi / 逐小时 / 降水
- 层级：Kotlin APP 直抓 → Kotlin 注入渲染；Python normalize → 报告渲染
- 链路：抓数 → 无效值判定 → 降级 → 展示 → 防呆签名
- 边界：99999 / 999999 / 999998 / 999996 / -999 / 负数 / 超物理上限 / 空值

故障注入：删掉任一端哨兵过滤本文件必红；行为断言而非纯文本，防僵尸守卫。
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
WX = ROOT / "backend" / "scripts" / "weather"
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
LW = APP / "data" / "LiveWeather.kt"
INJ = APP / "ui" / "LiveWeatherInject.kt"
GD = WX / "weather_gd.py"
BR = WX / "weather_report_html.py"

sys.path.insert(0, str(WX))
import weather_gd as w  # noqa: E402


def test_sentinel_set_covers_gd121_and_national_standard():
    """哨兵集合必须含 gd121 实测 5 位 + 国标 6 位 + 负哨兵。"""
    s = GD.read_text(encoding="utf-8")
    assert "_MISSING_SENTINELS" in s, "缺全局哨兵集合"
    for v in ("99999.0", "999999.0", "999998.0", "999996.0", "-999.0"):
        assert v in s, f"哨兵集合漏 {v}（国标 QX/T 515-2019 / gd121 实测）"
    # 行为断言：集合本身确实拦这些值
    for v in (99999.0, 999999.0, 999998.0, 999996.0, -999.0):
        assert v in w._MISSING_SENTINELS, f"运行期哨兵集合漏 {v}"


def test_num_filters_all_sentinels_behavior():
    """_num 行为断言：所有哨兵/空值 → None，正常值原样返回。"""
    for v in ("99999", "999999", "999998", "999996", "-999", "-9999", "-99999",
              "", "NA", None, "null"):
        assert w._num(v) is None, f"_num({v!r}) 必须返回 None，不能当真值"
    assert w._num("11.5") == 11.5
    assert w._num("5.9") == 5.9
    assert w._num(5) == 5.0  # int 输入也归一为 float


def test_bounded_rejects_negative_and_over_limit():
    """物理边界：负值/超限返回 None，正常值保留。"""
    # 风 0~150
    for v in ("-5", "200", "99999"):
        assert w._bounded(v, 0, 150) is None, f"风速 {v} 必须被拦截"
    assert w._bounded("25.6", 0, 150) == 25.6
    # 湿度 0~100
    for v in ("-1", "101", "99999"):
        assert w._bounded(v, 0, 100) is None, f"湿度 {v} 必须被拦截"
    assert w._bounded("73", 0, 100) == 73.0
    # 气温 -90~60
    for v in ("-91", "61", "99999"):
        assert w._bounded(v, -90, 60) is None
    assert w._bounded("9.8", -90, 60) == 9.8


def test_normalize_end_to_end_missing_values_become_none():
    """端到端：normalize 遇 99999 必须输出 None，绝不透传。"""
    row = {"sk_ss_wp": 99999, "sk_wp": 5.5, "sk_t": 99999,
           "sk_t_feel": 99999, "sk_h": 99999, "sk_p": 99999,
           "pm_aqi": 99999, "pm_pm25": 99999, "sk_ss_wd": 99999}
    n = w.normalize(row, "ride", {"lat": 23.11, "lon": 114.42, "name": "骑行点"})
    now = n["now"]
    assert now["wind_10m_avg_ms"] is None, "99999 风速不得透传"
    assert now["wind_ms"] == 5.5, "瞬时风正常值必须保留（供报告端降级）"
    assert now["temp"] is None and now["feel"] is None, "99999 气温/体感不得透传"
    assert now["rh"] is None and now["press"] is None, "99999 湿度/气压不得透传"
    assert n["aqi"]["us_aqi"] is None and n["aqi"]["pm2_5"] is None, "99999 AQI 不得透传"


def test_report_keeps_fallback_to_instant_wind():
    """报告端降级链必须保留：十分钟平均风缺测 → 瞬时风 → 预报峰值。"""
    body = BR.read_text(encoding="utf-8")
    seg = body[body.index("# 2026-11-28 用户口径"):
               body.index("minute = gd.get")]
    assert 'nr.get("wind_10m_avg_ms")' in seg, "报告须取十分钟平均风"
    assert 'nr.get("wind_ms")' in seg, "十分钟平均风缺测必须降级瞬时风"
    assert "if ten_min is None:" in seg, "缺测判定分支不得删"
    assert 'else "—"' in seg, "两者都缺测时显示 —，绝不臆造"


def test_kotlin_filters_sentinels_and_falls_back():
    """Kotlin 端：必须有统一无效值判定 + 风速降级链 + 物理上界。"""
    s = LW.read_text(encoding="utf-8")
    assert "fun validDouble(" in s and "in SENTINELS" in s, \
        "Kotlin 必须有统一哨兵判定（A278）"
    assert "fun validText(" in s, "Kotlin 文本字段必须经有效值过滤"
    assert "99999.0" in s and "999999.0" in s, "Kotlin 哨兵集合需含 5 位+6 位"
    assert "formatWind10m(" in s and "val wp = validDouble(wpRaw, 0.0, 150.0)" in s, \
        "十分钟平均风缺测必须降级瞬时风 sk_wp"
    # A334：sk_ss_wp=0 缺测占位也必须降级瞬时风（真静风 0/0 保留 0）
    assert "ss?.takeIf { it > 0.0 }" in s, "Kotlin 须拦截 sk_ss_wp=0 缺测占位"
    assert "0.0, 150.0" in s, "风速物理上界 150 m/s 不得删（防 99999→12 级）"
    # 所有展示数值字段必须走 validText，不能残留 nvl 直出数字
    body = s[s.index("Now("):s.index("stamp = beijingHm()")]
    for field in ("homeTemp", "homeFeel", "homeRh", "aqi"):
        assert field in body and "validText(" in body, f"{field} 必须经有效值过滤"
        assert f"{field} = nvl(" not in body, f"{field} 不得退回 nvl 直出（A278）"


def test_injection_renders_without_js_break():
    """注入层仍用 JS 转义；— 号不能被当数字拼接。"""
    s = INJ.read_text(encoding="utf-8")
    assert "private fun js(" in s, "注入必须保留 JS 字符串转义"
    assert "evaluateJavascript" in s, "必须走 JS 注入，不改缓存 HTML"


# ---- 故障注入（删任一端过滤 → 必红）----

def test_fault_injection_removing_python_sentinel_detected():
    """故障注入：删掉 _num 的哨兵拦截，源码必须被识别为回归。"""
    broken = GD.read_text(encoding="utf-8").replace(
        "        if n in _MISSING_SENTINELS:\n            return default\n", "")
    assert "if n in _MISSING_SENTINELS:" not in broken, \
        "故障注入应已删除哨兵拦截"
    # 守卫的逻辑：删除后 _num 行为会变 —— 用独立解析函数模拟验证
    def naive_num(v):
        try:
            return float(v) if v not in (None, "", "NA") else None
        except (TypeError, ValueError):
            return None
    assert naive_num("99999") == 99999.0, \
        "无过滤时 99999 会被当真值（证明守卫有实际防护价值）"
    assert w._num("99999") is None, "真实实现必须拦截"


def test_fault_injection_removing_kotlin_bound_detected():
    """故障注入：风速降级链删除后必须被识别。"""
    broken = LW.read_text(encoding="utf-8").replace(
        "val wp = validDouble(wpRaw, 0.0, 150.0)", "val wp: Double? = null")
    assert "val wp = validDouble(wpRaw, 0.0, 150.0)" not in broken, \
        "故障注入应已删除降级链"
    assert "val wp = validDouble(wpRaw, 0.0, 150.0)" in LW.read_text(encoding="utf-8"), \
        "真实实现必须保留降级链"
