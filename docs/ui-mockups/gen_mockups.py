#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 3 套报告页 UI 设计稿（手机 mockup），供用户直观抉择。
仅生成图片，不改业务代码。"""
import os, subprocess, html

OUT = os.path.dirname(os.path.abspath(__file__))
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

THEMES = [
    dict(id="1", name="方案一 · 豆绿夜读（推荐）", tag="圆角16 · 描边卡片 · 豆绿强调 · 指标2×3",
         bg="#1B2024", card="#252B30", soft="#2E353B", text="#E2DDD2", muted="#B6B0A3",
         line="#3A4249", accent="#5FB89A", accentText="#12251D", pos="#FF6B6B", neg="#42C6A7",
         radius=16, cols=2, shadow="0 2px 10px rgba(0,0,0,.25)",
         hero="linear-gradient(135deg,#2C4A3F,#1B2024)", ghost=False),
    dict(id="2", name="方案二 · 深墨青绿（紧凑）", tag="圆角12 · 沉浸暗卡 · 冷青绿 · 指标3×2",
         bg="#14191D", card="#1D2429", soft="#242C32", text="#E6EBE9", muted="#98A5A6",
         line="#2B363C", accent="#2FB89A", accentText="#08221B", pos="#FF6B6B", neg="#3ED1A8",
         radius=12, cols=3, shadow="none",
         hero="linear-gradient(135deg,#173A33,#14191D)", ghost=False),
    dict(id="3", name="方案三 · 暖米纸感（柔和）", tag="圆角20 · 柔阴影 · 暖米强调 · 指标2×3",
         bg="#1B2024", card="#262C2A", soft="#303631", text="#EDE6D4", muted="#BCB4A3",
         line="#3D423A", accent="#CBBC8E", accentText="#2A2413", pos="#FF7B7B", neg="#5CC9A0",
         radius=20, cols=2, shadow="0 8px 20px rgba(0,0,0,.3)",
         hero="linear-gradient(135deg,#3B3A2C,#1B2024)", ghost=True),
]

TPL = r"""<!DOCTYPE html><html lang="zh"><head><meta charset="utf-8">
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#101418;font-family:"Microsoft YaHei","PingFang SC",sans-serif;
  color:#cfd6d4;padding:20px 24px 26px;-webkit-font-smoothing:antialiased}}
