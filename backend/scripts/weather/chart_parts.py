#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天气报告柱状图纯渲染部件（2026-11-30 绞杀榕首块）。

从 build_report.py 抽出的原因：主文件 1793 行，bar_chart 是纯函数（无 IO/无全局状态），
是风险最低的第一块。主文件保留 re-export 作为接缝，调用方零改动。

A62 自适应数值规则（用户 2026-11-30 拍板）：
  柱高 >= 30px → 数值放柱内底部，按背景亮度选深/白字（绝不遮挡/压扁）
  矮柱       → 数值放柱顶外侧，柱同色字（深色背景上可读）

A81（2026-12-01 用户拍板）：手机窄屏 18 根柱，每格约 20px，小数点后 1 位
  （如 18.1）被裁切显示不全。改为**一律四舍五入到个位**，整数更清爽且必放得下。
  纯黑字 #14191D 观感生硬，改为深墨绿 #1B2B24（用户偏好色系）——相对亮度仍 >8:1，
  符合 WCAG AAA 大字号对比要求；暗柱维持白字。矮柱柱顶字同步由柱色改为
  #C4D0D9 浅灰（柱色在深底上偏暗、可读性差），对比度 >7:1。

A86（2026-12-01 二次修复）：A81 只改了浅柱深字，用户实测柱内数字「还是黑色」。
  真根因：报告 finalize 时 mailkit.retheme() 按 ROLE_MAP 把 #FFFFFF（深柱白字）
  全局替换成 #1D2429（bg_card 近黑）——20 处深墨绿没被换、33 处白字全被洗黑。
  修法：所有柱状图数值色前加 `/*hd:keep*/` 哨兵，retheme 显式跳过这些色值。

A89（2026-12-01 用户拍板·统一配色）：用户实测 A86 后「有黑色有白色观感更差了，
  要不统一黑色算了」。报告背景是深色 #242C32——若真用纯黑字会完全隐形（等于没数字），
  违背「数字必须看得清」的更早需求。当时取交集=统一浅灰 #C4D0D9。

A90（2026-12-01 用户再反馈·浅色柱里看不清）：v41 实测「浅色柱子里浅灰数字看不清」。
  浅柱（#e2e8f0/#a3e635/#bae6fd）上浅灰对比度仅 1.0–1.3，等于隐形，用户明确要「深灰色」。
  但深灰 #2C3630 在深底 #242C32 上对比度仅 1.13，矮柱柱顶字会隐形——两条约束取交集，
  唯一解=按柱色自适应：浅色柱用深灰 #2C3630（对比 7–10:1）、深色柱仍用浅灰 #C4D0D9、
  矮柱柱顶（深底上）保持浅灰。深灰与浅灰都带 /*hd:keep*/ 哨兵防 retheme 洗色。
邮件客户端会剥掉 <style>，因此全部用 inline style + table，不依赖 CSS 文件。
"""
from __future__ import annotations

import math

INSIDE_MIN = 30
# A90：浅色柱上的数值色=深灰（用户拍板「深灰色」，与 APP 浅色主题正文色 #2C3630 一致）。
VALUE_INK = "#2C3630"
DARK_INK = VALUE_INK          # 兼容旧名：浅柱深字
LIGHT_INK = "#C4D0D9"         # 深柱/深底上的浅灰字（深灰在深底会隐形）
SHORT_COL_LABEL = LIGHT_INK   # A90：矮柱柱顶位于深底，必须保持浅灰
# A86：retheme 的保留哨兵——柱状图数值色不能被全局换肤洗成近黑。
KEEP = "/*hd:keep*/"


def _luminance(hex_color: str) -> float:
    """WCAG 相对亮度，用于按柱色选对比度更高的字色。"""
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    ch = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _contrast_text(hex_color: str) -> str:
    """A90：按柱色在深灰/浅灰间选对比度更高的一个。

    浅柱 → 深灰 #2C3630（用户要的「深灰色」，浅柱上 7–10:1）；
    深柱 → 浅灰 #C4D0D9（深灰在深柱/深底会隐形，守「数字必须看得清」硬约束）。
    两色都带 /*hd:keep*/，retheme 不会洗色。
    """
    return DARK_INK if _contrast(DARK_INK, hex_color) > _contrast(LIGHT_INK, hex_color) else LIGHT_INK


def bar_chart(pairs, vmin, vmax, colorfn, hmax=96, show_every=2):
    """pairs: [(hour, value)] → inline table 柱状图 HTML。"""
    if not pairs:
        return ""
    span = max(vmax - vmin, 1e-6)
    cells = []
    for hour, v in pairs:
        h = int(round((v - vmin) / span * (hmax - 10) + 10))
        h = max(10, min(hmax, h))
        lbl = f"{hour:02d}" if hour % show_every == 0 else ""
        color = colorfn(v)
        # A81：一律四舍五入到个位，绝不显示小数（手机窄屏每格约 20px 放不下 18.1）。
        # 用 floor(v+0.5) 而非 f"{v:.0f}"——后者是银行家舍入，18.5 会变 18 不合直觉。
        txt = str(math.floor(v + 0.5)) if isinstance(v, (int, float)) else str(v)
        if h >= INSIDE_MIN:
            text_color = _contrast_text(color)
            bar_html = (
                f'<div style="height:{h}px;background:{color};border-radius:3px 3px 0 0;">'
                f'<div style="height:{h - 13}px;font-size:1px;line-height:1px;">&nbsp;</div>'
                f'<div style="height:13px;line-height:13px;font-size:10px;font-weight:700;'
                f'color:{KEEP}{text_color};text-align:center;">{txt}</div>'
                f'</div>'
            )
        else:
            # A81：矮柱柱顶数值统一浅灰（原柱色在深色报告底上偏暗、看不清）
            bar_html = (
                f'<div style="height:13px;line-height:13px;font-size:10px;font-weight:700;'
                f'color:{KEEP}{SHORT_COL_LABEL};text-align:center;">{txt}</div>'
                f'<div style="height:{h}px;background:{color};border-radius:3px 3px 0 0;">&nbsp;</div>'
            )
        cells.append(
            '<td valign="bottom" align="center" style="padding:0 1px;vertical-align:bottom;">'
            + bar_html +
            f'<div style="font-size:9px;color:#9aa7b8;height:13px;line-height:13px;">{lbl}</div>'
            '</td>')
    return ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'style="table-layout:fixed;border-collapse:collapse;">'
            f'<tr>{"".join(cells)}</tr></table>')
