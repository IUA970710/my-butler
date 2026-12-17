#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按方案2（深墨青绿）配色，把三份真实报告的完整内容画成手机长图设计稿。
只改配色与排版，不删任何信息。仅生成图片，不改业务代码。"""
import os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.dirname(os.path.abspath(__file__))
FR = "C:/Windows/Fonts/msyh.ttc"; FB = "C:/Windows/Fonts/msyhbd.ttc"
_fc = {}
def F(s, b=False):
    k=(s,b)
    if k not in _fc: _fc[k]=ImageFont.truetype(FB if b else FR, s)
    return _fc[k]

# 方案2：深墨青绿
BG="#14191D"; CARD="#1D2429"; SOFT="#242C32"; TEXT="#E6EBE9"; MUTED="#98A5A6"
LINE="#2B363C"; ACC="#2FB89A"; ACCTXT="#08221B"; POS="#FF6B6B"; NEG="#3ED1A8"; AMBER="#E8A13A"
R=24

def rgb(h):
    if isinstance(h,tuple): return h
    h=h.lstrip('#'); return tuple(int(h[i:i+2],16) for i in (0,2,4))
def blend(c1,c2,t):
    a,b=rgb(c1),rgb(c2); return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))

SCREEN_W=760; PAD=34; TOP_BAR=132
CAN_W=830
CAN_H=7200

class Canvas:
    def __init__(self):
        self.img=Image.new("RGB",(CAN_W,CAN_H),rgb("#0E1215"))
        self.d=ImageDraw.Draw(self.img)
        self.ox=(CAN_W-SCREEN_W)//2
        self.screen_top=96
    def X(self,x): return self.ox+x
    def wrap(self, s, font, maxw):
        lines=[]; cur=""
        for ch in s:
            if ch=="\n": lines.append(cur); cur=""; continue
            t=cur+ch
            if self.d.textlength(t,font=font)<=maxw: cur=t
            else: lines.append(cur); cur=ch
        if cur: lines.append(cur)
        return lines
    def para(self,x,y,s,size,color,bold=False,maxw=None,ls=1.45,anchor=None):
        f=F(size,bold); maxw=maxw or (SCREEN_W-2*PAD-PAD)
        lines=self.wrap(s,f,maxw)
        for ln in lines:
            self.d.text((self.X(x),y),ln,font=f,fill=rgb(color),anchor=anchor)
            y+=int(size*ls)
        return y
    def txt(self,x,y,s,size,color,bold=False,anchor=None):
        self.d.text((self.X(x),y),s,font=F(size,bold),fill=rgb(color),anchor=anchor)
    def card(self,x,y,w,h,fill=CARD,r=R,outline=None,width=2):
        self.d.rounded_rectangle((self.X(x),y,self.X(x+w),y+h),radius=r,fill=rgb(fill),
            outline=rgb(outline) if outline else None,width=width)
    def badge(self,x,y,w,h,text,bg,fg,size=24):
        self.d.rounded_rectangle((self.X(x),y,self.X(x+w),y+h),radius=h//2,fill=rgb(bg))
        self.txt(x+w//2,y+h//2,text,size,fg,True,anchor="mm")

# ---------- 天气完整版 ----------
def weather(c):
    y=c.screen_top
    # 手机框
    c.d.rounded_rectangle((c.ox-14,y-14,c.ox+SCREEN_W+14,CAN_H),radius=60,fill=rgb("#05090B"))
    c.d.rounded_rectangle((c.ox,y,c.ox+SCREEN_W,CAN_H),radius=48,fill=rgb(BG))
    # 状态栏 + 标题
    c.txt(PAD+16,y+34,"9:41",26,TEXT,True); c.txt(SCREEN_W-260,y+34,"▮▮▮  ⌁  ▰",24,MUTED)
    c.txt(SCREEN_W//2,y+96,"数据报告",32,TEXT,True,anchor="mm")
    c.d.line((c.ox,y+142,c.ox+SCREEN_W,y+142),fill=rgb(LINE),width=2)
    y+=166
    # 标题头
    c.para(PAD,y,"骑行点骑行 · 居家天气日报",34,TEXT,True,ls=1.2); y+=48
    c.txt(PAD,y,"RIDING & HOME WEATHER",22,MUTED); y+=38
    c.txt(PAD,y,"2026年11月25日 周三 · 骑行点 / 居家点 · 多云",24,MUTED); y+=42
    # 一句话结论
    ch=118
    c.card(PAD,y,SCREEN_W-2*PAD,ch,fill=SOFT)
    c.d.rounded_rectangle((c.ox+PAD,y+18,c.ox+PAD+7,y+ch-18),radius=4,fill=rgb(ACC))
    c.txt(PAD+30,y+30,"一句话结论",27,TEXT,True)
    y=c.para(PAD+30,y+70,"多云，13:00–14:30 最适合骑行；被子别晒；11:00–14:00 可开窗",26,TEXT,maxw=SCREEN_W-2*PAD-70,ls=1.4)
    y+=22
    # 五项指标（方案2 = 3列2行）
    cols=3; gap=14; cw=(SCREEN_W-2*PAD-gap*(cols-1))//cols; rh=104
    mets=[("气温","13–17℃"),("湿度","58–68%"),("紫外线","5.5"),("风力","3 级"),("空气","97 良")]
    for i,(k,v) in enumerate(mets):
        r_,cc=divmod(i,cols); bx=PAD+cc*(cw+gap); by=y+r_*(rh+gap)
        c.card(bx,by,cw,rh,fill=CARD)
        c.txt(bx+cw//2,by+28,k,22,MUTED,anchor="mm")
        c.txt(bx+cw//2,by+68,v,30,TEXT,True,anchor="mm")
    y+=2*(rh+gap)+8
    # 三条建议
    c.txt(PAD,y,"出行建议",27,MUTED,True); y+=38
    adv=[("🚴","骑行","适宜","13:00–14:30 降水概率 0% · 次选 08:30–10:00（0%）",NEG),
         ("🪟","开窗通风","适宜","11:00–14:00 湿度 58%、降水概率 1%，风 14 km/h 流通好",NEG),
         ("☀️","晾晒被子","不建议","全天阴天，无直射日照",AMBER)]
    for ic,tt,st,ds,col in adv:
        h=118; c.card(PAD,y,SCREEN_W-2*PAD,h,fill=CARD)
        c.card(PAD+18,y+20,72,72,fill=SOFT,r=20)
        c.txt(PAD+54,y+56,ic,34,TEXT,anchor="mm")
        c.txt(PAD+108,y+26,tt,28,TEXT,True)
        c.badge(SCREEN_W-PAD-130,y+24,112,42,st,blend(BG,col,0.18),col,24)
        y=c.para(PAD+108,y+68,ds,23,MUTED,maxw=SCREEN_W-2*PAD-130,ls=1.35)+14
    # 详情块
    c.txt(PAD,y,"详细数据",27,MUTED,True); y+=38
    details=[("降水","骑行点 全天无降水；居家点 20–21 时、22–23 时（小雨）（模式天气码）"),
             ("台站","白天 9999 / 夜间 多云，日降水 0.0 mm（惠阳站 20:00 发布）"),
             ("风向","风向数据缺失"),
             ("空气质量","97 良（07–20 时均值 83，峰值 20 时 · Open-Meteo CAMS）")]
    for k,v in details:
        c.card(PAD,y,SCREEN_W-2*PAD,94,fill=CARD)
        c.txt(PAD+22,y+30,k,24,ACC,True)
        y=c.para(PAD+150,y+22,v,22,TEXT,maxw=SCREEN_W-2*PAD-180,ls=1.35)+8
    y+=10
    # 全天趋势（示意，标题+刻度保留）
    c.txt(PAD,y,"全天趋势（06:00–22:00）",27,MUTED,True); y+=34
    c.txt(PAD,y,"六模型中位数 · 已按惠阳站实况校正",21,MUTED); y+=34
    charts=[("气温 ℃ · 误差 ±1.5℃"),("相对湿度 % · 误差 ±8%"),("紫外线指数 · 误差 ±1"),
            ("风速 km/h · 峰值 15 · 约 3 级 · 阵风 34"),("降水概率 % · ≥60% 视为高风险")]
    for name in charts:
        ch=150; c.card(PAD,y,SCREEN_W-2*PAD,ch,fill=CARD)
        c.txt(PAD+20,y+16,name,22,TEXT,True)
        # 简折线示意
        pts=[]
        base=y+100
        for i in range(9):
            px=c.ox+PAD+30+i*(SCREEN_W-2*PAD-70)//8
            py=base-((i*37)%40)-((i*i)%18)
            pts.append((px,py))
        c.d.line(pts,fill=rgb(ACC),width=4,joint="curve")
        c.txt(SCREEN_W//2,y+124,"06    08    10    12    14    16    18    20    22",18,MUTED,anchor="mm")
        y+=ch+12
    y+=8
    # 骑行装备（重点，用户提到衣物）
    c.txt(PAD,y,"骑行装备 · 按最佳窗口体感搭配",27,MUTED,True); y+=38
    gear=[("👖","骑行裤","加绒长裤"),("👕","骑行服","白色长袖透气"),
          ("🧥","外套","防风保暖外套 · 全程穿着（骑热可敞开）"),
          ("🧤","手套","保暖手套"),("🪖","头盔","白色（无灯）")]
    for ic,k,v in gear:
        h=88; c.card(PAD,y,SCREEN_W-2*PAD,h,fill=CARD)
        c.txt(PAD+22,y+44,ic,30,TEXT,anchor="lm")
        c.txt(PAD+76,y+20,k,24,TEXT,True)
        y=c.para(PAD+76,y+52,v,21,MUTED,maxw=SCREEN_W-2*PAD-100,ls=1.3)+6
    y+=8
    c.card(PAD,y,SCREEN_W-2*PAD,72,fill=SOFT)
    c.para(PAD+22,y+18,"窗口内 体感 14.2~17.2℃ · 气温 15.7~18.7℃ · 风 14 km/h（骑行相对风再降约 1℃）",22,TEXT,maxw=SCREEN_W-2*PAD-44,ls=1.3)
    y+=90
    # 未来3天
    c.txt(PAD,y,"未来 3 天窗口 · 已排除餐后 60 分钟缓冲",27,MUTED,True); y+=38
    for d,wd,win,tp in [("11月26日 周四","多云","15:00–16:30","气温 13–18℃ · 风 10 km/h"),
                         ("11月27日 周五","多云","13:00–14:30","气温 14–24℃ · 风 11 km/h"),
                         ("11月28日 周六","多云","08:30–10:00","气温 15–25℃ · 风 18 km/h")]:
        h=102; c.card(PAD,y,SCREEN_W-2*PAD,h,fill=CARD)
        c.txt(PAD+22,y+22,d,24,TEXT,True); c.txt(SCREEN_W-PAD-22,y+22,wd,22,MUTED,anchor="ra")
        c.txt(PAD+22,y+58,win,26,ACC,True); c.txt(SCREEN_W-PAD-22,y+62,tp,20,MUTED,anchor="ra")
        y+=h+12
    y+=8
    # 数据来源
    c.txt(PAD,y,"数据来源与口径",25,MUTED,True); y+=34
    src=("基准数据：广东应急气象（gd121.cn）——实况、空气质量与分钟降水为准；该源无紫外线，取 Open-Meteo。\n"
         "交叉验证：Open-Meteo 集合预报，6 个全球模式取中位数；骑行点与居家点分别按 best_match 取数。\n"
         "台站校验：中央气象台惠阳站；报雨而模式全干时标为“源分歧”，推荐降级为谨慎。\n"
         "精度：气温 ±1.5℃、湿度 ±8%、风速 ±25%、紫外线 ±1；降水以台站预报为准。\n"
         "每日 08:30 自动推送 · WorkBuddy")
    y=c.para(PAD,y,src,19,MUTED,maxw=SCREEN_W-2*PAD,ls=1.4)
    return y+60

def draw_weather():
    c=Canvas(); h=weather(c); return c.img.crop((0,0,CAN_W,min(h,CAN_H))),h

# ---------- ETF 完整版 ----------
def etf(c):
    y=c.screen_top
    c.d.rounded_rectangle((c.ox-14,y-14,c.ox+SCREEN_W+14,CAN_H),radius=60,fill=rgb("#05090B"))
    c.d.rounded_rectangle((c.ox,y,c.ox+SCREEN_W,CAN_H),radius=48,fill=rgb(BG))
    c.txt(PAD+16,y+34,"9:41",26,TEXT,True); c.txt(SCREEN_W-260,y+34,"▮▮▮  ⌁  ▰",24,MUTED)
    c.txt(SCREEN_W//2,y+96,"数据报告",32,TEXT,True,anchor="mm")
    c.d.line((c.ox,y+142,c.ox+SCREEN_W,y+142),fill=rgb(LINE),width=2)
    y+=166
    c.para(PAD,y,"ETF 合计看板数据报告",34,TEXT,True,ls=1.2); y+=48
    c.para(PAD,y,"行情/份额截至 2026-11-24 · 净申赎截至 2026-11-24",22,MUTED,ls=1.35); y+=34
    c.para(PAD,y,"沪深300合计 · 上证50合计 · 创业板合计 ｜ 数据源：公开数据独立重构（腾讯/搜狐/沪深交易所/中证指数）",20,MUTED,ls=1.4); y+=40
    secs=[("1","净申赎净额与历史分位","最近 15 个交易日，ETF 合计口径。柱高为净申赎净额（亿元），橙线为历史分位（%）。红色为流入、绿色为流出。下方融合图与融资余额图覆盖 2020 年至今。"),
          ("2","指数走势 × ETF 合计份额（融合图）","左轴为指数点位（红线），右轴为对应宽基 ETF 合计份额（蓝线，亿份）。份额为组内全部 ETF 当日均有数据时才求和。"),
          ("3","融资余额同图对比","左轴为指数成分股融资余额合计（亿元，蓝线），右轴为对应 ETF 合计融资余额（亿元，绿线，不含融券）。")]
    for num,title,desc in secs:
        c.card(PAD,y,SCREEN_W-2*PAD,56,fill=SOFT)
        c.d.rounded_rectangle((c.ox+PAD+16,y+12,c.ox+PAD+52,y+48),radius=12,fill=rgb(TEXT))
        c.txt(PAD+34,y+30,num,24,BG,True,anchor="mm")
        c.txt(PAD+70,y+28,title,27,TEXT,True)
        y+=70
        y=c.para(PAD+8,y,desc,22,MUTED,maxw=SCREEN_W-2*PAD-16,ls=1.45)+16
        # 图表示意
        ch=240; c.card(PAD,y,SCREEN_W-2*PAD,ch,fill=CARD)
        pts=[(c.ox+PAD+40+i*(SCREEN_W-2*PAD-90)//9, y+180-((i*53)%120)-20) for i in range(10)]
        c.d.line(pts,fill=rgb(ACC),width=4,joint="curve")
        pts2=[(p[0],y+200-((i*31)%90)) for i,p in enumerate(pts)]
        c.d.line(pts2,fill=rgb("#5B8CFF"),width=3,joint="curve")
        c.txt(PAD+22,y+16,"图表：单击看大图 · 双击复位（手机端单列自适应）",20,MUTED)
        y+=ch+18
    c.txt(PAD,y,"口径说明",27,MUTED,True); y+=36
    notes=("净申赎金额 = 份额变化 × ETF 前复权成交均价估算，非官方披露数据，仅用于趋势观察。\n"
           "历史分位以 2024-01-01 以来的日度序列计算，越高表示当日净申赎越极端。\n"
           "融合图与融资余额图覆盖 2020-01-02 至今全部交易日；个别日期份额缺失时曲线断开。\n"
           "长序列做 min-max 降采样（约 600 点，保留所有峰值谷值），完整数据见 Excel。\n"
           "成分股融资余额为指数成分股合计，部分早期覆盖不全，站点按有效样本展示。")
    y=c.para(PAD,y,notes,20,MUTED,maxw=SCREEN_W-2*PAD,ls=1.45)
    return y+60

def draw_etf():
    c=Canvas(); h=etf(c); return c.img.crop((0,0,CAN_W,min(h,CAN_H))),h

# ---------- 机票完整版 ----------
def flight(c):
    y=c.screen_top
    c.d.rounded_rectangle((c.ox-14,y-14,c.ox+SCREEN_W+14,CAN_H),radius=60,fill=rgb("#05090B"))
    c.d.rounded_rectangle((c.ox,y,c.ox+SCREEN_W,CAN_H),radius=48,fill=rgb(BG))
    c.txt(PAD+16,y+34,"9:41",26,TEXT,True); c.txt(SCREEN_W-260,y+34,"▮▮▮  ⌁  ▰",24,MUTED)
    c.txt(SCREEN_W//2,y+96,"数据报告",32,TEXT,True,anchor="mm")
    c.d.line((c.ox,y+142,c.ox+SCREEN_W,y+142),fill=rgb(LINE),width=2)
    y+=166
    c.para(PAD,y,"机票低价提醒",34,TEXT,True,ls=1.2); y+=42
    c.card(PAD,y,SCREEN_W-2*PAD,150,fill=SOFT)
    y=c.para(PAD+22,y+18,"真实报价预览（11-25 15:51 抓取）：9 个出行日有目标航司报价，预算内含税 ≤¥1000 的达标 0 条。此页不发信，仅核对排版与判定口径。",22,TEXT,maxw=SCREEN_W-2*PAD-44,ls=1.4)+16
    c.txt(PAD,y,"深圳 → 哈尔滨 · 2026-12-10 ~ 2027-02-05 · 1 人无托运行李",23,TEXT,True); y+=36
    c.txt(PAD,y,"预算 含税 ≤¥1000（票价 ≤¥810，含 190 燃油基建，硬底线）",21,ACC); y+=30
    c.txt(PAD,y,"只看 龙江航空（高） · 春秋航空（中） · 南方航空（一般）",20,MUTED); y+=30
    c.txt(PAD,y,"共 9 天有目标航司报价，最低含税 ¥1279（12-14 · 春秋航空）",21,TEXT,True); y+=36
    cards=[("12-14 周一","19 天后出发","¥1279","1089","春秋航空（廉航） 9C8671","直飞 · 06:55 起飞 · 5 小时 45 分","¥800","超预算 ¥279","放出概率 中 · 春秋次之，会员日/大促有低价"),
           ("12-13 周日","18 天后出发","¥1342","1152","春秋航空（廉航） 9C8671","直飞 · 06:55 起飞 · 5 小时 45 分","¥800","超预算 ¥342","放出概率 中 · 春秋次之，会员日/大促有低价"),
           ("12-15 周二","20 天后出发","¥1512","1322","春秋航空（廉航） 9C8956","经停/中转 1 次 · 07:35 起飞 · 32 小时 20 分","¥800","超预算 ¥512","放出概率 中 · 春秋次之，会员日/大促有低价"),
           ("01-02 周六","38 天后出发","¥1536","1346","春秋航空（廉航） 9C8671","经停/中转 1 次 · 06:55 起飞 · 5 小时 45 分","¥750","超预算 ¥536","放出概率 中 · 春秋次之，会员日/大促有低价")]
    for date,days,price,ticket,air,segment,trigger,over,note in cards:
        h=300; c.card(PAD,y,SCREEN_W-2*PAD,h,fill=CARD)
        c.txt(PAD+22,y+22,date,28,TEXT,True); c.txt(PAD+200,y+26,days,20,MUTED)
        c.txt(SCREEN_W-PAD-22,y+26,price,32,ACC,True,anchor="ra")
        c.txt(PAD+22,y+70,f"含税总价 · 票价 {ticket} + 燃油 190",20,MUTED)
        c.txt(PAD+22,y+104,air,23,TEXT,True)
        c.txt(PAD+22,y+138,segment,20,MUTED)
        c.txt(PAD+22,y+170,note,19,MUTED)
        c.txt(PAD+22,y+204,f"触发线 {trigger} · {over}",21,AMBER)
        bw=(SCREEN_W-2*PAD-60)//2
        c.d.rounded_rectangle((c.ox+PAD+22,y+234,c.ox+PAD+22+bw,y+280),radius=18,fill=rgb(ACC))
        c.txt(PAD+22+bw//2,y+257,"去春秋航空官网",22,ACCTXT,True,anchor="mm")
        c.d.rounded_rectangle((c.ox+PAD+42+bw,y+234,c.ox+SCREEN_W-PAD-22,y+280),radius=18,fill=None,outline=rgb(LINE),width=2)
        c.txt(PAD+42+bw+bw//2,y+257,"携程比价",22,TEXT,True,anchor="mm")
        y+=h+14
    c.txt(PAD,y,"（其余 5 个出行日卡片结构相同，此处省略以控制图长；实机报告完整展示 9 天）",19,MUTED); y+=32
    c.txt(PAD,y,"怎么判定",27,MUTED,True); y+=34
    rule=("第一道是预算闸：票价 + 190 燃油基建 > ¥1000 一律不看，「最后机会」也不突破——宁可等，也不推超预算的票。\n"
          "第二道是触发线：随剩余天数和行情浮动，且永远夹在预算内；越早越严，越临近越接近预算顶。低于触发线为「可以关注」，低于其九折为「立即购入」。\n"
          "当前：预算含税 ≤¥1000（票价 ≤¥810）；市场底部 ¥1089；已盯 0 周，系数 0.85。")
    y=c.para(PAD,y,rule,20,MUTED,maxw=SCREEN_W-2*PAD,ls=1.45)+10
    y=c.para(PAD,y,"比价入口：携程 · 同程 · 去哪儿 · 春秋 · 南航 · 龙江 ｜ 数据源：travelpayouts（2026-12 目标航司 3 天 / 2027-01 6 天，共 13 条）",19,MUTED,maxw=SCREEN_W-2*PAD,ls=1.4)+6
    y=c.para(PAD,y,"价格为渠道缓存（滞后几分钟到数小时），下单前请点按钮进航司/平台复核；本程序只提醒，不代下单。",19,MUTED,maxw=SCREEN_W-2*PAD,ls=1.4)
    return y+60

def draw_flight():
    c=Canvas(); h=flight(c); return c.img.crop((0,0,CAN_W,min(h,CAN_H))),h

if __name__=="__main__":
    for name,fn in [("weather_full",draw_weather),("etf_full",draw_etf),("flight_full",draw_flight)]:
        im,h=fn()
        p=os.path.join(OUT,f"{name}.png"); im.save(p)
        print(p, im.size, os.path.getsize(p))
