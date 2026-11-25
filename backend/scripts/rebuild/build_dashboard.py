# -*- coding: utf-8 -*-
"""用公开数据源独立重构 ETF 面板数据，输出同格式 dashboard_data.json。

数据源（全部公开、不依赖 wangwang-etf.com）：
  腾讯财经 fqkline        -> ETF 前复权 OHLC + 成交量
  搜狐 hisHq              -> 指数点位 + 成交额
  上交所 commonQuery      -> ETF 每日份额、融资融券明细
  深交所基金规模日报       -> 深市 ETF 份额、融资明细
  中证指数官网             -> 指数成分股

计算口径（与原站一致）：
  ETF 成交额估算 = (开+高+低+收)/4 × 成交量 × 100 / 1e8（亿元）
  份额复权       = 交易所原始份额 ÷ 折算因子（折算点由份额序列跳变自动识别）
  净申赎净额     = 组内各 ETF 的 (当日复权份额 - 上日复权份额) × 当日复权均价，加总
  历史分位       = |当日净申赎| 在 2024-01-01 以来序列中的百分位
  指数成交额     = 搜狐 hisHq 成交额字段（万元 ÷ 1e4 = 亿元）
  成分股融资余额 = 按当前指数成分股，汇总两所每日融资明细
"""
import os, json

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'cache')
OUT = os.path.join(os.path.dirname(ROOT), 'output')
os.makedirs(OUT, exist_ok=True)

CODES = {
    'hs300':   {'name': '沪深300合计', 'index': '沪深300指数', 'codes': ['510330', '159919', '510310', '510300']},
    'sse50':   {'name': '上证50合计',  'index': '上证50指数',  'codes': ['510050']},
    'chinext': {'name': '创业板合计',  'index': '创业板指数',  'codes': ['159915', '159952', '159977']},
}
ALL_CODES = sorted({c for v in CODES.values() for c in v['codes']})
PCT_START = '2024-01-01'


