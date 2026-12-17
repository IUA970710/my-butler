#!/usr/bin/env python3
"""从 docs/design/editor_tokens.json 生成预览稿（唯一设计源）。

用法：
    python tools/gen_editor_preview.py            # 生成两份预览 HTML
    python tools/gen_editor_preview.py --check    # 校验已生成 HTML 与令牌一致（CI 用）

A145 根因根治：2026-12-08 反复出现「预览≠实机」，根因是工作区存在手绘预览稿
（颜色/字号/描边/间隙全靠估），不在守卫覆盖范围。根治办法：
  1. editor_tokens.json 是 UI 唯一设计源；
  2. 本脚本生成【权威预览】（金额弹层 + 资产页一次看全），用户只看这一份；
  3. 守卫锁：权威预览逐字 == 生成产物；JSON ↔ Compose 逐字一致。
任何手改预览/手绘新预览的行为都会被 --check 抓到。
"""
import argparse
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOKENS = ROOT / "docs" / "design" / "editor_tokens.json"
PREVIEW = ROOT / "docs" / "design" / "金额编辑弹层_预览稿.html"
AUTHORITATIVE = ROOT / "docs" / "design" / "权威预览_金额弹层与资产页.html"


def load():
    return json.loads(TOKENS.read_text(encoding="utf-8"))


def _css_vars(d):
    c, ty, lo, ap = d["colors"], d["typography"], d["layout"], d["assetPage"]
    return f"""  --sheet:{c['sheetBg']}; --sheet-r:{c['sheetRadiusDp']}px; --input:{c['inputBg']};
  --input-bd:{c['inputBorder']}; --input-r:{c['inputRadiusDp']}px; --card:{c['cardBg']};
  --key:{c['keyBg']}; --key-bd:{c['keyBorder']}; --key-fg:{c['keyFg']};
  --fn-a:{c['fnPlusBg']}; --fn-b:{c['fnRenameBg']}; --fn-c:{c['fnDeleteBg']};
  --confirm:{c['confirmBg']}; --confirm-fg:{c['confirmFg']}; --confirm-bd:{c['confirmBorderFg']};
  --txt:{c['titleFg']}; --sub:{c['renameFg']}; --up:{c['deleteFg']};
  --amt-sp:{ty['amountSp']}px; --amt-w:{ty['amountWeight']};
  --title-sp:{ty['titleSp']}px; --title-w:{ty['titleWeight']};
  --key-sp:{ty['keySp']}px; --key-w:{ty['keyWeight']};
  --fn-sp:{ty['fnSp']}px; --fn-w:{ty['fnWeight']};
  --sign-sp:{ty['signSp']}px; --sign-w:{ty['signWeight']};
  --ok-sp:{ty['confirmSp']}px; --ok-w:{ty['confirmWeight']};
  --pad-h:{lo['padHorizontalDp']}px; --pad-v:{lo['padVerticalDp']}px;
  --gap:{lo['keyGapDp']}px; --row-gap:{lo['rowGapDp']}px;
  --key-h:{lo['keyHeightDp']}px; --fn-h:{lo['fnHeightDp']}px; --ok-h:{lo['confirmHeightDp']}px;
  --ok-w:{lo['confirmWidthPx']}px; --input-h:{lo['inputHeightPx']}px; --input-padv:{lo['inputPadVDp']}px;
  --frame-w:{lo['previewFrameWidthPx']}px;
  --asof-w:{ap['asOfInputWidthDp']}px;
}}"""


def _base_css(d):
    ok_bd = "1px solid var(--confirm-bd)" if d["layout"]["confirmBordered"] else "none"
    asof_align = "center" if d["assetPage"]["asOfTextCentered"] else "left"
    return f"""@font-face{{font-family:"FinanceSans";src:url("fonts/finance_sans_regular.otf") format("opentype");font-weight:400;font-display:block}}
@font-face{{font-family:"FinanceSans";src:url("fonts/finance_sans_medium.otf") format("opentype");font-weight:500;font-display:block}}
@font-face{{font-family:"FinanceSans";src:url("fonts/finance_sans_bold.otf") format("opentype");font-weight:700;font-display:block}}
*{{box-sizing:border-box}}
body{{margin:0;background:#14191D;color:var(--txt);font-family:"FinanceSans",sans-serif;padding:24px}}
.frame{{width:var(--frame-w);margin:0 auto}}
.cap{{color:var(--confirm-fg);font-size:13px;margin-bottom:10px}}
.sheet{{width:100%;background:var(--sheet);border-radius:var(--sheet-r) var(--sheet-r) 0 0;
  padding:var(--pad-v) var(--pad-h)}}
.t{{font-size:var(--title-sp);font-weight:var(--title-w);margin-bottom:10px}}
.f{{background:var(--input);border:1px solid var(--input-bd);border-radius:var(--input-r);
  padding:var(--input-padv) 12px;display:flex;align-items:center;min-height:var(--input-h);margin-bottom:10px}}
.amt{{font-size:var(--amt-sp);font-weight:var(--amt-w)}}
.caret{{display:inline-block;width:2px;height:27px;background:var(--confirm-fg);margin-left:2px}}
/* A142 方案A：键盘 3 列 + 右侧竖跨确定键 */
.kb{{display:flex;gap:var(--gap);align-items:stretch}}
.keys{{flex:1;display:grid;grid-template-columns:repeat(3,1fr);gap:var(--gap)}}
.k{{background:var(--key);border:1px solid var(--key-bd);border-radius:9px;height:var(--key-h);
  display:flex;align-items:center;justify-content:center;font-size:var(--key-sp);font-weight:var(--key-w);color:var(--key-fg)}}
.fnrow{{display:grid;grid-template-columns:repeat(3,1fr);gap:var(--gap);margin-top:var(--row-gap)}}
.fn{{border-radius:9px;height:var(--fn-h);display:flex;align-items:center;justify-content:center;
  font-size:var(--fn-sp);font-weight:var(--fn-w)}}
.fn.a{{background:var(--fn-a);color:var(--txt)}} .fn.b{{background:var(--fn-b);color:var(--sub)}}
.fn.c{{background:var(--fn-c);color:var(--up)}}
.fn.sign{{font-size:var(--sign-sp);font-weight:var(--sign-w)}}
/* A146：预览用浏览器 flex 按字形视觉居中，不套 Compose 的 fnTextOffsetY 行高盒补偿。 */
.ok{{flex:none;width:var(--ok-w);border-radius:9px;background:var(--confirm);color:var(--confirm-fg);
  border:{ok_bd};height:var(--ok-h);display:flex;align-items:center;justify-content:center;text-align:center;
  line-height:1.6;letter-spacing:1px;font-size:var(--ok-sp);font-weight:var(--ok-w)}}
/* A145 资产页：数据截至整行居中 + 日期框固定宽 + 文本居中 */
.netpad{{padding:8px 18px 12px;text-align:center}}
.netpad .hd{{font-size:16px;font-weight:700;color:var(--sub);margin-bottom:2px}}
.netpad .big{{font-size:30px;font-weight:700;letter-spacing:.5px}}
.netpad .row{{display:flex;justify-content:center;gap:26px;margin-top:10px;font-size:12px}}
.netpad .row b{{display:block;font-size:15px;margin-top:2px}}
.netpad .row b.neg{{color:var(--up)}}
.asof{{display:flex;align-items:center;justify-content:center;gap:8px;padding:6px 16px;font-size:11px;color:var(--sub)}}
.asof .box{{background:var(--input);border:1px solid var(--input-bd);border-radius:7px;color:var(--txt);
  padding:5px 8px;text-align:{asof_align};width:var(--asof-w)}}"""


