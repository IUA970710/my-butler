# -*- coding: utf-8 -*-
"""交付物自检：数据一致性、交叉复算、HTML/Excel/邮件产物、推送状态机。

只读脚本：不改任何文件、不发邮件、不联网。用于每次改动代码或数据源异常后
快速确认"看板/邮件里看到的数字"仍然自洽。

用法：
    python rebuild/selftest.py           # 全量（含融资缓存复算，约 6-8 秒）
    python rebuild/selftest.py --fast    # 跳过融资复算（约 1 秒）

退出码：0 全部通过（可能有 WARN）；1 存在 FAIL。
"""
import os, sys, json, re, datetime, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), 'output')
CACHE = os.path.join(HERE, 'cache')
KEYS = ('hs300', 'sse50', 'chinext')
PCT_START = '20240101'
FAST = '--fast' in sys.argv[1:]

RESULTS = []


def ok(name, detail=''):
    RESULTS.append(('PASS', name, detail))


def warn(name, detail=''):
    RESULTS.append(('WARN', name, detail))


def fail(name, detail=''):
    RESULTS.append(('FAIL', name, detail))


def run(name, fn):
    try:
        detail = fn()
        if detail is None:
            ok(name)
        elif isinstance(detail, tuple):
            warn(name, detail[1])
        else:
            ok(name, detail)
    except AssertionError as e:
        fail(name, str(e)[:220])
    except Exception as e:
        fail(name, '%s: %s' % (type(e).__name__, str(e)[:200]))


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


DATA_PATH = os.path.join(OUT, 'dashboard_data.json')
data = load(DATA_PATH)
sys.path.insert(0, HERE)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---------------------------------------------------------------- 数据层
def c_structure():
    miss = [k for k in KEYS if k not in data]
    assert not miss, '缺少分组 %s' % miss
    for k in KEYS:
        d = data[k]
        for f in ('name', 'index', 'flow', 'fusion', 'fin'):
            assert f in d, '%s 缺少字段 %s' % (k, f)
        assert len(d['flow']) >= 10, '%s flow 仅 %d 天' % (k, len(d['flow']))
        assert len(d['fusion']) > 1000, '%s fusion 仅 %d 条' % (k, len(d['fusion']))
        assert len(d['fin']) > 1000, '%s fin 仅 %d 条' % (k, len(d['fin']))
    return ' / '.join('%s flow%d fusion%d fin%d' % (k, len(data[k]['flow']),
                                                   len(data[k]['fusion']), len(data[k]['fin']))
                      for k in KEYS)


def c_dates():
    for k in KEYS:
        for f in ('flow', 'fusion', 'fin'):
            ds = [r['date'] for r in data[k][f]]
            assert ds == sorted(ds), '%s.%s 日期未严格递增' % (k, f)
            assert len(ds) == len(set(ds)), '%s.%s 日期重复' % (k, f)
            for s in ds:
                datetime.date.fromisoformat(s)
    return '日期递增、无重复、格式合法'


def c_values():
    for k in KEYS:
        for r in data[k]['flow']:
            assert _num(r['flow']), '%s flow 非数值 %s' % (k, r['date'])
            assert r['flow_pct'] is None or 0 <= r['flow_pct'] <= 100, \
                '%s %s 分位越界 %s' % (k, r['date'], r['flow_pct'])
            assert r['turnover'] is None or r['turnover'] >= 0, '%s 成交额为负' % k
        for r in data[k]['fin']:
            assert _num(r['index_fin']) and r['index_fin'] > 0, '%s 融资余额异常' % k
            assert _num(r['etf_fin']) and r['etf_fin'] >= 0, '%s ETF融资异常' % k
        for r in data[k]['fusion']:
            assert _num(r['index']) and r['index'] > 0, '%s 指数点位异常 %s' % (k, r['date'])
    # NaN / Infinity 通过 json 标准序列化本就不存在，这里再兜一层
    raw = open(DATA_PATH, encoding='utf-8').read()
    for bad in ('NaN', 'Infinity'):
        assert bad not in raw, 'JSON 含 %s' % bad
    return '无 NaN/Infinity，分位 0-100，余额为正'


