#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ETF 报告「更新时间」上下间隙预览 + 量测（2026-12-10 用户实测）。

用户反馈：ETF 页「更新时间」与上方 tab 间隙合理，但与下方标题「ETF 合计
看板数据报告」间隙过大，要求上下一致。

实机 = 云端 etf.html（含 <div id="hd-stamp">更新时间…） + report_theme
注入 CSS（.wrap padding-top:12px 造成下间隙比上间隙多 12px）。
本脚本渲染三层叠加后的真实 ETF 页，量【字形墨迹】间隙，出 A/B/C 三版预览。

用法：
  python tools/etf_stamp_gap_preview.py            # 出三版 PNG + 量测
  python tools/etf_stamp_gap_preview.py --only gaps # 只量当前间隙
输出目录：
  C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/审稿_ETF更新时间间隙_20261210/
"""
import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/scripts/shared"))
import report_theme  # noqa: E402

# 云端 etf.html 已 finalize（含完整 CSS，含 #hd-stamp 6.5px 规则）但无戳 div；
# 戳由 stamp_update_time 在发布时注入。用它 + 注入戳 div = 实机真实结构。
REPORT = ROOT / "backend/data/reports/etf.html"
OUTDIR = Path.home() / "WorkBuddy" / "2026-12-01-23-31-34" / "真预览_代码渲染" / "审稿_ETF更新时间间隙_20261210"
EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
STAMP = "2026-12-09 09:46"

# 三版候选：ETF 页 stamp 上下 padding。
# 实机根因：通用规则 body>div[style*="max-width"]{padding:12px 14px 32px} 覆盖了
# stamp 内联的 6px/2px，下 padding=32px + wrap 顶 12px → 下间隙远大于上间隙。
VARIANTS = {
    "A": ("原版(上12/下32)", ""),
    "B": ("改善(上13/下9)", "body>div#hd-stamp{padding:13px 14px 9px!important;}body>div#hd-stamp+.wrap{padding-top:0!important;}"),
    "C": ("对齐(上13/下4)", "body>div#hd-stamp{padding:13px 14px 4px!important;}body>div#hd-stamp+.wrap{padding-top:0!important;}"),
}

# 量字形墨迹：stamp 墨迹底 → h1 墨迹顶；tab 底(视口顶) → stamp 墨迹顶
MEASURE_JS = """()=>{
  const stamp=document.getElementById('hd-stamp');
  if(!stamp) return {error:'no #hd-stamp'};
  const h1=document.querySelector('.wrap header.top h1');
  const tr=document.createRange(); tr.selectNodeContents(stamp);
  const box=tr.getBoundingClientRect();
  const cs=getComputedStyle(stamp), cv=document.createElement('canvas').getContext('2d');
  cv.font=cs.font; const m=cv.measureText(stamp.textContent);
  const half=(box.height-m.fontBoundingBoxAscent-m.fontBoundingBoxDescent)/2;
  const baseline=box.top+half+m.fontBoundingBoxAscent;
  const inkBot=baseline+m.actualBoundingBoxDescent;
  const inkTop=baseline-m.actualBoundingBoxAscent;
  const hr=document.createRange(); hr.selectNodeContents(h1);
  const hbox=hr.getBoundingClientRect();
  const hcs=getComputedStyle(h1), hcv=document.createElement('canvas').getContext('2d');
  hcv.font=hcs.font; const hm=hcv.measureText(h1.textContent);
  const hhalf=(hbox.height-hm.fontBoundingBoxAscent-hm.fontBoundingBoxDescent)/2;
  const hbaseline=hbox.top+hhalf+hm.fontBoundingBoxAscent;
  const hInkTop=hbaseline-hm.actualBoundingBoxAscent;
  return {stampInkTop:inkTop.toFixed(1),
          gapDown:(hInkTop-inkBot).toFixed(1),
          gapUp:(inkTop-0).toFixed(1),
          wrapPadTop:getComputedStyle(document.querySelector('.wrap')).paddingTop};
}"""


def build_html(extra_css: str) -> str:
    import re
    raw = REPORT.read_text(encoding="utf-8")
    # 云端报告已 finalize（含 #hd-stamp CSS），但无戳 div。模拟 stamp_update_time
    # 在 <body> 后插入标准戳 div —— 与实机结构一致（戳 div 是 body 第一个子元素）。
    stamp_div = ('<div id="hd-stamp" style="max-width:640px;margin:0 auto;'
                 'padding:6px 12px 2px;font-size:13px;color:#888;">'
                 '更新时间：%s</div>' % STAMP)
    if 'id="hd-stamp"' not in raw:
        raw = re.sub(r'(<body[^>]*>)', r'\1' + stamp_div, raw, count=1)
    out = raw
    if extra_css:
        # 插到 </head> 前（最后注入，优先级最高），确保覆盖通用 !important 规则
        rule = "<style>" + extra_css + "</style>"
        out = out.replace("</head>", rule + "</head>", 1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["gaps"], help="只量当前间隙不出图")
    args = ap.parse_args()
    with sync_playwright() as p:
        br = p.chromium.launch(executable_path=EDGE, headless=True)
        page = br.new_page(viewport={"width": 411, "height": 900}, device_scale_factor=2)
        if args.only == "gaps":
            page.set_content(build_html(""), wait_until="load")
            print("[etf-gap] 当前实机间隙:", page.evaluate(MEASURE_JS))
            br.close()
            return
        OUTDIR.mkdir(parents=True, exist_ok=True)
        for tag, (name, css) in VARIANTS.items():
            page.set_content(build_html(css), wait_until="load")
            m = page.evaluate(MEASURE_JS)
            png = OUTDIR / ("etf_gap_%s.png" % tag)
            page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": 411, "height": 480})
            print("[etf-gap] %s %-14s %s -> %s" % (tag, name, m, png.name))
        br.close()


if __name__ == "__main__":
    main()
