# -*- coding: utf-8 -*-
"""机票监控回归测试：不发真信、不联网，验证"白名单→预算闸→判级→每档必弹→发信"整条链。

覆盖：
  A 命中【立即购入】→ 发信，标题含含税总价
  B 同一航班同一价位重复跑 → 本档仍照常提醒（A113 废除 12h 去重）
  C --force → 兼容保留，每档必弹后无需去重开关
  D 全部高于预算 → 不发命中邮件（APP 另写复核通知）
  E 远期 580（含税 770）→ 立即购入
  E2 远期 1050 → 超预算静默
  F 档位边界（28 天 / 触发线 780）
  G/H 预算闸与阶梯梯度（超预算行情不越线、临近放宽到预算顶）
  I 最后机会也守预算
  J 异常行情不越预算
  K 行情方向
  L/M 邮件手机端约束 + 航司与购票入口
  N 冷门航司兜底
  O 白名单外报价不入选（且不当失败）
  P 预算边界：810 允许 / 811 超预算
  Q 同价优先龙江
  R 窗口卡在除夕前
  S 预算内无票 → 兜底预警
  T 白名单顺序 = 概率顺序

用法：python flight/selftest_flight.py
"""
import os
import sys
import json
import shutil
import tempfile
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'guard'))

RESULTS = []


def check(name, cond, detail=''):
    RESULTS.append(('PASS' if cond else 'FAIL', name, detail))
    print('[%s] %-22s %s' % ('PASS' if cond else 'FAIL', name, detail))


class FakeSource:
    NAME = 'fake'
    prices = {}

    @staticmethod
    def ready(cfg):
        return True, ''

    @staticmethod
    def fetch(cfg, dates):
        return [dict(p, date=d, source='fake', url='')
                for d, p in FakeSource.prices.items() if d in dates], 'fake'


