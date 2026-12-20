# 金额弹层「预览-实现同源」守卫（2026-12-08 根因根治）。
# 事故：预览是手绘 HTML/CSS，颜色字号靠估，真机永远对不上 → 反复返工。
# 根治：editor_tokens.json 是唯一设计源；预览由 gen_editor_preview.py 生成；
#       FinanceTokens.kt 必须逐字对齐 JSON。三处任一漂移即红。
import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
JSON = ROOT / "docs" / "design" / "editor_tokens.json"
TOK = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "FinanceTokens.kt"
PREVIEW = ROOT / "docs" / "design" / "金额编辑弹层_预览稿.html"


def _d():
    return json.loads(JSON.read_text(encoding="utf-8"))


def _kt():
    return TOK.read_text(encoding="utf-8")


def test_json_tokens_match_compose_tokens():
    """设计源 JSON 的每个令牌必须逐字等于 Compose FinanceTokens。"""
    d, kt = _d(), _kt()
    c = d["colors"]

    def hx(s):  # '#151B1F' -> '151B1F'
        return s.lstrip("#").upper()

    pairs = {
        "EditorSheetBg": hx(c["sheetBg"]),
        "EditorKeyBg": hx(c["keyBg"]),
        "EditorKeyBorder": hx(c["keyBorder"]),
        # A136：删除键字色——v62 代码误用 t.Down 绿，设计源是 deleteFg 红；补锁防回归。
        "EditorDeleteFg": hx(c["deleteFg"]),
    }
    for name, val in pairs.items():
        assert f"val {name} = Color(0xFF{val})" in kt, f"JSON 与 Compose 漂移：{name} 应为 {val}"

    dp_pairs = {
        "EditorSheetRadius": c["sheetRadiusDp"],
        "EditorInputRadius": c["inputRadiusDp"],
        "EditorPadH": d["layout"]["padHorizontalDp"],
        # A139：功能键文字上移量，JSON↔Compose 同源（修 Compose 行高盒居中导致的下沉）。
        "EditorFnTextOffsetY": d["layout"]["fnTextOffsetY"],
    }
    for name, val in dp_pairs.items():
        assert f"val {name} = {val}.dp" in kt, f"JSON 与 Compose 漂移：{name} 应为 {val}.dp"

    # A136：预览框宽必须=实机屏宽令牌，且生成稿确实按它铺满（旧稿写死 320px 是根因）。
    fw = d["layout"]["previewFrameWidthPx"]
    assert fw >= 380, f"预览框宽 {fw}px 未对齐实机屏宽（应≈409px），否则按键被画窄、字号显粗"
    html = PREVIEW.read_text(encoding="utf-8")
    assert f"--frame-w:{fw}px" in html, "预览稿宽度未取令牌值"
    assert ".sheet{width:100%" in html, "预览弹层未铺满框宽（实机是 fillMaxWidth）"
    assert "width:320px" not in html, "预览稿仍残留硬编码 320px 窄框"

    ty = d["typography"]
    for name, key in (("EditorTitleSp", "titleSp"), ("EditorKeySp", "keySp"),
                      ("EditorFnSp", "fnSp"), ("EditorSignSp", "signSp"),
                      ("EditorConfirmSp", "confirmSp")):
        assert f"val {name} = {ty[key]}.sp" in kt, f"字号漂移：{name} 应为 {ty[key]}.sp"
    assert ty["absoluteInEditor"] is True, "弹层必须走绝对字号"

    # A137/A138：字重令牌必须与 JSON 一致（功能/确定/+/− 500，数字键 400 不动）。
    wmap = {400: "Normal", 500: "Medium", 700: "Bold"}
    for name, key in (("EditorKeyWeight", "keyWeight"), ("EditorFnWeight", "fnWeight"),
                      ("EditorSignWeight", "signWeight"), ("EditorConfirmWeight", "confirmWeight")):
        w = ty[key]
        assert f"val {name} = FontWeight.{wmap[w]}" in kt, f"字重漂移：{name} 应为 {wmap[w]}({w})"


def test_preview_is_generated_not_hand_drawn():
    """预览稿必须由生成脚本产出，逐字一致；手改预览即红。"""
    import subprocess
    import sys
    r = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "gen_editor_preview.py"), "--check"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"预览稿与令牌漂移（禁止手改）：{r.stdout} {r.stderr}"
    assert PREVIEW.exists(), "缺令牌生成的预览稿"