def render_editor(d):
    keys = "".join(f'<div class="k">{k}</div>'
                   for k in ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫"])
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>金额编辑弹层 · 令牌生成预览</title>
<style>:root{{
{_css_vars(d)}
{_base_css(d)}</style></head><body>
<div class="frame">
<div class="cap">金额编辑弹层 · 由 editor_tokens.json 自动生成（禁止手改）</div>
<div class="sheet">
  <div class="t">修改金额 · 东方财富</div>
  <div class="f"><span class="amt">+228340.56<span class="caret"></span></span></div>
  <div class="kb"><div class="keys">{keys}</div><div class="ok">确<br>定</div></div>
  <div class="fnrow"><div class="fn a sign"><span>+/−</span></div><div class="fn b"><span>改名</span></div><div class="fn c"><span>删除此账户</span></div></div>
</div>
</div>
</body></html>
"""


def render_authoritative(d):
    """权威预览：金额弹层 + 资产页一次看全，用户只看这一份。"""
    keys = "".join(f'<div class="k">{k}</div>'
                   for k in ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫"])
    sep = "，" if d["assetPage"]["thousandsSeparator"] else ""
    net = f"316{sep}650.79" if sep else "299820.14"
    assets = f"328{sep}682.62" if sep else "310450.28"
    debts = f"12{sep}031.83" if sep else "13420.66"
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>权威预览 · 金额弹层与资产页（令牌生成）</title>
<style>:root{{
{_css_vars(d)}
{_base_css(d)}
.two{{display:flex;gap:26px;align-items:flex-start;flex-wrap:wrap}}
.two .frame{{margin:0}}
.note{{color:var(--sub);font-size:12px;margin:10px 0 24px;line-height:1.8}}
.note b{{color:var(--confirm-fg)}}</style></head><body>
<div class="note"><b>权威预览</b> · 本页由 editor_tokens.json 自动生成，与实机逐字同源；手绘预览稿一律作废。金额格式：{'千分位' if sep else '无千分位逗号'}。</div>
<div class="two">
<div>
<div class="cap">① 金额编辑弹层</div>
<div class="frame"><div class="sheet">
  <div class="t">修改金额 · 东方财富</div>
  <div class="f"><span class="amt">+228340.56<span class="caret"></span></span></div>
  <div class="kb"><div class="keys">{keys}</div><div class="ok">确<br>定</div></div>
  <div class="fnrow"><div class="fn a sign"><span>+/−</span></div><div class="fn b"><span>改名</span></div><div class="fn c"><span>删除此账户</span></div></div>
</div></div>
</div>
<div>
<div class="cap">② 资产页（数据截至行）</div>
<div class="frame"><div class="sheet">
  <div class="netpad">
    <div class="hd">净资产</div><div class="big">{net}</div>
    <div class="row"><div>总资产<b>{assets}</b></div><div>总负债<b class="neg">{debts}</b></div></div>
  </div>
  <div class="asof"><span>数据截至</span><span class="box">2026-12-08</span></div>
</div></div>
</div>
</div>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="校验已生成 HTML 与令牌一致")
    args = ap.parse_args()
    d = load()
    expected = {PREVIEW: render_editor(d), AUTHORITATIVE: render_authoritative(d)}
    if args.check:
        for path, exp in expected.items():
            assert path.exists(), f"缺预览稿：{path}，先运行 python tools/gen_editor_preview.py"
            actual = path.read_text(encoding="utf-8")
            assert actual == exp, f"预览稿与令牌漂移（禁止手改）：{path.name}，请重新运行生成脚本"
        print("OK: 两份预览稿均与 editor_tokens.json 逐字一致")
    else:
        for path, exp in expected.items():
            path.write_text(exp, encoding="utf-8")
            print("generated:", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
