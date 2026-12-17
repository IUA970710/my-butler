# -*- coding: utf-8 -*-
"""机票低价「机会评分」——把命中票按「时间 × 价格 × 突破」排优先级。

需求来源（2026-11-28 用户拍板）：
  * 「出发时间上越临近农历新年越高，价格上越低越好」
  * 「今天 11-28 搜到的符合预期的低价票是 800 块、12-14 出发，
     记录下来比价；有更晚出发而且票价更低的，得分更高、通知优先级也更好」
  * 通知梯次：高分强提醒，低分静默记录，杜绝一天弹 4 次。

设计边界（严格遵守硬约束）：
  * 本模块**不改变命中判定**（那是 pricing.py 的职责，A9/A13 不动）：
    只给已命中的票打分、排序、定通知级别。
  * 不发邮件（A5/A13）：这里只输出 level 与文案，由 check.py 写 APP 通知。
  * 纯函数 + 可解释：任何分数都能拆成三维，便于用户核对与调参。

三维打分（满分 100，2026-11-30 用户拍板 A52：价格 60 / 日期 20 / 突破 20）：
  1) 时间分 20：出发日距除夕（lunar_eve）越近越高，分段线性插值。
  2) 价格分 60：含税总价相对「预算上限」与「该日历史中位价」越低越高。
  3) 突破分 20：按**全局历史最低价**比较（2026-12-03 用户拍板，覆盖 A52-A 按日口径）——
     全局历史最低价 = 比价任务以来查到的**所有价格里的最低**（跨所有出发日）；
     只有当前票价低于它才算破纪录；跌幅越大分越高（跌 5% 满分，微小下跌至少 1 分）。
     2026-12-03 事故：按日口径下 12-19 ¥1530 相对自己历史小跌 5% 白拿满 20 分，
     反超真正又便宜又近的 01-10 ¥1200，机会榜失真。用户明确突破应是全局历史最低。
     旧实现（A27）用固定基准票比「更晚+更便宜」，人人满分退化为常数，已废弃。

等级映射（A9/A12 不漏报：命中票一律至少 normal 弹窗，分数只决定强度）：
  strong (>=75)：强提醒渠道（声音+震动，标题带分数）
  normal (>=0) ：常规横幅提醒
  quiet         ：仅用于「未命中但想记录」的场景，命中票永不使用
通知数量梯次：一次命中多张票时只弹最高分那张的强提醒，其余并入一条摘要。
"""
import datetime
import statistics

CST = datetime.timezone(datetime.timedelta(hours=8))

# A52 用户拍板：价格权重大于日期权重 → 20/60/20（旧 A27 是 40/40/20）。
WEIGHTS = {'time': 20, 'price': 60, 'breakthrough': 20}
# 距除夕天数 → 时间分的锚点（A40 线性插值，A52 整体缩放到 20 分）。
# 最后一项 90 天只是插值上限，超过则取 2 分。
TIME_TIERS = [
    (0, 20), (7, 20), (14, 17), (21, 14), (35, 9), (50, 5), (90, 2),
]
# 破纪录跌幅达到 5% 即给满突破分；不足 5% 按比例给，任何正跌幅至少 1 分。
RECORD_DROP_FULL = 0.05
# 抓价异常保护：低于 ¥100 的"机票"一律不计入最低价纪录（独立审查 B1：
# 纪录取 min，一次 ¥1/¥100 脏数据会把该日永久钉死，突破分恒 0 且无法自愈）。
MIN_RECORDED_FARE = 100

DEFAULTS = {
    # 除夕锚点；默认从 config.window.end 取，这里仅作无配置时的兜底
    'lunar_eve': '2027-02-05',
    'strong_min': 75,
    'normal_min': 50,
}


def params(cfg):
    p = dict(DEFAULTS)
    p.update(cfg.get('opportunity_score') or {})
    return p


