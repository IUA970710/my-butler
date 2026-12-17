# -*- coding: utf-8 -*-
"""ETF 报告页头「数据截至」标注：各指标按真实末日期分别标注，绝不夸大。

背景（A220 · 2026-12-12）：原 make_html.py 用
    market_latest = max((v['fusion'] or v['fin']) ...)
标「行情/份额截至 X」。当某组某指标滞后（如 chinext 融资余额停 12-10，
其余到 12-11），max 取 12-11 掩盖滞后，用户误以为全部数据都到 11 号。

行业成熟做法（同花顺 F10 底部「数据更新时间」、暗盘资金页「数据截至 X 月 X 日」）：
每个指标按其真实截止日分别标注，滞后如实显示，不合并取 max。

铁律：
1. 每个指标的标注日期 = 所有组该指标真实末日期的最小值（min）——
   保证标注 <= 每组真实末日期，绝不夸大任何一组的时效性。
2. fusion / flow / fin 分别标注，禁止用 A 指标的日期冒充 B 指标。
3. 缺口组（无数据）返回 ''，由调用方显示 '-'，不伪造日期。
"""


def _min_date(all_latest, field):
    """返回所有组中该 field 真实末日期的最小值；无数据返回 ''。"""
    dates = [v.get(field) for v in all_latest.values() if v.get(field)]
    return min(dates) if dates else ''


def badge_dates(all_latest):
    """页头三组「数据截至」标注，各指标独立取最保守（最小）真实日期。

    all_latest: {key: {'flow': date, 'fusion': date, 'fin': date}}
    返回: {'market': ..., 'flow': ..., 'margin': ...}
    """
    return {
        'market': _min_date(all_latest, 'fusion'),
        'flow': _min_date(all_latest, 'flow'),
        'margin': _min_date(all_latest, 'fin'),
    }


def assert_honest(labels, all_latest):
    """守卫用：断言每个标注日期 <= 所有组该指标的真实末日期。

    违反即说明标注夸大了时效性（掩盖滞后）。
    """
    field_of = {'market': 'fusion', 'flow': 'flow', 'margin': 'fin'}
    for label_key, field in field_of.items():
        shown = labels.get(label_key) or ''
        if not shown:
            continue
        for group, vals in all_latest.items():
            real = vals.get(field) or ''
            if real and shown > real:
                raise AssertionError(
                    '%s 标注 %s 夸大：%s 组 %s 真实末日仅 %s'
                    % (label_key, shown, group, field, real))
