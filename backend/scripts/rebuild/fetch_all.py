# -*- coding: utf-8 -*-
"""独立抓取：不依赖 wangwang-etf.com。
数据源：
  1. 腾讯财经 fqkline   -> ETF 前复权/不复权日线
  2. 搜狐 hisHq         -> 指数日线点位与成交额
  3. 上交所/深交所       -> ETF 每日份额规模
  4. 上交所/深交所       -> 每日融资融券明细
  5. 中证指数官网         -> 指数当前成分股
"""
import os, sys, json, time, datetime, urllib.request, urllib.parse, concurrent.futures
import akshare as ak

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'cache')
os.makedirs(CACHE, exist_ok=True)

CODES = {
    'hs300':   ['510330', '159919', '510310', '510300'],
    'sse50':   ['510050'],
    'chinext': ['159915', '159952', '159977'],
}
ALL_CODES = sorted({c for v in CODES.values() for c in v})
INDEX = {'hs300': ('000300', 'sh000300'), 'sse50': ('000016', 'sh000016'),
         'chinext': ('399006', 'sz399006')}
START = '20200101'
# END 动态取今天，保证每日自动更新能抓到最新交易日
END = datetime.date.today().strftime('%Y%m%d')
# 分源起点：份额/两融受交易所接口历史覆盖限制，分别设置
SHARE_START = '20200101'   # 上交所 2012 起、深交所 2017 起有数据，统一从 2020 开始
MARGIN_START = '20200101'  # 两融 2010-03-31 起有数据，但为控请求量从 2020 开始


def save(name, obj):
    """内容与磁盘一致时不写盘：保持 mtime 稳定，让 daily_update 的指纹能真实反映"有无新数据"。"""
    p = os.path.join(CACHE, name)
    text = json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    try:
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                if f.read() == text:
                    print('[unchanged]', name, flush=True)
                    return
    except Exception:
        pass
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text)
    print('[saved]', name, os.path.getsize(p), flush=True)


def load(name):
    p = os.path.join(CACHE, name)
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return None


def _year_segments(start, end):
    """按自然年切片；每年约 250 个交易日，远低于接口 500 条上限。"""
    y0, y1 = int(start[:4]), int(end[:4])
    segs = []
    for y in range(y0, y1 + 1):
        s = max(start, '%d-01-01' % y)
        e = min(end, '%d-12-31' % y)
        if s <= e:
            segs.append((s, e))
    return segs


def fetch_tx_kline(code):
    """腾讯日线：按年分段拿前复权(qfqday)与不复权(day)，拼接去重。

    不复权价早期年份需走 kline/kline 接口（fqkline 对早期不返回 day），
    它是份额折算识别（raw/qfq 比值跳变）的必要条件。
    """
    prefix = 'sh' if code.startswith('5') else 'sz'
    de = '%s-%s-%s' % (END[:4], END[4:6], END[6:])
    s0full = '%s-%s-%s' % (START[:4], START[4:6], START[6:])
    qfq, raw = {}, {}
    for s0, e0 in _year_segments(s0full, de):
        url = ('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s%s,day,%s,%s,500,qfq'
               % (prefix, code, s0, e0))
        with urllib.request.urlopen(url, timeout=30) as r:
            obj = json.load(r)
        node = obj['data'].get(prefix + code, {})
        for row in node.get('qfqday', []):
            qfq[row[0]] = row
        for row in node.get('day', []):
            raw[row[0]] = row
        # 早期年份 fqkline 不带 day，用 kline/kline 补不复权价
        if not any(r0[0].startswith(s0[:4]) for r0 in raw):
            try:
                url2 = ('https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param=%s%s,day,%s,%s,500'
                        % (prefix, code, s0, e0))
                with urllib.request.urlopen(url2, timeout=30) as r2:
                    obj2 = json.load(r2)
                for row in obj2['data'].get(prefix + code, {}).get('day', []):
                    raw[row[0]] = row
            except Exception as e:
                print('[quotes][raw-fallback fail]', code, s0, e, str(e)[:60], flush=True)
    return {'qfq': [qfq[d] for d in sorted(qfq)], 'raw': [raw[d] for d in sorted(raw)]}