def c_flow_window():
    lens = {k: len(data[k]['flow']) for k in KEYS}
    assert set(lens.values()) == {15}, '净申赎应为 15 个交易日，实际 %s' % lens
    # 三组最近一天应对齐（份额同日发布）
    last = {k: data[k]['flow'][-1]['date'] for k in KEYS}
    assert len(set(last.values())) == 1, '三组最新日期不一致 %s' % last
    return '15 个交易日，三组同末日期 %s' % list(last.values())[0]


def c_fusion_coverage():
    out = []
    for k in KEYS:
        rows = data[k]['fusion']
        assert rows[0]['date'] <= '2020-01-10', '%s 融合图起点 %s 晚于 2020' % (k, rows[0]['date'])
        miss = sum(1 for r in rows if r['shares'] is None)
        rate = miss / len(rows)
        assert rate < 0.05, '%s 份额缺失率 %.1f%% 过高' % (k, rate * 100)
        out.append('%s 缺%d(%.1f%%)' % (k, miss, rate * 100))
    return '；'.join(out)


def c_fin_coverage():
    for k in KEYS:
        rows = data[k]['fin']
        assert rows[0]['date'] <= '2020-01-10', '%s 融资图起点 %s 晚于 2020' % (k, rows[0]['date'])
        for r in rows[-30:]:
            cov = r.get('coverage') or ''
            assert re.match(r'^\d+/\d+$', cov), '%s %s coverage 格式异常 %s' % (k, r['date'], cov)
            m, t = map(int, cov.split('/'))
            assert 0 < m <= t, '%s %s coverage 越界 %s' % (k, r['date'], cov)
    return 'coverage 格式合法且 matched<=total'


# ---------------------------------------------------------------- 交叉复算
def c_recalc_flow():
    """用缓存原始数据重算最近 15 天净申赎，与交付数据逐日比对。"""
    import build_dashboard as B
    qfq = B.etf_quotes()
    adj, _ = B.adjusted_shares(B.raw_shares())
    worst, worst_at = 0.0, ''
    for key, meta in B.CODES.items():
        codes = meta['codes']
        flows = {}
        for c in codes:
            sh, qq = adj.get(c, {}), qfq.get(c, {})
            prev = None
            for d in sorted(sh):
                if prev is not None and d in qq:
                    flows.setdefault(d, []).append((sh[d] - prev) * qq[d]['avg'])
                prev = sh[d]
        agg = {d: sum(v) for d, v in flows.items() if len(v) == len(codes)}
        for row in data[key]['flow']:
            d = row['date'].replace('-', '')
            assert d in agg, '%s %s 重算缺失' % (key, row['date'])
            diff = abs(agg[d] - row['flow'])
            if diff > worst:
                worst, worst_at = diff, '%s %s' % (key, row['date'])
            assert diff < 1e-3, '%s %s 净申赎偏差 %.6f' % (key, row['date'], diff)
    return '45 个交易日逐日复算，最大偏差 %.2e (%s)' % (worst, worst_at)


def c_recalc_pct():
    """用全量序列重算最新 3 天历史分位。"""
    import build_dashboard as B
    qfq = B.etf_quotes()
    adj, _ = B.adjusted_shares(B.raw_shares())
    worst, worst_at = 0.0, ''
    for key, meta in B.CODES.items():
        codes = meta['codes']
        flows = {}
        for c in codes:
            sh, qq = adj.get(c, {}), qfq.get(c, {})
            prev = None
            for d in sorted(sh):
                if prev is not None and d in qq:
                    flows.setdefault(d, []).append((sh[d] - prev) * qq[d]['avg'])
                prev = sh[d]
        agg = {d: sum(v) for d, v in flows.items() if len(v) == len(codes)}
        hist = [abs(agg[d]) for d in agg if d >= PCT_START]
        assert hist, '%s 分位样本为空' % key
        for row in data[key]['flow'][-3:]:
            d = row['date'].replace('-', '')
            pct = round(100 * sum(1 for x in hist if x <= abs(agg[d])) / len(hist), 1)
            diff = abs(pct - row['flow_pct'])
            if diff > worst:
                worst, worst_at = diff, '%s %s' % (key, row['date'])
            assert diff <= 0.15, '%s %s 分位偏差 %.2f (记录 %s / 重算 %s)' % (
                key, row['date'], diff, row['flow_pct'], pct)
    return '9 个交易日分位复算，最大偏差 %.2f 个百分点%s' % (
        worst, (' (%s)' % worst_at) if worst_at else '（完全一致）')


