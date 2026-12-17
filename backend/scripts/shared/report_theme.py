# -*- coding: utf-8 -*-
"""报告终版处理：一份 HTML，落地即方案2深墨青绿（治本白闪 + 排版固化）。

背景（2026-11-26 用户反馈）：
  APP 报告 WebView 加载的是后端邮件模板（写死浅色），靠 ReportTheme.inject 在
  onPageFinished 事后换肤 -> 首帧必然白闪 0.x 秒；且 JS 逐个 DOM 换肤漏了
  <b>/<a>/border，导致关键数值"隐形"、机票白边、排版错位。

治本方案：报告落地到 backend/data/reports/ 供 APP 读取前，先经过本模块：
  1) retheme(ink) —— 颜色字符串替换成方案2色板（inline style，首帧即深色，无闪）；
  2) 注入 <style> —— 手机排版修正（单列居中、建议卡两栏、隐藏重叠提示字等），
     同样首帧生效；
  3) 打 data-hd-theme="ink2" 标记 —— APP 的 ReportTheme.inject 见到该标记后
     跳过整体换肤（避免把方案2 #14191D 覆盖成 #1B2024），只做红涨绿跌着色。

邮件端不受影响：发邮件用的是未经 finalize 的原始 html，由 mailkit.retheme
（默认 ink）单独换色，两端配色同源、各用适配载体。
"""
import os
import sys

# mailkit 位于 rebuild/guard/，加入搜索路径以复用其 ROLE_MAP / retheme。
_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_GUARD = os.path.join(_SCRIPTS, 'rebuild', 'guard')
if _GUARD not in sys.path:
    sys.path.insert(0, _GUARD)
import mailkit  # noqa: E402

THEME = 'ink'
MARKER = 'data-hd-theme="ink2"'

# 手机排版修正：首帧即生效，杜绝"框不对齐 / 右边空 / 横向滑动 / 提示字重叠"。
# 规则来自 2026-11-26 逐项敲定的设计稿（render.py 8 条规则），此处固化为静态 CSS。
_VIEWPORT_META = '<meta name="viewport" content="width=device-width,initial-scale=1">'

