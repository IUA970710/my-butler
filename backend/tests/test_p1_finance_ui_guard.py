# P1 财务统计 UI 防复发守卫。
# 根因事故 2026-12-08：预览稿是 HTML/CSS，APP 实现是另一套 Compose，
# 两者没有共享令牌 → 真机字体/颜色/卡片/按钮全与已确认稿不一致。
# 本守卫把「预览稿 = 唯一设计源」锁死：CSS 变量与 Compose 令牌任一处漂移即红。
import hashlib
import json
import pathlib
import re

import pytest
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = pathlib.Path(__file__).resolve().parents[2]
HTML = ROOT / "docs" / "design" / "P1财务统计_预览稿.html"
KT = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "FinanceTokens.kt"
SCREEN = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt"

# CSS 变量 -> Compose 令牌名
TOKEN_MAP = {
    "bg": "Bg", "card": "Card", "line": "Line", "txt": "Txt", "sub": "Sub",
    "acc": "Acc", "up": "Up", "down": "Down", "warn": "Warn", "warnbg": "WarnBg",
}


def _css():
    return HTML.read_text(encoding="utf-8")


def _kt():
    return KT.read_text(encoding="utf-8")


def _check_tokens(css, kt):
    for css_name, kt_name in TOKEN_MAP.items():
        m = re.search(r"--%s:\s*#([0-9A-Fa-f]{6})" % css_name, css)
        assert m, "预览稿缺 CSS 变量 --%s" % css_name
        k = re.search(r"val\s+%s\s*=\s*Color\(0xFF([0-9A-Fa-f]{6})\)" % kt_name, kt)
        assert k, "FinanceTokens 缺令牌 %s" % kt_name
        assert m.group(1).upper() == k.group(1).upper(), (
            "令牌漂移：--%s=%s 但 FinanceTokens.%s=%s"
            % (css_name, m.group(1), kt_name, k.group(1))
        )


def test_design_tokens_match_preview_css():
    """CSS 变量与 Compose 令牌必须逐字一致——这是本次事故的直接根因。"""
    _check_tokens(_css(), _kt())


def test_font_chain_matches_preview():
    """真机字体偏差根治：预览与 APP 共用同一份 OFL 字体子集，不再依赖系统字体。"""
    css, kt = _css(), _kt()
    assert "@font-face" in css and "FinanceSans" in css, "预览稿未内嵌共享字体"
    for weight in ("finance_sans_regular.otf", "finance_sans_bold.otf"):
        assert weight in css, "预览稿缺共享字体 %s" % weight
        assert "R.font.%s" % weight[:-4] in kt, "Compose 缺共享字体 %s" % weight
    assert "DeviceFontFamilyName" not in kt, "不得回退到系统设备字体（与预览不一致）"
    assert "PingFang SC" not in css and "Microsoft YaHei" not in css,\
        "预览字体链不得再用 Android 不存在的字体"


def test_money_format_has_no_thousands_separator():
    """A145 用户拍板取消千分位逗号：金额一律 %.2f，权威预览与实机同口径。"""
    kt = _kt()
    assert 'String.format("%.2f", v)' in kt, "金额必须无千分位（%.2f）"
    assert '%,.2f' not in kt, "A145：千分位逗号已取消，不得回归"
    assert json.loads((ROOT / "docs" / "design" / "editor_tokens.json").read_text(encoding="utf-8"))["assetPage"]["thousandsSeparator"] is False, \
        "设计源 thousandSeparator 必须为 false"


def test_item_card_style_present():
    """预览稿每项有底色+边框+10dp 圆角；旧实现是裸 Row。"""
    s = SCREEN.read_text(encoding="utf-8")
    assert "t.Item" in s and "t.Line" in s and "t.CardRadius" in s, "条目卡片样式丢失"
    assert "background(t.Item" in s, "条目缺底色"


def test_top_edit_button_removed_a128():
    """A128 用户拍板删除编辑模式：顶栏 ⋯ 编辑、底部编辑/删除、保存到本机全删，
    改为点金额弹数字键盘改值、确定即自动保存。原「空占位按钮」约束随之作废。"""
    s = SCREEN.read_text(encoding="utf-8")
    for old in ("⋯ 编辑", "编辑 / 删除", "保存到本机", "AssetEditRow"):
        assert old not in s, "旧编辑模式按钮必须删除：%s" % old
    assert "editingAmount" in s and "AmountEditorDialog" in s, "金额点击编辑弹层缺失"
    assert "addingAccount" in s and "AddAccountDialog" in s, "新增账户弹层缺失"


