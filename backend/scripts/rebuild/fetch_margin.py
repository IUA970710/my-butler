# -*- coding: utf-8 -*-
"""融资融券明细抓取：分批并发、每批落盘，可断点续跑。"""
import os, json, time, sys, concurrent.futures
import akshare as ak

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(ROOT, 'cache')
DATES = [r[0] for r in json.load(open(os.path.join(CACHE, 'tx_510300.json'), encoding='utf-8'))['qfq']]
# 融资起点 2020-01-01（两融 2010 起有数据，为控请求量只取 2020 以后）
DATES = [d for d in DATES if d >= '2020-01-01']
# 2026-11-28 修复：原 DATES[:-1] 无条件裁掉最后一个交易日，导致融资余额图永远停在
# T-2（11-27 数据缺失：上交所当日两融 2000 行其实已公布，只是被裁掉没抓）。
# 改为不裁剪：当天两融尚未公布时 fetch_one 返回 {} 不入 store，run() 的 todo 会
# 在下次增量运行时自动重试该日，既不错漏也不重复抓已有日期。


def path(market):
    return os.path.join(CACHE, 'margin_%s.json' % market)


def load(market):
    p = path(market)
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    return {}


def save(market, data):
    """内容未变则不写盘，避免无谓刷新 mtime（影响每日更新的变化检测）。"""
    p = path(market)
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    try:
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                if f.read() == text:
                    return
    except Exception:
        pass
    with open(p, 'w', encoding='utf-8') as f:
        f.write(text)


def fetch_one(d, market):
    """只保留后续计算需要的代码与融资余额两列，大幅减小缓存体积。"""
    for attempt in range(2):
        try:
            dd = d.replace('-', '')
            df = ak.stock_margin_detail_sse(date=dd) if market == 'sse' else ak.stock_margin_detail_szse(date=dd)
            if df is None or not len(df):
                return {}
            code_col = '标的证券代码' if market == 'sse' else '证券代码'
            return {'code': df[code_col].astype(str).tolist(),
                    'bal': df['融资余额'].tolist()}
        except Exception:
            time.sleep(0.8)
    return None


def run(market, batch=40):
    store = load(market)
    # 空记录视为未抓到（融资余额 T+1 公布，当天可能尚无数据），下次继续重试
    todo = [d for d in DATES if not store.get(d)]
    print('[%s] cached %d, todo %d / %d' % (market, len([v for v in store.values() if v]), len(todo), len(DATES)), flush=True)
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(lambda d: fetch_one(d, market), chunk))
        for d, val in zip(chunk, results):
            if val:
                store[d] = val
        save(market, store)
        print('[%s] %d/%d saved' % (market, min(i + batch, len(todo)), len(todo)), flush=True)
    print('[%s] done, %d days' % (market, len([v for v in store.values() if v])), flush=True)


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else 'sse')
