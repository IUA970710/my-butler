# -*- coding: utf-8 -*-
"""生成自包含的 HTML 图表报告（内嵌 Chart.js 与全部数据）。"""
import os, json

from report_dates import badge_dates, assert_honest

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(BASE), 'output')

with open(os.path.join(BASE, 'chart.umd.min.js'), encoding='utf-8') as f:
    chartjs = f.read()
with open(os.path.join(BASE, 'hammerjs.min.js'), encoding='utf-8') as f:
    hammerjs = f.read()
with open(os.path.join(BASE, 'chartjs-plugin-zoom.min.js'), encoding='utf-8') as f:
    zoomjs = f.read()
with open(os.path.join(OUT, 'dashboard_data.json'), encoding='utf-8') as f:
    raw_data = json.load(f)

MAX_POINTS = 700  # 图表渲染上限；数值极值在降采样中保留，Excel 中仍为全量日频
# 2026-11-28 用户反馈：6 张长序列图从 2020 起横坐标过密。展示层裁到 2024-01-01，
# 缓存与 Excel 仍保留 2020 以来全量日频（口径说明同步注明）。
SERIES_START = '2024-01-01'


def trim_start(rows):
    """只裁图表展示起点；缓存/Excel 仍保留全量，避免改数据源丢历史。"""
    return [r for r in rows if r.get('date', '') >= SERIES_START]