def load(name, default=None):
    p = os.path.join(CACHE, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def iso(d):
    return '%s-%s-%s' % (d[:4], d[4:6], d[6:]) if '-' not in d else d


def compact(d):
    return d.replace('-', '')


# ---------------- 行情 ----------------
def etf_quotes():
    out = {}
    for code in ALL_CODES:
        obj = load('tx_%s.json' % code)
        if not obj:
            print('[warn] missing tx', code)
            continue
        by_date, prev = {}, None
        # 无分红/拆分的 ETF，腾讯只给 day（等价于前复权），需 fallback
        rows = obj['qfq'] if obj.get('qfq') else obj.get('raw') or obj.get('day') or []
        for r in rows:
            d = compact(r[0])
            o, h, l, c, vol = map(float, r[1:6])
            typical = (o + h + l + c) / 4.0
            change = None if prev in (None, 0) else round((c / prev - 1) * 100, 3)
            by_date[d] = {
                'close': round(c, 4),
                'avg': round(typical, 4),
                'turnover_yi': round(typical * vol * 100 / 1e8, 4),
                'change': change,
            }
            prev = c
        out[code] = by_date
    return out


def index_quotes():
    out = {}
    for key in CODES:
        rows = load('sohu_%s.json' % key, []) or []
        by_date = {}
        for r in rows:
            d = compact(str(r[0]))
            try:
                by_date[d] = {'close': float(r[2]), 'turnover_yi': round(float(r[8]) / 1e4, 4)}
            except (ValueError, IndexError):
                continue
        out[key] = by_date
    return out


# ---------------- 份额 ----------------
def raw_shares():
    sse = load('shares_sse.json', {}) or {}
    szse = load('shares_szse.json', {}) or {}
    out = {c: {} for c in ALL_CODES}
    for d, rec in sse.items():
        for c, v in (rec or {}).items():
            if c in out and v:
                out[c][compact(d)] = float(v)
    for seg, rec in szse.items():
        for d, vals in rec.items():
            for c, v in vals.items():
                if c in out and v:
                    out[c][compact(d)] = float(v)
    return out


def price_adjust_factor(code):
    """从腾讯不复权价与前复权价之比，得到每日价格复权因子。

    份额折算（拆分/合并）会同时改变份额与价格，因此价格因子跳变是
    份额折算的必要条件；单纯的大额申赎不会改变价格因子。
    """
    obj = load('tx_%s.json' % code) or {}
    raw_list = obj.get('raw') or []
    if not raw_list:  # 需补抓不复权价（缓存不存在时返回空）
        return {}
    raw = {compact(r[0]): float(r[2]) for r in raw_list if float(r[2])}
    qfq = obj.get('qfq') or raw_list
    q = {compact(r[0]): float(r[2]) for r in qfq if float(r[2])}
    return {d: raw[d] / q[d] for d in raw if d in q}


def detect_split_factor(share_by_date, price_factor=None):
    """检测真实份额折算点：份额跳变且价格复权因子同步跳变。

    返回 {date: 累计折算因子}；历史份额除以该因子归一到当前基准。
    """
    price_factor = price_factor or {}
    dates = sorted(share_by_date)
    factor, factors = 1.0, {}
    for i, d in enumerate(dates):
        if i > 0:
            p, c = dates[i - 1], d
            r_share = share_by_date[c] / share_by_date[p] if share_by_date[p] else 1
            # 价格因子在折算日会反向跳变（份额 2:1 折算 -> 价格因子约 0.5）
            pf_p, pf_c = price_factor.get(p), price_factor.get(c)
            price_jump = bool(pf_p and pf_c and abs(pf_c / pf_p - 1) > 0.3)
            if not price_jump:
                # 份额折算常出现在前一日（如 510310 份额 09-20 折算、价格因子 09-23 才跳）
                for nxt in dates[i + 1:i + 3]:
                    pn, cn = price_factor.get(c), price_factor.get(nxt)
                    if pn and cn and abs(cn / pn - 1) > 0.3:
                        price_jump = True
                        break
            # 只有份额缩水型折算（合并，如 2:1）才需把历史份额折算到当前基准；
            # 份额拆分（如 1:2）原站直接用原始份额，不调整。
            if price_jump and r_share < 0.7:
                for cand in (0.1, 0.2, 0.5):
                    if abs(r_share / cand - 1) < 0.08:
                        factor *= cand  # 份额缩水到 cand 倍，历史份额乘 cand 归一到当前
                        break
        factors[d] = factor
    base = factors[dates[-1]] if dates else 1.0
    if base:
        factors = {d: round(f / base, 8) for d, f in factors.items()}
    return factors


def adjusted_shares(raw):
    out = {c: {} for c in ALL_CODES}
    factors = {}
    for code in ALL_CODES:
        if not raw.get(code):
            continue
        f = detect_split_factor(raw[code], price_adjust_factor(code))
        factors[code] = f
        for d, v in raw[code].items():
            out[code][d] = v / f[d] / 1e8  # 亿份，归一到当前份额基准
    return out, factors


# ---------------- 融资 ----------------
def margin_series(index_cons):
    """汇总两所融资明细。

    优化：预构建 代码→所属分组 的映射，每天只遍历一次融资明细，
    同时提取 ETF 融资和三个指数的成分股融资，避免按组重复扫描全市场。
    """
    sse = load('margin_sse.json', {}) or {}
    szse = load('margin_szse.json', {}) or {}
    etf_fin = {c: {} for c in ALL_CODES}
    idx_fin = {k: {} for k in CODES}

    # 代码 -> 需要累加的指数分组列表（未补零，匹配时统一 zfill 后查表）
    code_groups = {}
    group_total = {}
    for key, cons in index_cons.items():
        group_total[key] = len(cons)  # 与原口径一致：分母用原始成分股数
        # 匹配判断按代码去重，避免成分股列表内重复代码被重复累加
        for c6 in set(str(c).zfill(6) for c in cons):
            code_groups.setdefault(c6, []).append(key)

    def rows_of(rec):
        """兼容新旧缓存格式：新={code:[],bal:[]}，旧=akshare全字段字典。"""
        if not isinstance(rec, dict):
            return (), ()
        if 'code' in rec and 'bal' in rec:
            return rec['code'], rec['bal']
        codes = rec.get('标的证券代码') or rec.get('证券代码') or ()
        return codes, rec.get('融资余额') or ()

    # 预合并目标代码集合：90% 的全市场代码一次集合判断即跳过，避免两次字典查找
    targets = set(code_groups) | set(etf_fin)
    # 每个交易日合并两所明细后一次性写入，避免后一市场覆盖前一市场
    for d in set(sse) | set(szse):
        cd = compact(d)
        totals = dict.fromkeys(CODES, 0.0)
        matched = dict.fromkeys(CODES, 0)
        for market in (sse, szse):
            rec = market.get(d)
            if not rec:
                continue
            codes, bals = rows_of(rec)
            for c6, bal in zip(codes, bals):
                if c6 not in targets or bal is None:
                    continue
                if not isinstance(bal, (int, float)):
                    try:
                        bal = float(bal)
                    except (ValueError, TypeError):
                        continue
                if c6 in etf_fin:
                    etf_fin[c6][cd] = bal
                grp = code_groups.get(c6)
                if grp:
                    for key in grp:
                        totals[key] += bal
                        matched[key] += 1
        for key in CODES:
            if matched[key]:
                idx_fin[key][cd] = {'balance': totals[key], 'matched': matched[key],
                                    'total': group_total[key]}
    return idx_fin, etf_fin


# ---------------- 主流程 ----------------
def main():
    qfq = etf_quotes()
    idx = index_quotes()
    raw = raw_shares()
    shares, factors = adjusted_shares(raw)
    index_cons = load('constituents.json', {}) or {}
    idx_fin, etf_fin = margin_series(index_cons)
    print('[data] quotes', len(qfq), 'index', list(idx), 'shares', {c: len(v) for c, v in shares.items()},
          'cons', {k: len(v) for k, v in index_cons.items()})

    result = {}
    for key, meta in CODES.items():
        codes = meta['codes']

        # 净申赎净额与分位
        flows = {}
        for code in codes:
            sh, qq = shares.get(code, {}), qfq.get(code, {})
            prev = None
            for d in sorted(sh):
                if prev is not None and d in qq:
                    flows.setdefault(d, []).append((sh[d] - prev) * qq[d]['avg'])
                prev = sh[d]
        agg = {d: sum(v) for d, v in flows.items() if len(v) == len(codes)}
        hist = [abs(agg[d]) for d in agg if d >= compact(PCT_START)]

        # 全量成交额序列（组内当日均有行情才求和），用于成交额历史分位
        turn_all = {}
        for d in set().union(*[set(qfq.get(c, {})) for c in codes]):
            vals = [qfq.get(c, {}).get(d, {}).get('turnover_yi') for c in codes]
            if all(v is not None for v in vals):
                turn_all[d] = sum(vals)
        turn_hist = [turn_all[d] for d in sorted(turn_all) if d >= compact(PCT_START)]

        flow_rows = []
        # 先取多几天，供下面按"三组共同日"裁剪后仍能凑满 15 个交易日
        for d in sorted(agg)[-20:]:
            val = agg[d]
            pct = round(100 * sum(1 for x in hist if x <= abs(val)) / len(hist), 1) if hist else None
            turn = round(turn_all.get(d, 0), 4)
            turn_pct = (round(100 * sum(1 for x in turn_hist if x <= turn) / len(turn_hist), 1)
                        if turn_hist else None)
            idx_turn = idx.get(key, {}).get(d, {}).get('turnover_yi')
            flow_rows.append({
                'date': iso(d), 'flow': round(val, 4), 'flow_pct': pct, 'delta_pct': pct,
                'turnover': turn, 'turnover_pct': turn_pct,
                'idx_turnover': idx_turn,
                'flow_to_idx': round(val / idx_turn * 100, 3) if idx_turn else None,
            })

        # 融合图
        fusion = []
        for d in sorted(idx.get(key, {})):
            vals = [shares.get(c, {}).get(d) for c in codes]
            total = round(sum(vals), 4) if all(v is not None for v in vals) else None
            fusion.append({'date': iso(d), 'index': idx[key][d]['close'], 'shares': total})

        # 融资余额（净买入 = 当日余额 - 前一交易日余额）
        fin = []
        prev_bal = prev_etf = None
        for d in sorted(idx_fin.get(key, {})):
            rec = idx_fin[key][d]
            vals = [etf_fin.get(c, {}).get(d) for c in codes]
            etf_total = round(sum(v / 1e8 for v in vals if v is not None), 4) if any(v is not None for v in vals) else None
            index_net = round((rec['balance'] - prev_bal) / 1e8, 4) if prev_bal is not None else None
            etf_net = (round(etf_total - prev_etf, 4)
                       if (etf_total is not None and prev_etf is not None) else None)
            fin.append({'date': iso(d), 'index_fin': round(rec['balance'] / 1e8, 4),
                        'etf_fin': etf_total, 'etf_margin': etf_total,
                        'index_net': index_net, 'etf_net': etf_net,
                        'coverage': '%d/%d' % (rec['matched'], rec['total'])})
            prev_bal = rec['balance']
            if etf_total is not None:
                prev_etf = etf_total

        result[key] = {
            'name': meta['name'], 'index': meta['index'], 'codes': codes,
            'flow': flow_rows, 'fusion': fusion, 'fin': fin,
            'meta': {'source': 'public (Tencent/Sohu/SSE/SZSE/CSI)',
                     'split_factors': {c: {d: f for d, f in factors.get(c, {}).items() if f != 1}
                                       for c in codes},
                     'flow_basis': '日份额变化 × 当日ETF前复权均价；份额已归一到当前基准'},
        }
        print('[built]', key, 'flow', len(flow_rows), 'fusion', len(fusion), 'fin', len(fin))

    # 三组对齐到"共同覆盖日"：上证50 只含 510050（沪市），而沪深300/创业板要等深市
    # 份额，前者常早一天拿到数据。不对齐会让看板、邮件、推送记录三处的最新交易日
    # 各说各话（也正因如此曾出现"标题 11-24、表格 11-23"且当天被误记为已推送）。
    ends = [result[k]['flow'][-1]['date'] for k in result if result[k].get('flow')]
    if ends:
        common = min(ends)
        for k in result:
            rows = [r for r in result[k].get('flow', []) if r['date'] <= common]
            if rows:
                if len(rows) != len(result[k]['flow']):
                    print('[align]', k, 'flow', len(result[k]['flow']), '->', len(rows), 'at', common)
                result[k]['flow'] = rows[-15:]

    path = os.path.join(OUT, 'dashboard_data.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, separators=(',', ':'))
    print('[saved]', path, os.path.getsize(path))


if __name__ == '__main__':
    main()
