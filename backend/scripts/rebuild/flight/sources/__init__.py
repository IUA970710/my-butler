# -*- coding: utf-8 -*-
"""机票数据源插件层。

每个渠道一个模块，统一暴露：
    NAME              渠道名（写进 state / 日志）
    ready(cfg)        -> (可用?, 原因)          配置齐不齐
    fetch(cfg, dates) -> (offers, note)         dates: ['2026-12-23', ...]

offer 统一结构（含税总价，人民币元）：
    {"date", "price", "airline", "flight_no", "transfers", "source", "url"}

中转过滤（2026-12-16 用户要求「只看直飞和经停，不要中转」）：
    transfers 是**换乘次数**——0 表示直飞或经停（同一航班号中途落地不换机），
    >0 表示中转（换飞机）。is_connection / drop_connections 是唯一判定点，
    抓取层（travelpayouts）与汇总层（check.collect）共用，杜绝口径漂移。

新增渠道只需在本目录加一个文件、在 SOURCES 里登记，不动主流程——这也是
"渠道越多、抢到低价概率越大"的落地方式：能用的渠道自动合并，同日期取最低价。
"""
from urllib.parse import quote

SOURCES = []


def is_connection(offer):
    """是否中转票（换乘 ≥1 次）。直飞/经停 transfers=0 保留，中转剔除。

    None/缺失按 0 处理——官网低价日历无换乘概念，一律视为直飞/经停。
    """
    try:
        n = int((offer or {}).get('transfers') or 0)
    except (TypeError, ValueError):
        return False
    return n > 0


def drop_connections(offers):
    """剔除所有中转票，返回 (保留列表, 剔除条数)。唯一过滤判定点。"""
    keep, dropped = [], 0
    for o in (offers or []):
        if is_connection(o):
            dropped += 1
        else:
            keep.append(o)
    return keep, dropped


def register(mod):
    if mod not in SOURCES:
        SOURCES.append(mod)
    return mod


def load_all():
    """按需导入内置渠道（单个渠道导入失败不影响其它渠道）。"""
    from . import (travelpayouts, amadeus, longjiang, spring, csair,
                   hainan, loongair)
    register(travelpayouts)
    register(amadeus)
    register(longjiang)      # 龙江官网低价日历（2026-11-27 用户授权接入）
    register(spring)         # 春秋官网低价趋势（2026-11-27 复用官网方法接入）
    register(csair)          # 南航官网低价日历（2026-11-27 复用官网方法接入）
    register(hainan)         # 海南航空（新海航）官网低价日历（2026-12-16 新增）
    register(loongair)       # 长龙航空官网低价日历（2026-12-16 新增）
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
        '海航': 'https://www.hnair.com/',
        '长龙': 'https://www.loongair.cn/',
    }