def test_subtitle_copy_matches_preview():
    """A129（2026-12-08）：删折叠提示句，「净资产」三字作表头加大加粗放到金额上面。
    预览稿（唯一设计源）与 Compose 实现必须同口径。"""
    s = SCREEN.read_text(encoding="utf-8")
    css = _css()
    old = "净资产 · 点击「▾」折叠各组"
    assert old not in css and old not in s, "折叠提示句必须删除"
    assert '<div class="hd">净资产</div>' in css, "预览稿缺净资产表头"
    assert 'FTxt("净资产", fs(t.TitleSp), t.Sub, FontWeight.Bold)' in s, \
        "实现里净资产表头未加大加粗"
    # 表头在金额数字之前
    assert s.index('FTxt("净资产"') < s.index("FTxt(t.money(net)"), "净资产表头必须在金额上面"


def test_fold_arrow_enlarged_bold_and_green_line_gone():
    """折叠箭头 10sp 常规→19sp 粗体；金额下的绿色下划线删除。"""
    tok, scr = _kt(), SCREEN.read_text(encoding="utf-8")
    assert "val ArrowSp = 19.sp" in tok, "折叠箭头字号未加大"
    assert 'FTxt(if (isCollapsed) "▸" else "▾", fs(t.ArrowSp), t.Acc, FontWeight.Bold)' in scr, \
        "折叠箭头未加粗"
    assert "bottomBorder(t.Acc)" not in scr, "金额下绿线未删除"


def test_no_global_material_theme_colors():
    """旧实现用 cs.surface/onSurface（App 全局米黄主题）导致颜色偏差，禁止回退。"""
    s = SCREEN.read_text(encoding="utf-8")
    for bad in ("cs.surface", "cs.onSurface", "cs.primary", "cs.onSurfaceVariant"):
        assert bad not in s, "不得再用全局主题色 %s，必须用 FinanceTokens" % bad


def test_guard_fails_when_compose_token_drifts():
    """故障注入：Compose 令牌改色必须红。"""
    with pytest.raises(AssertionError):
        _check_tokens(_css(), _kt().replace("val Acc = Color(0xFFCFD5D9)", "val Acc = Color(0xFF000000)"))


def test_guard_fails_when_preview_token_drifts():
    """故障注入：预览稿改色同样必须红（防止只改稿不改实现蒙混过关）。"""
    with pytest.raises(AssertionError):
        _check_tokens(_css().replace("--acc:#CFD5D9", "--acc:#123456"), _kt())


# ---- 2026-12-08 第二轮真机反馈：字号比例 / 粗体 / 截止日自动 / 首页检查更新 ----
def test_font_size_scaled_by_screen_width():
    """预览稿在 340px 手机框里设计；真机屏更宽，直接照搬 sp 会让字占画幅偏小。"""
    tok, scr = _kt(), SCREEN.read_text(encoding="utf-8")
    assert "DESIGN_FRAME_DP = 340" in tok, "缺预览稿设计基准宽度 340"
    assert "screenWidthDp" in tok and "coerceIn(0.9f, 1.35f)" in tok, "字号未做屏宽等比缩放"
    assert "fun fs(base: TextUnit)" in scr, "ScreensFinance 缺字号缩放包装函数 fs()"
    assert scr.count("fs(t.") >= 20, "非弹层字号未走 fs()，仍会占画幅偏小"
    # A135：金额弹层内字号走绝对值对齐目标预览，改名输入框是弹层内，允许裸字号。
    for bad in ("fontSize = t.AsofSp",):
        assert bad not in scr, f"裸字号未缩放：{bad}"


def test_bold_weights_match_preview_b_tags():
    """预览稿总资产/总负债数字、分组小计都是 <b> 粗体；v50 漏掉导致观感偏细。"""
    scr = SCREEN.read_text(encoding="utf-8")
    for line in ("FTxt(t.money(assets), fs(t.RowValueSp), t.Txt, FontWeight.Bold)",
                 "FTxt(t.money(debts), fs(t.RowValueSp), t.Down, FontWeight.Bold)"):
        assert line in scr, f"预览稿粗体未落地：{line}"
    seg = scr[scr.index("t.money(subtotal)"):scr.index("t.money(subtotal)") + 160]
    assert "FontWeight.Bold" in seg, "分组小计缺粗体"


def test_asof_auto_updates_on_data_change():
    """用户要求：数据有改动就把截止日自动更新到修改当天，但仍保留手动输入框。"""
    store = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
             / "data" / "AssetStore.kt").read_text(encoding="utf-8")
    scr = SCREEN.read_text(encoding="utf-8")
    ctrl = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
            / "presentation" / "finance" / "FinanceController.kt").read_text(encoding="utf-8")
    assert "fun today()" in store and "Asia/Shanghai" in store, "缺北京时间当天日期函数"
    # A128：改为 persist(next, AssetStore.today()) 统一写入，增删改仍自动刷新截止日。
    assert "persist(" in ctrl and ctrl.count("AssetStore.today()") >= 3, "增删改未自动刷新截止日"
    assert "BasicTextField(" in scr and "controller.updateAsOf(it)" in scr \
        and "AssetStore.saveAsOf(ctx, v)" in ctrl, "手动输入框被移除（不得锁死）"
    assert "数据截至" in scr, "截止日标签丢失"


