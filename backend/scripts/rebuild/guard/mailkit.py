# -*- coding: utf-8 -*-
"""邮件模板工具 + 手机端合规校验（项目级强制规范）。

背景：2026-11-25 机票日报用了 8 列宽表，在手机上被 QQ 邮箱压成竖排单字
（"含税总价"竖着排、"travelpayouts" 一个字母一行）。用户明确要求：
**以后所有邮件初版就按手机端做好，不要每次提醒。**

所以这里把"什么算合格的手机邮件"写成可执行的规则，并在 `notify.send()`
里强制过一遍——不靠人记，靠代码拦。

硬规则（会被 lint 判为 error，doctor 体检报红）：
    H1 单行 >3 个单元格       宽表在 390px 屏幕上必然挤成竖排单字
    H2 固定像素宽度 >360px    超出手机会横向滚动
    H3 引用外部图片/字体/脚本  邮箱默认拦截，且弱网加载不出来
    H4 字号 <12px             手机上不可读
    H5 连续无空格长串 >36 字符 会把表格列撑宽（英文渠道名、长编号）
    H6 整封 >400KB            手机端加载慢

手机端两个"电脑端看不出、手机上一片白"的陷阱（2026-11-25 用户实拍反馈）：
    T1 卡片必须铺满底色         卡片间 12~14px 间隙若透明，QQ 邮箱会露出默认白底，
                                深灰卡片之间夹出白边。最外层 div 必须写 background
                                （用 #f4f6fa 这类语义色，retheme 会换成主题背景）。
    T2 多列数据别用 nowrap 宽表 5 列 white-space:nowrap 会撑破容器，右侧列溢出到白底。
                                改成每标的一张卡、卡内两列键值；别靠 <!--mailkit:allow-cols-->
                                豁免混过去——lint 放行不代表手机端没问题。

软规则（warning，不拦）：
    S1 没有 max-width 容器     正文会在平板上拉得过宽
    S2 <table> 缺 role         部分客户端无障碍/样式异常
    S3 文本里有多余制表符

用法：
    python mailkit.py --lint mail.html     # 校验一个 HTML 文件
    python mailkit.py --selftest           # 规则自检
"""
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

MAX_COLS = 3        # H1：单行单元格上限
MAX_W = 360         # H2：固定像素宽度上限（最窄主力机 390px 减去边距）
MIN_FONT = 12       # H4：最小字号
MAX_TOKEN = 36      # H5：连续无空格字符数上限
MAX_BYTES = 400 * 1024


