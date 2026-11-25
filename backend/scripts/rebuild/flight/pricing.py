# -*- coding: utf-8 -*-
"""动态定价层：把"死守一个数"改成"跟着行情和时间走"。

背景：固定阶梯（比如远期只认 590）在现实里可能永远等不到，结果是
一路静默到起飞、反而买不到票。用户的最终目的是**坐上回家的飞机**，
所以触发线必须会动。

规则（三层，全部可解释）：

1) 底线 anchor —— 这条航线"近期客观能到多低"
   取最近 21 天所有快照里出现过的最低价。这是市场给出的答案，不是猜的。
   （只看近期：半年前的低价对眼下没参考意义。）

2) 学习系数 ratio —— "还要不要继续等"
   从 0.85 起步，每过一周 +0.05（上限 1.15）。
   含义：刚开盯时严格要求（市场底部再打 15% 才出手），
   等了一周还没等到，说明那个价不现实，逐步接受真实底部。
   —— 这就是"根据连续查询的数据动态调节"，不是拍脑袋。

3) 时间加速 —— "越晚越不能挑"
   距出发 ≤21 天再 +0.10，≤10 天再 +0.10。因为临近出发票价只会往上，
   客观规律如此。

触发线 line = clamp(max(阶梯关注线, anchor × ratio), 上限 = min(阶梯线 × cap_ratio, 预算票价上限))
  - 与阶梯线取 max：行情明显高于你的心理价时，别死等一个买不到的价；
  - 但有 cap_ratio（默认 1.35）封顶：数据异常时也不会喊出天价；
  - 再被预算票价上限（budget.total_max - fees.direct）夹住：动态层永远不可能喊出超预算的价。

判定（顺序很重要，预算是第一道闸）：
  0) 预算闸：票价 + 基建燃油 > budget.total_max → none，直接不看
     —— 这是用户的硬底线，"最后机会"也不能突破；宁可买不到，也不推超预算的票。
  buy   = 价格 ≤ line × buy_discount（默认九折）—— 明显低于当前目标线，建议立刻下手
  watch = 价格 ≤ line —— 到了这个阶段值得考虑的价位
  最后机会：距出发 ≤ last_chance_days 且 该日有报价 → 至少 watch
           （这是"回不去"的保底，但同样受预算闸约束）

ladder 里的 ideal 只作为邮件里的"梦想价"展示，不参与判定；
真正决定发不发信的是 line（跟随行情和时间浮动），以及预算闸。

所有参数在 config.json → dynamic / budget / fees 里，可随时调，改完下次运行即生效。
"""
import datetime

DEFAULTS = {
    'enabled': True,
    'start_ratio': 0.85,
    'week_step': 0.05,
    'max_ratio': 1.15,
    'cap_ratio': 1.35,
    'buy_discount': 0.90,
    'last_chance_days': 7,
    'near_boost': {'21': 0.10, '10': 0.10},   # 距出发 ≤N 天 → 系数再加多少
}


def params(cfg):
    p = dict(DEFAULTS)
    p.update(cfg.get('dynamic') or {})
    return p


def budget(cfg):
    """预算换算：只认「票价 + 一次基建燃油」的含税总价。

    fare_cap 是**票面价**能开到的最高值（total_max - fee），
    阶梯线和动态线都必须被它夹住，否则动态层迟早喊出超预算的价。
    """
    b = cfg.get('budget') or {}
    try:
        total_max = int(b.get('total_max') or 0)
    except (TypeError, ValueError):
        total_max = 0
    fees = cfg.get('fees') or {}
    try:
        fee = int(fees.get('direct') or 190)
    except (TypeError, ValueError):
        fee = 190
    return {'total_max': total_max, 'fee': fee,
            'fare_cap': max(0, total_max - fee) if total_max > 0 else 0}


def ladder_step(cfg, days):
    """按距出行天数取基准阶梯档。"""
    for s in sorted(cfg['ladder'], key=lambda x: x['days_max']):
        if days <= s['days_max']:
            return s
    return cfg['ladder'][-1]


def anchor_of(st, today_min=None, days=21):
    """近期行情底部：最近 days 天快照里出现过的最低价（含本轮），取整。

    只取近期而不是"历史全量"，是因为半年前的低价对眼下没有参考意义；
    而且 anchor 只用于把线**抬高**（max 阶梯线），过低只会让动态层自动退场。
    """
    cut = (datetime.datetime.now() - datetime.timedelta(days=days)).isoformat(timespec='seconds')
    recent, allp = [], []
    for snap in (st.get('snapshots') or []):
        vals = []
        for v in (snap.get('best') or {}).values():
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if v > 0:
                vals.append(v)
                allp.append(v)
        if vals and str(snap.get('ts') or '') >= cut:
            recent.extend(vals)
    if today_min:
        recent.append(float(today_min))
    pool = recent or allp
    return int(round(min(pool))) if pool else 0


