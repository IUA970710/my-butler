#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气报告「注入后」真预览（2026-12-09 A159 沉淀）。

为什么需要它：
  实机报告页 = 后端报告 HTML + APP 注入 CSS（report_theme.py finalize）
             + 下拉刷新注入的实况秒更条（LiveWeatherInject.kt）。
  只渲染裸 HTML（旧 report_preview/render.py 的做法）会漏掉这三层，
  导致「预览≠实机」反复复发——用户 2026-12-09 明确指出的根因。
  本脚本渲染三层叠加后的真实页面，与实机同源。

用法：
  python tools/quick_report_preview.py             # 默认天气报告
  python tools/quick_report_preview.py --only gaps # 只量间隙，不出图

输出：
  C:/Users/MyUser/WorkBuddy/2026-12-01-23-31-34/真预览_代码渲染/Report_weather_full_injected.png

同步约束：INJECT_JS 与 LiveWeatherInject.inject 的样式/文案同源；改其一必须改其二。
"""
import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "backend/data/reports/weather.html"
OUT = Path.home() / "WorkBuddy" / "2026-12-01-23-31-34" / "真预览_代码渲染" / "Report_weather_full_injected.png"
EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"

# 与 LiveWeatherInject.inject 同源（样式串 + 四行文案）。仅示例数值，排版为准。
INJECT_JS = r"""(function(){
var old=document.getElementById('hd-live-strip');
if(!old){old=document.createElement('div');old.id='hd-live-strip';
 document.body.insertBefore(old,document.body.firstChild);}
old.setAttribute('style','max-width:640px;margin:0 auto;padding:22px 14px 22px;'+
 'background:#252B30;color:#E2DDD2;border-radius:8px;'+
 'border:1px solid #2FB89A;font-size:12px;line-height:1.7;');
old.innerHTML='<div style="font-weight:700;color:#2FB89A;margin-bottom:3px;">'+
  '实况秒更 · 17:46</div>'+
 '<div>居家点 气温 17.9℃（体感 16℃） · 湿度 88%</div>'+
 '<div>骑行点 十分钟平均风 7.5 m/s（4 级）</div>'+
 '<div style="color:#B6B0A3;">AQI 8 · 观测 2026-12-09 17:35:00 · 广东气象 gd121</div>';
})()"""

MEASURE_JS = """()=>{
  const q=s=>document.querySelector(s), rect=s=>q(s).getBoundingClientRect();
  // A162 用户澄清：下边界是【墨绿色工作区上边缘】（内层卡片 table 顶），
  // 不是下面的亮绿头图 td[bgcolor="#2FB89A"]；认错边界会一直"修了却仍偏下"。
  const strip=rect('#hd-live-strip');
  const card=rect('table[data-hd-report="weather"] table');
  const stripEl=q('#hd-live-strip');
  // 实况条四行文字的 line box（第一行顶 ~ 最后一行底）
  const rows=[...stripEl.children].map(d=>d.getBoundingClientRect());
  const inkTop=rows[0].top, inkBot=rows[rows.length-1].bottom;
  // 更新时间戳：量【字形墨迹】。Range 行盒上下留白不等，行盒 14/14 时
  // 真实字形却上17.5/下15.5，曾骗过脚本假绿、用户肉眼仍见偏下。
  const stamp=q('#hd-stamp'), range=document.createRange();
  range.selectNodeContents(stamp); const tr=range.getBoundingClientRect();
  const cs=getComputedStyle(stamp), cv=document.createElement('canvas').getContext('2d');
  cv.font=cs.font; const m=cv.measureText(stamp.textContent);
  const half=(tr.height-m.fontBoundingBoxAscent-m.fontBoundingBoxDescent)/2;
  const baseline=tr.top+half+m.fontBoundingBoxAscent;
  const stampInkTop=baseline-m.actualBoundingBoxAscent;
  const stampInkBottom=baseline+m.actualBoundingBoxDescent;
  return {stripInkTop:(inkTop-strip.top).toFixed(1),
          stripInkBottom:(strip.bottom-inkBot).toFixed(1),
          stampGapUp:(stampInkTop-strip.bottom).toFixed(1),
          stampGapDown:(card.top-stampInkBottom).toFixed(1),
          stripMarginTop:getComputedStyle(stripEl).marginTop};
}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["gaps"], help="只量间隙不出图")
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=EDGE, headless=True)
        page = browser.new_page(viewport={"width": 411, "height": 900}, device_scale_factor=2)
        page.goto(REPORT.resolve().as_uri(), wait_until="load")
        page.evaluate(INJECT_JS)
        m = page.evaluate(MEASURE_JS)
        browser.close()
    print("[report-preview] 间隙:", m)
    # A161 验收：实况四行文字框内上下居中、更新时间上下间隙相等、tab 留 14px
    assert m["stripMarginTop"] == "14px", "实况条与 tab 行间隙应为 14px"
    assert abs(float(m["stripInkTop"]) - float(m["stripInkBottom"])) <= 1.5, \
        "实况四行文字应相对绿框上下居中"
    assert abs(float(m["stampGapUp"]) - float(m["stampGapDown"])) <= 1.5, \
        "更新时间应相对上方实况条与下方卡片顶上下居中"
    if args.only == "gaps":
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=EDGE, headless=True)
        page = browser.new_page(viewport={"width": 411, "height": 900}, device_scale_factor=2)
        page.goto(REPORT.resolve().as_uri(), wait_until="load")
        page.evaluate(INJECT_JS)
        page.screenshot(path=str(OUT), clip={"x": 0, "y": 0, "width": 411, "height": 700})
        browser.close()
    print("[report-preview] OK", OUT.name, OUT.stat().st_size, "B")


if __name__ == "__main__":
    main()
