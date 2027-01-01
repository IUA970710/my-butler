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

# A219（2026-12-12）：sohu 指数源 503/滞后时的腾讯兜底。
# sohu 行格式（降序）：[日期, 开, 收, 涨跌, 涨跌幅, 低, 高, 成交量, 成交额(万元), '-']
# build_dashboard.index_quotes() 只读 r[2] 收盘点位、r[8] 成交额(万元)。
# 腾讯 fqkline 只有 6 字段（日期/开/收/高/低/成交量），无历史成交额：
#   - 收盘点位取腾讯 r[2]（真值），这正是 fusion/index_fin 图所需；
#   - 成交额：仅当腾讯 qt 快照的日期 == 该行日期且 qt[37] 有值时写真值，
#     其余缺口日写 0（index_quotes 算出 turnover_yi=0 → flow_to_idx=None），
#     绝不拿点位或成交量假装成交额，避免造假数据污染 flow_to_idx。
# 合并策略：sohu 已缓存的历史行一律保留，腾讯只补 sohu 缺失的日期，
# 防止 sohu 恢复后回补历史时被腾讯 6 字段覆盖掉成交额真值。
_TX_INDEX_URL = ('https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
                 '?param=%s,day,%s,%s,200,qfq')


def _tx_index_rows(sym):
    """腾讯指数日线 → sohu 同款行（降序）。失败抛异常由调用方吞掉。
    只抓最近 90 天：兜底仅需补 sohu 缺口（通常 1-10 个交易日），
    历史行由 sohu 缓存保留，不必也不应全量重抓覆盖。"""
    end_d = datetime.date.today()
    start_d = end_d - datetime.timedelta(days=90)
    url = _TX_INDEX_URL % (sym, start_d.isoformat(), end_d.isoformat())
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    node = (data.get('data') or {}).get(sym) or {}
    rows = node.get('qfqday') or node.get('day') or []
    # qt 快照：qt[30]=时间戳(YYYYMMDDHHMMSS)、qt[37]=当日成交额(万元)
    qt = (node.get('qt') or {}).get(sym) or []
    snap_date, snap_amount = '', ''
    if len(qt) > 37:
        stamp = str(qt[30] or '')
        if len(stamp) >= 8:
            snap_date = '%s-%s-%s' % (stamp[:4], stamp[4:6], stamp[6:8])
        snap_amount = str(qt[37] or '')
    out = []
    for raw in rows:
        d = str(raw[0])
        # 只有快照日且成交额字段非空才写真值；其余缺口日 0（下游转 None）。
        amount = snap_amount if (d == snap_date and snap_amount) else '0'
        out.append([d, raw[1], raw[2], '-', '-', raw[4], raw[3], raw[5], amount, '-'])
    out.sort(key=lambda x: x[0], reverse=True)   # sohu 为降序
    return out