def eve_of(cfg):
    """除夕锚点：优先配置里的 lunar_eve，其次出行窗口终点。"""
    p = params(cfg)
    if p.get('lunar_eve'):
        return datetime.date.fromisoformat(str(p['lunar_eve']))
    return datetime.date.fromisoformat(cfg['window']['end'])


def time_score(cfg, date):
    """出发日距除夕越近越高（0-20），A40 线性插值 + A52 权重缩放。

    2026-11-29 用户实测「日期有差别却全同分」→ 锚点间线性插值保留微小差异。
    2026-11-30 用户拍板价格主导，日期满分从 40 降到 20，仍保持连续可区分。
    """
    d = datetime.date.fromisoformat(date) if isinstance(date, str) else date
    days = (eve_of(cfg) - d).days
    if days <= 0:
        return WEIGHTS['time'], days
    for i in range(1, len(TIME_TIERS)):
        hi, hi_score = TIME_TIERS[i]
        if days <= hi:
            lo, lo_score = TIME_TIERS[i - 1]
            ratio = (days - lo) / float(hi - lo)
            return round(lo_score + ratio * (hi_score - lo_score), 1), days
    return TIME_TIERS[-1][1], days


def fare_cap(cfg):
    """票价上限 = 预算含税上限 - 基建燃油（与 pricing.budget 同口径）。"""
    b = cfg.get('budget') or {}
    fee = (cfg.get('fees') or {}).get('direct', 190)
    try:
        total = int(b.get('total_max') or 0)
    except (TypeError, ValueError):
        total = 0
    return max(0, total - int(fee)), int(fee)


def history_high(st, date):
    """该出发日在历史快照里的中位票价（A40：抗离群，函数名保留兼容）。

    2026-11-27 17:13 那次异常快照把几乎全部日期写成 3360。旧实现取 max，
    导致所有日期的 high 都被这个单点异常顶到 3360 → hist_ratio 全部饱和到 1
    → 价格分恒 20。改用中位数：单点异常不影响，真实价差得以保留。
    """
    vals = []
    for snap in (st.get('snapshots') or []):
        v = (snap.get('best') or {}).get(date)
        if v is None:
            continue
        try:
            vals.append(float(v))
        except (TypeError, ValueError):
            continue
    if not vals:
        return 0
    return int(round(statistics.median(vals)))


def price_score(cfg, st, date, fare):
    """价格分（0-60），A40 精细化 + A52 权重放大：预算 50% + 该日历史中位价 50%。

    两个关键修复：
    * 维度 A 不再对超预算票一律给 0 —— 改线性递减（离预算越近分越高），
      因为机会榜展示的全部是超预算票，全给 0 等于抹掉整维区分度。
      注意：这只影响展示用的机会分，不改 pricing.judge 的命中判定（A9/A13）。
    * 维度 B 的历史参考价由 max 改中位数（见 history_high），去掉 3360 异常饱和。
    """
    cap, _ = fare_cap(cfg)
    fare = int(round(fare))
    # 维度 A：离预算票价上限的距离。预算内按原逻辑（省一半即满分）；
    # 超预算按 (cap-fare)/(cap) 线性给一个 0..1 的小分值，越接近预算分越高。
    budget_ratio = 0.0
    if cap > 0:
        if fare <= cap:
            budget_ratio = max(0.0, min(1.0, (cap - fare) / max(1.0, cap * 0.5)))
        else:
            budget_ratio = max(0.0, min(1.0, (2 * cap - fare) / max(1.0, cap)))
    # 维度 B：相对该日历史中位价降了多少（线性，去掉 50% 饱和）
    high = history_high(st, date)
    hist_ratio = 0.0
    if high > 0 and fare < high:
        hist_ratio = max(0.0, min(1.0, (high - fare) / max(1.0, high)))
    return round(WEIGHTS['price'] * (0.5 * budget_ratio + 0.5 * hist_ratio), 1), high