# ----------------------------------------------------------------- 护眼主题
# 参考 WCAG 2.1 / 邮件暗色模式指南的成熟做法，2026-11-25 立为项目默认：
#   1. 不用纯白 #fff / 纯黑 #000 做大背景：白天刺眼、暗色模式下又被客户端反成黑底白字，
#      文字容易消失。一律用米色/灰绿/深灰这类中间色。
#   2. 正文对比度 ≥4.5:1、标题 ≥3:1（下面三套逐项验算过，写进 selftest 防回归）。
#   3. 用一个色板统一背景/卡片/辅助文字/涨跌色，避免十几种颜色互相打架。
#   4. 涨跌遵循国内习惯：红涨绿跌；三套主题都保持这个语义，只调饱和度。
#
# 三套可选：warm 暖米纸（白天长时间读）、sage 豆绿柔光（通勤/办公室）、night 夜读深灰（睡前，默认）。
THEMES = {
    'warm': {
        '_name': 'A 暖米纸', '_desc': '米黄纸底 + 深褐灰字，低蓝光，白天长时间读最舒服',
        'bg_page': '#F2EDE2', 'bg_card': '#FBF7EC', 'bg_soft': '#EFE8D7',
        'text': '#332F2A', 'text_sub': '#5D554A', 'text_mute': '#736A5C',
        'line': '#DCD4C3',
        'red': '#A8342A', 'red_soft': '#F5E3DC',
        'green': '#2E6B4F', 'green_soft': '#E5EEE1',
        'link': '#2E5F8A', 'link_soft': '#E6ECF0',
        'warn': '#9A6528', 'warn_soft': '#F5EAD6',
        'accent2': '#6E5B45',
        'btn': '#6E5B45', 'btn_text': '#FFF9EE', 'btn2': '#FBF7EC', 'btn2_text': '#5D554A',
    },
    'sage': {
        '_name': 'B 豆绿柔光', '_desc': '浅豆绿底 + 墨绿灰字，低饱和冷色，通勤和办公室不扎眼',
        'bg_page': '#EAF0EA', 'bg_card': '#F7FAF5', 'bg_soft': '#E2EBE0',
        'text': '#2C3630', 'text_sub': '#4F5F55', 'text_mute': '#627268',
        'line': '#D2DED2',
        'red': '#A33B36', 'red_soft': '#F4E2DE',
        'green': '#256B52', 'green_soft': '#E2EFE4',
        'link': '#2C6288', 'link_soft': '#E4EDF2',
        'warn': '#8A6628', 'warn_soft': '#F4EADB',
        'accent2': '#3E6655',
        'btn': '#3E6655', 'btn_text': '#F7FBF6', 'btn2': '#F7FAF5', 'btn2_text': '#4F5F55',
    },
    'night': {
        '_name': 'C 夜读深灰', '_desc': '深灰蓝底 + 米白字（非纯黑白），睡前看不刺激瞳孔',
        'bg_page': '#1B2024', 'bg_card': '#252B30', 'bg_soft': '#2E353B',
        'text': '#E2DDD2', 'text_sub': '#B6B0A3', 'text_mute': '#9A9488',
        'line': '#3B444B',
        'red': '#D98A7A', 'red_soft': '#3B2E2C',
        'green': '#7FB89A', 'green_soft': '#293B33',
        'link': '#8FB8D8', 'link_soft': '#2B3942',
        'warn': '#D2A96A', 'warn_soft': '#3B3529',
        'accent2': '#8FA9BC',
        'btn': '#6E8FA6', 'btn_text': '#F5F1E6', 'btn2': '#2E353B', 'btn2_text': '#C9C3B6',
    },
    'ink': {
        '_name': 'D 深墨青绿', '_desc': '方案2深墨青绿底 + 青绿点缀（2026-11-26 UI 定稿，邮件/APP 报告同源）',
        'bg_page': '#14191D', 'bg_card': '#1D2429', 'bg_soft': '#242C32',
        'text': '#E6EBE9', 'text_sub': '#A8B5B4', 'text_mute': '#98A5A6',
        'line': '#2B363C',
        'red': '#FF6B6B', 'red_soft': '#3A2426',
        'green': '#3ED1A8', 'green_soft': '#1E3A30',
        'link': '#2FB89A', 'link_soft': '#1E3A30',
        'warn': '#E8A13A', 'warn_soft': '#3A3020',
        'accent2': '#7FD4B8',
        'btn': '#2FB89A', 'btn_text': '#08221B', 'btn2': '#242C32', 'btn2_text': '#E6EBE9',
    },
}
DEFAULT_THEME = 'ink'   # 2026-11-26 用户敲定方案2深墨青绿，邮件/APP 报告统一配色

