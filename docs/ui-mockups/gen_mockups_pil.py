#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 PIL 直接绘制 3 套报告页 UI 设计稿（手机 mockup），供直观抉择。仅生成图片。"""
import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.dirname(os.path.abspath(__file__))
FR = "C:/Windows/Fonts/msyh.ttc"
FB = "C:/Windows/Fonts/msyhbd.ttc"
_fc = {}
def F(size, bold=False):
    key = (size, bold)
    if key not in _fc:
        _fc[key] = ImageFont.truetype(FB if bold else FR, size)
    return _fc[key]

THEMES = [
  dict(id="1", name="方案一 · 豆绿夜读（推荐）", tag="圆角16 · 描边卡片 · 豆绿强调 · 指标 2×3",
    bg="#1B2024", card="#252B30", soft="#2E353B", text="#E2DDD2", muted="#B6B0A3",
    line="#3A4249", accent="#5FB89A", accTxt="#12251D", pos="#FF6B6B", neg="#42C6A7",
    r=32, cols=2, shadow=False, hero=("#2C4A3F","#1B2024"), ghost=False),
  dict(id="2", name="方案二 · 深墨青绿（紧凑）", tag="圆角12 · 沉浸暗卡 · 冷青绿 · 指标 3×2",
    bg="#14191D", card="#1D2429", soft="#242C32", text="#E6EBE9", muted="#98A5A6",
    line="#2B363C", accent="#2FB89A", accTxt="#08221B", pos="#FF6B6B", neg="#3ED1A8",
    r=24, cols=3, shadow=False, hero=("#173A33","#14191D"), ghost=False),
  dict(id="3", name="方案三 · 暖米纸感（柔和）", tag="圆角20 · 柔和阴影 · 暖米强调 · 指标 2×3",
    bg="#1B2024", card="#262C2A", soft="#303631", text="#EDE6D4", muted="#BCB4A3",
    line="#3D423A", accent="#CBBC8E", accTxt="#2A2413", pos="#FF7B7B", neg="#5CC9A0",
    r=40, cols=2, shadow=True, hero=("#3B3A2C","#1B2024"), ghost=True),
]

def rgb(h):
    h = h.lstrip('#'); return tuple(int(h[i:i+2],16) for i in (0,2,4))

def blend(c1, c2, t):
    a, b = rgb(c1), rgb(c2)
    return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))

def rr(d, box, r, fill=None, outline=None, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)

W, H = 2500, 1990
PX = 48; GAP = 40; PW = 780; PH = 1784; TOP = 118

def vgrad(d, box, c1, c2, r):
    x1,y1,x2,y2 = box
    for y in range(y1, y2):
        t = (y-y1)/max(1,(y2-y1))
        d.line([(x1,y),(x2,y)], fill=blend(c1,c2,t))
    # 圆角遮罩
    m = Image.new("L",(W,H),0); md=ImageDraw.Draw(m)
    md.rounded_rectangle(box, radius=r, fill=255)
    base = d._image if hasattr(d,'_image') else None

def text(d, xy, s, size, color, bold=False, anchor=None):
    d.text(xy, s, font=F(size,bold), fill=rgb(color) if isinstance(color,str) else color, anchor=anchor)

def phone_frame(d, ox, oy, t):
    # 阴影 + 机身
    rr(d, (ox+8,oy+14,ox+PW+8,oy+PH+14), 100, fill=(6,10,12))
    rr(d, (ox,oy,ox+PW,oy+PH), 96, fill="#05090B", outline="#12181C", width=3)
    sx, sy, sw, sh = ox+10, oy+10, PW-20, PH-20
    rr(d, (sx,sy,sx+sw,sy+sh), 86, fill=t["bg"])
    return sx, sy, sw, sh