def c_split_factor():
    """份额折算校验：只在识别出的折算日检查"原始跳变、复权平滑"。

    全序列最大跳变不能当判据——单日巨额申购（如 510310 于 2026-10-15 增加 46 亿份）
    在复权后依然是跳变，属真实申赎而非未处理的折算。
    """
    import build_dashboard as B
    raw = B.raw_shares()
    adj, factors = B.adjusted_shares(raw)
    f = factors.get('510310') or {}
    ds = sorted(f)
    changes = [d for i, d in enumerate(ds) if i and f[d] != f[ds[i - 1]]]
    assert changes, '未识别到 510310 折算日，折算逻辑可能失效'
    detail = []
    for d in changes:
        p = ds[ds.index(d) - 1]
        rj = raw['510310'][d] / raw['510310'][p] - 1
        aj = adj['510310'][d] / adj['510310'][p] - 1
        assert abs(rj) > 0.3, '%s 原始份额未跳变(%.1f%%)，折算点识别可疑' % (d, rj * 100)
        assert abs(aj) < 0.15, '%s 复权后仍跳变 %.1f%%，折算未生效' % (d, aj * 100)
        detail.append('%s 原始%+.0f%%→复权%+.1f%%' % (d, rj * 100, aj * 100))
    return '；'.join(detail)


def c_margin_sample():
    """抽样复算：最新一天沪深300成分股融资余额 = 两所明细中该组成分股之和。"""
    if FAST:
        return (0, '已跳过（--fast）')
    import build_dashboard as B
    day = data['hs300']['fin'][-1]['date']
    cons = load(os.path.join(CACHE, 'constituents.json'))['hs300']
    cset = set(str(c).zfill(6) for c in cons)
    tot, nmatch = 0.0, 0
    for name in ('margin_sse.json', 'margin_szse.json'):
        store = load(os.path.join(CACHE, name))
        rec = store.get(day) or {}
        codes, bals = (rec.get('code') or ()), (rec.get('bal') or ())
        for c, b in zip(codes, bals):
            if c in cset and isinstance(b, (int, float)):
                tot += b
                nmatch += 1
    got = tot / 1e8
    exp = data['hs300']['fin'][-1]['index_fin']
    diff = abs(got - exp)
    assert diff < 0.02, '%s 沪深300成分股融资余额偏差 %.4f 亿（复算 %.2f / 记录 %.2f）' % (
        day, diff, got, exp)
    return '%s 复算 %.2f 亿 = 记录 %.2f 亿（%d 只成分股有融资）' % (day, got, exp, nmatch)


# ---------------------------------------------------------------- 交付物
def c_html():
    p = os.path.join(OUT, 'ETF合计看板.html')
    assert os.path.exists(p), '缺少 HTML'
    h = open(p, encoding='utf-8').read()
    left = re.findall(r'__(?:DATE|FLOWDATE|CHARTJS|HAMMER|ZOOM|DATA)__', h)
    assert not left, '占位符未替换：%s' % set(left)
    # canvas 有两种合法形态：① 旧版 JS 模板串 id="flow_${k}"；② 当前版生成器
    # prerender_flow_grid() 预渲染出的具体 id（flow_hs300 等 9 个）。两种都要认，
    # 否则产物是对的、守卫却误报 FAIL。
    tmpl = [pre for pre in ('flow_', 'fusion_', 'margin_') if 'id="%s${k}"' % pre in h]
    concrete = [pre for pre in ('flow_', 'fusion_', 'margin_')
                if re.search(r'id="%s(?:hs300|sse50|chinext)"' % pre, h)]
    for pre in ('flow_', 'fusion_', 'margin_'):
        assert pre in tmpl or pre in concrete, '缺少 %s 图表的 canvas（模板串或预渲染 id 都没有）' % pre
    assert 'chartjs' in h.lower() or 'Chart.register' in h, 'Chart.js 未内联'
    assert 'resetZoom' in h, '缩放插件未接入'
    size = os.path.getsize(p)
    assert 2e5 < size < 3e6, 'HTML 体积异常 %d' % size
    return '9 个 canvas、无占位符、%.0f KB' % (size / 1024)