def trading_dates():
    """用腾讯 510300 日线取交易日历；起点不足时按年补齐早期。"""
    cached = load('tx_510300.json')
    s0full = '%s-%s-%s' % (START[:4], START[4:6], START[6:])
    rows = []
    if cached:
        if isinstance(cached, dict) and 'qfq' in cached:
            rows = cached['qfq']
        else:
            rows = cached
    # 缓存起点年份 <= 目标年份即视为覆盖（首个交易日通常是 01-02）
    if rows and rows[0][0][:4] <= START[:4]:
        return [r[0] for r in rows]
    # 起点不足：全量抓 510300 并合并旧缓存
    data = fetch_tx_kline('510300')
    old_q = {r[0]: r for r in rows}
    old_r = {r[0]: r for r in (cached or {}).get('raw', [])} if isinstance(cached, dict) else {}
    for r in data['qfq']:
        old_q[r[0]] = r
    for r in data['raw']:
        old_r[r[0]] = r
    merged = {'qfq': [old_q[d] for d in sorted(old_q)], 'raw': [old_r[d] for d in sorted(old_r)]}
    save('tx_510300.json', merged)
    return [r[0] for r in merged['qfq']]


def stage_quotes():
    """ETF 前复权 + 不复权行情；指数点位与成交额。

    已缓存且起点已覆盖 START 时只抓最近 90 天合并；否则按年补齐早期历史。
    """
    # 确保日历缓存存在（trading_dates 会按需抓 510300）
    dates = trading_dates()
    # 增量起点：最近 90 天，足够覆盖新增交易日并重算前复权尾部
    inc_start = (datetime.date.today() - datetime.timedelta(days=90)).strftime('%Y-%m-%d')
    de = '%s-%s-%s' % (END[:4], END[4:6], END[6:])
    today = datetime.date.today().isoformat()

    for code in ALL_CODES:
        name = 'tx_%s.json' % code
        try:
            old = load(name)
            prefix = 'sh' if code.startswith('5') else 'sz'
            # 159952 等无分红 ETF 只有 raw 无 qfq，判断起点须用合并后的序列
            rows = (old or {}).get('qfq') or (old or {}).get('raw') or []
            need_history = not (rows and rows[0][0][:4] <= START[:4])
            if not need_history and rows[-1][0] >= today:
                print('[quotes]', code, 'cached', rows[-1][0], flush=True)
                continue
            if need_history:
                # 缓存缺失或起点晚于目标：按年抓全量，并与已有缓存合并
                full = fetch_tx_kline(code)
                qfq = {r0[0]: r0 for r0 in (old or {}).get('qfq', [])}
                raw = {r0[0]: r0 for r0 in (old or {}).get('raw', [])}
                for r0 in full['qfq']:
                    qfq[r0[0]] = r0
                for r0 in full['raw']:
                    raw[r0[0]] = r0
                out = {'qfq': [qfq[d] for d in sorted(qfq)], 'raw': [raw[d] for d in sorted(raw)]}
                print('[quotes] full history', code, flush=True)
            else:
                # 已有完整历史：只抓增量段，合并进缓存（带重试，防腾讯偶发 501 限流）
                url = ('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=%s%s,day,%s,%s,500,qfq'
                       % (prefix, code, inc_start, de))
                obj = None
                for attempt in range(4):
                    try:
                        with urllib.request.urlopen(url, timeout=30) as r:
                            obj = json.load(r)
                        break
                    except Exception as e:
                        if attempt == 3:
                            raise
                        time.sleep(3 * (attempt + 1))
                node = obj['data'].get(prefix + code, {})
                qfq = {r0[0]: r0 for r0 in old.get('qfq', [])}
                raw = {r0[0]: r0 for r0 in old.get('raw', [])}
                for r0 in node.get('qfqday', []):
                    qfq[r0[0]] = r0
                for r0 in node.get('day', []):
                    raw[r0[0]] = r0
                out = {'qfq': [qfq[d] for d in sorted(qfq)], 'raw': [raw[d] for d in sorted(raw)]}
            save(name, out)
            print('[quotes]', code, len(out['qfq']), len(out['raw']), flush=True)
        except Exception as e:
            print('[quotes][FAIL]', code, e, flush=True)

    for key, (code, tcode) in INDEX.items():
        name = 'sohu_%s.json' % key
        cached = load(name) or []
        if cached:
            # sohu 为降序，首行即最新日期
            newest = str(cached[0][0])
            if newest >= today:
                print('[quotes]', key, 'sohu cached', newest, flush=True)
                continue
        url = ('https://q.stock.sohu.com/hisHq?code=zs_%s&start=%s&end=%s'
               '&stat=1&order=D&period=d&callback=cb&rt=jsonp' % (code, START, END))
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                txt = r.read().decode('utf-8', 'ignore')
            data = json.loads(txt[txt.index('(') + 1:txt.rindex(')')])
            rows = data[0]['hq'] if data and data[0].get('hq') else []
            save(name, rows)
            print('[quotes]', key, 'sohu rows', len(rows), flush=True)
        except Exception as e:
            print('[quotes][FAIL] sohu', key, e, flush=True)


