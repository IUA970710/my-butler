# -*- coding: utf-8 -*-
"""为邮件渲染 PNG 图表（融合图 / 融资余额 / 净申赎）。

坐标与配色跟 HTML 看板一致：指数红、份额蓝、ETF融资绿，A股习惯红涨绿跌。
matplotlib 缺失时静默返回空字典，邮件仍可只发文字版。
"""
import os
import datetime

OUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/output'
CHART_DIR = os.path.join(OUT, 'mail_preview', 'charts')

RED, BLUE, GREEN, AMBER = '#d94747', '#2f6fb3', '#12906a', '#d99427'
GRID = '#e8edf4'
SUB = '#6f7d8f'

DPI = 115
FIG_W = 8.8


def _setup():
    """延迟导入并配置中文字体；失败返回 False。"""
    try:
        import matplotlib
        matplotlib.use('Agg')
        from matplotlib import rcParams
    except Exception:
        return False
    rcParams['font.sans-serif'] = ['Microsoft YaHei', 'SimHei', 'SimSun', 'DejaVu Sans']
    rcParams['axes.unicode_minus'] = False
    rcParams['figure.facecolor'] = 'white'
    rcParams['savefig.facecolor'] = 'white'
    rcParams['axes.edgecolor'] = '#d5dde8'
    rcParams['axes.labelcolor'] = SUB
    rcParams['xtick.color'] = SUB
    rcParams['ytick.color'] = SUB
    rcParams['font.size'] = 9
    return True


def _style(ax, left_label, right_label=None):
    ax.grid(True, color=GRID, linewidth=.8)
    ax.set_axisbelow(True)
    for s in ('top',):
        ax.spines[s].set_visible(False)
    ax.set_ylabel(left_label, fontsize=8.5)
    ax.tick_params(labelsize=8)
    if right_label:
        ax2 = ax.twinx()
        ax2.set_ylabel(right_label, fontsize=8.5)
        ax2.tick_params(labelsize=8)
        ax2.spines['top'].set_visible(False)
        ax2.spines['left'].set_visible(False)
        ax2.grid(False)
        return ax2
    return None


def _dates(rows):
    return [datetime.date.fromisoformat(r['date']) for r in rows]


def _cfmt(ax):
    import matplotlib.dates as mdates
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=5, maxticks=7))
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m'))


def _save(fig, name):
    os.makedirs(CHART_DIR, exist_ok=True)
    path = os.path.join(CHART_DIR, name)
    fig.savefig(path, dpi=DPI, bbox_inches='tight', pil_kwargs={'optimize': True})
    import matplotlib.pyplot as plt
    plt.close(fig)
    return path


def fusion_chart(key, d):
    """指数点位（左，红） × ETF 合计份额（右，蓝）。"""
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    rows = d.get('fusion') or []
    if not rows:
        return None
    xs = _dates(rows)
    idx = [r.get('index') for r in rows]
    sh = [r.get('shares') for r in rows]

    fig, ax = plt.subplots(figsize=(FIG_W, 3.2))
    ax2 = _style(ax, '指数点位', 'ETF合计份额（亿份）')
    ax.plot(xs, idx, color=RED, linewidth=1.15, label=d['index'])
    ax2.plot(xs, sh, color=BLUE, linewidth=1.15, label=d['name'] + '份额')
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: '{:,.0f}'.format(v)))
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, p: '{:,.0f}'.format(v)))
    ax.set_title('%s：%s点位 × ETF合计份额' % (d['name'], d['index']),
                 fontsize=10.5, color='#25303d', pad=8, loc='left')
    _cfmt(ax)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc='upper center', bbox_to_anchor=(.5, -.14),
              ncol=2, frameon=False, fontsize=8.5)
    return _save(fig, 'fusion_%s.png' % key)


def margin_chart(key, d):
    """成分股融资余额（左，蓝） × ETF 合计融资余额（右，绿）。"""
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    rows = d.get('fin') or []
    if not rows:
        return None
    xs = _dates(rows)
    a = [r.get('index_fin') for r in rows]
    b = [r.get('etf_fin') for r in rows]

    fig, ax = plt.subplots(figsize=(FIG_W, 3.2))
    ax2 = _style(ax, '成分股融资余额（亿元）', 'ETF合计融资余额（亿元）')
    ax.plot(xs, a, color=BLUE, linewidth=1.15, label='成分股融资余额')
    ax2.plot(xs, b, color=GREEN, linewidth=1.15, label='ETF合计融资余额')
    for axx in (ax, ax2):
        axx.yaxis.set_major_formatter(FuncFormatter(lambda v, p: '{:,.0f}'.format(v)))
    ax.set_title('%s：融资余额' % d['name'], fontsize=10.5, color='#25303d', pad=8, loc='left')
    _cfmt(ax)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc='upper center', bbox_to_anchor=(.5, -.14),
              ncol=2, frameon=False, fontsize=8.5)
    return _save(fig, 'margin_%s.png' % key)


def flow_chart(data, keys):
    """最近 12 个交易日净申赎柱状图，三组纵向排列。

    文件名/cid 沿用历史 flow_15d，避免改动下游引用；窗口长度以本函数为准。
    """
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    keys = [k for k in keys if data.get(k, {}).get('flow')]
    if not keys:
        return None
    fig, axes = plt.subplots(len(keys), 1, figsize=(FIG_W, 1.85 * len(keys) + .5), sharex=False)
    if len(keys) == 1:
        axes = [axes]
    for ax, k in zip(axes, keys):
        d = data[k]
        rows = d['flow'][-12:]  # 只画最近 12 个交易日，趋势足够且与 3 日文字不冗余
        labels = [r['date'][5:] for r in rows]
        vals = [r.get('flow') or 0 for r in rows]
        colors = [RED if v >= 0 else GREEN for v in vals]
        ax.bar(range(len(vals)), vals, color=colors, width=.68)
        ax.axhline(0, color='#b9c4d2', linewidth=.8)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha='right', fontsize=7.5)
        ax.grid(True, color=GRID, linewidth=.7, axis='y')
        ax.set_axisbelow(True)
        for s in ('top', 'right'):
            ax.spines[s].set_visible(False)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: '{:,.0f}'.format(v)))
        ax.tick_params(labelsize=8)
        ax.set_title('%s 净申赎净额（亿元）' % d['name'], fontsize=9.5,
                     color='#25303d', pad=5, loc='left')
    fig.tight_layout(h_pad=1.4)
    return _save(fig, 'flow_15d.png')


def build_all(data, keys=('hs300', 'sse50', 'chinext')):
    """生成全部图表，返回 {cid: 文件路径}；任何异常都返回已生成的部分。"""
    if not _setup():
        return {}
    out = {}
    for k in keys:
        d = data.get(k)
        if not d:
            continue
        for fn, cid in ((fusion_chart, 'fusion_%s' % k), (margin_chart, 'margin_%s' % k)):
            try:
                p = fn(k, d)
                if p:
                    out[cid] = p
            except Exception as e:
                print('图表生成失败 %s: %s' % (cid, e))
    try:
        p = flow_chart(data, list(keys))
        if p:
            out['flow_15d'] = p
    except Exception as e:
        print('图表生成失败 flow_15d: %s' % e)
    return out


if __name__ == '__main__':
    import json
    with open(os.path.join(OUT, 'dashboard_data.json'), encoding='utf-8') as f:
        d = json.load(f)
    res = build_all(d)
    for cid, p in res.items():
        print('%-12s %7.1f KB  %s' % (cid, os.path.getsize(p) / 1024, p))
    print('合计 %.2f MB' % (sum(os.path.getsize(p) for p in res.values()) / 1048576))
