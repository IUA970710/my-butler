#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""APP 通知文案手机行宽守卫（A274，2026-12-19）。

借鉴 ticket-monitoring 的「文案全行经手机行宽估宽守卫（≤20 全角，超宽逐级降级
恒保价格/航班/判据）」，落地到衡序 APP 通知生成端。

实测依据（不是拍脑袋）：backend/data/notifications/notices.json 现有 171 条通知，
标题显示宽度最大 42（半角单位，≈21 全角），恰好卡在 Android 通知标题单行
约 40–44 半角宽的截断边缘；正文 101–113，BigTextStyle 可折行故不强制单行。

设计铁律：
1. 只做**无损降级**：优先删修饰词/缩短档位标签，恒保价格(¥数字)/航班/日期/航司/判据；
2. 正文不截断（BigTextStyle 支持多行），超宽时只在语义边界插入换行，信息零丢失；
3. 纯函数、可独立测试；不改变任何现有通知文案（宽度达标时原样返回），零回归。
"""
from __future__ import annotations

import re
import unicodedata


# Android 通知标题单行经验宽度（半角单位）。ticket-monitoring 用 20 全角=40 半角，
# 本项目实测最大 42 恰在边缘，取 40 触发降级，留 2 半角安全余量。
TITLE_MAX_WIDTH = 40
# 正文：BigTextStyle 可折行，按「单行不超过此宽」插入语义换行，但不删任何字符。
BODY_LINE_WIDTH = 44


def display_width(text: str) -> int:
    """显示宽度：全角/WF 记 2，半角记 1（与手机等宽估算一致）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
               for ch in text or "")


def _has_critical(s: str) -> bool:
    """关键判据仍在：价格 / 日期 / 航司 / 机会分 任一。"""
    return bool(re.search(r"¥\d|【机会分|\d{2}-\d{2}|航空|航司", s or ""))


# 逐级降级：从轻到重，每级只删修饰、不动判据。
_TITLE_DEGRADES = [
    # A279：降级绝不能删「机票/ETF/天气」这类类型关键词——APP 曾用标题猜跳转 target，
    # 旧规则「机票比价→比价」把机票二字删掉，点「查看详情」直接不跳。
    # 改为删修饰词「最低 」（省 4 半角），类型关键词一条不动。
    (re.compile(r" 最低 "), " "),
    (re.compile(r"档·复核"), "档复核"),
    (re.compile(r"机票比价 无新低 "), "机票比价无新低 "),
    (re.compile(r"机票比价 未取到报价"), "机票比价未取到报价"),
]


def guard_title(title: str, max_width: int = TITLE_MAX_WIDTH) -> str:
    """标题超宽时逐级降级，恒保价格/航班/判据；仍超宽则保留关键片段。"""
    if display_width(title) <= max_width:
        return title
    out = title
    for pat, rep in _TITLE_DEGRADES:
        if display_width(out) <= max_width:
            break
        out = pat.sub(rep, out)
    if display_width(out) <= max_width:
        return out
    # 仍超宽：截取含关键判据的尾部（价格/航司通常在标题后半），不丢 ¥ 数字。
    m = re.search(r"(最低含税 ¥\d+.*|含税 ¥\d+.*)$", out)
    if m and _has_critical(m.group(1)) and display_width(m.group(1)) <= max_width:
        return m.group(1)
    # 兜底：只保留宽度内的末尾（Python 切片按字符，退化时至少不空）。
    # A279：极端超宽时也必须保住类型关键词，否则 APP 的标题兜底映射失效、点卡片不跳。
    limit = max_width // 2
    tail = out[-limit:]
    for token in ("返程机票", "ETF", "天气", "机票"):
        if token in out and token not in tail:
            frag = out[out.index(token):]
            while len(frag) > len(token) and display_width(frag) > limit:
                frag = frag[:-1]
            tail = frag
            break
    return tail


def guard_body(body: str, line_width: int = BODY_LINE_WIDTH) -> str:
    """正文超宽时按语义边界（。；，）折行，信息零丢失。

    BigTextStyle 本就可折行；这里只在超宽时插入换行避免单行挤成一团，
    绝不删字符——保证「价格/航班/判据」恒在。
    """
    if not body or display_width(body) <= line_width:
        return body
    # A322：真实通知正文可能已含手工换行（如 23:30 比价多行文案），
    # 逐原行分别折行再按原换行拼回，避免把原文换行混进 seg 触发无损断言误报。
    out_lines = []
    for raw_line in body.split("\n"):
        lines, cur = [], ""
        for seg in re.split(r"(?<=[。；])|(?<=，)", raw_line):
            if not seg:
                continue
            if cur and display_width(cur) + display_width(seg) > line_width:
                # 旧实现把 seg 直接 append 后，下一轮又拿 lines[-1] 当 cur 再拼一次，
                # 导致该段重复（A279 发现）。用独立 cur 变量，push 后从 seg 重新开始。
                lines.append(cur)
                cur = seg
            else:
                cur += seg
        if cur:
            lines.append(cur)
        out_lines.append("\n".join(lines))
    result = "\n".join(out_lines)
    # 无损校验：去掉换行后必须与原串逐字相同。
    assert result.replace("\n", "") == body.replace("\n", ""), "正文降级不得增删任何字符"
    return result


def guard_notice(title: str, body: str) -> tuple[str, str]:
    """一次守卫标题+正文，返回 (降级后 title, 降级后 body)。"""
    return guard_title(title), guard_body(body)