def test_check_update_entry_on_home():
    """检查更新入口挪到首页；HomeScreen 新参数须有默认值，零回归。"""
    home = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
            / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    main = _app_src_mod.read("MainActivity.kt")
    hub = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
           / "ui" / "ScreensCategory.kt").read_text(encoding="utf-8")
    assert "onCheckUpdate: () -> Unit = {}" in home, "首页检查更新参数缺默认值（兼容旧调用）"
    assert 'Text("检查更新 ›"' not in home, "2026-12-23：首页不再显示检查更新"
    assert 'HubItem("更", "检查更新", "版本号与更新说明"' in hub, "检查更新须收敛到设置·本机大类"
    assert "onCheckUpdate = { c.checkUpdateNow() }" in main, "大类入口未接回调"
    # [GUARD-UPDATED 2027-01-02] A380：用户拍板取消旧首页，顶层默认分支改为 HxHomeShell 6 Tab 外壳；
    # 检查更新业务入口仍只保留「设置·本机」大类一处（新外壳「更多功能」→设置大类可达）。
    results = main[main.index("c.showResults -> ResultsScreen("):main.index("else -> HxHomeShell(")]
    assert "onCheckUpdate" not in results, "报告页不得再接检查更新回调"
    assert main.count("onCheckUpdate = { c.checkUpdateNow() }") == 1, "检查更新业务入口只能留一处"


# ---- 2026-12-08 第三轮真机反馈：字体逐字形一致 + 红圈多出的整框 ----
def test_shared_font_assets_are_byte_identical():
    """预览稿 @font-face 与 APP res/font 必须是同一份文件，否则字体仍会漂移。"""
    preview_dir = ROOT / "docs" / "design" / "fonts"
    app_dir = ROOT / "app" / "app" / "src" / "main" / "res" / "font"
    for name in ("finance_sans_regular.otf", "finance_sans_bold.otf"):
        p, a = preview_dir / name, app_dir / name
        assert p.exists() and a.exists(), f"共享字体缺失：{name}"
        ph = hashlib.sha256(p.read_bytes()).hexdigest()
        ah = hashlib.sha256(a.read_bytes()).hexdigest()
        assert ph == ah, f"字体文件漂移：{name} 预览={ph} APP={ah}"


def test_only_bottom_borders_like_preview():
    """A143：净资产块下、数据截至下两条暗线删除；分组区仍保留底部分隔线；整圈边框禁止。"""
    scr = SCREEN.read_text(encoding="utf-8")
    css = _css()
    assert "internal fun Modifier.bottomBorder" in scr, "分组区仍需要 bottomBorder Modifier"
    # A282：分组分隔线改为 palette 的 t.Line，浅色/深色各取对应值；深色原值仍等于 0xFF333B41。
    assert ".bottomBorder(t.Line)" in scr, "A143：分组区底部分隔线须保留（A282 起主题化）"
    assert ".bottomBorder(Color(" not in scr, "分组分隔线不得硬编码深色（浅色模式会残留深色线）"
    assert scr.count(".bottomBorder(") == 2, "只允许 Modifier 定义 + 分组区 1 处调用"
    for bad in (
        ".border(BorderStroke(t.Border, t.Line), RoundedCornerShape(0.dp))",
        ".border(BorderStroke(t.Border, Color(0xFF232C2F)), RoundedCornerShape(0.dp))",
    ):
        assert bad not in scr, f"整圈边框回归：{bad}"
    # A143：预览稿 netpad/asof 不得再有 border-bottom；grp 仍保留。
    for selector in (".netpad", ".asof"):
        block = re.search(re.escape(selector) + r"\{([^}]*)\}", css)
        assert block and "border-bottom" not in block.group(1),\
            f"预览稿 {selector} 暗线未删除"
    assert re.search(r"details\.grp\{[^}]*border-bottom:1px solid", css),\
        "预览稿分组区底部分隔线丢失"


def test_check_update_entry_is_in_first_row():
    """首页检查更新必须在首行可见，不能藏在二级页或另起一行被忽略。"""
    home = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
            / "ui" / "ScreensHome.kt").read_text(encoding="utf-8")
    overview = home.index("// 概览卡")
    # 2026-12-23：检查更新收进「设置 · 本机」，首页只剩大类入口，不再有独立检查更新行。
    assert 'Text("检查更新 ›"' not in home, "首页不得再出现检查更新行"
    assert home.index("// 首页只保留 4 大类入口") > overview, "4 大类入口须在概览卡之后"


def test_guard_fails_when_shared_font_drifts():
    """故障注入：APP 字体文件被替换必须红。"""
    with pytest.raises(AssertionError):
        app = ROOT / "app" / "app" / "src" / "main" / "res" / "font" / "finance_sans_regular.otf"
        original = app.read_bytes()
        try:
            app.write_bytes(original + b"\x00")
            test_shared_font_assets_are_byte_identical()
        finally:
            app.write_bytes(original)
