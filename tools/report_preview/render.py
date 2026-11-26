#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用报告手机设计稿渲染器（可复用管线）。

用法：
  python render.py <报告.html> <输出.png> [--theme ink|bean] [--width 390]

能力（本次踩坑沉淀，全部参数化）：
  1. 注入 viewport meta —— 消除机票"右侧留白"（缺 viewport 按 980px 缩放）
  2. 手机单列居中 —— 消除横向滑动、框不对齐
  3. 建议卡三等分 td 单列 + 内部左右两栏 —— 消除"框内右边空"
  4. DOM 换肤 —— 中性浅色背景/文字转深色，保留渐变头图与红涨绿跌
  5. 红涨绿跌着色 —— 汇总卡/表格数值按正负着色（中国习惯）
  6. 蓝色链接字收敛 —— 消除深色背景亮蓝跳色
  7. 隐藏图表操作提示伪元素 —— 消除文字与网格线重叠
  8. 按钮换肤 —— 蓝色实心→主题色，白底→幽灵描边

依赖：pip install playwright && python -m playwright install chromium
"""
import argparse
import os
import sys
from playwright.sync_api import sync_playwright
from themes import get

HERE = os.path.dirname(os.path.abspath(__file__))


def build_css(t):
    return f"""
<meta name="viewport" content="width=device-width,initial-scale=1">
<style id="preview-theme">
:root{{ --bg:{t['BG']};--card:{t['CARD']};--soft:{t['SOFT']};--text:{t['TEXT']};
       --muted:{t['MUTED']};--line:{t['LINE']};--accent:{t['ACC']}; }}
html,body{{ background:{t['BG']} !important; color:{t['TEXT']} !important;
  -webkit-text-size-adjust:100% !important; width:100% !important; margin:0 !important; }}
.wrap,body>div[style*="max-width"],div[style*="1240px"],body>div{{
  max-width:100% !important; width:100% !important; margin:0 auto !important;
  padding:12px 14px 32px !important; }}
*{{ font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif !important;
  box-sizing:border-box !important; }}
canvas{{ max-width:100% !important; }}
table{{ max-width:100% !important; }}
/* 建议卡：三等分 td 单列 + 内部左右两栏 */
td[width="33.33%"]{{ display:block !important; float:none !important;
  width:100% !important; max-width:100% !important; padding:0 0 10px !important; }}
