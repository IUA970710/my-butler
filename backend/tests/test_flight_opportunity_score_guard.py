# -*- coding: utf-8 -*-
"""守卫：机票机会评分系统（2026-11-28 用户拍板）。

核心需求：出发时间越临近农历新年越高，价格越低越好；
「更晚出发且票价更低」得分更高、通知优先级更好。
A9/A12：命中票一律弹窗，评分只决定强度，不许静默漏报。
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / 'backend' / 'scripts' / 'rebuild' / 'flight'
sys.path.insert(0, str(FLIGHT))
import scoring  # noqa: E402


def _check_src():
    """拆分后 check.py 与 report_html.py 共同构成检查器源码，守卫拼接后读。"""
    return ((FLIGHT / 'check.py').read_text(encoding='utf-8')
            + (FLIGHT / 'report_html.py').read_text(encoding='utf-8'))

CFG = {
    'window': {'start': '2026-12-10', 'end': '2027-02-05'},
    'budget': {'total_max': 1000}, 'fees': {'direct': 190},
    'opportunity_score': {'lunar_eve': '2027-02-05'},
}
ST = {
    'snapshots': [
        {'ts': '2026-11-25T10:00:00', 'best': {'2026-12-14': 1089, '2027-01-20': 1626}},
        {'ts': '2026-11-28T14:00:00', 'best': {'2026-12-14': 610, '2027-01-20': 900}},
    ],
    'opportunity_reference': {'date': '2026-12-14', 'fare': 800},
}


def test_time_score_closer_to_eve_higher():
    near, d1 = scoring.time_score(CFG, '2027-02-04')
    far, d2 = scoring.time_score(CFG, '2026-12-14')
    assert near > far, '越临近除夕时间分必须越高'
    assert d1 < d2
    assert 0 <= near <= scoring.WEIGHTS['time'] and 0 <= far <= scoring.WEIGHTS['time']


def test_price_score_cheaper_higher():
    s1, _ = scoring.price_score(CFG, ST, '2026-12-14', 610)
    s2, _ = scoring.price_score(CFG, ST, '2026-12-14', 1000)
    assert s1 > s2, '同一天价格越低分越高'
    assert 0 <= s1 <= scoring.WEIGHTS['price'] and 0 <= s2 <= scoring.WEIGHTS['price']


def test_breakthrough_later_and_cheaper_gets_full():
    """2026-12-03 用户拍板：突破比的是全局历史最低（跨所有出发日），不是该日最低。"""
    b1, note1 = scoring.breakthrough_score(CFG, ST, '2027-01-20', 500)
    assert b1 == 20 and '破纪录' in note1 and '¥610' in note1, \
        '全局最低 ¥610，本轮 ¥500 破纪录应满分'
    b2, _ = scoring.breakthrough_score(CFG, ST, '2026-12-10', 700)
    assert b2 == 0, '票价高于全局历史最低时不给突破分'


def test_later_cheaper_beats_earlier_expensive():
    a = scoring.score(CFG, ST, '2026-12-14', 800)
    b = scoring.score(CFG, ST, '2027-01-20', 700)
    assert b['score'] > a['score'], '更晚出发且更便宜的票总分必须更高'


def test_hit_never_quiet():
    """A9/A12：命中票不许静默，分数再低也是 normal。"""
    for fare in (800, 990, 610):
        s = scoring.score(CFG, ST, '2026-12-14', fare)
        assert s['level'] in ('strong', 'normal'), \
            '命中票 level 不得为 quiet（会漏弹）'


def test_rank_sorts_by_score_desc():
    rows = [
        {'date': '2026-12-14', 'fare': 610, 'total': 800},
        {'date': '2027-01-20', 'fare': 700, 'total': 890},
    ]
    ranked = scoring.rank(CFG, ST, rows, key='fare')
    assert ranked[0]['date'] == '2027-01-20', \
        '更晚出发且更便宜的票应排第一'


def test_check_integrates_scoring():
    src = _check_src()
    assert 'import scoring' in src, 'check.py 未接入评分模块'
    assert 'scoring.rank' in src, '命中票必须经评分排序'
    assert 'opportunity_score' in src and 'opportunity_level' in src, \
        'APP 通知须带机会分字段供分级'
    assert '_opportunity_html' in src, '报告页须展示机会榜'
    assert '100%%' in src, 'HTML 中 width="100%" 的 % 必须转义，否则格式化崩溃'


def test_annotate_keeps_input_order():
    """2026-11-28 15:56 用户反馈：卡片必须按价格升序，不许被机会分重排。"""
    rows = [
        {'date': '2027-01-20', 'fare': 700, 'total': 890},   # 分高但价高
        {'date': '2026-12-14', 'fare': 610, 'total': 750},   # 分低但价低
    ]
    kept = scoring.annotate(CFG, ST, rows, key='fare')
    assert [r['total'] for r in kept] == [890, 750], \
        'annotate 必须保持输入顺序（低价在前），不许按机会分重排'
    assert all('opportunity' in r for r in kept), 'annotate 仍须给每行打上机会分'
    assert kept[0]['opportunity']['score'] > kept[1]['opportunity']['score'], \
        '顺序不变但分数确实算出来了（用于机会榜）'


def test_report_rows_use_annotate_not_rank():
    """报告段必须用 annotate 保价格升序；rank 只允许出现在挑最高分提醒处。"""
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    assert 'rows = scoring.annotate' in src, \
        '报告卡片列表必须用 annotate 保持价格升序'
    # 报告段落（export_app_report 之前）不得出现 rows = scoring.rank
    before = src.split('export_app_report(cfg, rows')[0]
    assert 'rows = scoring.rank' not in before, \
        '报告段不得用 rank 重排卡片（会把低价票挤到后面）'
    assert 'rows.sort(key=lambda r: (r[\'total\']' in src, \
        '卡片列表必须有按含税总价升序的排序'


def test_publisher_uses_atomic_git_data_api():
    """通知断更根治：发布必须绕开脏工作区的 git pull --rebase。"""
    src = (ROOT / 'tools' / 'local_morning' / 'publish_app.py').read_text(encoding='utf-8')
    assert '_push_via_git_data_api' in src, '缺少 Git Data API 原子发布路径'
    # A53（2026-11-30 WinError 2 漏弹）：旧的 git status 硬依赖已删除，
    # 自动化环境 git 不在 PATH 时不能让 WinError 2 阻断发布。
    body = src[src.index('def push_data'):src.index('def main(')]
    assert "subprocess.run(['git'" not in body, '发布主路径不得依赖 git 子进程'
    assert 'git/blobs' in src and 'git/trees' in src and 'git/refs/heads/master' in src, \
        '原子提交必须走 blob→tree→commit→ref 四步'
    assert '[skip ci] chore: publish morning data' in src, '数据发布必须 skip ci'


def test_a40_scores_are_distinguishable_for_nearby_dates():
    """A40（2026-11-29 用户实测「时间价格都有微小差别，分数却全 58」）：
    01-03/05/06/11/12 距除夕 24-33 天，旧阶梯全塞 35 天档 → 时间分全 18，
    叠加价格饱和(3360 异常)+突破二值，5 张票全 58 分。修后必须逐张可区分。"""
    cfg = {
        'window': {'start': '2026-12-10', 'end': '2027-02-05'},
        'budget': {'total_max': 1000},
        'fees': {'direct': 190},
        'opportunity_score': {'lunar_eve': '2027-02-05'},
    }
    # 复刻真实 state：一条 3360 异常快照 + 各日期正常中位价
    snapshots = [{'ts': '2026-11-27T17:13:07', 'best': {d: 3360 for d in
                  ('2027-01-03', '2027-01-06', '2027-01-12', '2027-01-05', '2027-01-11')}}]
    for d, v in [('2027-01-03', 1501), ('2027-01-06', 970), ('2027-01-12', 1000),
                 ('2027-01-05', 1010), ('2027-01-11', 1533)]:
        for _ in range(6):
            snapshots.append({'ts': '2026-11-28T10:00:00', 'best': {d: v}})
    st = {'snapshots': snapshots, 'opportunity_reference': {'date': '2027-01-02', 'fare': 1346}}
    cases = [('2027-01-03', 1120), ('2027-01-06', 1160), ('2027-01-12', 1190),
             ('2027-01-05', 1200), ('2027-01-11', 1400)]
    scores = [scoring.score(cfg, st, d, total - 190)['score'] for d, total in cases]
    assert len(set(scores)) == len(scores), \
        '5 张不同日期/价格的票机会分必须各不相同，实际 %s' % scores
    # 越近除夕 + 越便宜的应排更高：01-03(33天/¥1120) 应高于 01-11(25天/¥1400)
    assert scores[0] > scores[-1], '最便宜的票机会分应高于最贵的票'


def test_a40_time_score_is_continuous_not_ladder():
    """时间分必须连续：24 天和 33 天不能落到同一档。"""
    a, _ = scoring.time_score(CFG, '2027-01-12')   # 距除夕 24 天
    b, _ = scoring.time_score(CFG, '2027-01-03')   # 距除夕 33 天
    assert a > b, '距除夕 24 天的时间分必须高于 33 天（A40 线性插值）'
    assert abs(a - b) > 2, '相邻日期时间分差要足够可见（不是粗阶梯同档）'


def test_a40_history_high_uses_median_not_max():
    """单条 3360 异常不得把该日历史参考价顶到 3360（否则价格分饱和）。"""
    st = {'snapshots': [
        {'ts': 'x', 'best': {'2027-01-03': 3360}},
        {'ts': 'y', 'best': {'2027-01-03': 930}},
        {'ts': 'z', 'best': {'2027-01-03': 960}},
    ]}
    assert scoring.history_high(st, '2027-01-03') == 960, \
        '历史参考价必须抗离群（中位数），不能被单点异常顶到 3360'


def test_a40_over_budget_price_not_all_zero():
    """超预算票价格分不能一维全 0（旧实现 budget_ratio 恒 0 抹掉区分度）。"""
    p1, _ = scoring.price_score(CFG, ST, '2027-01-03', 930)
    p2, _ = scoring.price_score(CFG, ST, '2027-01-03', 1210)
    assert p1 > p2 >= 0, '超预算票的价格分必须随价格上升而递减（不恒 0）'


def test_a41_opportunity_row_has_airline_and_anchor_no_algorithm_detail():
    """A41（用户拍板）：机会榜每行显示航司+机会分、整行可点击跳转卡片；
    不再显示时间/价格/突破明细；卡片带 id=card-日期 锚点。"""
    src = _check_src()
    # 机会榜函数体（_opportunity_html 到下一个 def 之间）
    seg = src.split('def _opportunity_html', 1)[1].split('\ndef ', 1)[0]
    assert 'href="#card-%s"' in seg, '机会榜整行须可点击跳转对应卡片'
    assert 'airline_name = AL.info' in seg, '机会榜须显示航司'
    assert '机会分 %.1f' in seg
    assert '时间 %.1f + 价格 %.1f + 突破 %.0f' not in seg, \
        '时间/价格/突破明细后台留存，APP 机会榜不再展示'
    # 卡片锚点
    ml = (FLIGHT / 'mail_layout.py').read_text(encoding='utf-8')
    assert 'id="card-%s"' in ml, '卡片须带稳定锚点 id=card-日期'


def test_a42_app_report_stamp_uses_cst_not_server_local_time():
    """A42（2026-11-29 补发 14:00 机票任务时发现）：云端 GitHub Actions 时区是 UTC，
    裸 datetime.now() 盖章会把报告"更新时间"写成 06:36（北京应为 14:36），
    用户误以为"更新时间停在/倒退"。报告戳必须用 CST(+08:00)，
    与通知时间戳（now(CST)）同口径。"""
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    # export_app_report 函数体内，更新时间戳必须用 now(CST)
    seg = src.split('def export_app_report', 1)[1].split('\ndef ', 1)[0]
    assert 'datetime.datetime.now(CST).strftime' in seg, \
        'APP 报告更新时间必须用 CST(+08:00)，与通知同口径'
    bare = [ln for ln in seg.splitlines()
            if 'stamp =' in ln and 'strftime' in ln and 'now(CST)' not in ln]
    assert not bare, '禁止裸 datetime.now() 盖章（云端 UTC 会让时间戳倒退 8 小时）: %s' % bare
    assert 'A42' in seg, '须标注 A42 依据'


# ---------------------------------------------------------------------------
# A52（2026-11-30 用户拍板）：价格 60 / 日期 20 / 突破 20；
# 突破纪录按每个出发日各记各的最低票价，破纪录才加分。
# ---------------------------------------------------------------------------

def test_a52_weights_price_dominant_and_sum_to_100():
    assert scoring.WEIGHTS == {'time': 20, 'price': 60, 'breakthrough': 20}, \
        '用户拍板：价格权重必须大于日期，且 60/20/20'
    assert sum(scoring.WEIGHTS.values()) == 100
    s = scoring.score(CFG, ST, '2027-01-20', 700)
    assert round(s['time_score'] + s['price_score'] + s['breakthrough_score'], 1) == s['score']


def test_a52_breakthrough_per_date_low_record_only_when_lower():
    """2026-12-03 覆盖 A52-A：突破比的是全局历史最低（跨所有出发日）。"""
    st = {'snapshots': [
        {'ts': 't1', 'best': {'2026-12-14': 600, '2027-01-20': 900}},
    ]}
    # 全局最低 = min(600,900)=600。跌破它才加分。
    small, note = scoring.breakthrough_score(CFG, st, '2026-12-14', 580)
    assert 0 < small < 20 and '¥600' in note and '¥580' in note
    big, _ = scoring.breakthrough_score(CFG, st, '2027-01-20', 500)
    assert big == 20, '跌破全局最低 ¥600 达 16.7% 应满分'
    # 同价/更贵一律 0；即使某日自己的旧纪录更高也不加分（不再按日比）
    assert scoring.breakthrough_score(CFG, st, '2026-12-14', 600)[0] == 0
    assert scoring.breakthrough_score(CFG, st, '2026-12-14', 610)[0] == 0
    assert scoring.breakthrough_score(CFG, st, '2027-01-20', 700)[0] == 0, \
        '01-20 相对自己旧纪录 ¥900 便宜，但没跌破全局 ¥600 → 必须 0 分'
    assert scoring.global_lowest_fare(st) == 600


def test_a112_global_breakthrough_no_false_credit_for_expensive_late_fare():
    """复现 2026-12-03 用户截图：12-19 ¥1530 靠按日虚假突破分反超 01-10 ¥1200。

    全局口径下 12-19（票价 ¥1340）远高于全局最低 ¥550 → 0 突破分；
    机会分应回落到 01-10 之后，榜单恢复「越近越便宜分越高」。
    """
    st = {'snapshots': [
        {'ts': 't1', 'best': {'2026-12-06': 550, '2026-12-19': 1410,
                              '2027-01-10': 1010, '2027-01-13': 1120}},
    ]}
    assert scoring.global_lowest_fare(st) == 550
    # 12-19：相对自己旧纪录 1410 跌 5%（按日口径会白拿 20），但没破全局 550
    bs_1219, _ = scoring.breakthrough_score(CFG, st, '2026-12-19', 1340)
    assert bs_1219 == 0, '¥1340 没跌破全局最低 ¥550，不许给突破分'
    s_1219 = scoring.score(CFG, st, '2026-12-19', 1340)
    s_0110 = scoring.score(CFG, st, '2027-01-10', 1010)
    assert s_0110['score'] > s_1219['score'], \
        '01-10 ¥1200 应排在 12-19 ¥1530 前面（越近越便宜）'


def test_a52_price_beats_date_when_cheaper_but_farther():
    """便宜优先：离春节远 7 天但便宜 ¥100 的票，新权重下应反超。"""
    cfg = {'window': {'start': '2026-12-01', 'end': '2027-02-05'},
           'budget': {'total_max': 1000}, 'fees': {'direct': 190},
           'opportunity_score': {'lunar_eve': '2027-02-05'}}
    # 三张票都已是各自日期最低纪录（break=0、hist=0），只比较日期与价格两维
    st = {'snapshots': [
        {'ts': 't1', 'best': {'2027-01-10': 500, '2027-01-03': 400, '2027-01-12': 700}},
    ]}
    near = scoring.score(cfg, st, '2027-01-10', 500)
    cheap = scoring.score(cfg, st, '2027-01-03', 400)
    expensive = scoring.score(cfg, st, '2027-01-12', 700)
    assert cheap['score'] > near['score'], '价格主导：便宜 ¥100 但远 7 天应反超'
    assert expensive['score'] < near['score'], '价格主导：最近但最贵应掉下来'


def test_a52_update_low_records_persists_and_credit_once():
    st = {'snapshots': [
        {'ts': 't1', 'best': {'2026-12-14': 600, '2027-01-20': 900}},
    ]}
    rows = [{'date': '2026-12-14', 'fare': 580}, {'date': '2027-01-20', 'fare': 950}]
    scoring.update_low_records(CFG, st, rows)
    assert st['fare_lows']['2026-12-14']['low'] == 580, '破纪录后须写入新最低价'
    assert st['fare_lows']['2027-01-20']['low'] == 900, '没破纪录不许把纪录改高'
    # 下一轮同价不再加分；再跌破全局最低（现 580）仍加分
    assert scoring.global_lowest_fare(st) == 580
    assert scoring.breakthrough_score(CFG, st, '2026-12-14', 580)[0] == 0
    assert scoring.breakthrough_score(CFG, st, '2026-12-14', 560)[0] > 0


def test_a52_check_persists_low_records_after_scoring_before_save():
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    assert 'scoring.update_low_records(cfg, st, rows)' in src, \
        'check.py 必须每轮把按出发日的最低价纪录写回 state'
    assert src.index('scoring.annotate(cfg, st, rows') < src.index('scoring.update_low_records'), \
        '必须先用旧纪录打分，再更新纪录（不许自己跟自己比）'
    # 用 rindex：前面 --preview 分支也有一处 save，本守卫只看最终落盘那次
    assert src.index('scoring.update_low_records') < src.rindex('save(STATE_PATH, st)'), \
        '纪录必须在 save 之前写入，否则无法累积到云端'


def test_a52_absurd_low_fare_cannot_poison_record():
    """独立审查 B1：抓价异常 ¥1/¥99 不许成为永久最低纪录（否则该日突破分恒 0）。"""
    st = {'snapshots': [{'ts': 't1', 'best': {'2026-12-14': 1, '2027-01-20': 99}}]}
    assert '2026-12-14' not in scoring.low_records(st)
    assert '2027-01-20' not in scoring.low_records(st)
    assert scoring.breakthrough_score(CFG, st, '2026-12-14', 600)[0] == 0
    scoring.update_low_records(CFG, st, [{'date': '2026-12-14', 'fare': 600}])
    assert st['fare_lows']['2026-12-14']['low'] == 600


def test_a52_update_keeps_records_for_dates_absent_this_round():
    """独立审查 B2：本轮没报价的日期不许丢纪录，否则下次同价会被误判破纪录。"""
    st = {'fare_lows': {'2026-12-01': {'low': 670, 'at': 't0'}}, 'snapshots': []}
    scoring.update_low_records(CFG, st, [{'date': '2026-12-14', 'fare': 610}])
    assert st['fare_lows']['2026-12-01']['low'] == 670, '无报价日期的纪录必须原样保留'
    assert scoring.breakthrough_score(CFG, st, '2026-12-01', 670)[0] == 0, \
        '跌破全局最低（现 610）才算破纪录，¥670 不加分'


def test_a52_mail_cards_keep_price_order_not_score_order():
    """独立审查 B3：邮件正文卡片按含税总价升序，机会分只定首选/标题。"""
    src = (FLIGHT / 'check.py').read_text(encoding='utf-8')
    seg = src.split('mail_rows =', 1)[1].split('lines = []', 1)[0]
    assert "key=lambda r: r['total']" in seg, '邮件卡片必须按含税总价升序'
    assert 'body_html(cfg, mail_rows' in seg, '邮件正文必须用价格升序的 mail_rows'