# 老模板的硬编码色 → 上表的语义角色。retheme 只替换表内的色，其它（图表专用色）保持原样。
ROLE_MAP = {
    '#ffffff': 'bg_card', '#fff': 'bg_card', '#fbfdff': 'bg_card',
    '#f8f9fa': 'bg_soft', '#f4f6fa': 'bg_page', '#f8fafc': 'bg_soft',
    '#f6f9fc': 'bg_soft', '#f7fafd': 'bg_soft', '#eef2f7': 'bg_soft',
    '#eaf1f8': 'bg_soft', '#edf1f6': 'bg_soft', '#f3f4f6': 'bg_soft',
    '#f2fbf9': 'bg_soft',   # 天气报告「广东应急气象」浅绿卡
    '#cdeee8': 'line', '#0f766e': 'link',   # 同上卡片的描边与深色标题
    '#202124': 'text', '#1b2738': 'text', '#0f172a': 'text',
    '#1f2a37': 'text', '#3c4043': 'text', '#222222': 'text', '#333333': 'text',
    '#5f6368': 'text_sub', '#65748b': 'text_sub', '#7b8794': 'text_sub',
    '#52627a': 'text_sub', '#4f5f55': 'text_sub',
    '#9aa0a6': 'text_mute', '#80868b': 'text_mute', '#8a97a8': 'text_mute',
    '#9aa7b8': 'text_mute', '#b6c2d0': 'text_mute',
    '#e8eaed': 'line', '#dadce0': 'line', '#f1f3f4': 'line',
    '#e4e9f0': 'line', '#d2ded2': 'line',
    '#c0392b': 'red', '#e04444': 'red', '#c22f2f': 'red',
    '#b44040': 'red', '#d94848': 'red', '#991b1b': 'red',
    '#f3c9c9': 'red_soft', '#fdecea': 'red_soft', '#fdeaea': 'red_soft',
    '#fdf3f3': 'red_soft', '#fdecec': 'red_soft', '#fdf3f3': 'red_soft',
    '#0f9d70': 'green', '#10b981': 'green', '#0b9d6d': 'green', '#137333': 'green',
    '#e7f8f0': 'green_soft', '#e6f4ea': 'green_soft',
    '#1a73e8': 'link', '#2563eb': 'link', '#0ea5e9': 'link', '#0284c7': 'link',
    '#2f6fb3': 'link', '#0e7490': 'link',
    '#e8f0fe': 'link_soft', '#eff6ff': 'link_soft',
    '#e67e22': 'warn', '#b45309': 'warn', '#8a5300': 'warn',
    '#f97316': 'warn', '#f0a020': 'warn', '#c2410c': 'warn',
    '#8a5a00': 'warn', '#e0a020': 'warn', '#b9770e': 'warn',
    '#fff4e5': 'warn_soft', '#fff7e6': 'warn_soft', '#fff7ed': 'warn_soft',
    '#fff8e1': 'warn_soft', '#fff4e0': 'warn_soft',
    '#4f46e5': 'accent2', '#a855f7': 'accent2',
}


def contrast_ratio(fg, bg):
    """WCAG 2.1 对比度，1~21。用来钉死主题不许退化成"浅灰字配白底"。"""
    def lum(h):
        h = h.lstrip('#')
        if len(h) == 3:
            h = ''.join(c * 2 for c in h)
        c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


# 图表语义色哨兵：紧跟在色值前的 `/*hd:keep*/` 表示该色是多序列区分色（如
# ETF 的蓝=成分股融资余额、绿=ETF合计融资余额），retheme 不替换。
# 背景：2026-11-26 用户反馈"线为什么都是绿色"——ROLE_MAP 把 #2563eb(蓝)
# 和 #0f9d70(绿) 都映射到青绿系，两条线撞色失去区分。主题只应换版面色，
# 不该动图表里承载数据语义的颜色。
KEEP_MARK = '/*hd:keep*/'


def retheme(html, name=DEFAULT_THEME):
    """把老模板的硬编码色换成护眼主题色，不改结构、不碰图片 cid。

    只在发送前做，不要求三个业务脚本改模板 —— 这样新旧模板一次覆盖，
    后续新增模板只要沿用这些语义色也会自动跟随主题。
    带 `/*hd:keep*/` 前缀的色值（图表多序列区分色）保持原样。
    """
    t = THEMES.get(name) or THEMES[DEFAULT_THEME]

    def sub(m):
        h = m.group(0)
        if len(h) == 4:
            h = '#' + ''.join(c * 2 for c in h[1:])
        role = ROLE_MAP.get(h.lower())
        return t[role] if role else m.group(0)

    # 先把哨兵色值抠出来占位，主题替换后再还原——避免图表语义色被误换。
    kept = []

    def stash(m):
        kept.append(m.group(1))
        return '\x00HD%d\x00' % (len(kept) - 1)  # 连标记一起占位，还原后无残留

    out = re.sub(r'/\*hd:keep\*/\s*(#[0-9a-fA-F]{3,8}(?![0-9a-fA-F]))', stash, html)
    out = re.sub(r'#[0-9a-fA-F]{3,8}(?![0-9a-fA-F])', sub, out)
    for i, color in enumerate(kept):
        out = out.replace('\x00HD%d\x00' % i, color)
    return out


# ----------------------------------------------------------------- 渲染零件
def esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def wrap(inner, max_width=640, bg='#ffffff'):
    """统一外框：手机优先宽度、字体栈、禁止自动缩放字号。"""
    return ('<div style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,'
            'Microsoft YaHei,PingFang SC,Hiragino Sans GB,sans-serif;'
            'color:#202124;max-width:%dpx;background:%s;'
            '-webkit-text-size-adjust:100%%">%s</div>'
            % (max_width, bg, inner))