def downsample(rows, limit=MAX_POINTS):
    """min-max 分桶降采样：每桶保留最大值/最小值点，且强制保留首尾。

    首尾必须保留：否则图表末端会缺掉最新一个交易日，卡片上的"最新份额/最新融资余额"
    也会取到旧日期。
    """
    if len(rows) <= limit:
        return rows
    fields = [k for k in rows[0] if k != 'date']
    buckets = []
    # 每个桶最多贡献约 4 个点（2 字段 × min/max），桶数取 limit/4
    per = max(1, len(rows) // max(1, limit // 4))
    for i in range(0, len(rows), per):
        buckets.append(rows[i:i + per])
    out, seen = [], set()
    last_bucket = len(buckets) - 1
    for bi, bucket in enumerate(buckets):
        picked = set()
        for field in fields:
            vals = [(j, r.get(field)) for j, r in enumerate(bucket)
                    if isinstance(r.get(field), (int, float))]
            if vals:
                picked.add(min(vals, key=lambda x: x[1])[0])
                picked.add(max(vals, key=lambda x: x[1])[0])
        if not picked:
            picked.add(0)
        if bi == 0:
            picked.add(0)
        if bi == last_bucket:
            picked.add(len(bucket) - 1)
        for j in sorted(picked):
            row = bucket[j]
            if row['date'] not in seen:
                seen.add(row['date'])
                out.append(row)
    out.sort(key=lambda r: r['date'])
    return out


# HTML 只需图表用到的字段；JSON/Excel 仍保留全量明细。
# 先投影再降采样：降采样按"实际绘制的字段"取舍，否则冗余字段会撑爆点数上限。
FLOW_FIELDS = ('date', 'flow', 'flow_pct', 'turnover', 'idx_turnover')
FUSION_FIELDS = ('date', 'index', 'shares')
FIN_FIELDS = ('date', 'index_fin', 'etf_fin')

# 降采样前记录各组各序列的真实最新日期，用于页头"数据截至"标注
ALL_LATEST = {k: {f: (v[f][-1]['date'] if v.get(f) else '')
                  for f in ('flow', 'fusion', 'fin')}
              for k, v in raw_data.items()}

for key, val in raw_data.items():
    val['fusion'] = downsample(trim_start([{f: r.get(f) for f in FUSION_FIELDS} for r in val.get('fusion', [])]))
    val['fin'] = downsample(trim_start([{f: r.get(f) for f in FIN_FIELDS} for r in val.get('fin', [])]))
    val['flow'] = [{f: r.get(f) for f in FLOW_FIELDS} for r in val.get('flow', [])]
    # codes/meta 仅用于说明，前端脚本未消费，剔除可再省约 2KB
    val.pop('codes', None)
    val.pop('meta', None)

data = json.dumps(raw_data, ensure_ascii=False, separators=(',', ':'))


# ---- 服务端预渲染（治本首帧纯文字闪烁）-----------------------------------
# 原来 summary/flowGrid/fusionGrid/marginGrid 四个空 div 全靠 JS innerHTML 填充，
# WebView 加载 482KB 内嵌库后才执行脚本，用户先看到纯文字、0.x 秒后才出内容。
# 这里用 Python 复刻同一套模板，首帧即带完整数值/表格/卡片，JS 只保留 Chart 初始化。
KEYS = ['hs300', 'sse50', 'chinext']


def _fmt(v, d=2):
    if v is None:
        return '-'
    return format(float(v), ',.%df' % d)


def _sign(v):
    return 'pos' if v > 0 else ('neg' if v < 0 else '')


def _chip_cls(pct):
    return 'hi' if pct >= 90 else ('lo' if pct <= 10 else 'mid')


def prerender_summary():
    """L-06：3 张汇总卡 + 3 日卡 + 12 行表合成 3 日期 × 3 指数速览矩阵。

    数值带 pos/neg 语义类（红涨绿跌）——原 .v 无类导致净流入继承浅灰白字。
    ETF成交额/指数成交额按用户要求不再展示（完整明细仍在 Excel）。
    """
    # 日期独占一行（colspan=3），下面 3 个指数等宽单元格 —— 分布均匀，不再有窄日期列。
    body = []
    for i in reversed(range(3)):            # -1 / -2 / -3：最新交易日排最上，与邮件一致
        date = raw_data[KEYS[0]]['flow'][-3 + i]['date']
        cells = []
        for k in KEYS:
            r = raw_data[k]['flow'][-3 + i]
            cls = _sign(r['flow'])
            # 用户反馈：三个日期都要有分位，不能只标最新日。
            pct = '<div class="pct">\u5206\u4f4d %s%%</div>' % _fmt(r['flow_pct'], 1)
            label = raw_data[k]['name'].replace('\u5408\u8ba1', '')
            cells.append(
                '<td><div class="lb">%s</div><div class="v %s">%s%s</div>%s</td>'
                % (label, cls, '+' if r['flow'] >= 0 else '', _fmt(r['flow']), pct))
        body.append('<tr><td class="dt" colspan="3">%s%s</td></tr><tr>%s</tr>'
                    % (date, '\uff08\u6700\u65b0\uff09' if i == 2 else '', ''.join(cells)))
    return '<div class="quickmatrix"><table>%s</table></div>' % ''.join(body)


def prerender_flow_grid():
    """L-06：12 行明细表删除——上方速览矩阵给近 3 日数值，图给 15 日趋势，互不重复。"""
    cards = []
    for k in KEYS:
        d = raw_data[k]
        cards.append(
            '<div class="card zoomable" data-kind="flow" data-key="%s"><h3>%s</h3>'
            '<div class="hint">\u6700\u8fd1 %d \u4e2a\u4ea4\u6613\u65e5 \u00b7 \u51c0\u7533\u8d4e\u51c0\u989d\uff08\u4ebf\u5143\uff09</div>'
            '<div class="chartbox"><canvas id="flow_%s"></canvas></div></div>'
            % (k, d['name'], len(d['flow']), k))
    return ''.join(cards)


def prerender_fusion_grid():
    cards = []
    for k in KEYS:
        d = raw_data[k]
        last = next((r for r in reversed(d['fusion'])
                     if r.get('shares') is not None and r.get('index') is not None), None)
        shares = _fmt(last['shares'], 1) if last else '-'
        cards.append(
            '<div class="card zoomable" data-kind="fusion" data-key="%s"><h3>%s</h3>'
            '<div class="hint">%s\u70b9\u4f4d \u00d7 %s\u76f8\u5173ETF\u5408\u8ba1\u4efd\u989d \u00a0|\u00a0 \u6700\u65b0\u4efd\u989d %s \u4ebf\u4efd</div>'
            '<div class="chartbox tall"><canvas id="fusion_%s"></canvas></div>'
            '<div class="legend-note">\u7ea2\uff1a\u6307\u6570\u70b9\u4f4d\uff08\u5de6\u8f74\uff09 \u00a0\u84dd\uff1aETF\u5408\u8ba1\u4efd\u989d\uff08\u53f3\u8f74\uff0c\u4ebf\u4efd\uff09</div></div>'
            % (k, d['name'], d['index'], d['name'].replace('\u5408\u8ba1', ''), shares, k))
    return ''.join(cards)


def prerender_margin_grid():
    cards = []
    for k in KEYS:
        d = raw_data[k]
        last = d['fin'][-1]
        cards.append(
            '<div class="card zoomable" data-kind="fin" data-key="%s"><h3>%s</h3>'
            '<div class="hint">%s\uff1a\u6210\u5206\u80a1\u878d\u8d44\u4f59\u989d %s \u4ebf \u00a0ETF\u5408\u8ba1\u878d\u8d44\u4f59\u989d %s \u4ebf</div>'
            '<div class="chartbox tall"><canvas id="margin_%s"></canvas></div>'
            '<div class="legend-note">\u84dd\uff1a\u6210\u5206\u80a1\u878d\u8d44\u4f59\u989d\uff08\u5de6\u8f74\uff0c\u4ebf\u5143\uff09 \u00a0\u7eff\uff1aETF\u5408\u8ba1\u878d\u8d44\u4f59\u989d\uff08\u53f3\u8f74\uff0c\u4ebf\u5143\uff09</div></div>'
            % (k, d['name'], last['date'], _fmt(last['index_fin'], 0),
               _fmt(last['etf_fin'], 1), k))
    return ''.join(cards)


PRERENDER = {
    '__SUMMARY__': prerender_summary(),
    '__FLOWGRID__': prerender_flow_grid(),
    '__FUSIONGRID__': prerender_fusion_grid(),
    '__MARGINGRID__': prerender_margin_grid(),
}

HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<!-- user-scalable=no 必须：Android WebView 自带双指/双击页面缩放会抢走 Chart.js 的
     pinch 手势，表现为「放大图偶发无法缩放」（2026-11-28 用户复现）。 -->
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>ETF 合计看板 · 净申赎 / 融合图 / 融资余额</title>
<style>
  :root{
    --bg:#f4f6fa; --card:#ffffff; --ink:#1b2738; --sub:#65748b; --line:#e4e9f0;
    /*hd:keep*/--blue:#2563eb; --red:#e04444; /*hd:keep*/--green:#0f9d70; --amber:#e8a13a;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
       font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
       font-size:14px;line-height:1.55}
  .wrap{max-width:1400px;margin:0 auto;padding:28px 24px 60px}
  header.top{margin-bottom:22px}
  header.top h1{font-size:26px;margin:0 0 6px;letter-spacing:-.3px}
  header.top .sub{color:var(--sub);font-size:13px}
  /* A221修复：badge 组独立成行，窄屏自动换行，不与后文挤在一起重叠。 */
  header.top .sub.badges{display:flex;flex-wrap:wrap;gap:6px 0;margin-bottom:6px}
  .badge{display:inline-block;background:#e8eefc;color:#2451b8;border-radius:6px;
         padding:2px 9px;font-size:12px;margin-right:8px;font-weight:600;white-space:nowrap}
  section{margin-top:34px}
  section > h2{font-size:19px;margin:0 0 4px;display:flex;align-items:center;gap:10px}
  section > h2 .num{display:inline-flex;width:26px;height:26px;border-radius:8px;
      background:var(--ink);color:#fff;align-items:center;justify-content:center;font-size:13px}
  section > .desc{color:var(--sub);font-size:12.5px;margin:0 0 14px}
  .grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;min-width:0}
  /* 窄屏治本：1fr = minmax(auto,1fr) 会被表格 nowrap 的 min-content 撑破，
     必须用 minmax(0,1fr) 且给 grid item .card 显式 min-width:0，杜绝横滑 7px。 */
  @media(max-width:1100px){
    .grid3,.summary{grid-template-columns:minmax(0,1fr)!important;min-width:0!important}
    .card{min-width:0!important;overflow:hidden!important}
    table{table-layout:fixed!important;width:100%!important}
    th,td{white-space:normal!important;word-break:break-word!important}
  }
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;
        min-width:0;padding:16px 18px;box-shadow:0 2px 10px rgba(20,40,80,.04)}
  .card h3{margin:0 0 2px;font-size:15.5px}
  .card .hint{color:var(--sub);font-size:12px;margin-bottom:10px}
  .chartbox{position:relative;height:300px}
  .chartbox.tall{height:330px}
  table{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:12px}
  th,td{padding:6px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
  th{color:var(--sub);font-weight:600;background:#f8fafc}
  td:first-child,th:first-child{text-align:left}
  tr:last-child td{border-bottom:none}
  .chip{display:inline-block;padding:1px 7px;border-radius:10px;font-weight:700;font-size:11.5px}
  .chip.hi{background:#fdeaea;color:#c22f2f}
  .chip.lo{background:#e5f6ee;color:#0b7e59}
  .chip.mid{background:#eef2f8;color:#52627a}
  .pos{color:var(--red);font-weight:700}
  .neg{color:var(--green);font-weight:700}
  .summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-bottom:6px;min-width:0}
  /* 方案2深墨青绿：与天气/机票卡统一（原蓝渐变在深色页里成了孤岛）。
     色值前的 hd:keep 哨兵保住渐变不被 retheme 改成纯深色块；文字用 ink 浅色。 */
  .sumcard{background:linear-gradient(135deg,/*hd:keep*/#242C32,/*hd:keep*/#1D2429);color:/*hd:keep*/#E6EBE9;border-radius:14px;padding:15px 18px;min-width:0}
  .sumcard .n{font-size:13px;opacity:.82}
  .sumcard .v{font-size:23px;font-weight:750;margin-top:2px}
  .sumcard .p{font-size:12px;opacity:.85;margin-top:3px}
  /* L-06：3×3 速览矩阵。窄屏也能一屏看完，替代原 3 卡+3 日卡+12 行表。 */
  .quickmatrix{background:var(--card);border:1px solid var(--line);border-radius:14px;
      padding:12px;overflow:hidden}
  .quickmatrix table{width:100%;table-layout:fixed;border-collapse:separate;
      border-spacing:6px;margin:0;font-size:14px}
  .quickmatrix th,.quickmatrix td{text-align:center!important;white-space:normal!important;
      word-break:break-word!important;border-bottom:none!important;padding:11px 4px}
  .quickmatrix th{font-size:12px;color:var(--sub);background:#f8fafc;border-radius:6px}
  .quickmatrix td{background:#f8f9fa;border-radius:9px}
  .quickmatrix td.dt{text-align:left!important;font-size:13px;font-weight:500;
      color:var(--sub);background:transparent;padding:10px 4px 2px}
  /* 用户反馈字体锐利：字重 700→500、字号 18→20、行高放宽、透明度降饱和感。 */
  .quickmatrix .lb{font-size:13px;color:var(--sub);line-height:1.5;opacity:.9}
  .quickmatrix .v{font-size:20px;font-weight:500;line-height:1.45;opacity:.92}
  .quickmatrix .v.pos{color:var(--red)}
  .quickmatrix .v.neg{color:var(--green)}
  .quickmatrix .pct{font-size:12px;color:var(--sub);margin-top:3px;opacity:.92}
  /* 6 张长序列图默认折叠：点了才展开，页面不再越滚越长。 */
  details.fold{margin-top:10px;border:1px solid var(--line);border-radius:12px;background:var(--card)}
  details.fold>summary{cursor:pointer;padding:12px 16px;font-size:14px;color:var(--sub);
      list-style:none;-webkit-tap-highlight-color:transparent}
  details.fold>summary::-webkit-details-marker{display:none}
  details.fold>summary::after{content:'+';float:right;font-size:22px;font-weight:700;line-height:1;color:var(--ink)}
  details.fold[open]>summary::after{content:'−';font-size:22px}
  details.fold .grid3{padding:0 14px 14px}
  footer{margin-top:38px;color:var(--sub);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
  footer li{margin:3px 0}
  .legend-note{font-size:11.5px;color:var(--sub);margin-top:8px}
  .card.zoomable{cursor:zoom-in;transition:box-shadow .15s,border-color .15s}
  .card.zoomable:hover{box-shadow:0 6px 22px rgba(37,99,235,.16);border-color:#b9cdf5}
  /* A221：卡片角标「点击放大·滚轮缩放·拖拽平移」操作指引已移除，空间留给图表本身。
     功能不变：点击卡片仍可放大。 */
  /* 建图重试耗尽时给出可见提示，不再静默空白（用户截图「图标丢失」） */
  .chartbox[data-chart-error="1"]::before{content:'图表加载失败，请展开后重试';position:absolute;
      left:0;right:0;top:42%;text-align:center;font-size:12px;color:#98A5A6;pointer-events:none}
  /* 弹窗遮罩必须隔离触摸链：否则在弹窗内滑动会穿透到底层报告页（用户真机反馈）。
     modal 内图表靠 Chart.js 的 pointer 事件平移，本身就需要 touch-action:none，不受影响。 */
  .modal{display:none;position:fixed;inset:0;background:rgba(12,20,34,.62);z-index:50;
         align-items:center;justify-content:center;padding:26px;
         touch-action:none;overscroll-behavior:contain}
  .modal.open{display:flex}
  .modal-panel{background:#fff;border-radius:16px;width:min(1240px,96vw);height:min(820px,92vh);
       display:flex;flex-direction:column;box-shadow:0 24px 70px rgba(0,0,0,.3);overflow:hidden}
  .modal-head{display:flex;align-items:center;justify-content:space-between;padding:16px 22px;
       border-bottom:1px solid var(--line)}
  .modal-head h3{margin:0;font-size:18px}
  .modal-head .hint{color:var(--sub);font-size:12px;margin-top:3px}
  .modal-close{border:none;background:#eef2f8;color:#41506a;width:34px;height:34px;border-radius:9px;
       font-size:20px;line-height:1;cursor:pointer}
  .modal-close:hover{background:#e2e9f5}
  .modal-chart{flex:1;min-height:0;padding:14px 20px}
  /* A222修复：必须 position:relative，否则子级 zone 的 position:absolute 会相对更外层
     （.modal/body）定位——实测 zone 跑到页面 y=14、竖贯 887px，盖住绘图区右缘和按钮，
     导致新增纵轴手势与原有 pan/pinch 全部失效。保持上条规则原样以兼容 v20 守卫。 */
  .modal-chart{position:relative}
  /* zoom/pinch 依赖 canvas 的 touch-action:none；祖先 .modal 的 none 不继承，须显式钉死，
     否则偶发「放大图能点 tooltip 却无法缩放」。内嵌图的 pan-y 规则不命中这里。 */
  .modal-chart{touch-action:none!important}
  .modal-chart canvas{touch-action:none!important}
  /* A221：右侧纵轴拖拽带（覆盖 y1 标签窄区，不压绘图区）——上下拖缩放纵轴，双击还原。
     物理分区，与绘图区 pan/pinch 互不抢事件（对齐黄金右侧价格轴 52dp 分区）。 */
  /* right:20px 对齐 .modal-chart 的 20px 内边距：zone 只落在 canvas 的 y1 轴标签区
     （实测 canvas x=46~366、y1 轴 x=315~366），不压绘图区，横滑/pinch 手势零干扰。 */
  .etf-yaxis-zone{position:absolute;top:14px;right:20px;bottom:14px;width:46px;z-index:5;
      touch-action:none;cursor:ns-resize;display:none}
  .modal.open .etf-yaxis-zone{display:block}
  .modal-foot{display:flex;align-items:center;justify-content:flex-end;padding:10px 22px 16px;
       color:var(--sub);font-size:12px}
  /* 触屏 WebView 的 :hover 会粘在最后点的按钮上（深色主题下原 #f3f6fb 更是亮白块），
     用户点完按钮必须恢复初始态：hover 仅桌面生效，按压才短暂高亮，点后 JS blur。 */
  .modal-foot button{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:8px;
       padding:5px 12px;font-size:12px;cursor:pointer;-webkit-tap-highlight-color:transparent}
  .modal-foot button:focus{outline:none}
  @media (hover:hover){.modal-foot button:hover{background:#e8eef6}}
  .modal-foot button:active{background:#2FB89A;color:#14191D}
  .modal-foot .btns{display:flex;gap:8px;flex-shrink:0}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <h1>ETF 合计看板数据报告</h1>
    <div class="sub badges"><span class="badge">行情/份额截至 __DATE__</span><span class="badge">融资余额截至 __MARGINDATE__</span><span class="badge">净申赎截至 __FLOWDATE__</span></div>
    <div class="sub">沪深300合计 · 上证50合计 · 创业板合计　|　数据源：公开数据独立重构（腾讯/搜狐/沪深交易所/中证指数）</div>
  </header>
  <div id="summary">__SUMMARY__</div>
  <section>
    <h2><span class="num">1</span>净申赎净额与历史分位</h2>
    <p class="desc">最近 15 个交易日，ETF 合计口径。柱高为净申赎净额（亿元），橙线为当日净申赎金额在 2024-01-01 以来的历史分位（%）。红色为流入、绿色为流出。下方融合图与融资余额图覆盖 2024-01-01 年至今（完整 2020 年以来日频见 Excel）。</p>
    <div class="grid3" id="flowGrid">__FLOWGRID__</div>
  </section>
  <section>
    <h2><span class="num">2</span>指数走势 × ETF 合计份额（融合图）</h2>
    <p class="desc">左轴为指数点位（红线），右轴为对应宽基 ETF 合计份额（蓝线，亿份）。默认折叠，展开后再加载图表。</p>
    <details class="fold" id="fusionFold"><summary>展开查看 3 张融合图</summary>
    <div class="grid3" id="fusionGrid">__FUSIONGRID__</div></details>
  </section>
  <section>
    <h2><span class="num">3</span>融资余额同图对比</h2>
    <p class="desc">左轴为指数成分股融资余额合计（亿元，蓝线），右轴为对应 ETF 合计融资余额（亿元，绿线，不含融券）。默认折叠，展开后再加载图表。</p>
    <details class="fold" id="marginFold"><summary>展开查看 3 张融资余额图</summary>
    <div class="grid3" id="marginGrid">__MARGINGRID__</div></details>
  </section>
  <footer>
    <strong>口径说明</strong>
    <ul>
      <li>净申赎金额 = 份额变化 × ETF 前复权成交均价估算，非官方披露数据，仅用于趋势观察。</li>
      <li>历史分位以 2024-01-01 以来的日度序列计算（与原站口径一致），越高表示当日净申赎金额在历史中越极端。</li>
      <li>融合图与融资余额图的图表展示区间为 <strong>2024-01-01 至今</strong>（2026-11-28 按用户体验改，横坐标不再过密）；缓存与 Excel 仍保留 2020 年以来全部交易日。个别日期份额缺失时曲线断开。</li>
      <li>长序列在图表中做 min-max 降采样（约 600 点，保留所有峰值与谷值），完整日频数据见 Excel。</li>
      <li>成分股融资余额为指数成分股合计，部分指数早期成分股覆盖不全，站点已按有效样本展示。</li>
    </ul>
  </footer>
</div>
<div class="modal" id="modal">
  <div class="modal-panel">
    <div class="modal-head">
      <div><h3 id="mTitle"></h3><div class="hint" id="mHint"></div></div>
      <button class="modal-close" id="mClose" title="关闭 (Esc)">×</button>
    </div>
    <div class="modal-chart"><canvas id="mChart"></canvas><div class="etf-yaxis-zone" id="mYAxis" title="上下拖动缩放纵轴 · 双击还原"></div></div>
    <div class="modal-foot">
      <div class="btns"><button id="mLatest" title="直达最新日期">跳到最新</button><button id="mReset">复位缩放</button><button id="mYReset" title="纵轴还原">纵轴还原</button></div>
    </div>
  </div>
</div>
<script>/*__CHARTJS__*/</script>
<script>/*__HAMMER__*/</script>
<script>/*__ZOOM__*/</script>
<script>const DATA=/*__DATA__*/;</script>
<script>
const KEYS=['hs300','sse50','chinext'];
// hd:keep 哨兵：蓝/绿是多序列区分色（成分股 vs ETF），主题换肤不得撞成同一色。
const C={blue:'/*hd:keep*/#2563eb',red:'#e04444',green:'/*hd:keep*/#0f9d70',amber:'#e8a13a'};
const fmt=(v,d=2)=>v==null?'-':Number(v).toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d});
const sign=v=>v>0?'pos':(v<0?'neg':'');

// ==== A221 纵轴缩放 + 右缘留白（移植黄金 K 线交互）========================
// A223：对齐黄金 GOLD_RIGHT_BLANK_MAX=12——最新数据点可被拖离右缘最多 12 根。
const ETF_RIGHT_BLANK_MAX=12;
// A223：默认打开即留 4 根白，末点不贴右缘；「跳到最新/复位缩放」回到该窗口。
const ETF_DEFAULT_RIGHT_BLANK=4;
// 价格轴缩放缓冲（拖动灵敏度）仍对齐黄金 20%。
const ETF_MAX_PADDING_RATIO=0.20;
// A223 用户实测「缩和放行程太短」：旧值 MIN=1.0 使「放大方向」完全被钳死，
// MAX=1.4 使缩小方向拖 240px 就打满。放开为 0.45~2.2：向下缩小 ~2.2 倍波幅、
// 向上可把曲线放大到原始波幅 45%，双向都有完整行程；仍不改动数据，仅改视窗。
const ETF_MIN_Y_ZOOM=0.45, ETF_MAX_Y_ZOOM=2.2;

// 移植黄金 goldAxisScaleCoeff（TradingView price-scale.ts）：
// 起点/当前点换算成"自底部向上"坐标，加 20% 高度缓冲防边缘过敏；锚点是拖拽快照，
// 不逐帧累加。向下拖 dy>0 = 区间变宽、曲线变矮（缩小）。
function etfAxisScaleCoeff(startY,currentY,height){
  const h=height, buffer=(h-1)*ETF_MAX_PADDING_RATIO;
  const s=Math.max(0,Math.min(startY,h)), c=Math.max(0,Math.min(currentY,h));
  const startFromBottom=Math.max(0,h-s), currentFromBottom=Math.max(0,h-c);
  return Math.max(0.1,(startFromBottom+buffer)/(currentFromBottom+buffer));
}
// 复用黄金 boundedGoldPriceRange：围绕原始高低点中心缩放。
// A223：上限由 1+2×padding(1.4×) 改为 ETF_MAX_Y_ZOOM(2.2×)，下限放开到 0.45×；
// 只缩放视窗、不改动数据，放大时超出视窗的线段被裁切（TradingView 同款行为）。
function etfBoundedRange(rawHigh,rawLow,yZoom){
  const hi=isFinite(rawHigh)?rawHigh:0, lo=isFinite(rawLow)?rawLow:hi;
  const top=Math.max(hi,lo), bottom=Math.min(hi,lo);
  const span=Math.max(top-bottom,0.01);
  const scale=Math.max(ETF_MIN_Y_ZOOM,Math.min(yZoom,ETF_MAX_Y_ZOOM));
  const shown=span*scale;
  const center=(top+bottom)/2;
  return [center-shown/2,center+shown/2];
}
// 取当前可见横窗内每条序列的极值（纵轴缩放基准，只缩放不改动数据）。
function etfVisibleBounds(ch){
  const xs=ch.scales.x;
  const i0=Math.max(0,Math.floor(xs.min||0)), i1=Math.min(ch.data.labels.length-1,Math.ceil(xs.max||0));
  const bound={y:[Infinity,-Infinity],y1:[Infinity,-Infinity]};
  ch.data.datasets.forEach((ds,di)=>{
    if(!ch.isDatasetVisible(di)) return;
    const axis=(ds.yAxisID==='y1')?'y1':'y';
    for(let i=i0;i<=i1;i++){
      const v=ds.data[i];
      if(v==null||!isFinite(v)) continue;
      if(v<bound[axis][0]) bound[axis][0]=v;
      if(v>bound[axis][1]) bound[axis][1]=v;
    }
  });
  if(bound.y[0]===Infinity) bound.y=[0,1];
  if(bound.y1[0]===Infinity) bound.y1=[0,1];
  return bound;
}
// ==== /A221 ====

const baseOpts=(yl,y1l)=>({
  // animation:false —— pan/wheel 时 Chart.js 每帧全量重绘 700 点×2 序列，
  // 默认缩放动画叠加会令 Android WebView 明显迟滞、不跟手（用户 2026-11-28 反馈）。
  // 根动画用 duration:0（不是 animation:false）：Chart.js 4.4.1 在 animation:false
  // 时连 transitions 作用域都不解析，zoom 阻尼会完全失效（独立审查源码求证）。
  // pan 走 update('none') 仍零动画，保持上轮跟手度；zoom 走 update('zoom') 得 180ms 阻尼。
  responsive:true,maintainAspectRatio:false,animation:{duration:0},
  transitions:{zoom:{animation:{duration:180,easing:'easeOutQuart'}}},
  interaction:{mode:'index',intersect:false},
  plugins:{
    legend:{position:'bottom',labels:{boxWidth:12,font:{size:11},usePointStyle:true,pointStyle:'circle'}},
    tooltip:{backgroundColor:'#1b2738',titleFont:{size:12},bodyFont:{size:12}}},
  scales:{
    x:{ticks:{maxTicksLimit:8,font:{size:10},color:'#8a97a8'},grid:{display:false}},
    y:{position:'left',title:{display:true,text:yl,font:{size:10}},
       ticks:{font:{size:10},color:'#8a97a8'},grid:{color:'#eef1f6'}},
    y1:{position:'right',title:{display:true,text:y1l,font:{size:10}},
       ticks:{font:{size:10},color:'#8a97a8'},grid:{drawOnChartArea:false}}
  }
});
// 六张长序列折线图共用缩放配置。
// 内嵌图(interactive=false)：禁 pan/pinch——Chart.js 的拖拽/双指手势会吞掉
// 移动端的页面纵向滑动，导致"其他页顺畅、唯独 ETF 页卡"（用户 2026-11-26 反馈）。
// 点击放大进 modal 后仍可用滚轮/拖拽看细节，交互不受损。
const withZoom=(opt,interactive)=>{
  const big=interactive===true;
  // 内嵌缩略图：禁 tooltip。Android WebView 的 touch 结束不派发 mouseout，
  // 手指划过弹出的 index tooltip 白框会永久残留（用户截图）；缩略图点开即放大，
  // 详情交给放大图。放大图(big)保留 tooltip 以便查看具体日期份额。
  if(!big && opt.plugins.tooltip) opt.plugins.tooltip.enabled=false;
  // 放大图：限制 DPR（手机常 3x~4x，canvas 像素翻 9~16 倍，pan 每帧重绘巨慢）。
  // 1.5 在清晰度与跟手度间取平衡；同时关掉过渡动画。
  if(big){opt.devicePixelRatio=Math.min(window.devicePixelRatio||1,1.5);}
  opt.plugins.zoom={
    limits:{x:{min:'original',max:'original'}},
    pan:{enabled:big,mode:'x'},
    zoom:{wheel:{enabled:big,speed:0.045},
          pinch:{enabled:big},mode:'x'}
  };
  return opt;
};
// A223 右缘留白真正生效的关键：chartjs-plugin-zoom v2.2.0 的 category 轴
// pan/zoom handler 把可视右界硬钳到 labels.length-1（源码 z.category：
// i=Math.min(i+s,o)，o=chart.getLabels().length-1），limits.x.max 对 category 轴
// 实测无效（zoomScale max=16 被钳回 14）。只有真正增加 label 才能把最新点拖离右缘。
// 只在放大图尾部补空 label + null 数据：不显示刻度文字、不绘制数据点、不改任何真实值，
// 仅提供平移缓冲（对齐黄金 GOLD_RIGHT_BLANK_MAX=12）；缩略图不补，保持贴右不吞页面纵滑。
function withBlankTail(cfg,interactive){
  if(interactive){
    const blank=()=>Array(ETF_RIGHT_BLANK_MAX).fill(null);
    cfg.data.labels=cfg.data.labels.concat(Array(ETF_RIGHT_BLANK_MAX).fill(''));
    cfg.data.datasets.forEach(ds=>{
      ds.data=ds.data.concat(blank());
      if(Array.isArray(ds.backgroundColor)) ds.backgroundColor=ds.backgroundColor.concat(blank());
    });
  }
  return cfg;
}
// A223：放大图默认横窗——真实数据末索引 = labels.length-1-ETF_RIGHT_BLANK_MAX。
// 默认让末点离右缘 ETF_DEFAULT_RIGHT_BLANK 根（不贴边）；左拖可继续扩到 12 根，
// 右拖则收窄回贴边。内嵌图不调用本函数，keep 原样。
function etfSnapX(ch,blank){
  if(!ch) return;
  const total=ch.data.labels.length;
  const lastReal=total-1-ETF_RIGHT_BLANK_MAX;
  if(lastReal<0) return;
  const from=Math.max(0,lastReal-59);  // 与「跳到最新」同宽 60 根
  const to=Math.min(total-1,lastReal+blank);
  try{ch.zoomScale('x',{min:from,max:to},'none');}catch(e){}
}
// 默认末点离右缘 4 根；双击纵轴带/纵轴还原走 blank=0（贴紧右缘，A216 语义）。
function etfDefaultXWindow(ch){ etfSnapX(ch,ETF_DEFAULT_RIGHT_BLANK); }
function etfSnapToRight(ch){ etfSnapX(ch,0); }
// 返回全新配置对象，供内嵌图与放大图各自独立使用（避免共享 options 被 Chart.js 改写）
function lineSpec(kind,k,interactive){
  const d=DATA[k];
  if(kind==='flow'){
    const rows=d.flow;
    const colors=rows.map(r=>r.flow>=0?'rgba(224,68,68,.78)':'rgba(15,157,112,.78)');
    const opt=withZoom(baseOpts('净申赎净额（亿元）','历史分位（%）'),interactive);
    opt.scales.y1.min=0;opt.scales.y1.max=100;
    return {title:d.name+' · 净申赎净额与历史分位',
      hint:'柱：净申赎净额（左轴，亿元）　橙线：历史分位（右轴，%）　红柱流入 / 绿柱流出',
      cfg:withBlankTail({type:'bar',data:{labels:rows.map(r=>r.date),datasets:[
        {type:'bar',label:'净申赎净额',data:rows.map(r=>r.flow),yAxisID:'y',
         backgroundColor:colors,borderRadius:4,maxBarThickness:34},
        {type:'line',label:'历史分位',data:rows.map(r=>r.flow_pct),yAxisID:'y1',borderColor:C.amber,
         backgroundColor:C.amber,tension:.3,pointRadius:3,borderWidth:2}
      ]},options:opt},interactive)};
  }
  const rows=kind==='fusion'?d.fusion:d.fin;
  if(kind==='fusion'){
    return {title:d.name+' · 指数走势 × ETF合计份额',
      hint:'红：指数点位（左轴）　蓝：ETF合计份额（右轴，亿份）',
      cfg:withBlankTail({type:'line',data:{labels:rows.map(r=>r.date),datasets:[
        {label:d.index,data:rows.map(r=>r.index),yAxisID:'y',borderColor:C.red,
         backgroundColor:C.red,borderWidth:1.6,pointRadius:0,tension:.15},
        {label:d.name+'份额',data:rows.map(r=>r.shares),yAxisID:'y1',borderColor:C.blue,
         backgroundColor:C.blue,borderWidth:1.6,pointRadius:0,tension:.15}
      ]},options:withZoom(baseOpts('指数点位','ETF合计份额（亿份）'),interactive)},interactive)};
  }
  return {title:d.name+' · 融资余额同图对比',
    hint:'蓝：成分股融资余额（左轴，亿元）　绿：ETF合计融资余额（右轴，亿元）',
    cfg:withBlankTail({type:'line',data:{labels:rows.map(r=>r.date),datasets:[
      {label:'成分股融资余额',data:rows.map(r=>r.index_fin),yAxisID:'y',borderColor:C.blue,
       backgroundColor:C.blue,borderWidth:1.6,pointRadius:0,tension:.15},
      {label:'ETF合计融资余额',data:rows.map(r=>r.etf_fin),yAxisID:'y1',borderColor:C.green,
       backgroundColor:C.green,borderWidth:1.6,pointRadius:0,tension:.15}
    ]},options:withZoom(baseOpts('成分股融资余额（亿元）','ETF合计融资余额（亿元）'),interactive)},interactive)};
}

// 首屏 summary / flowGrid / fusionGrid / marginGrid 已由服务端预渲染写入 HTML，
// JS 不再用 innerHTML 重建（这是首帧"先纯文字、0.x 秒后才完整"的根因）。
// L-06：融合图/融资图在默认折叠的 <details> 里，立即 new Chart 会拿到 0×0
// canvas（与之前弹窗空白同一类根因）。这里按可见性初始化，展开后补建。
const pendingCharts=[];
// 2026-11-28 事故闭环：原实现 try{new Chart}catch(e){} 静默吞异常——
// WebView 偶发首帧 canvas 尺寸为 0 时建图失败被吞，图卡永久空白且不再重试（用户截图）。
// 治本：①已建实例只 resize 绝不重复 new（Android WebView 重复 new 会令 canvas 尺寸累积→缩放失效）
//      ②ResizeObserver 代理容器尺寸（折叠展开/布局异步时不依赖 window.resize）
//      ③失败退避重试 3 次（两帧后），仍失败才留错误提示，不再静默空白。
const chartRetry={};
function makeInlineChart(cv,kind,k,retry){
  retry=retry||0;
  try{
    const old=Chart.getChart?Chart.getChart(cv):null;
    if(old){old.resize();return;}
  }catch(e){}
  if(cv.offsetParent===null){
    // 重试期间用户折叠 details：重新入队，展开时再补建，避免永久空白
    if(!pendingCharts.some(p=>p[0]===cv)) pendingCharts.push([cv,kind,k]);
    return;
  }
  try{
    // 重建前先断开旧 observer，避免闭包持有已销毁 chart
    const prevRO=cv.__hdRO; if(prevRO){try{prevRO.disconnect();}catch(e){}}
    const ch=new Chart(cv,lineSpec(kind,k).cfg);
    if(window.ResizeObserver){
      try{cv.__hdRO=new ResizeObserver(()=>{try{ch.resize();}catch(e){}});
          cv.__hdRO.observe(cv.parentElement||cv);}catch(e){}
    }
    requestAnimationFrame(()=>{try{ch.resize();}catch(e){}});
    delete chartRetry[cv.id];
  }catch(e){
    if(retry<3){
      chartRetry[cv.id]=(chartRetry[cv.id]||0)+1;
      const wait=120*(retry+1);
      setTimeout(()=>requestAnimationFrame(()=>makeInlineChart(cv,kind,k,retry+1)),wait);
    }else{
      cv.parentElement.setAttribute('data-chart-error','1');
    }
  }
}
[['flow','flow'],['fusion','fusion'],['fin','margin']].forEach(pair=>{
  const kind=pair[0], prefix=pair[1];
  KEYS.forEach(k=>{
    const cv=document.getElementById(prefix+'_'+k);
    if(!cv) return;
    if(cv.offsetParent===null){ pendingCharts.push([cv,kind,k]); }
    else{ makeInlineChart(cv,kind,k); }
  });
});
function flushPendingCharts(){
  for(let i=pendingCharts.length-1;i>=0;i--){
    const p=pendingCharts[i];
    if(p[0].offsetParent!==null){ makeInlineChart(p[0],p[1],p[2]); pendingCharts.splice(i,1); }
  }
}
document.querySelectorAll('details.fold').forEach(d=>{
  d.addEventListener('toggle',()=>{
    if(d.open) requestAnimationFrame(()=>requestAnimationFrame(flushPendingCharts));
  });
});

// 点击放大 + 弹窗缩放交互
// 2026-11-26 事故闭环：原实现先 new Chart 再 add('open')，Chart 在 display:none
// 的容器里拿到 0×0 尺寸 -> 弹窗空白；某些 WebView 缺 ResizeObserver 时 new Chart
// 直接抛错且弹窗永远打不开。现在改成「先显示 -> 强制布局 -> 再建图」，并全程兜底。
const modal=document.getElementById('modal'), mChartBox=document.querySelector('.modal-chart');
let mYAxis=document.getElementById('mYAxis');
let mChart=null, savedOverflow=null, mResizeObserver=null, mLastSpec=null, mZoomNeedsRebuild=false;
// A221：纵轴缩放状态。yZoom=1 表示自动（未缩放）；拖拽右侧纵轴带只改 y/y1 显示范围，横窗不动。
let mYZoom=1, mYDragStartY=NaN, mYDragStartZoom=1, mYDragTotalY=0;
function lockBg(){
  if(savedOverflow===null){savedOverflow=document.body.style.overflow;document.body.style.overflow='hidden';}
}
function unlockBg(){
  if(savedOverflow!==null){document.body.style.overflow=savedOverflow;savedOverflow=null;}
}
function buildModalChart(spec){
  // A221：innerHTML 重建会冲掉纵轴 zone 节点——必须连同 zone 一起重建，
  // 否则首次能拖纵轴、自愈重建后纵轴手势永久失效。
  mChartBox.innerHTML='<canvas id="mChart"></canvas><div class="etf-yaxis-zone" id="mYAxis" title="上下拖动缩放纵轴 · 双击还原"></div>';
  mYAxis=document.getElementById('mYAxis'); bindYZAxis();
  try{
    mChart=new Chart(document.getElementById('mChart'),spec.cfg);
    // A223：放大图尾部已注入 ETF_RIGHT_BLANK_MAX 个空 label——v2.2.0 的 category
    // 轴 pan/zoom 把右界硬钳 labels.length-1，limits.x.max 实测无效（旧实现只配
    // limits 导致「末点贴右」功能从未生效）。空 label 才是真正可平移的缓冲。
    // limits 保留作为配置声明（守卫锁定），实际留白由 withBlankTail + 默认窗口实现。
    try{
      const n=mChart.data.labels.length;
      if(n>0 && mChart.options.plugins.zoom && mChart.options.plugins.zoom.limits){
        mChart.options.plugins.zoom.limits.x.max=Math.max(0,n-1)+ETF_RIGHT_BLANK_MAX;
      }
    }catch(e){}
    // A223：默认窗口留 4 根白，末点不贴右缘；继续左拖可把留白扩到 12 根。
    try{ etfDefaultXWindow(mChart); }catch(e){}
    // WebView 可能不回调 ResizeObserver，显式双帧 resize 保证拿到真实尺寸
    requestAnimationFrame(()=>requestAnimationFrame(()=>{if(mChart){try{mChart.resize();}catch(e){}}}));
    // 旋转/键盘弹出等布局变化：ResizeObserver 主动代理（生产级稳定方案）
    if(mResizeObserver){try{mResizeObserver.disconnect();}catch(e){}}
    if(window.ResizeObserver){
      try{
        mResizeObserver=new ResizeObserver(()=>{if(mChart){try{mChart.resize();}catch(e){}}});
        mResizeObserver.observe(mChartBox);
      }catch(e){mResizeObserver=null;}
    }
  }catch(e){
    mChart=null;
    mChartBox.innerHTML='<div style="padding:24px;color:var(--sub);font-size:13px">图表加载失败，请关闭后重试</div>';
  }
}
function openModal(kind,key){
  // 幂等：先销毁上一个实例再开新图。重复 new Chart 会让 canvas 尺寸累积、zoom 手势失效
  // （Android WebView 已知问题），pointerup 与 click 双路径也可能重入本函数。
  try{if(mChart){mChart.destroy();mChart=null;}}catch(e){mChart=null;}
  if(mResizeObserver){try{mResizeObserver.disconnect();}catch(e){}mResizeObserver=null;}
  const spec=lineSpec(kind,key,true);  // 放大模式保留 pan/pinch，看细节不受损
  mLastSpec=spec;                     // 缩放自愈按同一 spec 重建，不丢当前图
  mZoomNeedsRebuild=false;
  mYZoom=1; mYDragStartY=NaN; mYDragTotalY=0;  // 换图重置纵轴缩放，避免上一图的 y 范围串到新图
  document.getElementById('mTitle').textContent=spec.title;
  document.getElementById('mHint').textContent=spec.hint;
  lockBg();
  modal.classList.add('open');       // 先显示（顺序不可颠倒）
  void mChartBox.offsetWidth;        // 强制同步布局，canvas 立即拿到非零尺寸
  buildModalChart(spec);
}
function closeModal(){
  modal.classList.remove('open');
  unlockBg();
  try{if(mChart){mChart.destroy();}}catch(e){}   // destroy 异常也不得卡住状态
  mChart=null;
  mLastSpec=null;
  mZoomNeedsRebuild=false;
  mYZoom=1; mYDragStartY=NaN; mYDragTotalY=0;
  if(mResizeObserver){try{mResizeObserver.disconnect();}catch(e){}mResizeObserver=null;}
  mChartBox.innerHTML='';
}
// 「偶发无法缩放」自愈门禁（2026-11-28 用户复现）：触屏下若实例被重复建、
// zoom/pinch/pan 配置被改写、canvas backing store 累积或 touch-action 失效，
// 手指落下只做只读检查并打标，绝不在手势进行中替换 canvas（会拆散双指序列，
// 反而让本次 pinch 必失败）；等 pointerup/cancel 没有活动指针了再自愈重建。
function ensureModalZoom(){
  if(!modal.classList.contains('open')) return;
  const cv=document.getElementById('mChart');
  if(!mChart||!cv||!mLastSpec) return;
  let bad=false;
  try{ if(Chart.getChart&&Chart.getChart(cv)!==mChart) bad=true; }catch(e){ bad=true; }
  try{
    const z=mChart.options.plugins.zoom;
    if(!z||!z.pan||!z.pan.enabled||!z.zoom||!z.zoom.wheel.enabled||!z.zoom.pinch.enabled) bad=true;
  }catch(e){ bad=true; }
  try{
    const dpr=Math.min(window.devicePixelRatio||1,1.5);
    if(cv.clientWidth>0 && cv.width>Math.round(cv.clientWidth*dpr*1.35)) bad=true;  // 尺寸累积
  }catch(e){}
  try{ cv.style.touchAction='none'; }catch(e){}
  mZoomNeedsRebuild=bad;
}
function repairModalZoom(){
  if(!mZoomNeedsRebuild) return;
  mZoomNeedsRebuild=false;
  const spec=mLastSpec;
  if(!spec||!modal.classList.contains('open')) return;
  try{if(mChart)mChart.destroy();}catch(e){}
  mChart=null;
  if(mResizeObserver){try{mResizeObserver.disconnect();}catch(e){}mResizeObserver=null;}
  buildModalChart(spec);
  if(mYZoom>1){requestAnimationFrame(()=>requestAnimationFrame(etfApplyYZoom));}  // A221：自愈重建后重放纵轴缩放
}
mChartBox.addEventListener('pointerdown',ensureModalZoom,true);
mChartBox.addEventListener('pointerup',repairModalZoom);
mChartBox.addEventListener('pointercancel',repairModalZoom);
document.querySelectorAll('.card.zoomable').forEach(card=>{
  let down=null, openedAt=0, suppressClickUntil=0;
  // 监听提升到整张卡片：手指轻微滑出 canvas 也能命中；阈值放宽适配手指抖动
  card.addEventListener('pointerdown',e=>{down={x:e.clientX,y:e.clientY,t:Date.now()}});
  card.addEventListener('pointerup',e=>{
    if(!down) return;
    const moved=Math.hypot(e.clientX-down.x,e.clientY-down.y);
    const held=Date.now()-down.t;
    down=null;
    if(moved<12 && held<800){openedAt=Date.now();openModal(card.dataset.kind,card.dataset.key);}
    else{suppressClickUntil=Date.now()+400;}  // 拖拽后浏览器补发的 click 不得误开弹窗
  });
  card.addEventListener('pointercancel',()=>{down=null;suppressClickUntil=Date.now()+400;});
  // 兜底：部分 WebView 的 PointerEvent 不可靠；时间戳去重避免与 pointerup 重复打开
  card.addEventListener('click',()=>{
    if(Date.now()<suppressClickUntil || Date.now()-openedAt<600) return;
    down=null;
    openedAt=Date.now();
    openModal(card.dataset.kind,card.dataset.key);
  });
});
// 按钮点完必须脱离焦点/粘滞 hover，恢复初始态（用户截图反馈）。
function bindFootButton(id,fn){
  const b=document.getElementById(id);
  if(!b)return;
  b.addEventListener('click',()=>{try{fn();}finally{try{b.blur();}catch(e){}}});
}
bindFootButton('mClose',closeModal);
// A223：复位缩放回到「默认留白窗口」（末点离右缘 4 根），不是 resetZoom 的全量贴边；
// 避免复位后末点又死贴右缘。纵轴还原仍走 etfResetY，互不干扰。
bindFootButton('mReset',()=>{if(mChart){try{etfDefaultXWindow(mChart);}catch(e){}}});
// 跳到最新后直接把 tooltip 打到最新数据点，不再让用户去最右端点一下才出白框。
function showLatestTip(){
  if(!mChart) return;
  const n=mChart.data.labels.length;
  if(!n) return;
  let idx=n-1;
  try{ while(idx>0 && mChart.data.datasets.every(d=>d.data[idx]==null)) idx--; }catch(e){}
  const active=[]; let px=null,py=null;
  try{
    mChart.data.datasets.forEach((ds,i)=>{
      if(ds.data[idx]==null) return;
      const meta=mChart.getDatasetMeta(i), pt=meta&&meta.data&&meta.data[idx];
      if(!pt) return;
      active.push({datasetIndex:i,index:idx});
      if(px===null){px=pt.x;py=pt.y;}
    });
    if(!active.length||px===null) return;
    mChart.setActiveElements(active);
    mChart.tooltip.setActiveElements(active,{x:px,y:py});
    // 必须激活之后再 render()：tooltip.setActiveElements 只改内部模型不重绘，
    // 顺序反了白框要等用户下一次点按才出现（2026-11-28 独立审查抓到）。
    mChart.render();
  }catch(e){}
}
// 跳到最新：用户想直接看最新日期那天，不必一路横滑（粘滞、不方便）。
// 用 chartjs-plugin-zoom 的 zoomScale 平移到末尾窗口，'none' 无动画立即到位。
function jumpToLatest(){
  if(!mChart) return;
  try{
    const total=mChart.data.labels.length;
    if(!total) return;
    const lastReal=total-1-ETF_RIGHT_BLANK_MAX;  // A223：补了空 label，末真实点是 total-1-12
    if(lastReal<0) return;
    const from=Math.max(0,lastReal-59);
    const to=Math.min(total-1,lastReal+ETF_DEFAULT_RIGHT_BLANK);  // 跳到最新也留 4 根白
    mChart.zoomScale('x',{min:from,max:to},'none');
    requestAnimationFrame(()=>requestAnimationFrame(showLatestTip)); // 缩放落位后再取像素坐标
  }catch(e){}
}
bindFootButton('mLatest',jumpToLatest);
modal.addEventListener('click',e=>{if(e.target===modal)closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&modal.classList.contains('open'))closeModal();});
mChartBox.addEventListener('dblclick',()=>{
  // 触屏双击复位会干扰双指缩放（「偶发无法缩放」复现因素之一），只保留桌面双击；
  // 手机用「复位缩放」按钮，功能不丢。
  if(window.matchMedia&&window.matchMedia('(pointer:coarse)').matches) return;
  // A223：复位到默认留白窗口，不用 resetZoom（那会拉回全量让末点重贴右缘）
  if(mChart){try{etfDefaultXWindow(mChart);}catch(e){}}
});

// ==== A221：纵轴独立缩放（移植黄金右侧价格轴手势）=========================
// 只改 y/y1 的 min/max 显示范围，横窗（x.min/x.max）与 pan 完全不动。
function etfApplyYZoom(){
  if(!mChart) return;
  try{
    const b=etfVisibleBounds(mChart);
    const rY=etfBoundedRange(b.y[0],b.y[1],mYZoom);
    const rY1=etfBoundedRange(b.y1[0],b.y1[1],mYZoom);
    mChart.options.scales.y.min=rY[0]; mChart.options.scales.y.max=rY[1];
    mChart.options.scales.y1.min=rY1[0]; mChart.options.scales.y1.max=rY1[1];
    mChart.update('none');
  }catch(e){}
}
function etfResetY(){
  mYZoom=1; mYDragStartY=NaN; mYDragTotalY=0;
  if(!mChart) return;
  try{
    delete mChart.options.scales.y.min; delete mChart.options.scales.y.max;
    delete mChart.options.scales.y1.min; delete mChart.options.scales.y1.max;
    mChart.update('none');
  }catch(e){}
}
bindFootButton('mYReset',etfResetY);
// 纵轴 zone 在 buildModalChart 重建后是全新节点，事件绑定必须可重复调用。
function bindYZAxis(){
  if(!mYAxis) return;
  // 双击纵轴带 = 还原纵轴 + 横轴 pan 归零（最新点贴紧右缘），对齐黄金 A216 语义。
  mYAxis.addEventListener('dblclick',e=>{
    e.preventDefault(); e.stopPropagation();
    etfResetY();
    if(mChart){try{etfSnapToRight(mChart);}catch(err){}}
  });
  // 右侧纵轴带：上下拖拽缩放纵轴。锚点是拖拽开始时的快照 zoom，不逐帧累加。
  mYAxis.addEventListener('pointerdown',e=>{
    e.preventDefault(); e.stopPropagation();
    try{mYAxis.setPointerCapture(e.pointerId);}catch(err){}
    mYDragStartY=e.clientY; mYDragStartZoom=mYZoom; mYDragTotalY=0;
  });
  mYAxis.addEventListener('pointermove',e=>{
    if(isNaN(mYDragStartY)) return;
    e.preventDefault(); e.stopPropagation();
    mYDragTotalY=e.clientY-mYDragStartY;
    const coeff=etfAxisScaleCoeff(mYDragStartY,mYDragStartY+mYDragTotalY,Math.max(1,mYAxis.clientHeight));
    mYZoom=Math.max(ETF_MIN_Y_ZOOM,Math.min(mYDragStartZoom*coeff,ETF_MAX_Y_ZOOM));
    etfApplyYZoom();
  });
  function etfEndYDrag(e){
    if(isNaN(mYDragStartY)) return;
    e&&e.stopPropagation&&e.stopPropagation();
    mYDragStartY=NaN; mYDragTotalY=0;
  }
  mYAxis.addEventListener('pointerup',etfEndYDrag);
  mYAxis.addEventListener('pointercancel',etfEndYDrag);
}
bindYZAxis();  // 首次（HTML 里的 zone 节点）
// ==== /A221 ====
</script>
</body>
</html>'''

# A220：各指标按真实末日期分别标注，禁止用 max(fusion or fin) 掩盖滞后组。
# 融资余额（深交所两融 T+1，周末不发布）常滞后行情一天，必须单独如实标注。
_labels = badge_dates(ALL_LATEST)
assert_honest(_labels, ALL_LATEST)  # 标注不得夸大任何一组的时效性
market_latest = _labels['market']
margin_latest = _labels['margin']
flow_latest = _labels['flow']
HTML = (HTML.replace('/*__CHARTJS__*/', chartjs)
             .replace('/*__HAMMER__*/', hammerjs)
             .replace('/*__ZOOM__*/', zoomjs)
             .replace('/*__DATA__*/', data)
             .replace('__MARGINDATE__', margin_latest or '-')
             .replace('__FLOWDATE__', flow_latest or '-')
             .replace('__DATE__', market_latest or '-'))
# 服务端预渲染占位符替换（必须放在库/数据替换之后，避免占位符与数据串冲突）
for ph, val in PRERENDER.items():
    HTML = HTML.replace(ph, val)
assert '__SUMMARY__' not in HTML and '__FLOWGRID__' not in HTML, '预渲染占位符未替换干净'
path = os.path.join(OUT, 'ETF合计看板.html')
with open(path, 'w', encoding='utf-8') as f:
    f.write(HTML)
print('saved', path, os.path.getsize(path), 'bytes')
