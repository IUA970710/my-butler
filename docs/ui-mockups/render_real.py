#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用真实报告 HTML + 方案2配色/排版覆盖，Playwright 手机视口截图。
图表=Chart.js 真实渲染，emoji=系统原生，内容=原报告一个不少。仅出图，不改业务代码。"""
import os
from playwright.sync_api import sync_playwright

BASE = "C:/Users/MyUser/WorkBuddy/2026-11-25-17-37-14/personal-butler/backend/data/reports"
OUT = os.path.dirname(os.path.abspath(__file__))

# 方案2：深墨青绿
BG="#14191D"; CARD="#1D2429"; SOFT="#242C32"; TEXT="#E6EBE9"; MUTED="#98A5A6"
LINE="#2B363C"; ACC="#2FB89A"; ACC_TXT="#08221B"; POS="#FF6B6B"; NEG="#3ED1A8"; AMBER="#E8A13A"

OVERRIDE = f"""
<meta name="viewport" content="width=device-width,initial-scale=1">
<style id="mock-theme">
:root{{ --bg:{BG};--card:{CARD};--soft:{SOFT};--text:{TEXT};--muted:{MUTED};
       --line:{LINE};--accent:{ACC}; }}
html,body{{ background:{BG} !important; color:{TEXT} !important;
  -webkit-text-size-adjust:100% !important; width:100% !important; margin:0 !important; }}
/* 手机单列居中，杜绝横向滑动与右侧空白 */
.wrap,body>div[style*="max-width"],div[style*="1240px"],body>div{{
  max-width:100% !important; width:100% !important; margin:0 auto !important;
  padding:12px 14px 32px !important; }}
*{{
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif !important;
  box-sizing:border-box !important;
}}
canvas{{ max-width:100% !important; }}
.grid3,.summary{{ grid-template-columns:1fr !important; }}
@media(min-width:761px){{
  .grid3{{ grid-template-columns:repeat(3,minmax(0,1fr)) !important; }}
}}
table{{ max-width:100% !important; }}
/* 天气建议卡：三等分 td 改单列（只命中建议卡，不动指标区） */
td[width="33.33%"]{{ display:block !important; float:none !important;
  width:100% !important; max-width:100% !important; padding:0 0 10px !important; }}
/* 卡片内部改左右两栏，消除右侧大片空白、降低卡片高度 */
td[width="33.33%"] > div[style*="border"]{{
  display:grid !important; grid-template-columns:70px 1fr !important;
  column-gap:10px !important; align-items:center !important; padding:11px 13px !important; }}