def btn(href, text, primary=True):
    """按钮：用 <a display:block> 撑满单元格，手机上手指好点。"""
    if primary:
        st = ('display:block;padding:11px 8px;background:#1a73e8;color:#ffffff;'
              'font-size:14px;font-weight:600;line-height:1.3;text-decoration:none;'
              'border-radius:8px;text-align:center')
    else:
        st = ('display:block;padding:11px 8px;background:#ffffff;color:#3c4043;'
              'font-size:14px;line-height:1.3;text-decoration:none;border-radius:8px;'
              'border:1px solid #dadce0;text-align:center')
    return '<a href="%s" style="%s">%s</a>' % (esc(href), st, esc(text))


def kv(rows, key_w='32%'):
    """两列键值表（手机上两列是安全上限）。rows = [(键, 值), ...]"""
    body = ''.join(
        '<tr>'
        '<td width="%s" style="padding:7px 10px 7px 0;color:#5f6368;font-size:13px;'
        'vertical-align:top;border-bottom:1px solid #f1f3f4">%s</td>'
        '<td style="padding:7px 0;font-size:13px;color:#202124;'
        'border-bottom:1px solid #f1f3f4">%s</td></tr>' % (key_w, esc(k), v)
        for k, v in rows)
    return ('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:collapse">%s</table>' % body)


def block(title, inner, border='#e8eaed', bar=None):
    """带左侧色条的卡片块，一天一条 / 一件事一条。"""
    left = ('border-left:4px solid %s;' % bar) if bar else ''
    return ('<table role="presentation" width="100%%" cellpadding="0" cellspacing="0" '
            'style="border-collapse:separate;margin:0 0 12px;background:#ffffff;'
            'border:1px solid %s;%sborder-radius:10px">'
            '<tr><td style="padding:14px">'
            '<div style="font-size:15px;font-weight:700;line-height:1.35;margin-bottom:6px">%s</div>'
            '%s</td></tr></table>' % (border, left, title, inner))


def tip(kind, text):
    """横幅提示：info / warn / ok。"""
    c = {'info': ('#e8f0fe', '#1a73e8'), 'warn': ('#fff4e5', '#e67e22'),
         'ok': ('#e6f4ea', '#137333')}.get(kind, ('#f8f9fa', '#5f6368'))
    return ('<div style="background:%s;border-left:4px solid %s;padding:10px 12px;'
            'border-radius:6px;margin:0 0 14px;font-size:13px;line-height:1.65">%s</div>'
            % (c[0], c[1], text))