def header(d, x, y, w, t, tab):
    # 状态栏
    text(d,(x+44,y+30),"9:41",26,t["text"],True)
    text(d,(x+w-200,y+30),"▮▮▮  ⌁  ▰",24,t["muted"])
    # 顶栏
    text(d,(x+w//2,y+96),"数据报告",32,t["text"],True,anchor="mm")
    d.line([(x,y+140),(x+w,y+140)],fill=rgb(t["line"]),width=2)
    # tabs
    tabs=["天气日报","ETF 看板","机票监控"]
    for i,lbl in enumerate(tabs):
        cx=x+w//6*(2*i+1)
        on = (i==tab)
        text(d,(cx,y+186),lbl,26,t["accent"] if on else t["muted"],on,anchor="mm")
        if on:
            rr(d,(cx-56,y+214,cx+56,y+218),3,fill=t["accent"])
    return y+236

def card_base(d, box, t, shadow=False):
    if shadow or t["shadow"]:
        rr(d,(box[0]+4,box[1]+8,box[2]+4,box[3]+8),t["r"],fill=(0,0,0))
    rr(d,box,t["r"],fill=t["card"],outline=None if t["id"]=="2" else t["line"],width=2)

def hero(d,x,y,w,t,date,title,sub):
    h=196
    d.rounded_rectangle((x,y,x+w,y+h),radius=t["r"],fill=rgb(t["hero"][0]))
    for yy in range(y,y+h):
        tt=(yy-y)/h
        d.line([(x,yy),(x+w,yy)],fill=blend(t["hero"][0],t["hero"][1],tt))
    # 圆角遮罩用背景四角覆盖
    text(d,(x+32,y+30),date,24,t["muted"])
    text(d,(x+32,y+74),title,44,t["text"],True)
    text(d,(x+32,y+138),sub,26,t["muted"])
    return y+h+22

def conclusion(d,x,y,w,t):
    h=150
    card_base(d,(x,y,x+w,y+h),t)
    rr(d,(x,y+16,x+8,y+h-16),4,fill=t["accent"])
    text(d,(x+34,y+26),"一句话结论",28,t["text"],True)
    text(d,(x+34,y+70),"13:00–16:00 有稳定通风窗口，",26,t["muted"])
    text(d,(x+34,y+106),"骑行与晾晒条件良好。",26,t["muted"])
    return y+h+20

def metrics(d,x,y,w,t):
    cols=t["cols"]; gap=16
    cw=(w-gap*(cols-1))//cols
    data=[("气温","26","°C"),("湿度","68","%"),("紫外线","中等",""),
          ("风力","2","级"),("空气","优",""),("降水","10","%")]
    rows=(len(data)+cols-1)//cols
    ch=112
    for i,(k,v,u) in enumerate(data):
        r,c=divmod(i,cols)
        bx=x+c*(cw+gap); by=y+r*(ch+gap)
        card_base(d,(bx,by,bx+cw,by+ch),t)
        text(d,(bx+cw//2,by+34),k,24,t["muted"],anchor="mm")
        text(d,(bx+cw//2,by+78),v+u,38,t["text"],True,anchor="mm")
    return y+rows*(ch+gap)+10

def advice(d,x,y,w,t,icon,title,desc,badge,bcolor):
    h=124
    card_base(d,(x,y,x+w,y+h),t)
    rr(d,(x+22,y+24,x+94,y+96),22,fill=t["soft"])
    text(d,(x+58,y+60),icon,38,t["text"],True,anchor="mm")
    text(d,(x+116,y+34),title,28,t["text"],True)
    text(d,(x+116,y+74),desc,23,t["muted"])
    tw=74
    rr(d,(x+w-tw-22,y+42,x+w-22,y+84),21,fill=blend(t["bg"],bcolor,0.18))
    text(d,(x+w-tw//2-22,y+63),badge,23,bcolor,True,anchor="mm")
    return y+h+16

def sec(d,x,y,s,t):
    text(d,(x,y),s,25,t["muted"],True); return y+38

def draw_weather(d,x,y,w,t,tab):
    y=header(d,x,y,w,t,tab)
    y=hero(d,x,y,w,t,"2026年11月25日 周三 · 骑行点 / 居家点",
           "多云转晴，午后适宜通风","体感舒适 · 昼夜温差较大，注意添衣")
    y=conclusion(d,x,y,w,t)
    y=metrics(d,x,y,w,t)
    y=sec(d,x,y,"今日建议",t)
    y=advice(d,x,y,w,t,"骑","骑行","14 点前后风力温和，路线干燥","适宜",t["neg"])
    y=advice(d,x,y,w,t,"窗","开窗通风","13–16 点窗口最佳,避开高峰","适宜",t["neg"])
    y=advice(d,x,y,w,t,"晒","晾晒被子","紫外线中等,午后日照充足","谨慎","#E8A13A")

def sumcard(d,box,c1,c2,k,v,p,pcolor=None):
    x1,y1,x2,y2=box
    d.rounded_rectangle(box,radius=28,fill=rgb(c1))
    for yy in range(y1,y2):
        tt=(yy-y1)/(y2-y1)
        d.line([(x1,yy),(x2,yy)],fill=blend(c1,c2,tt))
    text(d,(x1+28,y1+30),k,25,"#FFFFFF")
    text(d,(x1+28,y1+76),v,42,pcolor or "#FFFFFF",True)
    text(d,(x1+28,y1+134),p,22,"#D8DEE6")

def draw_etf(d,x,y,w,t,tab):
    y=header(d,x,y,w,t,tab)
    y=hero(d,x,y,w,t,"行情/份额截至 11-24 · 已居中单列","ETF 合计看板",
           "沪深300合计 · 净申赎 / 融资余额 / 份额变化")
    gap=18; cw=(w-gap)//2; ch=176
    sumcard(d,(x,y,x+cw,y+ch),"#2C4A6B","#1B3B57","近一周净申赎","+77.36 亿","红 = 流入")
    sumcard(d,(x+cw+gap,y,x+w,y+ch),"#3A3357","#24203D","近一月净申赎","-274.83 亿","绿 = 流出",t["neg"])
    y+=ch+22
    # 图表卡
    bh=300
    card_base(d,(x,y,x+w,y+bh),t)
    text(d,(x+28,y+26),"净申赎净额（近15日 · 亿元）",25,t["muted"],True)
    bars=[(42,t["pos"]),(60,t["pos"]),(33,t["neg"]),(70,t["pos"]),(52,t["pos"]),
          (28,t["neg"]),(80,t["pos"]),(45,t["pos"]),(62,t["pos"]),(38,t["neg"]),
          (55,t["pos"]),(30,t["neg"])]
    bx=x+34; bw=(w-68)//len(bars); by=y+bh-40
    for i,(hgt,c) in enumerate(bars):
        hh=int(hgt*1.9)
        rr(d,(bx+i*bw,by-hh,bx+i*bw+bw-8,by),6,fill=c)
    d.line([(x+34,by),(x+w-34,by)],fill=rgb(t["line"]),width=2)
    text(d,(x+34,y+bh-24),"● 红涨绿跌",22,t["muted"])
    y+=bh+22
    # 列表卡
    bh=250
    card_base(d,(x,y,x+w,y+bh),t)
    rows=[("沪深300ETF 510300","份额 3,494 亿 · 持仓比 82.76%","+2.31%",t["pos"]),
          ("上证50ETF 510050","份额 1,513 亿 · 持仓比 86.05%","-0.84%",t["neg"]),
          ("中证500ETF 510500","份额 1,111 亿 · 持仓比 76.86%","+1.12%",t["pos"])]
    for i,(nm,sub,pc,c) in enumerate(rows):
        ry=y+30+i*72
        text(d,(x+28,ry),nm,26,t["text"],True)
        text(d,(x+28,ry+36),sub,21,t["muted"])
        text(d,(x+w-34,ry+16),pc,28,c,True,anchor="ra")
        if i<2: d.line([(x+28,ry+64),(x+w-28,ry+64)],fill=rgb(t["line"]),width=2)

def flight_card(d,x,y,w,t,date,days,airline,flight,time,price,note,badge,bcolor,btns):
    h=384
    card_base(d,(x,y,x+w,y+h),t)
    text(d,(x+28,y+26),date,30,t["text"],True)
    text(d,(x+28,y+68),f"{days} · {airline} {flight}",23,t["muted"])
    tw=112
    rr(d,(x+w-tw-28,y+28,x+w-28,y+74),24,fill=blend(t["bg"],bcolor,0.18))
    text(d,(x+w-tw//2-28,y+51),badge,23,bcolor,True,anchor="mm")
    text(d,(x+28,y+112),"深圳 SZX",28,t["text"],True)
    text(d,(x+250,y+112),"→",28,t["muted"])
    text(d,(x+330,y+112),"上海 PVG",28,t["text"],True)
    text(d,(x+28,y+156),time,23,t["muted"])
    text(d,(x+28,y+205),f"¥{price}",50,t["accent"],True)
    text(d,(x+220,y+222),"含税总价",22,t["muted"])
    text(d,(x+28,y+268),note,20,t["muted"])
    bw=(w-76)//2
    rr(d,(x+28,y+h-62,x+28+bw,y+h-14),20,fill=t["accent"])
    text(d,(x+28+bw//2,y+h-38),btns[0],25,t["accTxt"],True,anchor="mm")
    rr(d,(x+48+bw,y+h-62,x+w-28,y+h-14),20,fill=None if t["ghost"] else t["soft"],
       outline=t["line"],width=2)
    text(d,(x+48+bw+bw//2,y+h-38),btns[1],25,t["text"],True,anchor="mm")
    return y+h+22

def draw_flight(d,x,y,w,t,tab):
    y=header(d,x,y,w,t,tab)
    y=hero(d,x,y,w,t,"目标价监控 · 未命中静默","深圳 ⇄ 上海",
           "往返直飞 · 目标价 ≤ ¥1300")
    y=flight_card(d,x,y,w,t,"01月15日 周四","18 天后出发","春秋航空","9C8931",
        "去程 08:35–10:55 · 直飞 2h20m","1279","票价 ¥1049 + 燃油 ¥230 · 低于目标价 ¥21",
        "立即购入",t["pos"],("去官网购票","携程比价"))
    y=flight_card(d,x,y,w,t,"01月22日 周四","25 天后出发","东方航空","MU5332",
        "去程 19:20–21:50 · 直飞 2h30m","1420","票价 ¥1190 + 燃油 ¥230 · 高于目标价 ¥120",
        "可以关注","#E8A13A",("去官网购票","携程比价"))

def render(t):
    img=Image.new("RGB",(W,H),rgb("#101418"))
    d=ImageDraw.Draw(img)
    text(d,(PX,44),t["name"],40,"#EDF2EF",True)
    text(d,(PX,86),t["tag"],26,"#85918D")
    tabs=[draw_weather,draw_etf,draw_flight]
    for i,fn in enumerate(tabs):
        ox=PX+i*(PW+GAP)
        sx,sy,sw,sh=phone_frame(d,ox,TOP,t)
        # 屏幕裁剪区（内容不越界）
        fn(d,sx,sy,sw,t,i)
    p=os.path.join(OUT,f"plan{t['id']}.png")
    img.save(p)
    print(p, os.path.getsize(p))

for t in THEMES:
    render(t)