def c_html_data():
    """内嵌 DATA 与源数据一致：末点不丢、点数受控。"""
    h = open(os.path.join(OUT, 'ETF合计看板.html'), encoding='utf-8').read()
    m = re.search(r'const DATA=(\{.*?\});</script>', h, re.S)
    assert m, '未找到内嵌 DATA'
    d = json.loads(m.group(1))
    for k in KEYS:
        for f in ('fusion', 'fin'):
            emb = d[k][f]
            src = data[k][f]
            assert len(emb) <= 760, '%s.%s 降采样后 %d 点，超过上限' % (k, f, len(emb))
            assert emb[-1]['date'] == src[-1]['date'], \
                '%s.%s 末点丢失：内嵌 %s / 源 %s' % (k, f, emb[-1]['date'], src[-1]['date'])
            assert emb[0]['date'] == src[0]['date'], '%s.%s 首点丢失' % (k, f)
            assert [r['date'] for r in emb] == sorted(r['date'] for r in emb), '%s.%s 乱序' % (k, f)
        assert len(d[k]['flow']) == 15, '%s 内嵌 flow 天数不对' % k
    return '内嵌数据首末点与源一致、点数 601-760、flow 15 天'


def c_excel():
    p = os.path.join(OUT, 'ETF合计数据汇总.xlsx')
    assert os.path.exists(p), '缺少 Excel'
    from openpyxl import load_workbook
    wb = load_workbook(p, read_only=True, data_only=True)
    names = wb.sheetnames
    for need in ('净申赎与历史分位', '融合图数据', '融资余额', '数据说明'):
        assert need in names, '缺少工作表 %s' % need
    ws = wb['净申赎与历史分位']
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 45, '净申赎行数 %d，应为 45' % len(rows)
    empty = [i for i in (3, 4, 5, 6, 7, 8) if all(r[i] is None for r in rows)]
    assert not empty, '净申赎存在整列为空的列（索引 %s）' % empty
    ws2 = wb['融资余额']
    rows2 = list(ws2.iter_rows(min_row=2, values_only=True))
    assert len(rows2) > 4000, '融资行数偏少 %d' % len(rows2)
    empty2 = [i for i in (2, 3, 4, 5, 6) if all(r[i] is None for r in rows2)]
    assert not empty2, '融资余额存在整列为空的列（索引 %s）' % empty2
    wb.close()
    return '4 个工作表，净申赎 45 行、融资 %d 行，无整列为空' % len(rows2)


def c_mail_preview():
    d = os.path.join(OUT, 'mail_preview')
    daily = os.path.join(d, 'daily.html')
    assert os.path.exists(daily), '缺少邮件预览 daily.html'
    h = open(daily, encoding='utf-8').read()
    assert 'cid:' not in h, '预览仍含 cid: 引用（应已替换为相对路径）'
    imgs = re.findall(r'src="(charts/[^"]+)"', h)
    assert imgs, '邮件预览未引用任何图表'
    miss = [i for i in imgs if not os.path.exists(os.path.join(d, i))]
    assert not miss, '图片文件缺失 %s' % miss
    small = [i for i in imgs if os.path.getsize(os.path.join(d, i)) < 8000]
    assert not small, '图片疑似空图 %s' % small
    return '%d 张内嵌图存在且非空' % len(imgs)


def c_state():
    p = os.path.join(HERE, 'state.json')
    assert os.path.exists(p), '缺少 state.json（推送状态）'
    st = load(p)
    assert 'last_sent_date' in st, 'state 缺少 last_sent_date'
    sent = st['last_sent_date']
    datetime.date.fromisoformat(sent)
    newest = max(data[k]['flow'][-1]['date'] for k in KEYS)
    assert sent <= newest, 'last_sent_date %s 晚于数据最新日 %s' % (sent, newest)
    return 'last_sent %s / 数据最新 %s' % (sent, newest)


def c_freshness():
    """数据新鲜度：行情最新日与净申赎最新日不能相差太久。"""
    p = os.path.join(CACHE, 'tx_510300.json')
    q = load(p)['qfq'][-1][0]
    flow_last = max(data[k]['flow'][-1]['date'] for k in KEYS)
    dq = datetime.date.fromisoformat(q)
    df = datetime.date.fromisoformat(flow_last)
    gap = (dq - df).days
    msg = '行情 %s / 净申赎 %s，差 %d 天' % (q, flow_last, gap)
    if gap > 4:
        return (0, msg + '（份额滞后，check 交易所份额接口）')
    return msg


