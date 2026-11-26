# -*- coding: utf-8 -*-
"""生成自包含的 HTML 图表报告（内嵌 Chart.js 与全部数据）。"""
import os, json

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
    val['fusion'] = downsample([{f: r.get(f) for f in FUSION_FIELDS} for r in val.get('fusion', [])])
    val['fin'] = downsample([{f: r.get(f) for f in FIN_FIELDS} for r in val.get('fin', [])])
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
<meta name="viewport" content="width=device-width, initial-scale=1">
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
  .badge{display:inline-block;background:#e8eefc;color:#2451b8;border-radius:6px;
         padding:2px 9px;font-size:12px;margin-right:8px;font-weight:600}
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
  details.fold>summary::after{content:'+';float:right;font-size:16px;color:var(--ink)}
  details.fold[open]>summary::after{content:'-'}
  details.fold .grid3{padding:0 14px 14px}
  footer{margin-top:38px;color:var(--sub);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
  footer li{margin:3px 0}
  .legend-note{font-size:11.5px;color:var(--sub);margin-top:8px}
  .card.zoomable{cursor:zoom-in;transition:box-shadow .15s,border-color .15s}
  .card.zoomable:hover{box-shadow:0 6px 22px rgba(37,99,235,.16);border-color:#b9cdf5}
  .card.zoomable .chartbox::after{content:'点击放大 · 滚轮缩放 · 拖拽平移';position:absolute;
      right:8px;top:2px;font-size:10.5px;color:#aab6c6;pointer-events:none}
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
  .modal-foot{display:flex;align-items:center;justify-content:space-between;padding:10px 22px 16px;
       color:var(--sub);font-size:12px}
  .modal-foot button{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:8px;
       padding:5px 12px;font-size:12px;cursor:pointer}
  .modal-foot button:hover{background:#f3f6fb}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <h1>ETF 合计看板数据报告</h1>
    <div class="sub"><span class="badge">行情/份额截至 __DATE__</span><span class="badge">净申赎截至 __FLOWDATE__</span>沪深300合计 · 上证50合计 · 创业板合计　|　数据源：公开数据独立重构（腾讯/搜狐/沪深交易所/中证指数）</div>
  </header>
  <div id="summary">__SUMMARY__</div>
  <section>
    <h2><span class="num">1</span>净申赎净额与历史分位</h2>
    <p class="desc">最近 15 个交易日，ETF 合计口径。柱高为净申赎净额（亿元），橙线为当日净申赎金额在 2024-01-01 以来的历史分位（%）。红色为流入、绿色为流出。下方融合图与融资余额图覆盖 2020 年至今。</p>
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
      <li>融合图与融资余额图的序列覆盖 <strong>2020-01-02 至今</strong>的全部交易日；个别日期份额缺失时曲线断开。早期成分股名单按当前名单回算，仅供趋势参考。</li>
      <li>长序列在图表中做 min-max 降采样（约 600 点，保留所有峰值与谷值），完整日频数据见 Excel。</li>
      <li>全部 9 张图：单击图表可弹出大图；滚轮缩放、按住拖拽平移（仅横轴），双击或点"复位缩放"还原。</li>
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
    <div class="modal-chart"><canvas id="mChart"></canvas></div>
    <div class="modal-foot">
      <span>滚轮缩放 · 拖拽平移 · 双击复位 · Esc 关闭</span>
      <button id="mReset">复位缩放</button>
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
const baseOpts=(yl,y1l)=>({
  responsive:true,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},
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
  opt.plugins.zoom={
    limits:{x:{min:'original',max:'original'}},
    pan:{enabled:interactive===true,mode:'x'},
    zoom:{wheel:{enabled:interactive===true,speed:0.08},
          pinch:{enabled:interactive===true},mode:'x'}
  };
  return opt;
};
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
      cfg:{type:'bar',data:{labels:rows.map(r=>r.date),datasets:[
        {type:'bar',label:'净申赎净额',data:rows.map(r=>r.flow),yAxisID:'y',
         backgroundColor:colors,borderRadius:4,maxBarThickness:34},
        {type:'line',label:'历史分位',data:rows.map(r=>r.flow_pct),yAxisID:'y1',borderColor:C.amber,
         backgroundColor:C.amber,tension:.3,pointRadius:3,borderWidth:2}
      ]},options:opt}};
  }
  const rows=kind==='fusion'?d.fusion:d.fin;
  if(kind==='fusion'){
    return {title:d.name+' · 指数走势 × ETF合计份额',
      hint:'红：指数点位（左轴）　蓝：ETF合计份额（右轴，亿份）',
      cfg:{type:'line',data:{labels:rows.map(r=>r.date),datasets:[
        {label:d.index,data:rows.map(r=>r.index),yAxisID:'y',borderColor:C.red,
         backgroundColor:C.red,borderWidth:1.6,pointRadius:0,tension:.15},
        {label:d.name+'份额',data:rows.map(r=>r.shares),yAxisID:'y1',borderColor:C.blue,
         backgroundColor:C.blue,borderWidth:1.6,pointRadius:0,tension:.15}
      ]},options:withZoom(baseOpts('指数点位','ETF合计份额（亿份）'),interactive)}};
  }
  return {title:d.name+' · 融资余额同图对比',
    hint:'蓝：成分股融资余额（左轴，亿元）　绿：ETF合计融资余额（右轴，亿元）',
    cfg:{type:'line',data:{labels:rows.map(r=>r.date),datasets:[
      {label:'成分股融资余额',data:rows.map(r=>r.index_fin),yAxisID:'y',borderColor:C.blue,
       backgroundColor:C.blue,borderWidth:1.6,pointRadius:0,tension:.15},
      {label:'ETF合计融资余额',data:rows.map(r=>r.etf_fin),yAxisID:'y1',borderColor:C.green,
       backgroundColor:C.green,borderWidth:1.6,pointRadius:0,tension:.15}
    ]},options:withZoom(baseOpts('成分股融资余额（亿元）','ETF合计融资余额（亿元）'),interactive)}};
}

// 首屏 summary / flowGrid / fusionGrid / marginGrid 已由服务端预渲染写入 HTML，
// JS 不再用 innerHTML 重建（这是首帧"先纯文字、0.x 秒后才完整"的根因）。
// L-06：融合图/融资图在默认折叠的 <details> 里，立即 new Chart 会拿到 0×0
// canvas（与之前弹窗空白同一类根因）。这里按可见性初始化，展开后补建。
const pendingCharts=[];
function makeInlineChart(cv,kind,k){
  try{ new Chart(cv, lineSpec(kind,k).cfg); }catch(e){}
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
let mChart=null, savedOverflow=null;
function lockBg(){
  if(savedOverflow===null){savedOverflow=document.body.style.overflow;document.body.style.overflow='hidden';}
}
function unlockBg(){
  if(savedOverflow!==null){document.body.style.overflow=savedOverflow;savedOverflow=null;}
}
function buildModalChart(spec){
  mChartBox.innerHTML='<canvas id="mChart"></canvas>';
  try{
    mChart=new Chart(document.getElementById('mChart'),spec.cfg);
    // WebView 可能不回调 ResizeObserver，显式 resize 保证拿到真实尺寸
    requestAnimationFrame(()=>{if(mChart){try{mChart.resize();}catch(e){}}});
  }catch(e){
    mChart=null;
    mChartBox.innerHTML='<div style="padding:24px;color:var(--sub);font-size:13px">图表加载失败，请关闭后重试</div>';
  }
}
function openModal(kind,key){
  const spec=lineSpec(kind,key,true);  // 放大模式保留 pan/pinch，看细节不受损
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
  mChartBox.innerHTML='';
}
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
document.getElementById('mClose').onclick=closeModal;
document.getElementById('mReset').onclick=()=>{if(mChart){try{mChart.resetZoom();}catch(e){}}};
modal.addEventListener('click',e=>{if(e.target===modal)closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&modal.classList.contains('open'))closeModal();});
mChartBox.addEventListener('dblclick',()=>{if(mChart){try{mChart.resetZoom();}catch(e){}}});
</script>
</body>
</html>'''

market_latest = max((v['fusion'] or v['fin'] for v in ALL_LATEST.values()), default='')
flow_latest = min((v['flow'] for v in ALL_LATEST.values() if v['flow']), default='')
HTML = (HTML.replace('/*__CHARTJS__*/', chartjs)
             .replace('/*__HAMMER__*/', hammerjs)
             .replace('/*__ZOOM__*/', zoomjs)
             .replace('/*__DATA__*/', data)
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
