# -*- coding: utf-8 -*-
"""2026-12-29 天气建议湿度诚实性守卫。

用户真报：2026-12-29 08:36 日报湿度均值51%，骑行/开窗/晾晒却不同程度暗示湿度高。
已核对原报告：空气161中度污染、居家day_rh51.1%、日照sunny/uv_max5.5/overcastFalse。
既有门槛：运动理想40–60%、通风/晾晒仅>75%否决；51%不触发任何湿度否决。
根因：建议为空时任意失败默认回退成湿度文案；且展示用实况AQI、门槛只读模型逐时AQI，
实况>150时晾晒仍可能推荐。修法：只改原因呈现+实况高污染保守否决；评分权重/阈值不变。
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/scripts/weather'))
import weather_data as wd  # noqa: E402
import window_score as ws  # noqa: E402
import weather_report_html as rh  # noqa: E402
DAY = '2026-12-29'
TIMES = [f'{DAY}T{h:02d}:00' for h in range(6, 23)]


def _doc(rh_value=51, code=1, uv=5.5):
    h = {v: [20.0] * len(TIMES) for v in wd.GLOBAL_VARS}
    h['time'] = TIMES
    h['weather_code'] = [code] * len(TIMES)
    h['uv_index'] = [uv if 10 <= int(t[11:13]) <= 15 else 0.0 for t in TIMES]
    h['precipitation_probability'] = [0.0] * len(TIMES)
    h['wind_direction_10m'] = [90.0] * len(TIMES)
    h['wind_speed_10m'] = [6.0] * len(TIMES)
    h['wind_gusts_10m'] = [12.0] * len(TIMES)
    vals = rh_value if isinstance(rh_value, list) else [rh_value] * len(TIMES)
    h['relative_humidity_2m'] = list(vals)
    return {'hourly': h}


def _render(rh_value=51, hourly_aqi=180, observed_aqi=161, code=1, uv=5.5):
    doc = _doc(rh_value, code=code, uv=uv)
    aq = {'hourly': {'time': TIMES, **{v: [hourly_aqi] * len(TIMES) for v in wd.AQ_VARS}}}
    ride_h, home_h, _ = wd.build_hourly({'bm:ride': doc, 'bm:home': doc, 'g:model_a': doc, 'aq': aq}, True)
    gd = {'aqi': {'us_aqi': observed_aqi}} if observed_aqi is not None else None
    html = rh.build_html(DAY, ride_h, home_h, {'temp': 0.0, 'wind': 0.0}, 'test', gd=gd)
    return ride_h, home_h, html


def test_screenshot_51_percent_aqi161_is_pollution_not_humidity():
    ride_h, home_h, html = _render(rh_value=51, hourly_aqi=180, observed_aqi=161)
    pts = ws.day_stats(home_h, DAY)
    adv = ws.build_advice(pts)
    assert round(adv['day_rh']) == 51 and not adv['vents'] and not adv['drys']
    assert ws.vent_block_code(pts, 161) == 'pollution' and ws.dry_block_code(pts, 161) == 'pollution'
    assert '湿度偏高' not in html, '51%远低于既有75%门槛，绝不许再输出湿度偏高/返潮/不易晾干'
    assert '开窗易返潮' not in html and '不易晾干' not in html
    assert '空气污染（AQI 161），开窗引入污染' in html, '开窗被拒的真实原因是AQI161污染'
    assert '空气污染（AQI 161），污染物易附着被褥' in html, '晾晒被拒的真实原因是AQI161污染'
    assert '空气污染（AQI 161），建议改室内或降低强度' in html, '骑行谨慎须说明是污染而非湿度51'


def test_observed_pollution_overrides_model_below150_for_all_three_activities():
    ride_h, home_h, html = _render(rh_value=51, hourly_aqi=130, observed_aqi=161)
    hpts = ws.day_stats(home_h, DAY)
    adv = ws.build_advice(hpts)
    assert adv['vents'] and adv['drys'], '前提：模型逐时<150时旧逻辑会给开窗和晾晒窗口'
    assert ws.vent_block_code(hpts, None) is None and ws.dry_block_code(hpts, None) is None
    assert ws.vent_block_code(hpts, 161) == 'pollution' and ws.dry_block_code(hpts, 161) == 'pollution'
    assert '空气污染（AQI 161），开窗引入污染' in html and '空气污染（AQI 161），污染物易附着被褥' in html
    assert '综合最优 1 小时' not in html and '有日照、湿度' not in html, '顶部实况161中度污染时仍推荐开窗/晾晒属自相矛盾'
    assert '湿度偏高' not in html


def test_real_high_humidity_still_reported_as_humidity_not_silenced():
    ride_h, home_h, html = _render(rh_value=80, hourly_aqi=80, observed_aqi=80)
    hpts = ws.day_stats(home_h, DAY)
    assert ws.vent_block_code(hpts, 80) == 'humidity' and ws.dry_block_code(hpts, 80) == 'humidity'
    assert '室外湿度偏高（80%），暂不建议开窗' in html
    assert '室外湿度偏高（80%），不易晾干' in html
    assert '空气污染' not in html


def test_wind_only_blocker_is_named_wind_not_humidity():
    doc = _doc(rh_value=51)
    doc['hourly']['wind_speed_10m'] = [45.0] * len(TIMES)
    doc['hourly']['wind_gusts_10m'] = [50.0] * len(TIMES)
    aq = {'hourly': {'time': TIMES, **{v: [50.0] * len(TIMES) for v in wd.AQ_VARS}}}
    ride_h, home_h, _ = wd.build_hourly({'bm:ride': doc, 'bm:home': doc, 'g:model_a': doc, 'aq': aq}, True)
    html = rh.build_html(DAY, ride_h, home_h, {'temp': 0.0, 'wind': 0.0}, 'test')
    assert ws.vent_block_code(ws.day_stats(home_h, DAY), 50) == 'wind'
    assert '室外风力过大，通风有安全风险' in html and '湿度偏高' not in html


def test_non_humidity_short_window_is_not_blamed_on_humidity():
    vals = [51.0] * len(TIMES)
    for i, t in enumerate(TIMES):
        if int(t[11:13]) in (10, 11, 14, 15): vals[i] = 80.0
    # 直接构造逐时元组，独立验证晾晒10–15时只有两段单小时可用→不足连续3小时
    pts = [(float(h), 20.0, vals[i], 5.5 if 10 <= h <= 15 else 0.0, 0.0, 1, 6.0, 12.0, 0, 0.0, 50.0)
           for i, h in enumerate(range(6, 23))]
    assert ws.dry_block_code(pts, 50) == 'persistence'
    assert ws._dry_hour_blockers(pts[6]) == set() and ws._dry_hour_blockers(pts[7]) == set()
    assert ws._dry_hour_blockers(pts[4]) == {'humidity'}


def test_plan_and_recheck_use_same_blockers_and_old_guards_kept():
    br = (ROOT / 'backend/scripts/weather/build_report.py').read_text(encoding='utf-8')
    wr = (ROOT / 'backend/scripts/weather/window_recheck.py').read_text(encoding='utf-8')
    for token in ('vent_block_code(hpts, aqi)', 'dry_block_code(hpts, aqi)',
                  '"ok": bool(adv["vents"]) and vent_block is None',
                  '"ok": bool(adv["drys"]) and dry_block is None'):
        assert token in br, '计划落盘与报告未共用真实阻塞：' + token
    for token in ('br.vent_block_code(hpts, aqi)', 'br.dry_block_code(hpts, aqi)'):
        assert token in wr, '到点复核未共用真实阻塞：' + token
    src = (ROOT / 'backend/scripts/weather/window_score.py').read_text(encoding='utf-8')
    assert 'p[2] <= 75' in src and 'p[2] < 75' in src, '原通风/晾晒75%门槛不得被改判'
    assert '(40, 60, 100)' in src, '骑行40–60理想区间不得被改判'


def test_fault_injection_reintroduced_humidity_fallback_is_detected():
    _, _, good = _render(rh_value=51, hourly_aqi=180, observed_aqi=161)
    assert '湿度偏高' not in good
    regressed = good.replace('空气污染（AQI 161），开窗引入污染', '湿度偏高（51%），开窗易返潮')
    assert regressed != good and '湿度偏高（51%）' in regressed, '故障注入未生效'
    def honest(html, rh_value):
        return not (rh_value < 75 and '湿度偏高' in html)
    assert honest(good, 51) and not honest(regressed, 51)