def stage_shares():
    """交易所 ETF 份额规模。沪市按日抓，深市按季度抓。"""
    dates = trading_dates()
    sse_path = os.path.join(CACHE, 'shares_sse.json')
    sse = load('shares_sse.json') or {}

    def one(d):
        data_str = d  # 交易日历已是 YYYY-MM-DD 格式
        url = 'https://query.sse.com.cn/commonQuery.do'
        params = {'isPagination': 'true', 'pageHelp.pageSize': '10000',
                  'pageHelp.pageNo': '1', 'pageHelp.beginPage': '1',
                  'pageHelp.cacheSize': '1', 'pageHelp.endPage': '1',
                  'sqlId': 'COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L',
                  'STAT_DATE': data_str}
        headers = {'Referer': 'https://www.sse.com.cn/', 'User-Agent': 'Mozilla/5.0'}
        for attempt in range(2):
            try:
                req = urllib.request.Request(url + '?' + urllib.parse.urlencode(params), headers=headers)
                with urllib.request.urlopen(req, timeout=20) as resp:
                    obj = json.load(resp)
                result = obj.get('result') or []
                out = {}
                for row in result:
                    code = str(row.get('SEC_CODE', '')).zfill(6)
                    if code in ('510330', '510310', '510300', '510050'):
                        out[code] = float(row.get('TOT_VOL', 0)) * 10000
                return d, out
            except Exception:
                time.sleep(1)
        return d, None

    # 空 dict 也视为"未抓到"：份额当日未公布时会返回空表，不能当成已完成落盘
    todo = [d for d in dates if not sse.get(d)]
    print('[shares] sse todo', len(todo), flush=True)
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for d, val in ex.map(one, todo):
            if val:  # 只写非空结果，空结果留待下次重抓
                sse[d] = val
                done += 1
            if done % 50 == 0 and done:
                save('shares_sse.json', sse)
                print('[shares] sse progress', done, '/', len(todo), flush=True)
    save('shares_sse.json', sse)

    szse = load('shares_szse.json') or {}
    # 按半年分段：深交所接口单次查询不得超过 6 个月（全年窗口会返回空表）
    segments = []
    for year in range(int(SHARE_START[:4]), int(END[:4]) + 1):
        for m in (1, 7):
            s = '%d%02d01' % (year, m)
            e = '%d%02d31' % (year, m + 5) if m == 7 else '%d%02d30' % (year, m + 5)
            if s < SHARE_START or s > END:
                continue
            if e > END:
                e = END
            segments.append((s, e))
    cur_half = '%d%02d01' % (int(END[:4]), 1 if int(END[4:6]) <= 6 else 7)
    recent_start = (datetime.date.today() - datetime.timedelta(days=15)).strftime('%Y%m%d')
    for s, e in segments:
        key = s + '_' + e
        # 历史半年段跳过；当前半年需刷新（份额每日变化）
        if key in szse and key.split('_')[0] != cur_half:
            continue
        # 当前段已有缓存时只补最近 15 天：整段是全市场半年级数据（约 6.5 万行 / 70 秒），
        # 每天重拉完全没必要，增量 15 天仅约 5 秒。
        qs = max(s, recent_start) if key in szse else s
        for attempt in range(3):
            try:
                df = ak.fund_scale_daily_szse(start_date=qs, end_date=e, symbol='ETF')
                keep = df[df['基金代码'].astype(str).isin(['159919', '159915', '159952', '159977'])] if len(df) else df
                rec = {}
                for _, r in keep.iterrows():
                    d = str(r['日期']).replace('-', '')
                    rec.setdefault(d, {})[str(r['基金代码'])] = float(r['基金份额'])
                if rec:
                    # 当前半年段每次整体刷新：合并旧值而非直接替换，防止接口临时返回空表时丢历史
                    old = szse.get(key) or {}
                    old.update(rec)
                    szse[key] = old
                    print('[shares] szse', key, len(rec), flush=True)
                else:
                    print('[shares] szse empty(keep old)', key, flush=True)
                break
            except Exception as ex2:
                print('[shares][retry] szse', key, str(ex2)[:80], flush=True)
                time.sleep(2)
        save('shares_szse.json', szse)