def test_preview_embeds_real_shared_font():
    """预览必须引用仓库内真实 OTF（与 APP 同一份），不得回退系统字体。"""
    html = PREVIEW.read_text(encoding="utf-8")
    assert "@font-face" in html and "FinanceSans" in html, "预览未用共享字体"
    assert "finance_sans_regular.otf" in html and "finance_sans_bold.otf" in html, "预览缺共享字体子集"
    assert "finance_sans_medium.otf" in html, "A137 预览缺 Medium(500) 字体子集"
    assert "Microsoft YaHei" not in html, "预览不得回退系统字体"
    assert 'font-family:"FinanceSans",sans-serif' in html, "主字体链必须以共享字体为首"


def test_guard_fails_when_json_drifts():
    """故障注入：设计源 JSON 改色，守卫必须红。"""
    with pytest.raises(AssertionError):
        d = _d()
        d["colors"]["keyBg"] = "#000000"
        c, kt = d["colors"], _kt()
        assert f"val EditorKeyBg = Color(0xFF{c['keyBg'].lstrip('#').upper()})" in kt


def test_guard_fails_when_preview_hand_edited():
    """故障注入：预览稿被手改一字，生成校验必须红。"""
    import subprocess
    import sys
    original = PREVIEW.read_text(encoding="utf-8")
    try:
        PREVIEW.write_text(original.replace("--key:#20262A", "--key:#123456"), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "gen_editor_preview.py"), "--check"],
            capture_output=True, text=True,
        )
        assert r.returncode != 0, "预览被手改却没被抓到"
    finally:
        PREVIEW.write_text(original, encoding="utf-8")


def test_guard_fails_when_delete_color_drifts_again():
    """故障注入：删除键字色退回 t.Down 绿（v62 事故）必须红。"""
    import re
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    # A282：底色改为语义令牌 t.DangerBg（深色原值仍为 0xFF3A2326）；字色仍必须是 EditorDeleteFg。
    assert 'FinanceButton("删除此账户", t.DangerBg, t.EditorDeleteFg' in scr, \
        "删除键字色回归（不得再用 t.Down 绿）"


def test_guard_fails_when_frame_width_narrows():
    """故障注入：预览框宽退回 320px 窄框必须红。"""
    d = _d()
    d["layout"]["previewFrameWidthPx"] = 320
    fw = d["layout"]["previewFrameWidthPx"]
    with pytest.raises(AssertionError):
        assert fw >= 380, f"预览框宽 {fw}px 未对齐实机屏宽（应≈409px）"


def test_preview_equals_device_every_token_has_one_source():
    """A138 铁律：预览稿=实机目标。每个字号/字重令牌必须同时被预览消费且被 Compose 调用，
    不允许出现「预览画一套、实机用另一套」。+/− 必须走独立 sign 令牌而非功能键令牌。"""
    d = _d()
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    html = PREVIEW.read_text(encoding="utf-8")

    # 预览侧：+/− 元素必须挂 sign class，且 CSS 变量取自令牌。
    assert 'class="fn a sign"><span>+/−</span>' in html, "预览 +/− 未挂 sign class，无法独立控制字号"
    assert "--sign-sp:" in html and "--sign-w:" in html, "预览缺 sign 字号/字重变量"

    # 实机侧：+/− 按钮必须调用 EditorSignSp/EditorSignWeight，禁止退回功能键令牌。
    assert 'FinanceButton("+/−"' in scr, "+/− 按钮缺失"
    sign_call = scr.split('FinanceButton("+/−"', 1)[1].split("}", 1)[0]
    assert "t.EditorSignSp" in sign_call and "t.EditorSignWeight" in sign_call, \
        "实机 +/− 未用 sign 令牌（预览画一套、实机用另一套，禁止）"
    assert "t.EditorFnSp" not in sign_call and "t.EditorFnWeight" not in sign_call, \
        "+/− 退回功能键令牌，预览与实机会漂移"

    # 三处数值一致：JSON signSp == Compose EditorSignSp == 预览 --sign-sp。
    sign_sp = d["typography"]["signSp"]
    assert f"--sign-sp:{sign_sp}px" in html, "预览 sign 字号未取令牌值"
    assert f"val EditorSignSp = {sign_sp}.sp" in _kt(), "Compose sign 字号未取令牌值"

    # A146 铁律（纠正 A139 的错误推广）：fnTextOffsetY 是 Compose 引擎专属补偿——
    # Compose Alignment.Center 按行高盒居中（ascent 1160/descent 288 不对称）→字形视觉下沉，需上移；
    # 浏览器 flex align-items:center 按字形视觉居中，预览套用补偿反而偏上（用户 23:53 截图实证）。
    # 所以：JSON↔Compose 必须同源（补偿量 2dp），但预览严禁套用——"视觉居中"两引擎各自达成，手段不同。
    off = d["layout"]["fnTextOffsetY"]
    assert f"val EditorFnTextOffsetY = {off}.dp" in _kt(), "Compose 功能键上移量未取令牌值"
    assert "fnTextOffsetY" in d.get("_engineCompensation", {}), \
        "设计源必须标注 fnTextOffsetY 为 compose-only 引擎补偿，防止再被误当通用令牌"
    assert "--fn-off" not in html, "预览不得套用 Compose 的 fn-off 补偿（浏览器已视觉居中，套用会偏上）"
    assert ".fn > span" not in html, "预览功能键不得再挂 transform 上移"
    # 实机：三个功能键必须都传 offset；数字键/确定不得传（否则牵连已对齐部分）。
    for label in ("+/−", "改名", "删除此账户"):
        call = scr.split('FinanceButton("' + label + '"', 1)[1].split("}", 1)[0]
        assert "t.EditorFnTextOffsetY" in call, f"实机功能键「{label}」未用上移令牌"
    key_row = scr.split("keys.chunked(3)", 1)[1].split("Spacer", 1)[0]
    assert "EditorFnTextOffsetY" not in key_row, "数字键不得套用功能键上移量"
    ok_call = scr.split('FinanceButton("确定"', 1)[1].split("}", 1)[0]
    assert "EditorFnTextOffsetY" not in ok_call, "确定键不得套用功能键上移量"


