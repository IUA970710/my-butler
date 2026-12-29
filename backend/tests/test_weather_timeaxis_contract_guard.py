# -*- coding: utf-8 -*-
"""A314 天气时间轴与同源一致性合同守卫（对象×层级×链路×边界 + 故障注入）。

事故（2026-12-22）：bm:home 抓取失败 → fill_bm_gaps_from_cache 整份替换旧日期基线
→ build_hourly 按索引裸拷列 → 12-22 拿到 11-28 天气码 [3]*6 → 报告判「全天阴天，
无直射日照」，与当日 bm:ride 的 UV 柱（峰值 5）直接矛盾。

闭环三层：入口时间轴契约 / 同源交叉纠偏 / 本守卫（合同 + 故障注入行为断言）。
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/scripts/weather"))
import weather_data as wd  # noqa: E402
import window_score as ws  # noqa: E402
import weather_report_html as rh  # noqa: E402

CONTRACT = json.loads(
    (ROOT / "backend/scripts/weather/weather_contract.json").read_text(encoding="utf-8"))
TODAY = "2026-12-22"
STALE = "2026-11-28"
DAYS = [(STALE, TODAY)]


def _times(day, hours=range(6, 23)):
    return [f"{day}T{h:02d}:00" for h in hours]


def _sample_doc(day, code=1, uv=1.0, pop=0.0, wdir=180.0):
    t = _times(day)
    h = {v: [20.0] * len(t) for v in wd.GLOBAL_VARS}
    h["time"] = t
    h["weather_code"] = [code] * len(t)
    h["uv_index"] = [uv] * len(t)
    h["precipitation_probability"] = [pop] * len(t)
    h["wind_direction_10m"] = [wdir] * len(t)
    return {"hourly": h}


def _fixture_bm_home_failure():
    """复现事故输入：bm:home 失败 + 旧日期基线缓存 + 今日 bm:ride 有直射日照。"""
    today = _sample_doc(TODAY)
    t = today["hourly"]["time"]
    for i, hh in enumerate(range(6, 23)):
        if 10 <= hh <= 15:
            today["hourly"]["weather_code"][i] = [0, 1, 2, 1, 2, 0][hh - 10]
            today["hourly"]["uv_index"][i] = [2.0, 4.0, 5.0, 5.0, 5.0, 3.0][hh - 10]
    stale = _sample_doc(STALE, code=3, uv=0.0, pop=0.0, wdir=90.0)
    aq = {"hourly": {"time": t, **{v: [80.0] * len(t) for v in wd.AQ_VARS}}}
    raw = {"bm:ride": today, "g:model_a": _sample_doc(TODAY), "aq": aq}
    return raw, stale, t


def _cache_file(cache):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(cache, f)
    f.close()
    return f.name


def test_contract_registers_full_matrix():
    """合同登记对象×层级×链路×边界；新增字段/链路/消费点必须同步登记。"""
    assert CONTRACT["id"] == "A314-weather-timeaxis-contract"
    assert set(CONTRACT["objects"]["bm_vars"]) == set(wd.BM_VARS)
    assert set(CONTRACT["objects"]["global_vars"]) == set(wd.GLOBAL_VARS)
    assert set(CONTRACT["objects"]["aq_vars"]) == set(wd.AQ_VARS)
    assert set(CONTRACT["hour_fallback_allowed"]) == set(wd.HOUR_FALLBACK_VARS)
    assert set(CONTRACT["hour_fallback_forbidden"]) == set(wd.NON_HOUR_FALLBACK_VARS)
    assert not (set(CONTRACT["hour_fallback_allowed"]) & set(CONTRACT["hour_fallback_forbidden"]))
    for layer in ("fetch", "workflow_baseline", "gap_fill", "fold", "reconcile",
                  "score", "render", "consume", "artifact", "guard"):
        assert layer in CONTRACT["layers"], f"合同缺层级 {layer}"
    for rel in CONTRACT["pipelines"] + CONTRACT["consumers"]:
        assert (ROOT / rel).exists(), f"合同登记了不存在的链路/消费点 {rel}"
    expected_fi = {
        "bm_home_failure_with_stale_baseline": "test_fault_injection_bm_home_failure_with_stale_baseline",
        "mismatched_g_model_time_axis": "test_fault_injection_mismatched_g_model_time_axis",
        "stale_bm_home_doc_with_wrong_time_axis": "test_fault_injection_stale_bm_home_doc_with_wrong_time_axis",
        "overcast_vs_uv_conflict": "test_overcast_vs_uv_conflict_reconcile",
        "both_sources_code3_with_high_uv": "test_both_sources_code3_with_high_uv",
    }
    assert set(CONTRACT["fault_injections"]) == set(expected_fi), "合同故障注入登记不全"
    for name, fn in expected_fi.items():
        assert fn in globals(), f"合同登记的故障注入未实现：{name}"
    assert "uv_sunlight_vetoes_overcast_even_if_both_sources_code3" in CONTRACT["invariants"]


def test_fault_injection_bm_home_failure_with_stale_baseline():
    """核心事故注入：bm:home 失败 + 旧日期基线 → 报告不得出现「全天阴天」。"""
    raw, stale, times = _fixture_bm_home_failure()
    assert "bm:home" not in raw, "故障注入前置：bm:home 必须缺失"
    p = _cache_file({"bm:ride": stale, "bm:home": stale})
    try:
        wd.fill_bm_gaps_from_cache(raw, p)
        ride_h, home_h, _ = wd.build_hourly(raw, True)
        assert wd.reconcile_bm_sources(ride_h, home_h) is False, "同源数据本已一致，不该触发纠偏"
        assert home_h["time"] == times, "折回时间轴必须等于本次抓取时间轴"
        idx = [i for i, t in enumerate(times) if t.startswith(TODAY) and 10 <= int(t[11:13]) <= 15]
        assert [home_h["weather_code"][i] for i in idx] == [0, 1, 2, 1, 2, 0], \
            "居家天气码被旧日期基线污染（A314 复发）"
        assert [home_h["uv_index"][i] for i in idx] == [2.0, 4.0, 5.0, 5.0, 5.0, 3.0]
        adv = ws.build_advice(ws.day_stats(home_h, TODAY))
        assert adv["overcast"] is False, "不得判全天阴天"
        html = rh.build_html(TODAY, ride_h, home_h, {"temp": -1.2, "wind": 1.2}, "test")
        assert "全天阴天，无直射日照" not in html, "报告仍输出与 UV 柱冲突的错误结论"
    finally:
        os.unlink(p)


def test_fault_injection_mismatched_g_model_time_axis():
    """注入时间轴偏移 1 小时的全球模型，折叠层必须按时间字符串对齐而非按索引裸拷。"""
    raw, _, times = _fixture_bm_home_failure()
    shifted = _sample_doc(TODAY)
    shifted["hourly"]["time"] = [t[:11] + f"{int(t[11:13]) + 1:02d}:00" for t in times]
    # 按偏移模型自身时间轴赋值：12:00→12.0、22:00→22.0；6:00 缺失
    shifted["hourly"]["temperature_2m"] = [float(t[11:13]) for t in shifted["hourly"]["time"]]
    raw = {"bm:ride": raw["bm:ride"], "g:model_b": shifted, "aq": raw["aq"]}
    p = _cache_file({})
    try:
        wd.fill_bm_gaps_from_cache(raw, p)
        ride_h, home_h, _ = wd.build_hourly(raw, True)
        assert ride_h["time"] == times
        assert ride_h["temperature_2m"][times.index(f"{TODAY}T06:00")] is None, \
            "偏移模型缺失的 6 点错位填了值（时间轴契约失效）"
        assert ride_h["temperature_2m"][times.index(f"{TODAY}T12:00")] == 12.0, \
            "12 点取值未按时间字符串对齐（按索引错位）"
        assert ride_h["temperature_2m"][times.index(f"{TODAY}T22:00")] == 22.0
    finally:
        os.unlink(p)


def test_fault_injection_stale_bm_home_doc_with_wrong_time_axis():
    """注入旧日期完整 bm:home doc（模拟整份顶替），折叠后不得贴到今天。"""
    raw, stale, times = _fixture_bm_home_failure()
    raw["bm:home"] = stale
    p = _cache_file({"bm:ride": stale, "bm:home": stale})
    try:
        wd.fill_bm_gaps_from_cache(raw, p)
        ride_h, home_h, _ = wd.build_hourly(raw, True)
        assert home_h["time"] == times
        idx = [i for i, t in enumerate(times) if t.startswith(TODAY) and 10 <= int(t[11:13]) <= 15]
        assert [home_h["weather_code"][i] for i in idx] == [0, 1, 2, 1, 2, 0], \
            "旧日期 bm:home doc 仍按列错位进入报告"
    finally:
        os.unlink(p)


def test_hour_fallback_field_policy():
    """日内周期量可同小时兜底；天气码/风向禁止跨日套用；精确命中永远优先。"""
    today = _times(TODAY)
    stale = {"hourly": {
        "time": _times(STALE),
        "uv_index": [7.0] * 17,
        "precipitation_probability": [60.0] * 17,
        "weather_code": [3] * 17,
        "wind_direction_10m": [90.0] * 17,
    }}
    for v in CONTRACT["hour_fallback_allowed"]:
        out = wd._align_series(stale, today, v, hour_fallback=True)
        assert all(x is not None for x in out), f"{v} 同小时兜底失效（A302 回归）"
    for v in CONTRACT["hour_fallback_forbidden"]:
        out = wd._align_series(stale, today, v, hour_fallback=False)
        assert all(x is None for x in out), f"{v} 跨日天气码/风向套用未禁（A314 复发）"
    exact = {"hourly": {"time": [f"{STALE}T12:00", f"{TODAY}T12:00"],
                        "weather_code": [3, 1]}}
    assert wd._align_series(exact, [f"{TODAY}T12:00"], "weather_code",
                            hour_fallback=False) == [1], "精确命中必须优先"


def test_overcast_vs_uv_conflict_reconcile():
    """第二层防线：同坐标阴天 vs 直射 UV 冲突时以同日 bm:ride 纠偏，不误伤真阴天。"""
    raw, _, times = _fixture_bm_home_failure()
    p = _cache_file({})
    try:
        wd.fill_bm_gaps_from_cache(raw, p)
        ride_h, home_h, _ = wd.build_hourly(raw, True)
        # 故障注入：把 home 改成旧日期阴天码，保留 UV 非 0 以外的同源量
        bad = wd._align_series({"hourly": {"time": _times(STALE),
                                        "weather_code": [3] * 17}},
                            times, "weather_code", hour_fallback=True)
        home_h["weather_code"] = bad
        # A314b：判定层现已用 UV 否决 overcast（即使码全 3），这是第一道防线；
        # 纠偏层仍须检测码冲突并纠偏（数据层清理），二者独立不可互相替代。
        assert ws.build_advice(ws.day_stats(home_h, TODAY))["overcast"] is False, \
            "判定层未用 UV 否决旧日期阴天码"
        assert wd.reconcile_bm_sources(ride_h, home_h) is True, "未检测到阴天 vs UV 冲突"
        idx = [i for i, t in enumerate(times)
               if t.startswith(TODAY) and 10 <= int(t[11:13]) <= 15]
        assert home_h["weather_code"][idx[0]] == ride_h["weather_code"][idx[0]], \
            "纠偏后居家天气码未与骑行同源"
        # 真阴天：两边都 code=3、UV=0，不得误纠偏
        ride_h2, home_h2, _ = wd.build_hourly(_fixture_bm_home_failure()[0], True)
        for h in (ride_h2, home_h2):
            idx = [i for i, t in enumerate(times)
                   if t.startswith(TODAY) and 10 <= int(t[11:13]) <= 15]
            for i in idx:
                h["weather_code"][i] = 3
                h["uv_index"][i] = 0.0
        assert wd.reconcile_bm_sources(ride_h2, home_h2) is False, "真阴天被误纠偏"
    finally:
        os.unlink(p)


def test_both_sources_code3_with_high_uv():
    """A314 复发故障注入：两源天气码全 3、UV 峰值 4.8（12:30 任务实况）。

    reconcile 前提「骑行有晴码」不成立，不能靠纠偏兜底；判定层/文案层/计划层
    三处必须各自用 UV 否决「全天阴天」。任一漏掉即红灯。
    """
    # 判定层：code 全 3 + UV>=2 → overcast 必须 False
    pts = []
    for hh in range(6, 23):
        uv = 4.8 if 10 <= hh <= 15 else 0.0
        pts.append([float(hh), 20.0, 60.0, uv, 0.0, 3, 10.0, 12.0, 0, 0.0, 82.0])
    adv = ws.build_advice(pts)
    assert adv["uv_max"] >= 2.0
    assert adv["overcast"] is False, "判定层未用 UV 否决 overcast（A314 复发）"
    # 真阴天（UV=0）仍须判 overcast，不许为图绿一律否决
    dark = [[p[0], p[1], p[2], 0.0, p[4], 3, p[6], p[7], p[8], p[9], p[10]] for p in pts]
    assert ws.build_advice(dark)["overcast"] is True, "真阴天被误否决"

    # 文案层：两源同阴 + UV 高，真实渲染不得出现「无直射日照 / 日照不足」
    both = _sample_doc(TODAY, code=3, uv=4.8, pop=0.0, wdir=90.0)
    aq = {"hourly": {"time": both["hourly"]["time"],
                     **{v: [82.0] * len(both["hourly"]["time"]) for v in wd.AQ_VARS}}}
    ride_h, home_h, _ = wd.build_hourly(
        {"bm:ride": both, "g:model_a": both, "aq": aq}, True)
    html = rh.build_html(TODAY, ride_h, home_h, {"temp": -1.0, "wind": 1.0}, "test")
    assert "全天阴天，无直射日照" not in html, "文案层未用 UV 否决阴天文案"
    assert "云量偏多，日照不足" not in html, "文案层未用 UV 否决日照不足"
    # 2026-12-29 用户纠正：本夹具 RH=60%、AQI=82，远未触发75%湿度门槛；高 UV/阴码
    # 真正未过的是连续晴码，旧“湿度偏高”是错误默认归因。保留A314核心（不得否认高UV），
    # 改断言为真实阻塞原因，并明确禁止再把60%误报成湿度高（不是删守卫/放宽UV约束）。
    assert "云量条件不满足连续晾晒要求，暂不建议晾晒" in html, \
        "高UV但晴码不足时须说明云量条件，不得否认直射，也不得误报湿度"
    assert "湿度偏高" not in html, "RH=60%未达75%门槛，不得再输出湿度偏高"

    # 计划层：save_plan 写死 overcast = adv.overcast and uv<2
    src = (ROOT / "backend/scripts/weather/build_report.py").read_text(encoding="utf-8")
    assert '"overcast": bool(adv["overcast"]) and (adv.get("uv_max") or 0) < 2.0' in src, \
        "计划层落盘自检缺失——冲突快照可上云"


def _report_stub(pts, adv):
    """最小报告上下文，仅供 build_html 文案层断言；不跑完整渲染。"""
    return {"pts": pts, "hpts": pts, "adv": adv, "date": TODAY,
            "bias_note": "", "model_note": "", "ride_rain": "", "home_rain": "",
            "cma": "", "sun_tip": "", "site": ""}


def test_all_consumers_share_same_reconciled_pipeline():
    """报告/计划/复核/提醒四个消费点必须共用 load_pair → 纠偏口径单一源。"""
    src = (ROOT / "backend/scripts/weather/weather_data.py").read_text(encoding="utf-8")
    assert "fill_bm_gaps_from_cache(raw, CACHE)" in src
    assert "ride_h, home_h, nmodel = build_hourly(raw, need_home)" in src
    assert "reconcile_bm_sources(ride_h, home_h)" in src
    assert "if need_home:" in src
    for rel in CONTRACT["consumers"]:
        code = (ROOT / rel).read_text(encoding="utf-8")
        assert "load_pair(" in code, f"{rel} 绕过 load_pair，会拿到未纠偏数据"
    br = (ROOT / "backend/scripts/weather/build_report.py").read_text(encoding="utf-8")
    assert "reconcile_bm_sources" in br, "build_report 未 re-export 同源纠偏函数"


def _artifact_conflict(html, plan=None):
    """纯函数：定稿 HTML 与窗口计划是否出现「全天阴天」+ 直射 UV 并存。"""
    import re
    conflict = False
    if "全天阴天，无直射日照" in html:
        # A347：柱状图按 A81 四舍五入显示整数，1.5~1.99 会显示成 2；把展示值
        # 当作精确 UV 会把真实 uv_max=1.9 的真阴天误判成 A314 冲突。优先读
        # 摘要区的 1 位小数真值（与计划/判定同精度）；旧产物无摘要才退回柱值，
        # 且整数 2 不能证明原始值 >=2.0，只有 >=3 才是确定冲突。
        m = re.search(r'紫外线<br><b[^>]*>([0-9.]+)</b>', html)
        if m:
            conflict = float(m.group(1)) >= 2.0
        else:
            i = html.find("紫外线指数")
            seg = html[i:html.find("</table>", i)] if i >= 0 else ""
            vals = [float(x) for x in re.findall(r'text-align:center;">([0-9.]+)</div>', seg)]
            # 柱状图 6..22 时，索引 4..9 = 10..15 点（晾晒阴天判定窗口）
            conflict = any(v >= 3.0 for v in vals[4:10])
    dry = (plan or {}).get("dry") or {}
    if dry.get("overcast") and (dry.get("uv_max") or 0) >= 2.0:
        conflict = True
    return conflict


def test_artifact_no_overcast_uv_conflict():
    """产物守卫 + 故障注入：真实产物不得冲突；注入本次事故样本必须能拦住。"""
    import re
    html = (ROOT / "backend/data/reports/weather.html").read_text(encoding="utf-8")
    plan_path = ROOT / "backend/data/reports/weather_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else None
    assert not _artifact_conflict(html, plan), \
        "产物出现「全天阴天」与 UV>=2 冲突——云端未按 A314 重算（A314 复发）"
    # A347 故障注入：把真实 HTML 的晾晒副文案改成事故文案，同时把摘要区精确 UV
    # 抬到 2.4（真实 A314 冲突必须同时具备高 UV 真值；仅把 1.9 的柱值舍入成 2 不算）。
    broken = re.sub(r'有日照、湿度[^<]*|云量偏多，日照不足|湿度偏高，不易晾干|白天有降水，容易返潮|云量条件不满足连续晾晒要求，暂不建议晾晒|空气污染（AQI[^<]*，污染物易附着被褥',
                    '全天阴天，无直射日照', html, count=1)
    broken = re.sub(r'(紫外线<br><b[^>]*>)([0-9.]+)(</b>)',
                    lambda m: m.group(1) + "2.4" + m.group(3), broken, count=1)
    assert "全天阴天，无直射日照" in broken and _artifact_conflict(broken), \
        "产物守卫无法拦住 A314 事故样本（假绿）"
    assert _artifact_conflict(broken, {"dry": {"overcast": True, "uv_max": 2.4}}), \
        "HTML 精确摘要 >=2.0 与计划冲突未拦住（假绿）"
    assert _artifact_conflict(html, {"dry": {"overcast": True, "uv_max": 5.0}}), \
        "窗口计划阴天 vs UV 冲突未拦住（假绿）"
    assert not _artifact_conflict(html, {"dry": {"overcast": False,
                                                 "uv_max": 5.0,
                                                 "sunny": True,
                                                 "reason": "全天阴天或湿度高"}}), \
        "窗口计划合并文案被误判为冲突"


def test_uv_display_precision_boundary_is_consistent():
    """A347：判定/计划/HTML 摘要共用 1 位小数精度；图表整数四舍五入不得当精确阈值。

    云端 2026-12-26 08:36 产物实况：uv_max=1.9、code 全 3 → 真阴天，
    柱状图按 A81 把 1.9 显示成 2，旧守卫误报 A314 复发并阻断 v250 发布。
    """
    import re

    def pts_with(uv):
        out = []
        for hh in range(6, 23):
            # 10–15 点全阴码，峰值 UV 覆盖到所有时段以独立于窗口
            out.append([float(hh), 20.0, 60.0, uv, 0.0, 3, 10.0, 12.0, 0, 0.0, 82.0])
        return out

    # 判定层先量化：1.94→1.9 仍可判真阴天；1.96→2.0 必须否决 overcast。
    low = ws.build_advice(pts_with(1.94))
    assert low["uv_max"] == 1.9 and low["overcast"] is True
    high = ws.build_advice(pts_with(1.96))
    assert high["uv_max"] == 2.0 and high["overcast"] is False, \
        "UV 量化后 >=2.0 仍判全天阴天，计划/摘要将出现 2.0 与无日照矛盾"
    assert ws.build_advice(pts_with(0.0))["overcast"] is True

    # 文案层：真实渲染 1.9 时，摘要写 1.9（不是 2.0），柱状图仍按 A81 显示整数。
    both = _sample_doc(TODAY, code=3, uv=1.9, pop=0.0, wdir=90.0)
    aq = {"hourly": {"time": both["hourly"]["time"],
                     **{v: [82.0] * len(both["hourly"]["time"]) for v in wd.AQ_VARS}}}
    ride_h, home_h, _ = wd.build_hourly({"bm:ride": both, "g:model_a": both, "aq": aq}, True)
    html = rh.build_html(TODAY, ride_h, home_h, {"temp": -1.0, "wind": 1.0}, "test")
    assert "全天阴天，无直射日照" in html, "1.9 的真阴天文案被误否决"
    assert re.search(r'紫外线<br><b[^>]*>1\.9</b>', html), "HTML 摘要未保留 1 位小数精度"
    assert not _artifact_conflict(html, {"dry": {"overcast": True, "uv_max": 1.9}}), \
        "把柱状图四舍五入后的 2 当成 UV>=2.0，误杀真阴天产物"
    # 对照：同一真实 HTML 只把摘要 UV 抬到 2.0，必须判冲突（不能为绿放宽阈值）。
    hot = re.sub(r'(紫外线<br><b[^>]*>)([0-9.]+)(</b>)',
                 lambda m: m.group(1) + "2.0" + m.group(3), html, count=1)
    assert _artifact_conflict(hot, {"dry": {"overcast": True, "uv_max": 2.0}}), \
        "摘要 UV=2.0 与全天阴天并存未拦住"
    assert _artifact_conflict(html, {"dry": {"overcast": True, "uv_max": 2.0}}), \
        "计划 uv_max=2.0 与全天阴天并存未拦住"