def stage_margin():
    """两所融资融券明细，按日抓全市场后按成分股/ETF 汇总。"""
    # 融资余额 T+1 开市前公布，最后 1-2 天可能尚无数据，留接口自行返回空
    ms = '%s-%s-%s' % (MARGIN_START[:4], MARGIN_START[4:6], MARGIN_START[6:])
    dates = [d for d in trading_dates() if d >= ms]
    sse = load('margin_sse.json') or {}
    szse = load('margin_szse.json') or {}

    def one(d, market):
        store = sse if market == 'sse' else szse
        if d in store:
            return market, d, None
        for attempt in range(3):
            try:
                df = ak.stock_margin_detail_sse(date=d) if market == 'sse' else ak.stock_margin_detail_szse(date=d)
                if df is None or not len(df):
                    return market, d, {}
                return market, d, df.to_dict('list')
            except Exception:
                time.sleep(1 + attempt)
        return market, d, None

    tasks = [(d, m) for m in ('sse', 'szse') for d in dates
             if not (sse if m == 'sse' else szse).get(d)]
    print('[margin] todo', len(tasks), flush=True)
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futures = [ex.submit(one, d, m) for d, m in tasks]
        for fut in concurrent.futures.as_completed(futures):
            try:
                market, d, val = fut.result()
            except Exception:
                continue
            if val:  # 空结果（数据尚未公布）不落盘，留待下次重抓
                (sse if market == 'sse' else szse)[d] = val
                done += 1
            if done % 25 == 0 and done:
                save('margin_sse.json', sse)
                save('margin_szse.json', szse)
                print('[margin] progress', done, '/', len(tasks), flush=True)
    save('margin_sse.json', sse)
    save('margin_szse.json', szse)


def stage_constituents():
    """指数成分股。调样不频繁（季度/半年度），缓存超过 7 天才刷新。"""
    out = load('constituents.json') or {}
    meta = load('constituents_meta.json') or {}
    today = datetime.date.today().isoformat()
    for key, (code, _) in INDEX.items():
        last = meta.get(key, '')
        if key in out and last and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(last)).days < 7:
            continue
        for attempt in range(2):
            try:
                df = ak.index_stock_cons_csindex(symbol=code)
                out[key] = df['成分券代码'].astype(str).str.zfill(6).tolist()
            except Exception:
                # 创业板(399006)在中证接口无数据，回退到深证接口
                try:
                    d2 = ak.index_stock_cons(symbol=code)
                    col = '品种代码' if '品种代码' in d2 else '成分券代码'
                    out[key] = d2[col].astype(str).str.zfill(6).tolist()
                except Exception as e:
                    print('[cons][FAIL]', key, str(e)[:80], flush=True)
                    continue
            meta[key] = today
            print('[cons]', key, len(out[key]), flush=True)
            break
    save('constituents.json', out)
    save('constituents_meta.json', meta)


if __name__ == '__main__':
    stages = sys.argv[1:] or ['quotes', 'shares', 'margin', 'cons']
    if 'quotes' in stages:
        stage_quotes()
    if 'cons' in stages:
        stage_constituents()
    if 'shares' in stages:
        stage_shares()
    if 'margin' in stages:
        stage_margin()
    print('[done]', stages, flush=True)