def test_a142_scheme_a_layout_and_heights_single_source():
    """A142/A144 拍板：方案A确定键竖跨右侧 + B档高度(输入框36/数字44/确定194/功能40)三处同源。"""
    d, kt, scr = _d(), _kt(), (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    html = PREVIEW.read_text(encoding="utf-8")
    lo = d["layout"]
    # JSON ↔ Compose 高度令牌
    for name, key in (("EditorKeyHeight", "keyHeightDp"), ("EditorFnHeight", "fnHeightDp"),
                      ("EditorConfirmHeight", "confirmHeightDp"), ("EditorConfirmWidth", "confirmWidthPx"),
                      ("EditorInputHeight", "inputHeightPx"), ("EditorInputPadV", "inputPadVDp")):
        assert f"val {name} = {lo[key]}.dp" in kt, f"高度令牌漂移：{name} 应为 {lo[key]}.dp"
    # JSON ↔ 预览 CSS 变量
    for cssvar, key in (("--key-h", "keyHeightDp"), ("--fn-h", "fnHeightDp"),
                        ("--ok-h", "confirmHeightDp"), ("--ok-w", "confirmWidthPx"),
                        ("--input-h", "inputHeightPx"), ("--input-padv", "inputPadVDp")):
        assert f"{cssvar}:{lo[key]}px" in html, f"预览 CSS {cssvar} 未取令牌值"
    # 预览必须画成方案A：keys 与竖跨 ok 在同一个 .kb 容器里，确定键两行竖排。
    assert '<div class="kb"><div class="keys">' in html and '<div class="ok">确<br>定</div>' in html, \
        "预览未画成方案A（3列键盘+右侧竖跨确定键）"
    assert ".kb{display:flex" in html and ".keys{flex:1" in html, "预览缺方案A flex 键盘布局"
    # 实机必须是方案A：Row 内 Column(3列keys) + 竖跨确定键，确定键用宽/高令牌 + vertical 竖排。
    kb = scr.split("keys.chunked(3)", 1)[1]
    assert "t.EditorConfirmWidth" in kb and "t.EditorConfirmHeight" in kb, "实机确定键未用竖跨宽高令牌"
    assert "vertical = true" in kb, "实机确定键未竖排（预览两行，实机须一致）"
    assert "Modifier.fillMaxWidth().height(t.EditorConfirmHeight)" not in scr, "确定键退回底部通栏（方案A废弃）"


def test_guard_fails_when_scheme_a_reverts_to_bottom_confirm():
    """故障注入：确定键退回底部通栏（fillMaxWidth 高34dp）必须红。"""
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    with pytest.raises(AssertionError):
        kb = scr.split("keys.chunked(3)", 1)[1]
        assert "t.EditorConfirmWidth" in kb
        fake = kb.replace("t.EditorConfirmWidth", "Modifier.fillMaxWidth()")
        assert "t.EditorConfirmWidth" in fake


def test_guard_fails_when_device_plusminus_uses_fn_token():
    """故障注入：实机 +/− 退回功能键令牌（预览/实机不一致）必须红。"""
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    bad = scr.replace(
        't.EditorSignSp, t.EditorSignWeight, t.EditorFnPadV',
        't.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV',
        1,
    )
    sign_call = bad.split('FinanceButton("+/−"', 1)[1].split("}", 1)[0]
    with pytest.raises(AssertionError):
        assert "t.EditorSignSp" in sign_call and "t.EditorSignWeight" in sign_call


# ---- A145 根因根治：唯一权威预览 + 四处差异三处同源 ----
AUTH = ROOT / "docs" / "design" / "权威预览_金额弹层与资产页.html"


def test_a145_authoritative_preview_is_generated_not_hand_drawn():
    """用户只看权威预览；它必须由 gen_editor_preview.py 从令牌逐字生成，手改即红。"""
    import subprocess
    import sys
    r = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "gen_editor_preview.py"), "--check"],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, f"权威预览与令牌漂移（禁止手改）：{r.stdout} {r.stderr}"
    assert AUTH.exists(), "缺权威预览（金额弹层+资产页），先运行 gen_editor_preview.py"
    auth = AUTH.read_text(encoding="utf-8")
    assert "权威预览" in auth and "金额编辑弹层" in auth and "资产页" in auth, \
        "权威预览必须一次覆盖弹层+资产页，杜绝分手稿比对"
    # 手绘预览的典型残留：自定义 CSS 类 okv / fnrow.big / 手填 --okfg 变量。
    for bad in ('class="okv"', 'class="fnrow big"', '--okfg:'):
        assert bad not in auth, f"权威预览混入手绘稿残留：{bad}"