def reference_of(cfg, st):
    """基准票：用户显式记录的优先，其次历史快照里最早命中的一条。

    st['opportunity_reference'] 形如 {'date': '2026-12-14', 'fare': 800}。
    """
    ref = st.get('opportunity_reference')
    if isinstance(ref, dict) and ref.get('date') and ref.get('fare'):
        try:
            return str(ref['date']), int(ref['fare'])
        except (TypeError, ValueError):
            pass
    for snap in sorted(st.get('snapshots') or [], key=lambda s: str(s.get('ts') or '')):
        for date, fare in sorted((snap.get('best') or {}).items()):
            try:
                if float(fare) > 0:
                    return date, int(round(float(fare)))
            except (TypeError, ValueError):
                continue
    return None, None


def low_records(st):
    """按出发日的动态历史最低价纪录（A52-A）：{date: 最低票价}。

    两个数据源（state['fare_lows'] 与 state['snapshots']）取**更低值**，
    防止任一源丢记录后被高值覆盖而虚报"破纪录"。只接受 >= MIN_RECORDED_FARE
    的票价，忽略抓价异常产生的 0/负数/离谱低值（独立审查 B1）。
    """
    out = {}
    for snap in st.get('snapshots') or []:
        for date, fare in (snap.get('best') or {}).items():
            try:
                v = int(round(float(fare)))
            except (TypeError, ValueError):
                continue
            if v < MIN_RECORDED_FARE:
                continue
            if date not in out or v < out[date]:
                out[date] = v
    lows = st.get('fare_lows') or {}
    for date, rec in lows.items():
        try:
            v = int(round(float(rec.get('low') if isinstance(rec, dict) else rec)))
        except (TypeError, ValueError, AttributeError):
            continue
        if v >= MIN_RECORDED_FARE and (date not in out or v < out[date]):
            out[date] = v
    return out


def update_low_records(cfg, st, rows):
    """每轮比价后把各出发日的最低价写回 state（A52-A「记录每次比价的最低价」）。

    调用点必须在 scoring.annotate / rank 之后、save(STATE_PATH) 之前——
    这样本轮票价只与**此前**纪录比较，破纪录才加分；本轮价格随后成为新纪录。
    """
    lows = low_records(st)
    ts = datetime.datetime.now(CST).isoformat(timespec='seconds')
    # 独立审查 B2：必须保留本轮没有报价的日期纪录，否则一旦某日跌出 rows[:40]
    # 且快照被裁剪，旧纪录丢失会让下次同价被误判成"破纪录"拿满分。
    out = {d: dict(v) if isinstance(v, dict) else {'low': v, 'at': ts}
           for d, v in (st.get('fare_lows') or {}).items()}
    for r in rows or []:
        date = r.get('date')
        try:
            fare = int(round(float(r.get('fare'))))
        except (TypeError, ValueError):
            continue
        if not date or fare < MIN_RECORDED_FARE:
            continue
        prev = lows.get(date)
        if prev is None or fare < prev:
            lows[date] = fare
        out[date] = {'low': lows[date], 'at': ts}
    st['fare_lows'] = out
    return out


def global_lowest_fare(st):
    """全局历史最低票价 = 比价任务以来查到的所有价格里的最低（跨所有出发日）。

    2026-12-03 用户拍板覆盖 A52-A「按出发日各记各的」：用户原话「这个历史最低价
    不是单指某一日而是比价任务以来查到的所有价格的最低价，低于这个价格才算突破」。
    数据源与 low_records 相同（snapshots + fare_lows）取最低值，取其中全局最小。
    """
    lows = low_records(st)
    return min(lows.values()) if lows else None


