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

HTML = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ETF 合计看板 · 净申赎 / 融合图 / 融资余额</title>
<style>
  :root{
    --bg:#f4f6fa; --card:#ffffff; --ink:#1b2738; --sub:#65748b; --line:#e4e9f0;
    --blue:#2563eb; --red:#e04444; --green:#0f9d70; --amber:#e8a13a;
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
  .grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
  @media(max-width:1100px){.grid3{grid-template-columns:1fr}}
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;
        padding:16px 18px;box-shadow:0 2px 10px rgba(20,40,80,.04)}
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
  .summary{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-bottom:6px}
  .sumcard{background:linear-gradient(135deg,#1f3b63,#2d5290);color:#fff;border-radius:14px;padding:15px 18px}
  .sumcard .n{font-size:13px;opacity:.82}
  .sumcard .v{font-size:23px;font-weight:750;margin-top:2px}
  .sumcard .p{font-size:12px;opacity:.85;margin-top:3px}
  footer{margin-top:38px;color:var(--sub);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
  footer li{margin:3px 0}
  .legend-note{font-size:11.5px;color:var(--sub);margin-top:8px}
  .card.zoomable{cursor:zoom-in;transition:box-shadow .15s,border-color .15s}
  .card.zoomable:hover{box-shadow:0 6px 22px rgba(37,99,235,.16);border-color:#b9cdf5}
  .card.zoomable .chartbox::after{content:'点击放大 · 滚轮缩放 · 拖拽平移';position:absolute;
      right:8px;top:2px;font-size:10.5px;color:#aab6c6;pointer-events:none}
  .modal{display:none;position:fixed;inset:0;background:rgba(12,20,34,.62);z-index:50;
         align-items:center;justify-content:center;padding:26px}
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
  <div class="summary" id="summary"></div>
  <section>
    <h2><span class="num">1</span>净申赎净额与历史分位</h2>
    <p class="desc">最近 15 个交易日，ETF 合计口径。柱高为净申赎净额（亿元），橙线为当日净申赎金额在 2024-01-01 以来的历史分位（%）。红色为流入、绿色为流出。下方融合图与融资余额图覆盖 2020 年至今。</p>
    <div class="grid3" id="flowGrid"></div>
  </section>
  <section>
    <h2><span class="num">2</span>指数走势 × ETF 合计份额（融合图）</h2>
    <p class="desc">左轴为指数点位（红线），右轴为对应宽基 ETF 合计份额（蓝线，亿份）。份额为组内全部 ETF 当日均有数据时才求和。</p>
    <div class="grid3" id="fusionGrid"></div>
  </section>
  <section>
    <h2><span class="num">3</span>融资余额同图对比</h2>
    <p class="desc">左轴为指数成分股融资余额合计（亿元，蓝线），右轴为对应 ETF 合计融资余额（亿元，绿线，不含融券）。</p>
    <div class="grid3" id="marginGrid"></div>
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
const C={blue:'#2563eb',red:'#e04444',green:'#0f9d70',amber:'#e8a13a'};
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
// 六张长序列折线图共用：滚轮缩放 + 拖拽平移（仅 X 轴），带边界限制
const withZoom=opt=>{
  opt.plugins.zoom={
    limits:{x:{min:'original',max:'original'}},
    pan:{enabled:true,mode:'x'},
    zoom:{wheel:{enabled:true,speed:0.08},pinch:{enabled:true},mode:'x'}
  };
  return opt;
};
// 返回全新配置对象，供内嵌图与放大图各自独立使用（避免共享 options 被 Chart.js 改写）
function lineSpec(kind,k){
  const d=DATA[k];
  if(kind==='flow'){
    const rows=d.flow;
    const colors=rows.map(r=>r.flow>=0?'rgba(224,68,68,.78)':'rgba(15,157,112,.78)');
    const opt=withZoom(baseOpts('净申赎净额（亿元）','历史分位（%）'));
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
      ]},options:withZoom(baseOpts('指数点位','ETF合计份额（亿份）'))}};
  }
  return {title:d.name+' · 融资余额同图对比',
    hint:'蓝：成分股融资余额（左轴，亿元）　绿：ETF合计融资余额（右轴，亿元）',
    cfg:{type:'line',data:{labels:rows.map(r=>r.date),datasets:[
      {label:'成分股融资余额',data:rows.map(r=>r.index_fin),yAxisID:'y',borderColor:C.blue,
       backgroundColor:C.blue,borderWidth:1.6,pointRadius:0,tension:.15},
      {label:'ETF合计融资余额',data:rows.map(r=>r.etf_fin),yAxisID:'y1',borderColor:C.green,
       backgroundColor:C.green,borderWidth:1.6,pointRadius:0,tension:.15}
    ]},options:withZoom(baseOpts('成分股融资余额（亿元）','ETF合计融资余额（亿元）'))}};
}

// 顶部汇总：最新一日
document.getElementById('summary').innerHTML=KEYS.map(k=>{
  const d=DATA[k], r=d.flow[d.flow.length-1];
  return `<div class="sumcard"><div class="n">${d.name} · ${r.date}</div>
    <div class="v ${r.flow>=0?'':' '}">${r.flow>=0?'+':''}${fmt(r.flow)} 亿</div>
    <div class="p">净申赎历史分位 ${fmt(r.flow_pct,1)}% · ETF成交额 ${fmt(r.turnover,1)} 亿</div></div>`;
}).join('');

// 1. 净申赎净额 + 历史分位
document.getElementById('flowGrid').innerHTML=KEYS.map(k=>{
  const d=DATA[k], rows=d.flow;
  const tbl=rows.map(r=>{
    const cls=r.flow_pct>=90?'hi':(r.flow_pct<=10?'lo':'mid');
    return `<tr><td>${r.date.slice(5)}</td><td class="${sign(r.flow)}">${r.flow>=0?'+':''}${fmt(r.flow)}</td>
      <td><span class="chip ${cls}">${fmt(r.flow_pct,1)}%</span></td>
      <td>${fmt(r.turnover,1)}</td><td>${fmt(r.idx_turnover,0)}</td></tr>`;
  }).join('');
  return `<div class="card zoomable" data-kind="flow" data-key="${k}"><h3>${d.name}</h3>
    <div class="hint">最近 ${rows.length} 个交易日 · 净申赎净额（亿元）</div>
    <div class="chartbox"><canvas id="flow_${k}"></canvas></div>
    <table><thead><tr><th>日期</th><th>净申赎(亿)</th><th>历史分位</th><th>成交额(亿)</th><th>指数成交额</th></tr></thead>
    <tbody>${tbl}</tbody></table></div>`;
}).join('');
KEYS.forEach(k=>{
  new Chart(document.getElementById('flow_'+k),lineSpec('flow',k).cfg);
});

// 2. 融合图
document.getElementById('fusionGrid').innerHTML=KEYS.map(k=>{
  const d=DATA[k];
  const last=[...d.fusion].reverse().find(r=>r.shares!=null&&r.index!=null);
  return `<div class="card zoomable" data-kind="fusion" data-key="${k}"><h3>${d.name}</h3>
    <div class="hint">${d.index}点位 × ${d.name.replace('合计','')}相关ETF合计份额　|　最新份额 ${fmt(last?.shares,1)} 亿份</div>
    <div class="chartbox tall"><canvas id="fusion_${k}"></canvas></div>
    <div class="legend-note">红：指数点位（左轴）　蓝：ETF合计份额（右轴，亿份）</div></div>`;
}).join('');
KEYS.forEach(k=>{
  new Chart(document.getElementById('fusion_'+k),lineSpec('fusion',k).cfg);
});

// 3. 融资余额
document.getElementById('marginGrid').innerHTML=KEYS.map(k=>{
  const d=DATA[k];
  const last=d.fin[d.fin.length-1];
  return `<div class="card zoomable" data-kind="fin" data-key="${k}"><h3>${d.name}</h3>
    <div class="hint">${last.date}：成分股融资余额 ${fmt(last.index_fin,0)} 亿　ETF合计融资余额 ${fmt(last.etf_fin,1)} 亿</div>
    <div class="chartbox tall"><canvas id="margin_${k}"></canvas></div>
    <div class="legend-note">蓝：成分股融资余额（左轴，亿元）　绿：ETF合计融资余额（右轴，亿元）</div></div>`;
}).join('');
KEYS.forEach(k=>{
  new Chart(document.getElementById('margin_'+k),lineSpec('fin',k).cfg);
});

// 点击放大 + 弹窗缩放交互
const modal=document.getElementById('modal'), mChartBox=document.querySelector('.modal-chart');
let mChart=null;
function openModal(kind,key){
  const spec=lineSpec(kind,key);
  document.getElementById('mTitle').textContent=spec.title;
  document.getElementById('mHint').textContent=spec.hint;
  mChartBox.innerHTML='<canvas id="mChart"></canvas>';
  mChart=new Chart(document.getElementById('mChart'),spec.cfg);
  modal.classList.add('open');
}
function closeModal(){
  if(mChart){mChart.destroy();mChart=null;}
  mChartBox.innerHTML='';
  modal.classList.remove('open');
}
document.querySelectorAll('.card.zoomable').forEach(card=>{
  const cv=card.querySelector('canvas');
  let down=null;
  cv.addEventListener('pointerdown',e=>{down={x:e.clientX,y:e.clientY,t:Date.now()}});
  cv.addEventListener('pointerup',e=>{
    if(!down) return;
    const moved=Math.hypot(e.clientX-down.x,e.clientY-down.y);
    const held=Date.now()-down.t;
    down=null;
    // 只有短距离、短时间的点击才放大；拖拽平移不触发
    if(moved<5 && held<400) openModal(card.dataset.kind,card.dataset.key);
  });
});
document.getElementById('mClose').onclick=closeModal;
document.getElementById('mReset').onclick=()=>{if(mChart)mChart.resetZoom();};
modal.addEventListener('click',e=>{if(e.target===modal)closeModal();});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&modal.classList.contains('open'))closeModal();});
mChartBox.addEventListener('dblclick',()=>{if(mChart)mChart.resetZoom();});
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
path = os.path.join(OUT, 'ETF合计看板.html')
with open(path, 'w', encoding='utf-8') as f:
    f.write(HTML)
print('saved', path, os.path.getsize(path), 'bytes')