def make_cfg(tmp, dates, repeat_hours=8, name='cfg.json'):
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    cfg['window'] = {'start': min(dates), 'end': max(dates)}
    cfg['notify']['repeat_hours'] = repeat_hours
    p = os.path.join(tmp, name)
    json.dump(cfg, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
    return cfg, p


def run(tmp, cfg_path, argv=None):
    import check
    import notify
    import sources
    sources.load_all = lambda: [FakeSource]      # 用假渠道替换真实渠道
    sent = []

    def fake_send(subject, html=None, text=None, cfg=None):
        sent.append(subject)
        return True, 'fake-sent'

    notify.send = fake_send
    check.notify.send = fake_send
    # 全部产物隔离到 tmp：只隔离 CFG/STATE 不够，check.py 命中时会写 NOTICES_FILE，
    # 不隔离就会把假价格（¥710 等）写进生产 notices.json，触发假弹窗 + 同时间戳污染
    # （违反硬约束 C2）。REPORTS_DIR 同理，避免自检覆盖真实 flight.html。
    env = {'FLIGHT_CFG': cfg_path,
           'FLIGHT_STATE': os.path.join(tmp, 'state.json'),
           'NOTICES_FILE': os.path.join(tmp, 'notices.json'),
           'REPORTS_DIR': tmp}
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        import importlib
        importlib.reload(check)
        check.notify.send = fake_send
        rc = check.main(argv or [])
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return rc, sent


def main():
    tmp = tempfile.mkdtemp(prefix='flighttest_')
    today = datetime.date.today()
    st_path = os.path.join(tmp, 'state.json')

    def day(n):
        return (today + datetime.timedelta(days=n)).isoformat()

    d10, d15, d28, d38, d50 = day(10), day(15), day(28), day(38), day(50)
    for f in (st_path,):
        if os.path.exists(f):
            os.remove(f)
    try:
        cfg, cfgp = make_cfg(tmp, [d28])

        FakeSource.prices = {d28: {'price': 520, 'airline': 'CZ', 'flight_no': 'CZ3661', 'transfers': 0}}
        rc, sent = run(tmp, cfgp)
        check('A 立即购入并发信', rc == 0 and len(sent) == 1 and '710' in sent[0],
              'rc=%s subject=%s（票价520+190=710）' % (rc, sent[0] if sent else '无'))

        rc, sent = run(tmp, cfgp)
        check('B 重复仍提醒（A113）', rc == 0 and len(sent) == 1, 'rc=%s 发信数=%d' % (rc, len(sent)))

        rc, sent = run(tmp, cfgp, ['--force'])
        check('C --force 兼容保留', rc == 0 and len(sent) == 1, 'rc=%s 发信数=%d' % (rc, len(sent)))

        FakeSource.prices = {d28: {'price': 2000, 'airline': 'CZ', 'flight_no': 'CZ3661', 'transfers': 0}}
        for f in (st_path,):
            if os.path.exists(f):
                os.remove(f)
        rc, sent = run(tmp, cfgp)
        check('D 超预算静默', rc == 0 and len(sent) == 0, 'rc=%s 发信数=%d' % (rc, len(sent)))

        cfg2, cfgp2 = make_cfg(tmp, [d50], name='cfg2.json')
        FakeSource.prices = {d50: {'price': 580, 'airline': 'LT', 'flight_no': 'LT6678',
                                   'transfers': 0}}
        if os.path.exists(st_path):
            os.remove(st_path)
        rc, sent = run(tmp, cfgp2)
        check('E 远期 580 立即购入', rc == 0 and len(sent) == 1,
              'rc=%s（含税 770，远期触发线 720/买入 648）' % rc)

        FakeSource.prices = {d50: {'price': 1050, 'airline': 'LT', 'flight_no': 'LT6678',
                                   'transfers': 0}}
        if os.path.exists(st_path):
            os.remove(st_path)
        rc, sent = run(tmp, cfgp2)
        check('E2 远期 1050 静默', rc == 0 and len(sent) == 0,
              'rc=%s（1050+190=1240 超预算）' % rc)

        import check as C
        import pricing

        # A150：阶梯轴改为"距除夕天数"，给固定除夕锚点，避免 window.end 随用例漂移。
        EVE = datetime.date(2027, 2, 5)
        cfg['opportunity_score'] = dict(cfg.get('opportunity_score') or {}, lunar_eve=EVE.isoformat())

        def de(days_to_eve):
            return (EVE - datetime.timedelta(days=days_to_eve)).isoformat()

        d_eve28 = de(28)
        lvl, info = C.grade(cfg, d_eve28, 760,
                            st={'snapshots': [{'best': {d_eve28: 800}}]}, anchor=800)
        check('F 档位边界', lvl == 'watch' and info['line'] == 780,
              '距除夕 28 天 ¥760 → %s（触发线 %d / 买入线 %d）' % (lvl, info['line'], info['buy']))

        # ---- 预算闸 + 阶梯梯度（A150：入参改为距除夕天数） ----
        def j(days, fare, anchor, started_days_ago=0):
            d = de(days)
            s = {'learn': {'started': (today - datetime.timedelta(days=started_days_ago)).isoformat()},
                 'snapshots': [{'best': {d: anchor}}]}
            return pricing.judge(cfg, s, d, fare, anchor)

        lv, inf = j(38, 1200, 1346)
        check('G 超预算行情不越线', lv == 'none' and inf['line'] == 750 and inf.get('over_budget'),
              '38 天 含税1390 超预算 → %s；触发线回落到阶梯 %d' % (lv, inf['line']))

        lv, inf = j(38, 700, 1346)
        check('G2 预算内才算档位', lv == 'watch' and inf['line'] == 750,
              '38 天 含税890 ≤1000 → %s' % lv)

        lv, inf = j(15, 800, 1346)
        check('H 临近放宽到预算顶', inf['line'] == 810 and lv == 'watch',
              '15 天触发线 %d（预算票价顶 810），¥800 → %s' % (inf['line'], lv))

        lv, inf = j(5, 900, 1346)
        check('I 最后机会也守预算', lv == 'none' and inf.get('over_budget')
              and not inf.get('last_chance'),
              '5 天 ¥900 含税 1090 → %s（不会因"最后机会"放行）' % lv)

        lv, inf = j(60, 1350, 9000)
        check('J 异常行情不越预算', inf['line'] <= 810 and inf['line'] == 720,
              '底部9000 → 线被压在阶梯 %d（预算顶 810）' % inf['line'])

        now = datetime.datetime.now()

        def snap(back, price):
            return {'ts': (now - datetime.timedelta(days=back)).isoformat(timespec='seconds'),
                    'best': {d28: price}}

        tu, du = pricing.trend_of({'snapshots': [snap(10, 1000), snap(2, 1100)]})
        td, dn = pricing.trend_of({'snapshots': [snap(10, 1200), snap(2, 1000)]})
        check('K 行情方向', tu == 0.05 and td == -0.05, '涨 %s / 跌 %s' % (du, dn))

        # L 邮件模板的手机端约束：宽表会被 QQ 邮箱挤成竖排单字，这里把规则钉死
        import check as C2
        import airlines as AL
        rows_html = [{'date': d28, 'fare': 700, 'price': 700, 'total': 890, 'fee': 190,
                      'days': 28, 'source': 'travelpayouts', 'level': 'none', 'line': 750,
                      'fare_cap': 810, 'level_label': '距线 +¥-50', 'leg': '直飞/经停',
                      'airline': '9C', 'flight_no': '9C8671',
                      'dep_time': '06:55', 'dur_min': 345, 'last_chance': False}]
        html = C2.body_html(cfg, rows_html, {'travelpayouts': 'ok'}, '')
        import re
        cells = [t.count('<td') for t in re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.S)]
        check('L 无宽表（手机不错位）', max(cells or [0]) <= 3,
              '单行最多 %d 个单元格（超过 4 个在手机上就会竖排单字）' % max(cells or [0]))

        check('M 航司与购票入口', '春秋航空' in html and '9C8671' in html
              and 'ch.com' in html and 'ctrip.com' in html,
              '含航司中文名/航班号/官网按钮/比价按钮：%s'
              % ('是' if '春秋航空' in html else '缺'))

        check('M2 价格拆解与概率', '¥890' in html and '票价 700 + 燃油 190' in html
              and '放出概率' in html,
              '大字数总价、小字拆票价+燃油、标注放出概率')

        nm, site, low = AL.info('LT')
        check('N 冷门航司兜底', nm == '龙江航空' and site and AL.info('ZZ')[0] == 'ZZ',
              '龙江=%s；未知代码回落=%s' % (nm, AL.info('ZZ')[0]))

        # O 白名单外报价：有价但不入选，且不按失败上报
        if os.path.exists(st_path):
            os.remove(st_path)
        FakeSource.prices = {d28: {'price': 600, 'airline': 'CA', 'flight_no': 'CA1301',
                                   'transfers': 0, 'whitelisted': False}}
        rc, sent = run(tmp, cfgp)
        check('O 白名单外不入选', rc == 0 and len(sent) == 0,
              'rc=%s（国航 600 不参与判定，也不报故障）' % rc)

        # P 预算边界：票价 810 → 含税 1000 允许；811 → 1001 超预算（15 天档触发线正好 810）
        lv1, i1 = j(15, 810, 900)
        lv2, i2 = j(15, 811, 900)
        check('P 预算边界 810/811', i1['total'] == 1000 and lv1 == 'watch'
              and i2['total'] == 1001 and lv2 == 'none',
              '810→含税%d %s；811→含税%d %s' % (i1['total'], lv1, i2['total'], lv2))

        # Q 同价优先龙江（白名单顺序 LT > 9C > CZ）
        only = cfg['airlines']['only']
        pick = C2.best_by_date([
            {'date': d28, 'price': 700, 'airline': 'CZ'},
            {'date': d28, 'price': 700, 'airline': 'LT'},
        ], only)
        check('Q 同价优先龙江', pick[d28]['airline'] == 'LT',
              '同日同价 CZ/LT → 选 %s' % pick[d28]['airline'])

        # R 窗口卡在除夕前（2027-02-05），起点放宽
        win = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))['window']
        check('R 窗口到除夕前', win['end'] == '2027-02-05' and win['start'] <= '2026-12-10',
              '%s ~ %s' % (win['start'], win['end']))

        # S 预算内无票 → 兜底预警（功能保留，但默认关闭；这里显式打开验证它仍可用）
        cfg_default = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
        check('S0 默认严格静默', cfg_default['notify']['budget_alert']['enabled'] is False,
              '无票不打扰，只有命中预算才发信')
        cfg3, cfgp3 = make_cfg(tmp, [d10], name='cfg3.json')
        cfg3['notify']['budget_alert']['enabled'] = True
        json.dump(cfg3, open(cfgp3, 'w', encoding='utf-8'), ensure_ascii=False)
        if os.path.exists(st_path):
            os.remove(st_path)
        FakeSource.prices = {d10: {'price': 900, 'airline': 'CZ', 'flight_no': 'CZ3661',
                                   'transfers': 0}}
        rc, sent = run(tmp, cfgp3)
        check('S 预算内无票预警', rc == 0 and len(sent) == 1 and '预算内仍无票' in sent[0],
              'rc=%s subject=%s' % (rc, sent[0] if sent else '无'))

        # 2026-12-16 五家：原三家顺序不变；新增 HU/GJ 无历史统计，如实标『待观察』
        check('T 概率顺序', [AL.lucky(c)[0] for c in only] == ['高', '中', '一般', '待观察', '待观察'],
              ' '.join('%s=%s' % (c, AL.lucky(c)[0]) for c in only))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    f = sum(1 for r in RESULTS if r[0] == 'FAIL')
    print('\n%d 通过 / %d 失败' % (len(RESULTS) - f, f))
    return 1 if f else 0


if __name__ == '__main__':
    sys.exit(main())