/* 左栏：emoji / 标题 / 徽章 */
td[width="33.33%"] > div[style*="border"] > div:nth-child(1){{
  grid-column:1; grid-row:1; margin-top:0 !important; font-size:22px !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(2){{
  grid-column:1; grid-row:2; margin-top:1px !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(3){{
  grid-column:1; grid-row:3; margin-top:4px !important; justify-self:start; }}
/* 右栏：时段 / 说明 */
td[width="33.33%"] > div[style*="border"] > div:nth-child(4){{
  grid-column:2; grid-row:1 / span 2; margin-top:0 !important; align-self:end;
  white-space:nowrap !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(5){{
  grid-column:2; grid-row:3; margin-top:3px !important; }}
/* ETF 图表：隐藏与网格线重叠的操作提示文字（点击/缩放/平移功能保留） */
.card.zoomable .chartbox::after{{ content:none !important; display:none !important; }}
/* ETF 汇总数值等宽数字 */
.sumcard .v{{ font-variant-numeric:tabular-nums; }}
</style>
"""

JS = f"""
() => {{
  const BG='{BG}', CARD='{CARD}', SOFT='{SOFT}', TEXT='{TEXT}', MUTED='{MUTED}',
        LINE='{LINE}', ACC='{ACC}', ACC_TXT='{ACC_TXT}', POS='{POS}', NEG='{NEG}', AMBER='{AMBER}';
  function parse(c){{ if(!c)return null; const m=c.match(/rgba?\\(\\s*(\\d+)[,\\s]+(\\d+)[,\\s]+(\\d+)/);
    return m?[+m[1],+m[2],+m[3]]:null; }}
  function lum(r){{ return 0.299*r[0]+0.587*r[1]+0.114*r[2]; }}
  function neutral(r){{ return (Math.max(...r)-Math.min(...r))<45; }}
  function setBg(el,c){{ el.style.setProperty('background-color',c,'important'); }}
  function setFg(el,c){{ el.style.setProperty('color',c,'important'); }}
  const all=document.querySelectorAll('body,div,section,article,table,tr,td,th,span,p,h1,h2,h3,h4,li,ul,ol,b,strong,a,small,i,em');
  for(const el of all){{
    const cs=getComputedStyle(el);
    const bg=parse(cs.backgroundColor);
    const hasGrad=cs.backgroundImage && cs.backgroundImage.includes('gradient');
    // 背景：中性浅色 -> 卡片/柔和；保留渐变头图
    if(!hasGrad && bg && neutral(bg) && lum(bg)>200){{
      // 纯白大容器用 BG，小块用 CARD
      if(lum(bg)>250) setBg(el,BG); else setBg(el,CARD);
    }}
    // 文字：中性深色 -> 浅/次；彩色保留（红涨绿跌/橙徽章）
    const fg=parse(cs.color);
    if(fg && neutral(fg) && lum(fg)<130){{
      if(lum(fg)<80) setFg(el,TEXT); else setFg(el,MUTED);
    }}
    // 蓝色链接字（非语义色）在深色下收敛为次文字色，避免亮蓝跳色
    if(fg && !neutral(fg) && fg[2]>fg[0]+25 && fg[2]>fg[1]+15 && lum(fg)<200){{
      setFg(el,MUTED);
    }}
    // 边框：中性浅色 -> 深色（消除白边）
    const bc=parse(cs.borderTopColor)||parse(cs.borderLeftColor);
    if(bc && neutral(bc) && lum(bc)>200 && cs.borderTopWidth!=='0px'){{
      el.style.setProperty('border-color',LINE,'important');
    }}
  }}
  // 蓝色主按钮 -> 豆绿实心；白底次按钮 -> 幽灵描边
  document.querySelectorAll('a').forEach(a=>{{
    const cs=getComputedStyle(a); const bg=parse(cs.backgroundColor);
    if(bg && !neutral(bg) && bg[2]>bg[0] && bg[2]>bg[1]){{ // 蓝色系
      setBg(a,ACC); setFg(a,ACC_TXT);
      a.style.setProperty('border-color',ACC,'important');
    }} else if(bg && neutral(bg) && lum(bg)>230){{
      setBg(a,'transparent'); setFg(a,TEXT);
      a.style.setProperty('border','1px solid '+LINE,'important');
    }}
  }})
  // ETF 顶部汇总数值：流入红 / 流出绿（中国习惯），并统一字号
  document.querySelectorAll('.sumcard .v').forEach(v=>{{
    const t=v.textContent.trim();
    const neg=t.indexOf('-')>=0;
    setFg(v, neg ? NEG : POS);
    v.style.setProperty('font-weight','800','important');
  }})
  // 表格内 pos/neg 类确保红绿正确（防被换肤覆盖）
  document.querySelectorAll('.pos').forEach(el=>setFg(el,POS));
  document.querySelectorAll('.neg').forEach(el=>setFg(el,NEG));
  document.documentElement.style.setProperty('color-scheme','dark');
}}
"""

def render(name, src, need_js=True):
    html_path = os.path.join(OUT, f"_tmp_{name}.html")
    raw = open(os.path.join(BASE, src), encoding="utf-8").read()
    # 在 </head> 前或文档开头注入覆盖样式
    if "</head>" in raw:
        raw = raw.replace("</head>", OVERRIDE + "</head>", 1)
    else:
        raw = OVERRIDE + raw
    open(html_path, "w", encoding="utf-8").write(raw)
    out = os.path.join(OUT, f"real_{name}.png")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width":390,"height":844}, device_scale_factor=2,
                                is_mobile=True, has_touch=True)
        page.goto("file:///" + html_path.replace("\\","/"), wait_until="networkidle", timeout=60000)
        try: page.wait_for_timeout(2500)  # 等 Chart.js 渲染
        except: pass
        if need_js:
            page.evaluate(JS)
            page.wait_for_timeout(400)
        page.screenshot(path=out, full_page=True)
        browser.close()
    from PIL import Image
    im = Image.open(out)
    print(f"real_{name}.png", im.size, os.path.getsize(out))

if __name__ == "__main__":
    render("weather","weather.html")
    render("etf","etf.html")
    render("flight","flight.html")
