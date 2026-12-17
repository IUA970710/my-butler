# -*- coding: utf-8 -*-
"""航司代码 → 中文名 + 官网（用于邮件里"去哪买"）。

cover 只求覆盖国内主力 + 常见东南亚/日韩廉航；查不到的代码回落到携程搜索，
不会因为缺少映射就漏掉信息。
"""

# code: (中文名, 官网首页, 是否廉航)
AIRLINES = {
    'CA': ('中国国航', 'https://www.airchina.com.cn/', 0),
    'MU': ('东方航空', 'https://www.ceair.com/', 0),
    'CZ': ('南方航空', 'https://www.csair.com/', 0),
    'HU': ('海南航空', 'https://www.hnair.com/', 0),
    'ZH': ('深圳航空', 'https://www.shenzhenair.com/', 0),
    '3U': ('四川航空', 'https://www.sichuanair.com/', 0),
    'MF': ('厦门航空', 'https://www.xiamenair.com/', 0),
    'SC': ('山东航空', 'https://www.sda.cn/', 0),
    'FM': ('上海航空', 'https://www.ceair.com/', 0),
    'HO': ('吉祥航空', 'https://www.juneyaoair.com/', 0),
    'KN': ('中国联航', 'https://www.cu-air.com/', 1),
    'GS': ('天津航空', 'https://www.tianjin-air.com/', 0),
    'JD': ('首都航空', 'https://www.jdair.net/', 0),
    'NS': ('河北航空', 'https://www.hbhk.com.cn/', 0),
    'KY': ('昆明航空', 'https://www.airkunming.com/', 0),
    'TV': ('西藏航空', 'https://www.tibetairlines.com.cn/', 0),
    'GJ': ('长龙航空', 'https://www.loongair.cn/', 0),
    'QW': ('青岛航空', 'https://www.qdairlines.com/', 0),
    'Y8': ('金鹏航空', 'https://www.yzr.com.cn/', 0),
    'BK': ('奥凯航空', 'https://www.okair.net/', 0),
    'EU': ('成都航空', 'https://www.chengduair.cc/', 0),
    'G5': ('华夏航空', 'https://www.chinaexpressair.com/', 0),
    'PN': ('西部航空', 'https://www.westair.cn/', 1),
    '8L': ('祥鹏航空', 'https://www.luckyair.net/', 1),
    'DR': ('瑞丽航空', 'https://www.rlair.net/', 0),
    'A6': ('湖南航空', 'https://www.hnairlines.com/', 0),
    'DZ': ('东海航空', 'https://www.donghaiair.com/', 0),
    'GT': ('桂林航空', 'https://www.airguilin.com/', 0),
    'GX': ('北部湾航空', 'https://www.gxairlines.com/', 0),
    'UQ': ('乌鲁木齐航空', 'https://www.urumqi-air.com/', 0),
    'LT': ('龙江航空', 'https://www.longjianghk.com/', 1),
    '9C': ('春秋航空', 'https://www.ch.com/', 1),
    'AQ': ('九元航空', 'https://www.9air.com/', 1),
    'FD': ('泰国亚航', 'https://www.airasia.com/', 1),
    'AK': ('亚洲航空', 'https://www.airasia.com/', 1),
    'VU': ('越游航空', 'https://www.vietravelairlines.com/', 1),
    'VJ': ('越捷航空', 'https://www.vietjetair.com/', 1),
    'WE': ('泰国微笑', 'https://www.thaismileair.com/', 0),
    'SL': ('泰狮航', 'https://www.lionairthai.com/', 1),
    'TR': ('酷航', 'https://www.flyscoot.com/', 1),
    'OZ': ('韩亚航空', 'https://www.flyasiana.com/', 0),
    'KE': ('大韩航空', 'https://www.koreanair.com/', 0),
    'JL': ('日本航空', 'https://www.jal.co.jp/', 0),
    'NH': ('全日空', 'https://www.ana.co.jp/', 0),
}


def info(code):
    """返回 (中文名, 官网, 是否廉航)；未知代码给可读兜底。"""
    code = (code or '').strip().upper()
    if code in AIRLINES:
        return AIRLINES[code]
    return (code or '未知航司', '', 0)


# 低价票放出概率的经验判断（用户长期盯这条线的结论：龙江 > 春秋 > 南航）。
# 只用于同价取舍和邮件标注，不参与价格判定。
LUCK = {
    'LT': ('高', '#c0392b', '龙江最常放特价，优先盯'),
    '9C': ('中', '#8a5a00', '春秋次之，会员日/大促有低价'),
    'CZ': ('一般', '#5f6368', '南航班次稳但特价少'),
    # 2026-12-16 新纳入比价：暂无历史放出概率数据，如实标注「待观察」，不编造高/中/一般。
    'HU': ('待观察', '#5f6368', '2026-12-16 新纳入比价，暂无放出概率统计'),
    'GJ': ('待观察', '#5f6368', '2026-12-16 新纳入比价，暂无放出概率统计'),
}


def lucky(code):
    """返回 (概率标签, 颜色, 一句话)。非白名单航司给灰底兜底。"""
    return LUCK.get((code or '').strip().upper(), ('—', '#9aa0a6', ''))


def rank(only, code):
    """白名单内的优先级序号（越小越优先）；不在名单里给 99。

    only 就是 config.airlines.only，数组顺序即用户说的概率高低顺序。
    """
    code = (code or '').strip().upper()
    try:
        return list(only).index(code)
    except (ValueError, TypeError):
        return 99


def label(code, flight_no=''):
    """邮件里显示的一行，如「春秋航空 9C8671」。"""
    name, _, low = info(code)
    no = (flight_no or '').strip().upper()
    tag = '（廉航）' if low else ''
    return ('%s%s %s' % (name, tag, no)).strip() if no else '%s%s' % (name, tag)