def week_index(st, today=None):
    """开盯以来第几周（0 = 第一周）。"""
    today = today or datetime.date.today()
    started = st.get('learn', {}).get('started') or today.isoformat()
    try:
        d0 = datetime.date.fromisoformat(started)
    except ValueError:
        d0 = today
    return max(0, (today - d0).days // 7)


def _snap_prices(snap):
    out = []
    for v in (snap.get('best') or {}).values():
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v > 0:
            out.append(v)
    return out


def trend_of(st, days=7):
    """行情方向：最近 days 天的最低价 vs 更早两段的最低价。

    涨 → 说明在进涨价通道，早点放宽，别等没了；跌 → 可以再等等。
    返回 (系数增量, 描述)。
    """
    now = datetime.datetime.now()
    cut1 = (now - datetime.timedelta(days=days)).isoformat(timespec='seconds')
    cut2 = (now - datetime.timedelta(days=days * 3)).isoformat(timespec='seconds')
    rec, prev = [], []
    for snap in (st.get('snapshots') or []):
        ts = str(snap.get('ts') or '')
        vals = _snap_prices(snap)
        if not vals:
            continue
        if ts >= cut1:
            rec.extend(vals)
        elif ts >= cut2:
            prev.extend(vals)
    if not rec or not prev:
        return 0.0, '样本不足'
    r, p = min(rec), min(prev)
    if r >= p * 1.05:
        return 0.05, '上行 %+.0f%%' % ((r / p - 1) * 100)
    if r <= p * 0.95:
        return -0.05, '下行 %+.0f%%' % ((r / p - 1) * 100)
    return 0.0, '平稳'


def ratio_of(cfg, weeks, days, trend=0.0):
    p = params(cfg)
    r = p['start_ratio'] + p['week_step'] * weeks + float(trend)
    r = max(p['start_ratio'] - 0.05, min(r, p['max_ratio']))
    for edge, boost in sorted(p['near_boost'].items(), key=lambda kv: int(kv[0])):
        if days <= int(edge):
            r += float(boost)
    return round(r, 3)


def lines(cfg, st, days, anchor, weeks=None):
    """算出某档次的三条线。返回 dict。

    票面价口径（不含 190 燃油基建）；含税总价 = 票面 + fee，由 judge 判。
    """
    p = params(cfg)
    b = budget(cfg)
    step = ladder_step(cfg, days)
    base_ideal, base_watch = int(step['ideal']), int(step['watch'])
    # 阶梯值本身也不许越过预算顶（改配置写嗨了也不会喊出买不起的价）
    if b['fare_cap'] > 0:
        base_ideal = min(base_ideal, b['fare_cap'])
        base_watch = min(base_watch, b['fare_cap'])
    if not p['enabled'] or anchor <= 0:
        return {'step': step, 'ideal': base_ideal, 'watch': base_watch, 'buy': base_ideal,
                'dyn': 0, 'ratio': 0, 'capped': False, 'dynamic': False,
                'fare_cap': b['fare_cap'], 'fee': b['fee']}
    weeks = week_index(st) if weeks is None else weeks
    trend, tdesc = trend_of(st)
    ratio = ratio_of(cfg, weeks, days, trend)
    dyn = int(round(anchor * ratio))
    cap = int(round(base_watch * p['cap_ratio']))
    if b['fare_cap'] > 0:
        cap = min(cap, b['fare_cap'])
    # 市场底部本身就超预算时，动态层的"放宽"没有意义（放也放不出买得起的价），
    # 此时退回阶梯线——否则动态线会一直顶在预算顶，等于任何预算内票都收，阶梯就失效了。
    affordable = (b['fare_cap'] <= 0) or (dyn <= b['fare_cap'])
    dyn_eff = dyn if affordable else 0
    line = min(max(base_watch, dyn_eff), cap)
    if b['fare_cap'] > 0:
        line = min(line, b['fare_cap'])
    buy = int(round(line * p['buy_discount']))
    return {'step': step, 'ideal': base_ideal, 'watch': base_watch, 'buy': buy,
            'dyn': dyn, 'ratio': ratio, 'capped': line == cap and dyn_eff > cap,
            'line': line, 'dynamic': True, 'trend': tdesc,
            'fare_cap': b['fare_cap'], 'fee': b['fee'],
            'budget_capped': not affordable}


def judge(cfg, st, date, fare, anchor, weeks=None):
    """返回 (level, info)。level ∈ buy / watch / none。

    fare 是**票面价**（不含燃油基建）。先过预算闸，再谈档位——
    超预算一律 none，且不支持"最后机会"翻盘。
    """
    days = (datetime.date.fromisoformat(date) - datetime.date.today()).days
    info = lines(cfg, st, days, anchor, weeks)
    line = info.get('line', info['watch'])
    b = budget(cfg)
    total = int(round(fare)) + b['fee']
    info.update({'days': days, 'fare': fare, 'price': fare, 'total': total,
                 'line': line, 'total_max': b['total_max']})
    if b['total_max'] > 0 and total > b['total_max']:
        info['over_budget'] = True
        return 'none', info
    p = params(cfg)
    if fare <= info['buy']:
        return 'buy', info
    if fare <= line:
        return 'watch', info
    if days <= int(p['last_chance_days']):
        info['last_chance'] = True
        return 'watch', info
    return 'none', info


def describe(cfg, st, anchor):
    """给日志/--explain 用的一行摘要。"""
    p = params(cfg)
    b = budget(cfg)
    weeks = week_index(st)
    btxt = ('预算含税 ≤¥%d（票价 ≤¥%d）' % (b['total_max'], b['fare_cap'])
            if b['total_max'] > 0 else '未设预算上限')
    if not p['enabled']:
        return '%s；动态调节已关闭，按固定阶梯判定' % btxt
    if anchor <= 0:
        return '%s；暂无行情样本（还没取到过价格），按固定阶梯判定' % btxt
    boost, tdesc = trend_of(st)
    return ('%s；市场底部 ¥%d；已盯 %d 周，系数 %.2f（上限 %.2f），行情%s'
            % (btxt, anchor, weeks, p['start_ratio'] + p['week_step'] * weeks,
               p['max_ratio'], tdesc))