def _merge_index_rows(sohu_rows, tx_rows):
    """保留 sohu 全部历史行；腾讯只补缺失日期。按日期降序返回。"""
    by_date = {str(r[0]): r for r in (sohu_rows or []) if r}
    added = 0
    for r in (tx_rows or []):
        d = str(r[0])
        if d not in by_date:
            by_date[d] = r
            added += 1
    return [by_date[d] for d in sorted(by_date, reverse=True)], added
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
            except Exception as exc:
                print('[quotes][raw-fallback fail]', code, s0, e0, str(exc)[:60], flush=True)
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

    def _one_etf(code):
        name = 'tx_%s.json' % code
        try:
            old = load(name)
            prefix = 'sh' if code.startswith('5') else 'sz'
            # 159952 等无分红 ETF 只有 raw 无 qfq，判断起点须用合并后的序列
            rows = (old or {}).get('qfq') or (old or {}).get('raw') or []
            need_history = not (rows and rows[0][0][:4] <= START[:4])
            if not need_history and rows[-1][0] >= today:
                print('[quotes]', code, 'cached', rows[-1][0], flush=True)
                return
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

    def _one_index(key):
        code = INDEX[key][0]
        sym = INDEX[key][1]
        name = 'sohu_%s.json' % key
        cached = load(name) or []
        if cached:
            # sohu 为降序，首行即最新日期
            newest = str(cached[0][0])
            if newest >= today:
                print('[quotes]', key, 'sohu cached', newest, flush=True)
                return
        url = ('https://q.stock.sohu.com/hisHq?code=zs_%s&start=%s&end=%s'
               '&stat=1&order=D&period=d&callback=cb&rt=jsonp' % (code, START, END))
        rows = []
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                txt = r.read().decode('utf-8', 'ignore')
            data = json.loads(txt[txt.index('(') + 1:txt.rindex(')')])
            rows = data[0]['hq'] if data and data[0].get('hq') else []
            save(name, rows)
            print('[quotes]', key, 'sohu rows', len(rows), flush=True)
        except Exception as e:
            print('[quotes][FAIL] sohu', key, e, flush=True)

        # A219：sohu 失败（rows 空）或虽成功但仍落后 today 时，用腾讯补缺口。
        # 不覆盖 sohu 已拿到的行；腾讯只补缺失交易日，成交额缺日写 0 不造假。
        sohu_newest = str(rows[0][0]) if rows else ''
        if (not rows) or sohu_newest < today:
            try:
                tx_rows = _tx_index_rows(sym)
                # base = sohu 本次结果 ∪ 旧缓存，sohu 优先（刚拿到的最新真值），
                # 确保任何情况下都不丢历史行。
                base, _ = _merge_index_rows(rows, cached)
                merged, added = _merge_index_rows(base, tx_rows)
                if added or merged != cached:
                    save(name, merged)
                print('[quotes]', key, 'tencent fallback added', added,
                      'newest', (merged[0][0] if merged else '-'), flush=True)
            except Exception as e:
                print('[quotes][FAIL] tencent', key, e, flush=True)

    # A102b：云端境外 runner 串行 8 只 ETF + 3 指数，单只 501 重试 18s 累加到
    # 300s 超时 → 残缺数据进重建触发 IndexError。按份额/两融同款有界并发改并行，
    # 每只 ETF 写自己的缓存文件，互不共享可变状态；重试/合并/跳过语义全部保留。
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(_one_etf, ALL_CODES))
        list(ex.map(_one_index, sorted(INDEX)))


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
    # A195/F14 根治（2026-12-11）：境外 runner 上上交所接口瞬时抖动/限流会让整批
    # 并发请求全返空 → 沪市份额停在旧日期 → 行情新、净申赎旧的残缺报告静默上云。
    # 对第一轮仍缺的交易日串行重试两轮（带间隔避开瞬时限流），绝大多数抖动在此自愈。
    missing = [d for d in todo if not sse.get(d)]
    for rnd in (1, 2):
        if not missing:
            break
        recovered = 0
        print('[shares] sse retry round %d, missing %d' % (rnd, len(missing)), flush=True)
        still = []
        for d in missing:
            _, val = one(d)
            if val:
                sse[d] = val
                recovered += 1
            else:
                still.append(d)
            time.sleep(0.4)  # 串行节流，规避上交所对密集请求的瞬时限流
        missing = still
        if recovered:
            save('shares_sse.json', sse)
            print('[shares] sse retry round %d recovered %d' % (rnd, recovered), flush=True)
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
    # A378（2027-01-01 跨半年边界）：1 月 1 日切到新半年后，上一半年段仍含最近交易日
    # （12-30/12-31），若把它当历史跳过，而新半年段当天休市为空，深份额就会停在 12-01。
    # 当前半年与上一半年都按 recent_start 增量刷新，历史更早半年仍跳过。
    prev_half = '%d%02d01' % (int(END[:4]) - (1 if int(END[4:6]) <= 6 else 0),
                              7 if int(END[4:6]) <= 6 else 1)
    refresh_halves = {cur_half, prev_half}
    recent_start = (datetime.date.today() - datetime.timedelta(days=15)).strftime('%Y%m%d')
    for s, e in segments:
        key = s + '_' + e
        # 历史半年段跳过；当前/上一半年需刷新（份额每日变化，跨年边界不能漏上一半年末）
        if key in szse and key.split('_')[0] not in refresh_halves:
            continue
        # 当前段已有缓存时只补最近 15 天：整段是全市场半年级数据（约 6.5 万行 / 70 秒），
        # 每天重拉完全没必要，增量 15 天仅约 5 秒。
        # 当前/上一半年一律只补最近 15 天，避免半年整段（184 天）被深交所拒为空表；
        # 合并旧值保留历史，绝不用空段替换已有缓存。
        qs = max(s, recent_start) if (key in szse or key.split('_')[0] in refresh_halves) else s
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
                    if attempt < 2:
                        time.sleep(2)
                        continue  # 深交所接口偶发瞬时空表（非无交易日），有界重试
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

    def _one_cons(key):
        code = INDEX[key][0]
        for attempt in range(2):
            try:
                df = ak.index_stock_cons_csindex(symbol=code)
                return key, df['成分券代码'].astype(str).str.zfill(6).tolist()
            except Exception:
                # 创业板(399006)在中证接口无数据，回退到深证接口
                try:
                    d2 = ak.index_stock_cons(symbol=code)
                    col = '品种代码' if '品种代码' in d2 else '成分券代码'
                    return key, d2[col].astype(str).str.zfill(6).tolist()
                except Exception as e:
                    print('[cons][FAIL]', key, str(e)[:80], flush=True)
                    return key, None

    todo = []
    for key in INDEX:
        last = meta.get(key, '')
        if key in out and last and (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(last)).days < 7:
            continue
        todo.append(key)
    # A102b：成分股三接口同样改有界并发；返回值在主线程合并，避免 dict 并发写。
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        for key, rows in ex.map(_one_cons, todo):
            if rows:
                out[key] = rows
                meta[key] = today
                print('[cons]', key, len(rows), flush=True)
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
