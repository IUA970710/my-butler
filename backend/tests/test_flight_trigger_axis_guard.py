# -*- coding: utf-8 -*-
"""守卫：机票触发线的阶梯轴（A150，2026-12-09 用户拍板修正）。

根因：策略 §3「提前 N 天」按【距除夕】分档（腊月天花板 1/17–1/22 放宽到
含税 1200），旧实现 ladder_step 错喂【距今天数】，导致越靠近春节的出发日
被判"还早"、线压低——与"越临近春节越放宽"的拍板方向相反。

铁律：
  * 阶梯线(ladder)按【距除夕天数】取档：越近春节 days 越小 → 线越高。
  * near_boost / last_chance / refund_window 仍按【距出发天数】：越临近出发越不能挑。
  * 两个轴不得混用；judge 与 explain 都必须显式传 ladder_days=距除夕。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / 'backend' / 'scripts' / 'rebuild' / 'flight'
sys.path.insert(0, str(FLIGHT))
import pricing  # noqa: E402

CFG = {
    'window': {'start': '2026-12-01', 'end': '2027-02-05'},
    'opportunity_score': {'lunar_eve': '2027-02-05'},
    'budget': {'total_max': 1000}, 'fees': {'direct': 190},
    'ladder': [
        {'days_max': 15, 'ideal': 700, 'watch': 810, 'label': '临近出发，预算内就走'},
        {'days_max': 21, 'ideal': 690, 'watch': 800, 'label': '兜底区间'},
        {'days_max': 30, 'ideal': 670, 'watch': 780, 'label': '放宽出手'},
        {'days_max': 45, 'ideal': 640, 'watch': 750, 'label': '特价高发'},
        {'days_max': 9999, 'ideal': 590, 'watch': 720, 'label': '耐心等特价'},
    ],
    'dynamic': {'enabled': True, 'near_boost': {'21': 0.10, '10': 0.10}},
}
ST = {'snapshots': [], 'learn': {'started': '2026-12-09'}}


def _src(name):
    return (FLIGHT / name).read_text(encoding='utf-8')


def test_eve_anchor_matches_scoring():
    """除夕锚点优先 lunar_eve，与机会评分同口径。"""
    assert pricing.eve_of(CFG).isoformat() == '2027-02-05'
    fallback = dict(CFG)
    fallback.pop('opportunity_score')
    assert pricing.eve_of(fallback).isoformat() == '2027-02-05'  # 退回 window.end


def test_days_to_eve_is_departure_to_eve_not_today():
    """距除夕天数只取决于出发日，与"今天"无关；越晚出发（越近春节）越小。"""
    far = pricing.days_to_eve(CFG, '2026-12-20')
    near = pricing.days_to_eve(CFG, '2027-01-22')
    eve_day = pricing.days_to_eve(CFG, '2027-02-05')
    assert far == 47 and near == 14 and eve_day == 0
    assert far > near > eve_day


def test_ladder_axis_monotonic_nearer_eve_higher():
    """核心：同一行情下，出发日越临近春节，触发线越高（不再越近越低）。"""
    lines = []
    for d in ['2026-12-20', '2027-01-06', '2027-01-16', '2027-01-22', '2027-02-05']:
        ld = pricing.days_to_eve(CFG, d)
        info = pricing.lines(CFG, ST, 0, 0, ladder_days=ld)
        lines.append(info['watch'])
    assert lines == sorted(lines), '阶梯线必须随"距除夕越近"单调不降，实际 %s' % lines
    assert lines[0] == 720 and lines[-1] == 810, '远档应 720、腊月天花板档应 810，实际 %s' % lines


def test_judge_feeds_eve_days_to_ladder():
    """judge 必须把距除夕天数喂给阶梯，info 里记录 days_to_eve 供审计。"""
    _, far = pricing.judge(CFG, ST, '2026-12-20', 700, 0)
    _, near = pricing.judge(CFG, ST, '2027-01-22', 700, 0)
    assert far['days_to_eve'] > near['days_to_eve']
    assert near['line'] >= far['line'], '临近春节的触发线不得低于远期'


def test_near_boost_still_uses_days_to_departure():
    """near_boost/last_chance 的"距出发"轴不能被误改成距除夕。"""
    # 出发日距今天 8 天：应触发 near_boost（≤10 天 +0.10），ratio 高于无 boost 的基准。
    import datetime
    d = (datetime.date.today() + datetime.timedelta(days=8)).isoformat()
    _lvl, info = pricing.judge(CFG, ST, d, 700, 0)
    # 距出发 8 天 → last_chance 仍按距出发判定（≤7 才保底；这里 8 天不触发），语义未被换轴污染。
    assert info['days'] == 8
    assert not info.get('last_chance'), '距出发 8 天不应触发最后机会（证明 last_chance 用距出发轴）'
    # ratio_of 源码里 near_boost 仍读 days（距出发），不读 ladder_days。
    src = _src('pricing.py')
    assert 'if days <= int(edge):' in src, 'near_boost 必须仍按距出发天数 days 判定'


def test_judge_and_explain_pass_ladder_days_explicitly():
    """judge / check.py explain 都必须显式传 ladder_days，不能退回距今天轴。"""
    check_src = _src('check.py')
    assert 'pricing.lines(cfg, _st, days, _anchor, ladder_days=ld)' in check_src, \
        'explain 未显式传距除夕轴'
    assert 'pricing.days_to_eve(cfg, d)' in check_src
    pricing_src = _src('pricing.py')
    assert 'info = lines(cfg, st, days, anchor, weeks, ladder_days=ld)' in pricing_src, \
        'judge 未显式传距除夕轴'


def test_fault_injection_old_axis_is_caught():
    """故障注入：把阶梯轴改回距今天数，单调性断言必须失败（守卫非假绿）。"""
    bad = []
    for d in ['2026-12-20', '2027-01-06', '2027-01-16', '2027-01-22', '2027-02-05']:
        days = 11 if d == '2026-12-20' else 28 if d == '2027-01-06' else 38 if d == '2027-01-16' else 44 if d == '2027-01-22' else 58
        info = pricing.lines(CFG, ST, days, 0)  # 不传 ladder_days → 退回距今天数（旧行为）
        bad.append(info['watch'])
    # 旧行为下越近春节线越低（720→810 反转为 810→720），单调不降不成立。
    assert bad != sorted(bad), '故障注入失效：退回距今天数竟未被单调性发现'