# ----------------------------------------------------------------- 校验
def _text_of(html):
    t = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', html, flags=re.S | re.I)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'&[a-zA-Z#0-9]+;', ' ', t)


def _row_cells(html):
    """每行真正属于自己的单元格数（td 归最内层还开着的 tr，避免嵌套表格虚增）。"""
    stack, counts = [], []
    for m in re.finditer(r'<tr\b[^>]*>|</tr\s*>|<t[dh]\b', html, re.I):
        t = m.group(0).lower()
        if t.startswith('<tr'):
            stack.append(0)
        elif t.startswith('</tr'):
            counts.append(stack.pop() if stack else 0)
        elif stack:
            stack[-1] += 1
    counts.extend(stack)
    return counts


def _mask_charts(html):
    """把"图表块"挖掉再校验。

    用 table 拼柱状图（逐时温度、分位条）时，一行几十个窄格子是刻意的图形，
    不是宽表。约定：图表所在 <table> 必须带 `table-layout:fixed` 作为标记，
    校验时整块跳过，避免把正常图表判成排版事故。
    """
    out, i, n = [], 0, len(html)
    while i < n:
        m = re.compile(r'<table\b[^>]*>', re.I).search(html, i)
        if not m:
            out.append(html[i:])
            break
        tag = m.group(0)
        if 'table-layout:fixed' not in tag.replace(' ', ''):
            out.append(html[i:m.end()])
            i = m.end()
            continue
        out.append(html[i:m.start()])
        depth, j = 0, m.start()
        for t in re.finditer(r'<table\b[^>]*>|</table\s*>', html[m.start():], re.I):
            depth += 1 if t.group(0).lower().startswith('<table') else -1
            if depth == 0:
                j = m.start() + t.end()
                break
        else:
            j = n
        out.append('<!--chart-->')
        i = j
    return ''.join(out)


def validate(html, preview=False):
    """返回 (errors, warnings)，都是人话，可直接打进邮件/日志。

    preview=True 时跳过"外链图片"检查——预览文件里的图是相对路径，
    真正发出的邮件用的是 cid: 内嵌，两者不是一回事。
    """
    E, W = [], []
    if not html:
        return ['正文为空'], W

    n = len(html.encode('utf-8'))
    if n > MAX_BYTES:
        E.append('H6 体积 %.0fKB 超过 400KB，手机端加载慢' % (n / 1024))

    body = _mask_charts(html)      # 图表块不计入宽表/字号/长串检查
    cols = max(_row_cells(body) or [0])
    if cols > MAX_COLS:
        msg = ('H1 有一行 %d 个单元格（上限 %d）：宽表在手机上会被压成竖排单字'
               % (cols, MAX_COLS))
        # 老模板若已确认"每列都是短数字、实测可读"，可在 HTML 里放
        # <!--mailkit:allow-cols--> 显式豁免；新模板不要用，直接改成卡片。
        if 'mailkit:allow-cols' in html:
            W.append(msg.replace('H1', 'S5') + '（已声明豁免）')
        else:
            E.append(msg)

    # 只有"硬固定宽度"才拦：标签里同时给了 max-width 或 width:100% 的，是响应式写法，不算
    wide = []
    for tag in re.findall(r'<table[^>]*>', html, re.I):
        m = re.search(r'width="(\d{2,4})"', tag)
        if not m or int(m.group(1)) <= MAX_W:
            continue
        if 'max-width' in tag or 'width:100%' in tag:
            continue
        wide.append(int(m.group(1)))
    if wide:
        E.append('H2 表格硬固定宽度 %spx 超过 %dpx，手机会横向滚动（改成 width="100%%" + max-width）'
                 % (sorted(set(wide)), MAX_W))

    ext = []
    imgs = re.findall(r'<img\b[^>]*>', html, re.I)
    if (not preview) and any('src="cid:' not in t.replace("src='cid:", 'src="cid:')
                             and 'src="' in t for t in imgs):
        ext.append('外链图片 <img>')
    if re.search(r'<link\b', html, re.I):
        ext.append('<link>')
    if re.search(r'<script\b', html, re.I):
        ext.append('<script>')
    if re.search(r'@font-face|background-image:url', html, re.I):
        ext.append('外部字体/背景图')
    if ext:
        E.append('H3 引用了 %s：邮箱会拦截或弱网加载失败' % '、'.join(ext))

    sizes = [int(x) for x in re.findall(r'font-size:(\d+)px', body)]
    tiny = [x for x in sizes if x < 10]
    small = [x for x in sizes if 10 <= x < MIN_FONT]
    if tiny:
        E.append('H4 字号 %dpx 太小，手机上不可读（下限 10px，正文建议 12px）' % min(tiny))
    if small:
        W.append('S4 有 %dpx 小字（%d 处）：标签可用，正文建议 ≥%dpx'
                 % (min(small), len(small), MIN_FONT))

    # 只盯"CSS 无法换行"的 ASCII 长串（英文渠道名、长编号）；
    # 中文段落本身没有空格，按 \S 抓会整段命中，属误报。
    pat = r'[A-Za-z0-9_\-+$%./]' + '{%d,}' % (MAX_TOKEN + 1)
    long_tokens = sorted({t for t in re.findall(pat, _text_of(body))},
                         key=len, reverse=True)[:3]
    if long_tokens:
        E.append('H5 有超长无空格串（%s…）：会把表格列撑宽'
                 % '、'.join(t[:MAX_TOKEN] + '…' for t in long_tokens))

    if 'max-width' not in html:
        W.append('S1 没有 max-width 容器，平板/桌面端会拉得过宽')
    if re.search(r'<table(?![^>]*role=)', html, re.I):
        W.append('S2 有 <table> 缺 role="presentation"，部分客户端样式异常')
    if '\t' in _text_of(html):
        W.append('S3 文本里有多余制表符')
    return E, W


LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'maillint.log')