.stage-title{{font-size:17px;font-weight:700;color:#e8eeeb;margin-bottom:3px;letter-spacing:.5px}}
.stage-tag{{font-size:12px;color:#85918d;margin-bottom:18px}}
.row{{display:flex;gap:20px}}
.phone{{width:390px;height:880px;background:#05090b;border:6px solid #0a0f12;border-radius:46px;
  overflow:hidden;position:relative;box-shadow:0 18px 40px rgba(0,0,0,.5)}}
.screen{{width:100%;height:100%;background:__BG__;color:__TEXT__;display:flex;flex-direction:column;
  font-size:13px;position:relative}}
.status{{height:34px;display:flex;align-items:center;justify-content:space-between;padding:0 22px;
  font-size:12px;font-weight:700;color:__TEXT__}}
.status .icons{{font-size:11px;letter-spacing:1px}}
.topbar{{height:46px;display:flex;align-items:center;justify-content:center;font-size:15px;
  font-weight:700;border-bottom:1px solid __LINE__}}
.tabs{{height:40px;display:flex;border-bottom:1px solid __LINE__}}
.tabs div{{flex:1;display:flex;align-items:center;justify-content:center;font-size:12px;color:__MUTED__}}
.tabs div.on{{color:__ACCENT__;font-weight:700;border-bottom:2px solid __ACCENT__}}
.scroll{{flex:1;overflow:hidden;padding:12px 12px 24px}}
.hero{{border-radius:__R__px;background:__HERO__;padding:16px 16px 15px;margin-bottom:12px;
  box-shadow:__SHADOW__}}
.hero .date{{font-size:11px;color:__MUTED__;margin-bottom:7px}}
.hero h1{{font-size:21px;line-height:1.25;margin-bottom:5px}}
.hero .sub{{font-size:12px;color:__MUTED__}}
.card{{background:__CARD__;border:__BORDER__;border-radius:__R__px;padding:13px 14px;
  margin-bottom:11px;box-shadow:__SHADOW__}}
.sec-t{{font-size:12px;font-weight:700;color:__MUTED__;letter-spacing:.5px;margin:2px 0 8px}}
.concl{{border-left:3px solid __ACCENT__;background:__CARD__;border-radius:__R__px;
  padding:12px 14px;margin-bottom:12px;box-shadow:__SHADOW__}}
.concl b{{font-size:13px}}
.concl p{{font-size:12px;color:__MUTED__;line-height:1.6;margin-top:5px}}
.metrics{{display:grid;grid-template-columns:repeat(__COLS__,1fr);gap:8px;margin-bottom:12px}}
.metric{{background:__CARD__;border:__BORDER__;border-radius:__R__px;padding:11px 6px;
  text-align:center;box-shadow:__SHADOW__}}
.metric .k{{font-size:11px;color:__MUTED__;margin-bottom:5px}}
.metric .v{{font-size:19px;font-weight:800;color:__TEXT__}}
.metric .v small{{font-size:11px;font-weight:500;color:__MUTED__;margin-left:1px}}
.advice{{display:flex;align-items:center;gap:11px;background:__CARD__;border:__BORDER__;
  border-radius:__R__px;padding:12px;margin-bottom:9px;box-shadow:__SHADOW__}}
.advice .ic{{width:38px;height:38px;border-radius:11px;background:__SOFT__;display:flex;
  align-items:center;justify-content:center;font-size:19px}}
.advice .bd{{flex:1}}
.advice .bd b{{font-size:13px}}
.advice .bd p{{font-size:11px;color:__MUTED__;margin-top:3px;line-height:1.45}}
.badge{{font-size:10px;padding:3px 8px;border-radius:9px;font-weight:700;white-space:nowrap}}
.b-ok{{background:rgba(63,193,155,.16);color:__NEG__}}
.b-warn{{background:rgba(232,161,58,.18);color:#E8A13A}}
.b-hot{{background:rgba(255,107,107,.16);color:__POS__}}
.summary{{display:grid;grid-template-columns:repeat(2,1fr);gap:9px;margin-bottom:12px}}
.sumcard{{border-radius:__R__px;padding:13px;box-shadow:__SHADOW__;color:#fff}}
.sumcard .k{{font-size:11px;opacity:.85}}
.sumcard .v{{font-size:20px;font-weight:800;margin-top:3px}}
.sumcard .p{{font-size:10px;opacity:.85;margin-top:2px}}
.s1{{background:linear-gradient(135deg,#2C4A6B,#1B3B57)}}
.s2{{background:linear-gradient(135deg,#3A3357,#24203D)}}
.s3{{background:linear-gradient(135deg,#2C4A3F,#1B352C)}}
.chart{{height:118px;display:flex;align-items:flex-end;gap:5px;padding:6px 2px 0;
  border-bottom:1px solid __LINE__}}
.chart .bar{{flex:1;border-radius:3px 3px 0 0;min-height:6px}}
.rowline{{display:flex;justify-content:space-between;align-items:center;padding:9px 0;
  border-bottom:1px solid __LINE__}}
.rowline:last-child{{border-bottom:none}}
.rowline .l b{{font-size:12px}}
.rowline .l p{{font-size:10px;color:__MUTED__;margin-top:2px}}
.rowline .r{{text-align:right;font-size:13px;font-weight:700}}
.price{{font-size:25px;font-weight:800;color:__ACCENT__}}
.price small{{font-size:11px;color:__MUTED__;font-weight:500}}
.btns{{display:flex;gap:8px;margin-top:12px}}
.btn{{flex:1;text-align:center;padding:9px 0;border-radius:10px;font-size:12px;font-weight:700}}
.btn-primary{{background:__ACCENT__;color:__ACCEPT__}}
.btn-ghost{{background:transparent;color:__TEXT__;border:1px solid __LINE__}}
.route{{display:flex;align-items:center;gap:8px;font-size:13px;font-weight:700;margin:9px 0}}
.route .arw{{color:__MUTED__;font-size:12px}}
.meta{{font-size:10px;color:__MUTED__;line-height:1.5;margin-top:6px}}
.dot{{display:inline-block;width:5px;height:5px;border-radius:50%;background:__ACCENT__;margin-right:5px}}
</style></head><body>
<div class="stage-title">__NAME__</div><div class="stage-tag">__TAG__</div>
<div class="row">
  <!-- 天气 -->
  <div class="phone"><div class="screen">
    <div class="status"><span>9:41</span><span class="icons">▮▮▮ ⌁ ▰</span></div>
    <div class="topbar">数据报告</div>
    <div class="tabs"><div class="on">天气日报</div><div>ETF 看板</div><div>机票监控</div></div>
    <div class="scroll">
      <div class="hero"><div class="date">2026年11月25日 周三 · 骑行点 / 居家点</div>
        <h1>多云转晴，午后适宜通风</h1><div class="sub">体感舒适 · 昼夜温差较大，注意添衣</div></div>
      <div class="concl"><b>一句话结论</b><p>13:00–16:00 有稳定通风窗口，骑行与晾晒条件良好；夜间转凉，敏感人群注意保暖。</p></div>
      <div class="metrics">
        __METRICS__
      </div>
      <div class="sec-t">今日建议</div>
      <div class="advice"><div class="ic">🚴</div><div class="bd"><b>骑行</b><p>14 点前后风力温和，路线干燥</p></div><span class="badge b-ok">适宜</span></div>
      <div class="advice"><div class="ic">🪟</div><div class="bd"><b>开窗通风</b><p>13–16 点窗口最佳，避开早晚高峰</p></div><span class="badge b-ok">适宜</span></div>
      <div class="advice"><div class="ic">🧺</div><div class="bd"><b>晾晒被子</b><p>紫外线中等，午后日照充足</p></div><span class="badge b-warn">谨慎</span></div>
    </div>
  </div></div>
  <!-- ETF -->
  <div class="phone"><div class="screen">
    <div class="status"><span>9:41</span><span class="icons">▮▮▮ ⌁ ▰</span></div>
    <div class="topbar">数据报告</div>
    <div class="tabs"><div>天气日报</div><div class="on">ETF 看板</div><div>机票监控</div></div>
    <div class="scroll">
      <div class="hero"><div class="date">行情/份额截至 11-24 · 数据已居中单列</div>
        <h1>ETF 合计看板</h1><div class="sub">沪深300合计 · 净申赎 / 融资余额 / 份额变化</div></div>
      <div class="summary">
        <div class="sumcard s1"><div class="k">近一周净申赎</div><div class="v">+77.36 亿</div><div class="p">红=流入</div></div>
        <div class="sumcard s2"><div class="k">近一月净申赎</div><div class="v" style="color:#FF9B9B">-274.83 亿</div><div class="p">绿=流出</div></div>
      </div>
      <div class="card"><div class="sec-t">净申赎净额（近15日）</div>
        <div class="chart">
          <div class="bar" style="height:42%;background:__POS__"></div><div class="bar" style="height:60%;background:__POS__"></div>
          <div class="bar" style="height:33%;background:__NEG__"></div><div class="bar" style="height:70%;background:__POS__"></div>
          <div class="bar" style="height:52%;background:__POS__"></div><div class="bar" style="height:28%;background:__NEG__"></div>
          <div class="bar" style="height:80%;background:__POS__"></div><div class="bar" style="height:45%;background:__POS__"></div>
          <div class="bar" style="height:62%;background:__POS__"></div><div class="bar" style="height:38%;background:__NEG__"></div>
          <div class="bar" style="height:55%;background:__POS__"></div><div class="bar" style="height:30%;background:__NEG__"></div>
        </div>
        <div class="meta"><span class="dot"></span>红涨绿跌 · 单位：亿元</div>
      </div>
      <div class="card"><div class="sec-t">重点标的</div>
        <div class="rowline"><div class="l"><b>沪深300ETF 510300</b><p>份额 3,494 亿 · 持仓比 82.76%</p></div><div class="r" style="color:__POS__">+2.31%</div></div>
        <div class="rowline"><div class="l"><b>上证50ETF 510050</b><p>份额 1,513 亿 · 持仓比 86.05%</p></div><div class="r" style="color:__NEG__">-0.84%</div></div>
        <div class="rowline"><div class="l"><b>中证500ETF 510500</b><p>份额 1,111 亿 · 持仓比 76.86%</p></div><div class="r" style="color:__POS__">+1.12%</div></div>
      </div>
    </div>
  </div></div>
  <!-- 机票 -->
  <div class="phone"><div class="screen">
    <div class="status"><span>9:41</span><span class="icons">▮▮▮ ⌁ ▰</span></div>
    <div class="topbar">数据报告</div>
    <div class="tabs"><div>天气日报</div><div>ETF 看板</div><div class="on">机票监控</div></div>
    <div class="scroll">
      <div class="hero"><div class="date">目标价监控 · 未命中静默</div>
        <h1>深圳 ⇄ 上海</h1><div class="sub">往返直飞 · 目标价 ≤ ¥1300</div></div>
      <div class="card">
        <div class="rowline" style="border:none;padding-top:2px"><div class="l"><b style="font-size:15px">01月15日 周四</b><p>18 天后出发 · 春秋航空 9C8931</p></div><span class="badge b-hot">立即购入</span></div>
        <div class="route"><span>深圳 SZX</span><span class="arw">→</span><span>上海 PVG</span></div>
        <div class="meta">去程 08:35–10:55 · 直飞 2h20m · 含税总价</div>
        <div class="price">¥1279 <small>含税</small></div>
        <div class="meta">票价 ¥1049 + 燃油 ¥230 · 低于目标价 ¥21</div>
        <div class="btns"><div class="btn btn-primary">去官网购票</div><div class="btn __GHOST__">携程比价</div></div>
      </div>
      <div class="card">
        <div class="rowline" style="border:none;padding-top:2px"><div class="l"><b style="font-size:15px">01月22日 周四</b><p>25 天后出发 · 东方航空 MU5332</p></div><span class="badge b-warn">可以关注</span></div>
        <div class="route"><span>深圳 SZX</span><span class="arw">→</span><span>上海 PVG</span></div>
        <div class="meta">去程 19:20–21:50 · 直飞 2h30m</div>
        <div class="price" style="color:__TEXT__">¥1420 <small>含税</small></div>
        <div class="btns"><div class="btn btn-primary">去官网购票</div><div class="btn __GHOST__">携程比价</div></div>
      </div>
      <div class="meta" style="text-align:center;margin-top:6px">无白边 · 卡片主题化 · 主次按钮协调</div>
    </div>
  </div></div>
</div></body></html>"""

METRICS = [
    ("气温", "26", "°C"), ("湿度", "68", "%"), ("紫外线", "中等", ""),
    ("风力", "2", "级"), ("空气", "优", ""), ("降水概率", "10", "%"),
]

def metrics_html(cols):
    cards = "".join(
        f'<div class="metric"><div class="k">{k}</div><div class="v">{v}<small>{u}</small></div></div>'
        for k, v, u in METRICS)
    return cards

def render(t):
    border = "none" if t["id"] == "2" else f'1px solid {t["line"]}'
    ghost = "btn-ghost" if t["ghost"] else "btn-ghost"
    mp = {
        "__NAME__": t["name"], "__TAG__": t["tag"], "__BG__": t["bg"], "__CARD__": t["card"],
        "__SOFT__": t["soft"], "__TEXT__": t["text"], "__MUTED__": t["muted"], "__LINE__": t["line"],
        "__ACCENT__": t["accent"], "__ACCEPT__": t["accentText"], "__POS__": t["pos"], "__NEG__": t["neg"],
        "__R__": str(t["radius"]), "__COLS__": str(t["cols"]), "__SHADOW__": t["shadow"],
        "__HERO__": t["hero"], "__BORDER__": border, "__GHOST__": ghost,
        "__METRICS__": metrics_html(t["cols"]),
    }
    s = TPL
    for k, v in mp.items():
        s = s.replace(k, v)
    return s

def main():
    for t in THEMES:
        hp = os.path.join(OUT, f"plan{t['id']}.html")
        pp = os.path.join(OUT, f"plan{t['id']}.png")
        with open(hp, "w", encoding="utf-8") as f:
            f.write(render(t))
        cmd = [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--force-device-scale-factor=2", "--no-first-run", "--no-default-browser-check",
               f"--user-data-dir={os.path.join(OUT, 'edge_profile_'+t['id'])}",
               "--window-size=1250,985", f"--screenshot={pp}", "file:///" + hp.replace("\\", "/")]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        print(f"plan{t['id']}:", "OK" if os.path.exists(pp) else "FAIL", 
              os.path.getsize(pp) if os.path.exists(pp) else "", r.returncode)
        if r.returncode and not os.path.exists(pp):
            print(r.stderr[-800:])

if __name__ == "__main__":
    main()