td[width="33.33%"] > div[style*="border"]{{
  display:grid !important; grid-template-columns:70px 1fr !important;
  column-gap:10px !important; align-items:center !important; padding:11px 13px !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(1){{ grid-column:1; grid-row:1; margin-top:0 !important; font-size:22px !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(2){{ grid-column:1; grid-row:2; margin-top:1px !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(3){{ grid-column:1; grid-row:3; margin-top:4px !important; justify-self:start; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(4){{ grid-column:2; grid-row:1 / span 2; margin-top:0 !important; align-self:end; white-space:nowrap !important; }}
td[width="33.33%"] > div[style*="border"] > div:nth-child(5){{ grid-column:2; grid-row:3; margin-top:3px !important; }}
/* 隐藏图表操作提示伪元素（功能保留，仅去文字） */
.card.zoomable .chartbox::after{{ content:none !important; display:none !important; }}
.sumcard .v{{ font-variant-numeric:tabular-nums; }}
</style>
"""


def build_js(t):
    return f"""
() => {{
  const BG='{t['BG']}', CARD='{t['CARD']}', TEXT='{t['TEXT']}', MUTED='{t['MUTED']}',
        LINE='{t['LINE']}', ACC='{t['ACC']}', ACC_TXT='{t['ACC_TXT']}',
        POS='{t['POS']}', NEG='{t['NEG']}';
  const parse=c=>{{ if(!c)return null; const m=c.match(/rgba?\\(\\s*(\\d+)[,\\s]+(\\d+)[,\\s]+(\\d+)/); return m?[+m[1],+m[2],+m[3]]:null; }};
  const lum=r=>0.299*r[0]+0.587*r[1]+0.114*r[2];
  const neutral=r=>(Math.max(...r)-Math.min(...r))<45;
  const setBg=(el,c)=>el.style.setProperty('background-color',c,'important');
  const setFg=(el,c)=>el.style.setProperty('color',c,'important');
  const all=document.querySelectorAll('body,div,section,article,table,tr,td,th,span,p,h1,h2,h3,h4,li,ul,ol,b,strong,a,small,i,em');
  for(const el of all){{
    const cs=getComputedStyle(el);
    const bg=parse(cs.backgroundColor);
    const hasGrad=cs.backgroundImage && cs.backgroundImage.includes('gradient');
    if(!hasGrad && bg && neutral(bg) && lum(bg)>200) setBg(el, lum(bg)>250?BG:CARD);
    const fg=parse(cs.color);
    if(fg && neutral(fg) && lum(fg)<130) setFg(el, lum(fg)<80?TEXT:MUTED);
    if(fg && !neutral(fg) && fg[2]>fg[0]+25 && fg[2]>fg[1]+15 && lum(fg)<200) setFg(el,MUTED);
    const bc=parse(cs.borderTopColor)||parse(cs.borderLeftColor);
    if(bc && neutral(bc) && lum(bc)>200 && cs.borderTopWidth!=='0px') el.style.setProperty('border-color',LINE,'important');
  }}
  document.querySelectorAll('a').forEach(a=>{{
    const bg=parse(getComputedStyle(a).backgroundColor);
    if(bg && !neutral(bg) && bg[2]>bg[0] && bg[2]>bg[1]){{ setBg(a,ACC); setFg(a,ACC_TXT); a.style.setProperty('border-color',ACC,'important'); }}
    else if(bg && neutral(bg) && lum(bg)>230){{ setBg(a,'transparent'); setFg(a,TEXT); a.style.setProperty('border','1px solid '+LINE,'important'); }}
  }});
  // 红涨绿跌（中国习惯）
  document.querySelectorAll('.sumcard .v').forEach(v=>{{
    setFg(v, v.textContent.trim().indexOf('-')>=0 ? NEG : POS);
    v.style.setProperty('font-weight','800','important');
  }});
  document.querySelectorAll('.pos').forEach(el=>setFg(el,POS));
  document.querySelectorAll('.neg').forEach(el=>setFg(el,NEG));
  document.documentElement.style.setProperty('color-scheme','dark');
}}
"""


def render(src, out, theme_key="ink", width=390):
    t = get(theme_key)
    raw = open(src, encoding="utf-8").read()
    css = build_css(t)
    raw = raw.replace("</head>", css + "</head>", 1) if "</head>" in raw else css + raw
    tmp = os.path.join(HERE, "_preview_tmp.html")
    open(tmp, "w", encoding="utf-8").write(raw)
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page(viewport={"width": width, "height": 844}, device_scale_factor=2,
                        is_mobile=True, has_touch=True)
        pg.goto("file:///" + tmp.replace("\\", "/"), wait_until="networkidle", timeout=60000)
        pg.wait_for_timeout(2500)
        pg.evaluate(build_js(t))
        pg.wait_for_timeout(400)
        pg.screenshot(path=out, full_page=True)
        b.close()
    from PIL import Image
    print(f"OK -> {out}  {Image.open(out).size}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="报告 HTML -> 手机设计稿（可复用渲染管线）")
    ap.add_argument("src", help="报告 HTML 路径")
    ap.add_argument("out", help="输出 PNG 路径")
    ap.add_argument("--theme", default="ink", choices=["ink", "bean"], help="配色预设")
    ap.add_argument("--width", type=int, default=390, help="手机视口宽度")
    a = ap.parse_args()
    render(a.src, a.out, a.theme, a.width)