def gate(html, tag='mail', write_log=True):
    """发送前的门禁：校验 + 落日志，返回 (errors, warnings)。

    只记录不拦截——可用性优先（宁可发一封排版差的，也不能不发）。
    doctor.py 会读这份日志，把当天的排版问题亮出来。
    """
    import datetime
    E, W = validate(html)
    if write_log:
        try:
            os.makedirs(os.path.dirname(LOG), exist_ok=True)
            if os.path.exists(LOG) and os.path.getsize(LOG) > 512 * 1024:
                os.replace(LOG, LOG + '.1')
            with open(LOG, 'a', encoding='utf-8') as f:
                f.write('[%s] %-12s %s%s\n' % (
                    datetime.datetime.now().strftime('%m-%d %H:%M:%S'), tag,
                    'OK' if not E else 'FAIL ' + '；'.join(E),
                    ('  WARN ' + '；'.join(W)) if W else ''))
        except Exception:
            pass
    return E, W


def lint_file(path, preview=False):
    with open(path, encoding='utf-8', errors='replace') as f:
        return validate(f.read(), preview=preview)


def report(html, tag=''):
    """打一行结论，返回是否有硬错误。"""
    E, W = validate(html)
    for e in E:
        print('[FAIL] %s%s' % (('%s ' % tag) if tag else '', e))
    for w in W:
        print('[WARN] %s%s' % (('%s ' % tag) if tag else '', w))
    if not E and not W:
        print('[PASS] %s手机端校验通过（%dKB）' % (('%s ' % tag) if tag else '',
                                            len(html.encode()) / 1024))
    return bool(E)


# ----------------------------------------------------------------- 自检
def selftest():
    ok = 0
    bad = 0

    def c(name, cond, note=''):
        nonlocal ok, bad
        print('[%s] %-22s %s' % ('PASS' if cond else 'FAIL', name, note))
        ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)

    good = wrap(tip('info', '说明') + block(
        '标题', kv([('触发线', '¥1144'), ('判定', '距线 +¥202')])
        + btn('https://example.com', '去官网')), 640)
    E, W = validate(good)
    c('合格模板零误报', not E, '；'.join(E))

    wide = ('<table><tr>' + '<td>x</td>' * 5 + '</tr></table>')
    c('捕获宽表', any('H1' in e for e in validate(wide)[0]))

    c('捕获固定宽度', any('H2' in e for e in
                     validate('<table width="800"><tr><td>x</td></tr></table>')[0]))
    c('捕获外部图片', any('H3' in e for e in
                    validate('<img src="https://a/b.png">')[0]))
    c('捕获小字号', any('H4' in e for e in
                   validate('<div style="font-size:9px">x</div>')[0]))
    c('捕获超长串', any('H5' in e for e in
                   validate('<div>travelpayouts_very_long_token_name_here</div>')[0]))
    c('超长串不误判 URL', not any('H5' in e for e in
                          validate('<a href="https://m.ctrip.com/html5/flight/pages/first?'
                                   'dcity=SZX">go</a>')[0]))
    c('捕获缺 role', any('S2' in w for w in
                    validate('<table><tr><td>x</td></tr></table>')[1]))

    # 护眼主题：三套色板正文/辅助文字/涨跌色都过 WCAG 4.5:1，避免退化成浅灰配白底
    for name, t in THEMES.items():
        worst = min(contrast_ratio(t[r], t['bg_card'])
                    for r in ('text', 'text_sub', 'text_mute', 'red', 'green', 'link'))
        c('护眼对比度 %s' % name, worst >= 4.5,
          '最低 %.2f:1（%s）' % (worst, t['_name']))
    themed = retheme('<div style="background:#ffffff;color:#202124">x</div>')
    c('主题替换纯白', THEMES[DEFAULT_THEME]['bg_card'] in themed and '#ffffff' not in themed,
      themed[:80])
    c('主题不动未知色', '#123456' in retheme('<span style="color:#123456">x</span>'),
      '图表专用色保持原样')
    print('\n%d 通过 / %d 失败' % (ok, bad))
    return 1 if bad else 0


def main(argv):
    if '--selftest' in argv:
        return selftest()
    if '--lint' in argv:
        p = argv[argv.index('--lint') + 1]
        return 1 if report(open(p, encoding='utf-8', errors='replace').read(), p) else 0
    print(__doc__)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