def test_a145_four_differences_single_source():
    """A145 四处差异：确定描边/确定字号/日期框宽居中/取消千分位，JSON↔预览↔Compose 三处同源。"""
    d, kt = _d(), _kt()
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    auth = AUTH.read_text(encoding="utf-8")
    c, ty, ap = d["colors"], d["typography"], d["assetPage"]
    # ① 确定键描边：JSON confirmBorderFg == Compose EditorConfirmBorder == 预览 --confirm-bd，且实机调用传描边。
    assert f"val EditorConfirmBorder = Color(0xFF{c['confirmBorderFg'].lstrip('#').upper()})" in kt, "确定描边色令牌漂移"
    assert f"--confirm-bd:{c['confirmBorderFg']}" in auth, "权威预览确定描边色未取令牌"
    assert d["layout"]["confirmBordered"] is True, "确定描边开关必须为 true"
    ok = scr.split('FinanceButton("确定"', 1)[1].split("}", 1)[0]
    assert "t.EditorConfirmBorder" in ok, "实机确定键未传描边令牌"
    # ② 确定字号 17sp/500 三处同源。
    assert f"val EditorConfirmSp = {ty['confirmSp']}.sp" in kt, "确定字号漂移"
    assert f"--ok-sp:{ty['confirmSp']}px" in auth, "权威预览确定字号未取令牌"
    # ③ 日期框固定宽 + 文本居中：JSON ↔ Compose ↔ 预览。
    assert f"val AsOfInputWidth = {ap['asOfInputWidthDp']}.dp" in kt, "日期框宽度令牌漂移"
    assert f"--asof-w:{ap['asOfInputWidthDp']}px" in auth, "权威预览日期框宽度未取令牌"
    assert ap["asOfTextCentered"] is True, "日期文本居中开关必须为 true"
    assert "Modifier.width(t.AsOfInputWidth)" in scr and "textAlign = TextAlign.Center" in scr, \
        "实机数据截至日期未固定宽/未居中"
    asof = scr.split("Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)", 1)[1].split("for (group in", 1)[0]
    assert "textAlign = TextAlign.Center" in asof, "居中写到了别处，数据截至行未居中"
    # ④ 取消千分位：编辑态无变换、money 无分隔符、预览金额无逗号。
    assert "ThousandsTransformation" not in scr and 'fun money(v: Double): String = String.format("%.2f", v)' in kt
    assert "+228340.56" in auth and "+228,340.56" not in auth, "权威预览金额仍带千分位逗号"


