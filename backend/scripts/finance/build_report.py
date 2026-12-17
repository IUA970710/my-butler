# -*- coding: utf-8 -*-
"""P1 财务统计：finance_data.json -> finance.html（第 4 报告，独立入口）。

只渲染聚合曲线/汇总与三条口径说明；账户逐日明细与样例资产快照不入云。
配色沿用方案2深墨青绿，红涨绿跌（A6 中国习惯）。

A262（2026-12-17 用户拍板）：公开仓库版本「零真实信息」——金额全为 null，
曲线清空，报告一律显示 —。真报告由本机 finance_data.json + 本脚本在本机生成，
再由用户从 APP「导入本机真报告」写入手机，既不进公开仓库也不上云。
本生成器对 null 全链路安全：无数据/空曲线/空年度都不崩，显示 — 与占位提示。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DEFAULT_DATA = os.path.join(REPO, 'backend', 'data', 'finance_data.json')
OUT = os.path.join(REPO, 'backend', 'data', 'reports', 'finance.html')


def money(v):
    if v is None:
        return '—'
    return f'{v:,.2f}'


def pct(v):
    return '—' if v is None else f'{v:.2f}%'


def signed(v):
    """账户盈亏：null 显示 —，否则带 +/- 两位小数。"""
    return '—' if v is None else f'{v:+,.2f}'


def sign_class(v):
    return '' if v is None else ('up' if v >= 0 else 'down')


def build(data):
    k = data['kpi']
    pc = data['profit_curve']
    ac = data['asset_curve']
    annual = data['annual_income']
    ex = data['expense']
    notes = data['notes']
    dates_json = json.dumps(pc['dates'], ensure_ascii=False)
    profit_json = json.dumps(pc['values'])
    adates_json = json.dumps(ac['dates'], ensure_ascii=False)
    abal_json = json.dumps(ac['values'])
    annual_years = json.dumps([a['year'] for a in annual])
    # null 年度值保持 null 传给前端，前端显示 —（不再 `or 0` 伪造 0 值）
    annual_vals = json.dumps([a['income_wage_and_invest'] for a in annual])
    notes_html = ''.join(f'<li>{n}</li>' for n in notes)
    stamp = data['generated_at']
    snap = data.get('account_snapshot')
    snap_html = ''
    if snap:
        rows = ''.join(
            f'<div class="ratio"><span>{a["name"]}</span><b>{money(a.get("total"))}</b></div>'
            f'<div class="ratio"><span>　{a["pnl_label"]}</span>'
            f'<b class="{sign_class(a.get("pnl"))}">{signed(a.get("pnl"))}</b></div>'
            for a in snap['accounts']
        )
        snap_html = f'''<div class="card"><h3>最新账户余额（截图识别）</h3>
{rows}
<div class="ratio" style="border-top:1px solid var(--line);padding-top:6px"><span>两账户合计</span><b>{money(snap.get('total'))}</b></div>
<div class="meta" style="margin:6px 0 0">截至 {snap.get('as_of', '—')} · 来源：{snap.get('source', '—')} · 仅账户总额，逐笔持仓与账号不上云</div></div>'''
    cum_income = money(data.get('cumulative_income_2019_2025'))
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>投资净值 · 衡序</title>
<style>
:root{{--bg:#14191D;--card:#1D2429;--line:#2C3638;--txt:#E6EBE9;--sub:#9AA6A2;--acc:#2FB89A;--up:#E5484D;--down:#30A46C;--warn:#E5A93B}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--txt);font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;padding:14px 12px 40px;line-height:1.5}}
h2{{font-size:16px;margin:0 0 4px}}
.meta{{font-size:11px;color:var(--sub);margin-bottom:12px}}
.kpis{{display:flex;gap:8px;margin-bottom:14px}}
.kpi{{flex:1;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 6px;text-align:center}}
.kpi b{{display:block;font-size:16px}}
.kpi small{{color:var(--sub);font-size:10px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px;margin-bottom:12px}}
.card h3{{font-size:13px;margin:0 0 8px;color:var(--txt);font-weight:600}}
canvas{{width:100%;height:190px;display:block}}
.empty{{color:var(--sub);font-size:12px;text-align:center;padding:28px 0}}
.ratio{{display:flex;justify-content:space-between;font-size:12px;margin:6px 0}}
.ratio span{{color:var(--sub)}} .ratio b{{color:var(--txt)}}
.up{{color:var(--up)}} .down{{color:var(--down)}}
.note{{background:#2A2418;border:1px solid #4A3A1E;border-radius:10px;padding:10px 12px;font-size:11px;color:#D9C9A8}}
.note b{{color:var(--warn)}} .note ol{{margin:6px 0 0;padding-left:18px}} .note li{{margin:4px 0}}
.bar{{display:flex;align-items:center;gap:6px;font-size:10px;margin:4px 0}}
.bar .yr{{width:32px;color:var(--sub)}} .bar .track{{flex:1;height:8px;background:#161C20;border-radius:4px;overflow:hidden}}
.bar .fill{{height:100%;background:var(--acc);border-radius:4px}} .bar .fill.neg{{background:var(--down)}}
.bar .val{{width:58px;text-align:right}}
</style></head><body>
<h2>投资净值</h2>
<div class="meta">更新时间：{stamp}　·　来源：本机真实报告导入后显示（公开版金额已清零）</div>
<div class="kpis">
  <div class="kpi"><b class="{sign_class(k.get('profit_lifetime'))}">{money(k.get('profit_lifetime'))}</b><small>投资以来总收益</small></div>
  <div class="kpi"><b class="{sign_class(k.get('profit_this_year'))}">{money(k.get('profit_this_year'))}</b><small>2026 工资&amp;投资收益</small></div>
  <div class="kpi"><b>{money(k.get('asset_balance_latest'))}</b><small>最新资产余额</small></div>
</div>
{snap_html}
<div class="card"><h3>累计收益走势（2025 → 2026）</h3>{chart_or_empty(pc['dates'], 'c1')}</div>
<div class="card"><h3>2026 账户资产余额</h3>{chart_or_empty(ac['dates'], 'c2')}</div>
<div class="card"><h3>年度工资&amp;投资收益</h3>
  <div id="bars"></div>
  <div class="ratio"><span>累计工资&amp;投资收益（2019–2025）</span><b>{cum_income}</b></div>
  <div class="ratio"><span>2019–2025 累计</span><b>{cum_income}</b></div>
</div>
<div class="card"><h3>收益对消费的覆盖</h3>
  <div class="ratio"><span>可投资本金</span><b>{money(k.get('investable_capital'))}</b></div>
  <div class="ratio"><span>可覆盖支出年化（按年均支出）</span><b>{pct(ex.get('cover_rate_by_avg_expense'))}</b></div>
  <div class="ratio"><span>可覆盖支出年化（按 2026 预估）</span><b>{pct(ex.get('cover_rate_by_2026_expense'))}</b></div>
  <div class="ratio"><span>2026 收益率</span><b class="{sign_class(k.get('return_rate_2026'))}">{pct(k.get('return_rate_2026'))}</b></div>
</div>
<div class="note"><b>数据口径（源 Excel 未改）</b><ol>{notes_html}</ol>
<div style="margin-top:6px">资产快照与各账户明细只存本机不上云，本报告只展示聚合曲线与汇总。</div>
<div style="margin-top:6px">公开仓库版本金额已清零（—）。请在本机生成真实报告后，于 APP 财务页「导入本机真报告」查看真值。</div></div>
<script>
const D={dates_json},P={profit_json},AD={adates_json},AB={abal_json};
const Y={annual_years},V={annual_vals};
const validV=V.filter(v=>v!==null&&v!==undefined);
if(validV.length){{
  const mx=validV.map(Math.abs).reduce((a,b)=>Math.max(a,b),1);
  document.getElementById('bars').innerHTML=Y.map((y,i)=>{{
    if(V[i]===null||V[i]===undefined) return `<div class="bar"><span class="yr">${{y}}</span><div class="track"></div><span class="val">—</span></div>`;
    const w=Math.abs(V[i])/mx*100, neg=V[i]<0;
    return `<div class="bar"><span class="yr">${{y}}</span><div class="track"><div class="fill ${{neg?'neg':''}}" style="width:${{w}}%"></div></div><span class="val">${{V[i].toFixed(0)}}</span></div>`;
  }}).join('');
}} else {{
  document.getElementById('bars').innerHTML=Y.map(y=>`<div class="bar"><span class="yr">${{y}}</span><div class="track"></div><span class="val">—</span></div>`).join('');
}}
function draw(id,labels,vals,color){{
  if(!labels.length||!vals.length) return;
  const c=document.getElementById(id); if(!c) return;
  const dpr=window.devicePixelRatio||1;
  const w=c.clientWidth||320,h=c.clientHeight||190;c.width=w*dpr;c.height=h*dpr;
  const x=c.getContext('2d');x.scale(dpr,dpr);x.clearRect(0,0,w,h);
  const pad=24,min=Math.min.apply(null,vals),max=Math.max.apply(null,vals);
  const rng=(max-min)||1, sx=(w-pad*2)/(labels.length-1||1), sy=(h-pad*2)/rng;
  const py=v=>h-pad-(v-min)*sy;
  x.strokeStyle='#2C3638';x.lineWidth=1;
  for(let i=0;i<3;i++){{const yy=pad+(h-pad*2)*i/2;x.beginPath();x.moveTo(pad,yy);x.lineTo(w-pad,yy);x.stroke();}}
  x.strokeStyle=color;x.lineWidth=2;x.beginPath();
  vals.forEach((v,i)=>{{const px=pad+i*sx,yy=py(v);i?x.lineTo(px,yy):x.moveTo(px,yy);}});
  x.stroke();
  x.fillStyle='#9AA6A2';x.font='10px sans-serif';
  x.fillText(labels[0]||'',2,h-4);x.fillText(labels[labels.length-1]||'',w-58,h-4);
}}
draw('c1',D,P,'#2FB89A');draw('c2',AD,AB,'#E5A93B');
</script>
</body></html>"""


def chart_or_empty(dates, canvas_id):
    if dates:
        return f'<canvas id="{canvas_id}"></canvas>'
    return '<div class="empty">— 本机导入真实报告后显示走势 —</div>'


def main():
    data_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DATA
    with open(data_path, encoding='utf-8') as f:
        data = json.load(f)
    html = build(data)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(html)
    print('written:', OUT, len(html), 'bytes')


if __name__ == '__main__':
    main()