# 注意：不要在注入 CSS 里无条件加 viewport meta——原报告（如 ETF make_html.py）
# 已有一个，重复 meta 会让媒体查询基准不可靠。finalize() 里改为条件注入。
_LAYOUT_CSS = """
<style id="hd-app-theme">
html,body{background:#14191D!important;color:#E6EBE9!important;
  -webkit-text-size-adjust:100%!important;width:100%!important;margin:0!important;}
.wrap,body>div[style*="max-width"],div[style*="1240px"]{
  max-width:100%!important;width:100%!important;margin:0 auto!important;
  padding:12px 14px 32px!important;}
*{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif!important;
  box-sizing:border-box!important;}
canvas{max-width:100%!important;}
table{max-width:100%!important;}
/* ETF 横滑兜底：若原报告 CSS 未修，这里再钉死一次（1fr→minmax(0,1fr)+min-width:0） */
@media(max-width:1100px){
  .grid3,.summary{grid-template-columns:minmax(0,1fr)!important;min-width:0!important}
  .card{min-width:0!important;overflow:hidden!important}
  table{table-layout:fixed!important;width:100%!important}
  th,td{white-space:normal!important;word-break:break-word!important}
}
/* 建议卡：三等分 td 单列 + 内部左右两栏（消"右边空"） */
td[width="33.33%"]{display:block!important;float:none!important;
  width:100%!important;max-width:100%!important;padding:0 0 10px!important;}
td[width="33.33%"]>div[style*="border"]{
  display:grid!important;grid-template-columns:70px 1fr!important;
  column-gap:10px!important;align-items:center!important;padding:11px 13px!important;}
td[width="33.33%"]>div[style*="border"]>div:nth-child(1){grid-column:1;grid-row:1;margin-top:0!important;font-size:22px!important;}
td[width="33.33%"]>div[style*="border"]>div:nth-child(2){grid-column:1;grid-row:2;margin-top:1px!important;}
td[width="33.33%"]>div[style*="border"]>div:nth-child(3){grid-column:1;grid-row:3;margin-top:4px!important;justify-self:start;}
td[width="33.33%"]>div[style*="border"]>div:nth-child(4){grid-column:2;grid-row:1/span 2;margin-top:0!important;align-self:end;white-space:nowrap!important;}
td[width="33.33%"]>div[style*="border"]>div:nth-child(5){grid-column:2;grid-row:3;margin-top:3px!important;}
/* 隐藏图表操作提示伪元素（功能保留，仅去与网格重叠的文字） */
.card.zoomable .chartbox::after{content:none!important;display:none!important;}
/* ETF 页滑动不跟手兜底：内嵌图只响应点击放大，触摸纵向滑动交还页面滚动。
   pan/pinch 已在源码 make_html.py 关闭；这里再钉死 touch-action 防产物漏改。 */
.chartbox canvas{touch-action:pan-y!important;}
/* ETF 汇总卡与天气/机票统一为方案2卡片色（原蓝渐变在深色页里成孤岛）。 */
.sumcard{background:linear-gradient(135deg,#242C32,#1D2429)!important;color:#E6EBE9!important;}
.sumcard .v{font-variant-numeric:tabular-nums;}
/* A161（2026-12-09 用户实测第二轮，设计库固化）：
   1) 实况秒更四行文字在绿框内上下居中：原 padding 被通用 12/14/32!important 覆盖成
      上12/下32（实机量上24/下50，偏上）；改上22/下22，22=(12+32)/2 故框高不变。
   2) 更新时间戳相对「上方实况条」与「下方天气卡片顶」居中：
      上 = #hd-stamp padding-top；下 = 外层 table padding-top（到卡片顶，
      不含卡片内 12px spacer——上一轮误把 spacer 计入下间隙才误判居中）。
      原 20/8（实机量上32/下6，偏下）；视觉居中必须量【字形墨迹】而非 Range 行盒：
      行盒 14/14 时墨迹实测上17.5/下15.5（偏下 1px），故 padding-top 14→13。
   注：id 选择器优先级高于通用 body>div[style*="max-width"] 的 12/14/32!important；
       table 规则须限定 data-hd-report="weather"，不得影响 ETF/机票两页（用户已认可）。 */
body>div#hd-live-strip{margin-top:14px!important;padding:22px 14px 22px!important;}
body>div#hd-stamp{padding:6.5px 14px 6.5px!important;}
body>table[data-hd-report="weather"]{padding-top:2px!important;}
/* A169（2026-12-10 用户拍板「ETF 间隙 C」）：ETF/机票页戳后紧跟 .wrap，
   通用规则 padding 12/14/32 把戳下撑到 32px + wrap 顶 12px = 下间隙 56px。
   相邻兄弟选择器只命中「戳+.wrap」（天气页戳后是 table，天然不受影响），
   把戳 padding 收到 13/4、wrap 顶归零 → 字形墨迹上 17 / 下 16，上下一致。 */
body>div#hd-stamp+.wrap{padding-top:0!important;}
body>div#hd-stamp:has(+.wrap){padding:13px 14px 4px!important;}
</style>
"""


def finalize(html: str) -> str:
    """把原始报告 html 处理成方案2深墨青绿、排版已修正的 APP 终版。"""
    if not html:
        return html
    if MARKER in html:          # 幂等：避免重复注入
        return html
    out = mailkit.retheme(html, THEME)
    # viewport meta 条件注入：源码已有则不再加，杜绝重复 meta 破坏媒体查询基准。
    if 'name="viewport"' not in out and 'name=\'viewport\'' not in out:
        out = out.replace('<head>', '<head>' + _VIEWPORT_META, 1) if '<head>' in out \
            else _VIEWPORT_META + out
    # 标记写到 <html> 标签上，供 APP inject 识别。
    if '<html' in out:
        out = out.replace('<html', '<html ' + MARKER, 1)
    else:
        # 机票等邮件片段无 <html> 根标签：补一个带标记的包裹层。
        out = '<div ' + MARKER + '>' + out + '</div>'
    # 注入排版 CSS：优先放 </head> 前，保证首帧生效。
    if '</head>' in out:
        out = out.replace('</head>', _LAYOUT_CSS + '</head>', 1)
    elif '<body' in out:
        out = out.replace('<body', _LAYOUT_CSS + '<body', 1)
    else:
        out = _LAYOUT_CSS + out
    return out


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='报告 html -> 方案2 APP 终版')
    ap.add_argument('src')
    ap.add_argument('dst')
    a = ap.parse_args()
    with open(a.src, encoding='utf-8') as f:
        raw = f.read()
    res = finalize(raw)
    with open(a.dst, 'w', encoding='utf-8') as f:
        f.write(res)
    print('finalized', a.dst, len(res), 'bytes')
