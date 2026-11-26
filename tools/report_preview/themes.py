#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可复用配色主题库。新增主题只需加一个字典，无需改渲染逻辑。

中国习惯：红涨绿跌（POS=涨/流入红，NEG=跌/流出绿）。
"""

# 方案2：深墨青绿（本次定稿）
INK_GREEN = dict(
    name="深墨青绿",
    BG="#14191D", CARD="#1D2429", SOFT="#242C32",
    TEXT="#E6EBE9", MUTED="#98A5A6", LINE="#2B363C",
    ACC="#2FB89A", ACC_TXT="#08221B",
    POS="#FF6B6B", NEG="#3ED1A8", AMBER="#E8A13A",
)

# 方案1：豆绿柔光（浅色主题备用）
BEAN_LIGHT = dict(
    name="豆绿柔光",
    BG="#F7FAF5", CARD="#FFFFFF", SOFT="#EFF4EC",
    TEXT="#2C3630", MUTED="#6B766E", LINE="#DDE6DB",
    ACC="#3E8C6F", ACC_TXT="#FFFFFF",
    POS="#C0392B", NEG="#1E8449", AMBER="#B7791F",
)

THEMES = {
    "ink": INK_GREEN,
    "bean": BEAN_LIGHT,
}

DEFAULT = "ink"


def get(key):
    return THEMES.get(key, INK_GREEN)
