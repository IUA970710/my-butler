# -*- coding: utf-8 -*-
"""机票数据源插件层。

每个渠道一个模块，统一暴露：
    NAME              渠道名（写进 state / 日志）
    ready(cfg)        -> (可用?, 原因)          配置齐不齐
    fetch(cfg, dates) -> (offers, note)         dates: ['2026-12-23', ...]

offer 统一结构（含税总价，人民币元）：
    {"date", "price", "airline", "flight_no", "transfers", "source", "url"}

新增渠道只需在本目录加一个文件、在 SOURCES 里登记，不动主流程——这也是
"渠道越多、抢到低价概率越大"的落地方式：能用的渠道自动合并，同日期取最低价。
"""
from urllib.parse import quote

SOURCES = []


def register(mod):
    if mod not in SOURCES:
        SOURCES.append(mod)
    return mod


def load_all():
    """按需导入内置渠道（单个渠道导入失败不影响其它渠道）。"""
    from . import travelpayouts, amadeus, longjiang, spring, csair
    register(travelpayouts)
    register(amadeus)
    register(longjiang)      # 龙江官网低价日历（2026-11-27 用户授权接入）
    register(spring)         # 春秋官网低价趋势（2026-11-27 复用官网方法接入）
    register(csair)          # 南航官网低价日历（2026-11-27 复用官网方法接入）
    return SOURCES


def build_urls(cfg, date):
    """给邮件用的官方/OTA 直达链接（点开即可复核，也便于人工下单）。"""
    f, t = cfg['route']['from'], cfg['route']['to']
    fc, tc = cfg['route']['from_city'], cfg['route']['to_city']
    qfc, qtc = quote(fc), quote(tc)
    return {
        '携程': ('https://m.ctrip.com/html5/flight/pages/first?dcity=%s&acity=%s'
                 '&ddate=%s&dcityName=%s&acityName=%s' % (f, t, date, qfc, qtc)),
        '同程': ('https://m.ly.com/ft/touch/book1?fromCode=%s&toCode=%s'
                 '&fromCity=%s&toCity=%s&date=%s' % (f, t, qfc, qtc, date)),
        '去哪儿': ('https://touch.qunar.com/h5/flight/flightlist?startCity=%s'
                   '&destCity=%s&startDate=%s' % (qfc, qtc, date)),
        '春秋': 'https://www.ch.com/',
        '南航': 'https://www.csair.com/cn/',
        '龙江': 'https://www.longjianghk.com/',
    }