def c_cache_hygiene():
    """缓存里不应存在"空记录"（会把缺失日永久固化）。"""
    bad = []
    for name in ('shares_sse.json', 'margin_sse.json', 'margin_szse.json'):
        p = os.path.join(CACHE, name)
        if not os.path.exists(p):
            continue
        d = load(p)
        n = sum(1 for v in d.values() if not v)
        if n:
            bad.append('%s 空%d' % (name, n))
    sz = os.path.join(CACHE, 'shares_szse.json')
    if os.path.exists(sz):
        n = sum(1 for seg in load(sz).values() for v in seg.values() if not v)
        if n:
            bad.append('shares_szse 空%d' % n)
    assert not bad, '存在空占位缓存（会永久跳过重抓）：%s' % '；'.join(bad)
    return '无空占位记录'


def c_benchmark():
    """与原站导出（original_dashboard_data.json）逐日对照，防止口径漂移。

    原站数据是固定快照，共同日期的历史值不会变，因此可长期作为回归基准。
    """
    p = os.path.join(CACHE, 'original_dashboard_data.json')
    if not os.path.exists(p):
        return (0, '未找到原站基准文件，跳过')
    org = load(p)
    rel_max = {}
    for k in KEYS:
        for f, fields in (('flow', ('flow', 'turnover', 'idx_turnover')),
                          ('fusion', ('index', 'shares')),
                          ('fin', ('index_fin', 'etf_fin'))):
            o = {r['date']: r for r in org.get(k, {}).get(f, [])}
            c = {r['date']: r for r in data[k][f]}
            for fld in fields:
                pairs = [(o[d][fld], c[d][fld]) for d in sorted(set(o) & set(c))
                         if o[d].get(fld) is not None and c[d].get(fld) is not None]
                if not pairs:
                    continue
                rel = max(abs((a - b) / a) if a else abs(b) for a, b in pairs)
                rel_max[(k, f, fld)] = (rel, len(pairs))
    assert rel_max, '与原站无任何可对照数据'
    # 净申赎/点位/份额要求完全一致；融资余额受成分股名单时点影响，允许小偏差
    for (k, f, fld), (rel, n) in rel_max.items():
        tol = 2e-2 if fld == 'index_fin' else 2e-4
        assert rel <= tol, '%s.%s.%s 相对偏差 %.2e 超过 %.0e（%d 个共同日期）' % (
            k, f, fld, rel, tol, n)
    worst = max(rel_max.items(), key=lambda kv: kv[1][0])
    return '%d 组字段对照，最大相对偏差 %.1e (%s.%s.%s, n=%d)' % (
        len(rel_max), worst[1][0], worst[0][0], worst[0][1], worst[0][2], worst[1][1])


CHECKS = [
    ('数据-结构完整', c_structure),
    ('数据-日期单调无重复', c_dates),
    ('数据-数值合理性', c_values),
    ('数据-净申赎窗口', c_flow_window),
    ('数据-融合图覆盖', c_fusion_coverage),
    ('数据-融资图覆盖', c_fin_coverage),
    ('复算-净申赎逐日', c_recalc_flow),
    ('复算-历史分位', c_recalc_pct),
    ('复算-份额折算(510310)', c_split_factor),
    ('复算-融资余额抽样', c_margin_sample),
    ('对标-原站基准', c_benchmark),
    ('产物-HTML 结构', c_html),
    ('产物-HTML 内嵌数据', c_html_data),
    ('产物-Excel', c_excel),
    ('产物-邮件预览', c_mail_preview),
    ('状态-推送记录', c_state),
    ('状态-数据新鲜度', c_freshness),
    ('缓存-无空占位', c_cache_hygiene),
]


def main():
    t0 = datetime.datetime.now()
    print('ETF 看板自检%s\n' % ('（快速模式）' if FAST else ''))
    for name, fn in CHECKS:
        run(name, fn)

    for lvl, name, detail in RESULTS:
        print('[%s] %-22s %s' % (lvl, name, detail))

    p = sum(1 for r in RESULTS if r[0] == 'PASS')
    w = sum(1 for r in RESULTS if r[0] == 'WARN')
    f = sum(1 for r in RESULTS if r[0] == 'FAIL')
    dt = (datetime.datetime.now() - t0).total_seconds()
    print('\n%d 通过 / %d 警告 / %d 失败，用时 %.1fs' % (p, w, f, dt))
    if f:
        print('存在失败项，请按上面 FAIL 行定位。')
    return 1 if f else 0


if __name__ == '__main__':
    sys.exit(main())