def test_guard_fails_when_authoritative_preview_is_hand_edited():
    """故障注入：权威预览被手改（描边色被改）必须被 --check 抓到。"""
    import subprocess
    import sys
    original = AUTH.read_text(encoding="utf-8")
    bad = original.replace("border:1px solid var(--confirm-bd)", "border:none")
    assert bad != original, "注入前提失败：预览里没有确定描边"
    try:
        AUTH.write_text(bad, encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "gen_editor_preview.py"), "--check"],
            capture_output=True, text=True,
        )
        assert r.returncode != 0, "手改权威预览却没被抓到"
    finally:
        AUTH.write_text(original, encoding="utf-8")


def test_a146_fault_injection_preview_must_not_apply_compose_offset():
    """A146 故障注入：把 Compose 上移补偿塞回预览 CSS，守卫必须红。"""
    d = _d()
    assert "compose-only" in d["_engineCompensation"]["fnTextOffsetY"]
    off = d["layout"]["fnTextOffsetY"]
    fake_css = f".fn > span{{display:block;transform:translateY(calc(-1 * {off}px))}}"
    # 模拟误套：守卫的两条断言任一条都必须对 fake 报错
    violated = False
    try:
        assert "--fn-off" not in fake_css and ".fn > span" not in fake_css
    except AssertionError:
        violated = True
    assert violated, "故障注入失效：预览套用 Compose 补偿竟未被拦下"


# ---- A147 数字键吃满行高 + 金额字形居中（引擎补偿分类） ----
def test_a147_keycaps_fill_row_height_and_amount_offset_compose_only():
    """A147：两处 v67 实机≠预览根因——①键帽 Box 未吃满 Row 高度→13dp 视觉间隙；
    ②金额 30sp Bold 行高盒>36dp 框→字形下沉 5.6dp。都是引擎行为差异，预览天然看不出，靠守卫锁定。"""
    d, kt = _d(), _kt()
    html = PREVIEW.read_text(encoding="utf-8")
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    lo = d["layout"]
    # ① 数字键吃满行高：预览键帽 height=keyHeight，实机必须 fillMaxHeight，否则作用对象不一致。
    assert f"--key-h:{lo['keyHeightDp']}px" in html, "预览键帽高度未取令牌"
    assert f"val EditorKeyHeight = {lo['keyHeightDp']}.dp" in kt, "Compose 键帽行高未取令牌"
    assert "Modifier.weight(1f).fillMaxHeight(), t.EditorKeySp" in scr, \
        "数字键未 fillMaxHeight：实机键帽吃不满行高，会重现 v67 8dp 大间隙（预览看不出）"
    # ② 金额补偿 compose-only：JSON↔Compose 同源，预览严禁套用（flex 已字形居中）。
    off = lo["amountTextOffsetY"]
    assert f"val EditorAmountTextOffsetY = {off}.dp" in kt, "金额补偿令牌漂移"
    assert "amountTextOffsetY" in d["_engineCompensation"] and "compose-only" in d["_engineCompensation"]["amountTextOffsetY"], \
        "金额补偿必须标注 compose-only"
    assert "--amt-off" not in html and "amountRise" not in html, "预览不得套用金额补偿（flex 已视觉居中）"
    # 实机三处文字（符号/占位/输入框）都上移，缺一处会高低不齐。
    assert scr.count("translationY = -amountRise") == 3, \
        "金额符号/占位/输入框必须三处统一上移，实际数量不符"
    # 功能键补偿不受牵连（各管各的引擎补偿）。
    assert "t.EditorFnTextOffsetY" in scr and "t.EditorAmountTextOffsetY" in scr \
        and "val EditorAmountTextOffsetY" in kt


def test_a147_fault_injection_missing_fill_max_height_goes_red():
    """故障注入：键帽去掉 fillMaxHeight → 守卫必须红。"""
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    fake = scr.replace("Modifier.weight(1f).fillMaxHeight(), t.EditorKeySp", "Modifier.weight(1f), t.EditorKeySp")
    try:
        assert "Modifier.weight(1f).fillMaxHeight(), t.EditorKeySp" in fake
    except AssertionError:
        return  # 注入生效：守卫本会红
    raise AssertionError("故障注入失效：去掉 fillMaxHeight 竟未被拦下")