def breakthrough_score(cfg, st, date, fare):
    """突破分（0-20）：当前票价**打破全局历史最低价**才加分。

    2026-12-03 用户拍板（覆盖 A52-A 按日口径）：全局历史最低价 = 比价任务以来
    查到的所有价格的最低价（跨所有出发日），只有低于它才算破纪录。
    例如全局最低 ¥550（12-06），某日查到 ¥540 → 破纪录加分；任何日期查到
    ¥550 或更贵 → 不加分。跌幅越大分越高：跌 5% 满分，任意正跌幅至少 1 分。
    date 参数仅为兼容调用签名保留，判分不再依赖出发日。
    """
    try:
        fare = int(round(float(fare)))
    except (TypeError, ValueError):
        return 0, None
    prev = global_lowest_fare(st)
    if not prev or fare >= prev:
        return 0, None
    drop = prev - fare
    ratio = drop / float(prev)
    pts = max(1, int(round(WEIGHTS['breakthrough'] * min(1.0, ratio / RECORD_DROP_FULL))))
    return pts, '破纪录 ¥%d→¥%d（低 ¥%d）' % (prev, fare, drop)


def score(cfg, st, date, fare):
    """给单张命中票打分。返回 dict（含三维明细与等级）。"""
    ts, days = time_score(cfg, date)
    ps, high = price_score(cfg, st, date, fare)
    bs, note = breakthrough_score(cfg, st, date, fare)
    total = round(ts + ps + bs, 1)
    p = params(cfg)
    # A9/A12：命中即提醒，低分也绝不静默（quiet 仅供未命中的记录场景）。
    if total >= p['strong_min']:
        level = 'strong'
    else:
        level = 'normal'
    return {
        'date': date, 'fare': int(round(fare)), 'score': total,
        'time_score': ts, 'days_to_eve': days,
        'price_score': ps, 'history_high': high,
        'breakthrough_score': bs, 'breakthrough_note': note,
        'level': level,
    }


def annotate(cfg, st, rows, key='fare'):
    """只给每行附加 opportunity 字段，保持输入顺序不变。

    报告页卡片列表必须用这个 —— 卡片按价格升序展示，机会分只作展示，
    不许重排卡片顺序（2026-11-28 用户反馈：低价票要排在最前方便查看）。
    """
    return [dict(r, opportunity=score(cfg, st, r['date'], r[key])) for r in rows]


def rank(cfg, st, rows, key='fare'):
    """打分并按机会分降序（同分按出发日晚优先）——只用于挑最高分那张提醒。"""
    out = annotate(cfg, st, rows, key=key)
    out.sort(key=lambda x: (-x['opportunity']['score'], -_date_ord(x['date'])))
    return out


def _date_ord(date):
    """日期转序号，便于同分时出发晚的排前面。"""
    return datetime.date.fromisoformat(date).toordinal() if isinstance(date, str) else date.toordinal()


def describe(row):
    """给通知/报告用的一行中文说明。"""
    o = row['opportunity'] if 'opportunity' in row else row
    bits = ['机会分 %d' % round(o['score']),
            '距除夕 %d 天' % o['days_to_eve']]
    if o.get('breakthrough_note'):
        note = o['breakthrough_note']
        # A111：破纪录按票面价判定（与 fare_lows 历史同口径），而通知标题/首选
        # 显示含税价（票面+燃油）。同一句里 ¥570 破纪录 + ¥760 含税看起来像数据错乱。
        # 显式标注"票面价"，让两种口径各自清楚，不再误导。
        if '破纪录' in note and '票面' not in note:
            note = note.replace('破纪录 ¥', '破纪录（票面）¥', 1)
        bits.append(note)
    return ' · '.join(bits)


if __name__ == '__main__':
    import json
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = json.load(open(os.path.join(here, 'config.json'), encoding='utf-8'))
    st = json.load(open(os.path.join(here, 'state.json'), encoding='utf-8'))
    for d, f in [('2026-12-14', 610), ('2026-12-10', 780), ('2027-01-20', 700)]:
        print(d, f, json.dumps(score(cfg, st, d, f), ensure_ascii=False))