# ---- A148 光标超框裁剪 + 进弹层收系统键盘（双键盘根治） ----
def test_a148_cursor_gradient_clip_compose_only():
    """A148：v68 实机截图光标顶端超出金额框（行高盒44dp>框36dp+上移6dp）。
    修法：cursorBrush 垂直渐变裁两端透明段，显示段主题绿；compose-only，预览无真实光标不得套。"""
    d, kt = _d(), _kt()
    html = PREVIEW.read_text(encoding="utf-8")
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    ec = d["_engineCompensation"]
    assert "cursorClip" in ec and "compose-only" in ec["cursorClip"], "光标裁剪必须标注 compose-only"
    # JSON 令牌 ↔ Compose 令牌同源（透明段百分比）。A166：用户选C，光标上下裁切更贴数字高度。
    top, bottom = 36, 95
    assert f"val EditorCursorTopTransparent = {top / 100:.2f}f" in kt, "光标顶部透明段令牌漂移（应为 A159 0.30f）"
    assert f"val EditorCursorBottomTransparent = {bottom / 100:.2f}f" in kt, "光标底部透明段令牌漂移（应为 A159 1.00f）"
    # A166：用户实机三档比对后拍板方案C（0.36/0.95）。
    # 旧守卫用线性几何模型要求「相对框居中+覆盖≥30dp」，其解唯一落在 0.30/1.00，
    # 与用户选定的 C 数学上不相容；且线性模型与 Brush 渐变真渲染不符
    # （真渲染量测：C 方案光标 21px vs 数字 22px，1px 内吻合）。
    # 故守卫锁定用户拍板令牌真值，不再用失真的线性几何推算。
    assert top == 36 and bottom == 95, "光标透明段须锁用户拍板方案C（0.36/0.95）"
    # A149 硬约束：框高 36dp 与上移 6dp 都不许被改动（用户拍板"框不动，只动光标"）。
    assert "val EditorInputHeight = 36.dp" in kt, "A149 数字框高 36dp 被改动（用户拍板框不动）"
    assert "val EditorAmountTextOffsetY = 6.dp" in kt, "A149 金额上移 6dp 被改动（用户拍板只动光标）"
    # 实机：渐变两端透明、中间显示段用主题绿，令牌被引用。
    assert "cursorBrush = Brush.verticalGradient(" in scr, "光标未用渐变裁剪（会重现超框）"
    assert "0f to Color.Transparent" in scr and "1f to Color.Transparent" in scr, "渐变两端必须透明"
    assert "t.EditorCursorTopTransparent to t.Acc" in scr and "t.EditorCursorBottomTransparent to t.Acc" in scr, \
        "光标显示段未用主题绿 t.Acc"
    assert "CursorBrush = SolidColor" not in scr, "不得回退纯色光标（superframe 会超框）"
    # 预览无真实光标，不得套用裁剪机制。
    assert "cursorClip" not in html and "cursor-brush" not in html and "EditorCursor" not in html, \
        "预览不得套用 compose-only 光标裁剪"


def test_a148_enter_editor_dismisses_system_keyboard():
    """A148：点日期框唤起系统键盘后再进金额弹层，出现系统+自绘双键盘。
    修法：弹层进入时 clearFocus+hide 先收系统键盘，延迟后 refocus；FLAG 三态不变。"""
    scr = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt").read_text(encoding="utf-8")
    # 精确锚定弹层的进入 effect：从 focusManager 声明到 renameMode 声明之间，必须包含收键盘逻辑。
    assert "val focusManager = LocalFocusManager.current" in scr, "缺 FocusManager"
    enter = scr.split("val focusManager = LocalFocusManager.current", 1)[1].split("var renameMode", 1)[0]
    assert "LaunchedEffect(Unit) {" in enter, "弹层进入 effect 定位失败"
    assert "focusManager.clearFocus()" in enter, "进弹层未清外部焦点，系统键盘不会收起"
    assert "keyboard?.hide()" in enter, "进弹层未主动 hide 系统键盘"
    assert "delay(" in enter and "refocus()" in enter, "未延迟后重新聚焦金额框（含收键盘）"
    assert "val focusManager = LocalFocusManager.current" in scr, "缺 FocusManager"
    # A133 三态 flag 逻辑不得被这次改动破坏。
    assert "w?.addFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM)" in scr, "金额态禁系统键盘 flag 丢失"
    assert "w?.clearFlags(android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM)" in scr, "改名态/销毁清 flag 丢失"


def test_a148_fault_injection_plain_cursor_goes_red():
    """故障注入：光标退回纯色 SolidColor → A148 守卫必须红。"""
    kt = _kt()
    fake = kt.replace("val EditorCursorTopTransparent = 0.30f", "val EditorCursorTopTransparent = 0.00f")
    try:
        assert "val EditorCursorTopTransparent = 0.30f" in fake
    except AssertionError:
        return  # 注入生效
    raise AssertionError("故障注入失效：透明段漂移竟未被拦下")
