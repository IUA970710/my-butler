# -*- coding: utf-8 -*-
"""A128 守卫：资产页编辑交互改造——删编辑模式、点金额弹键盘改值、新增账户选类别+改名。

2026-12-08 14:25 用户真机截图反馈：
  1) 删掉顶栏「⋯ 编辑」与底部「编辑 / 删除」「保存到本机」三个按钮；
  2) 点具体明细金额 → 底部弹数字键盘 → 改值 → 点确定更新；
  3) 新增账户默认塞进「投资账户」改为 APP 内可选类别；
  4) 新增账户名称可自己填，不能固定叫「新增账户」。
  5) 用户拍板：改名/删除入口在金额弹层里补回；确定即自动保存。

零回归：finance 独立入口；既有 5 页 Pager / REPORT_KEYS / 报告子 Tab / 通知映射
逐字不动；资产明细仍只存本机（A6，AssetStore SharedPreferences）。
"""
import re
from pathlib import Path

import pytest
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
SCREEN = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensFinance.kt"
STORE = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "data" / "AssetStore.kt"
RESULTS = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "ScreensResults.kt"
TOKENS = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui" / "FinanceTokens.kt"
FINANCE_CTRL = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "presentation" / "finance" / "FinanceController.kt"


def _s(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def _code(s: str) -> str:
    """去注释：守卫只管实际代码，注释里会提旧按钮名。"""
    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", s, flags=re.S))


# ---- 1. 三个旧按钮全删 ----
def test_old_edit_mode_buttons_removed():
    s = _code((_s(SCREEN) + _s(FINANCE_CTRL)))
    for old in ("⋯ 编辑", "⋯ 完成", "编辑 / 删除", "完成编辑", "保存到本机", "AssetEditRow"):
        assert old not in s, "旧编辑模式按钮未删除：%s" % old
    assert "var editing by" not in s, "editing 编辑开关必须删除"


# ---- 2. 点金额弹数字键盘改值 ----
def test_amount_click_opens_numeric_keypad():
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "editingAmount" in s and "AmountEditorDialog(" in s, "缺金额编辑弹层"
    # A129（2026-12-08）：热区从数字小 Box 升到整行 48dp，弹层提到 FinanceScreen 根层（Pager 外）。
    assert "controller: FinanceController" in s and "editingAmount = item" in s, "明细行未接点击回调"
    assert ".clickable { controller.editingAmount = item }" in s, "整行未接点击事件"
    assert "Modifier.fillMaxWidth().heightIn(min = 48.dp)" in s, "金额行热区不足 48dp"
    assert "bottomBorder(t.Acc)" not in s, "金额下的绿线必须删除（用户反馈多余）"
    # 弹层在根层渲染：AmountEditorDialog 调用必须出现在 AssetOverviewScreen 定义之前。
    assert s.index("AmountEditorDialog(") < s.index("private fun AssetOverviewScreen("), \
        "弹层必须提到 FinanceScreen 根层（Pager 外），不能留在资产页内"
    # 自绘数字键盘：数字/小数点/退格/确定，按用户截图；正负用 +/− 单独按钮。
    assert 'listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "⌫")' in s, \
        "数字键盘按键不符合用户截图"
    assert 'FinanceButton("确定"' in s, "缺确定按钮"
    assert 'TextButton(onClick = onDelete)' not in s, "旧删除按钮写法已废弃"


def test_rename_and_delete_restored_in_dialog():
    """用户拍板：弹层里补回改名+删除，能力不丢失。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "onRename:" in s and "onDelete:" in s, "弹层缺改名/删除回调"
    assert '"改名"' in s and '"删除此账户"' in s, "弹层缺改名/删除入口"
    assert "renameMode" in s, "改名子模式缺失"


# ---- 3. 确定即自动保存（删掉保存按钮后） ----
def test_confirm_persists_immediately():
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "fun persist(" in s, "缺统一写入本机函数"
    assert "AssetStore.save(ctx, next)" in s and "AssetStore.saveAsOf(ctx, nextAsOf)" in s, \
        "确定后未写本机与截止日"
    assert s.count("persist(") >= 4, "金额确认/改名/删除/新增未全部走自动保存"


# ---- 4. 新增账户：选类别 + 自定义名称 ----
def test_add_account_choose_group_and_custom_name():
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "AddAccountDialog(" in s, "缺新增账户弹层"
    assert "groups.forEach { g ->" in s and "val groups: List<String> get() = AssetStore.GROUPS" in s, "类别未做成可选项"
    assert "group = g" in s, "点击类别未生效"
    # 名称输入框可编辑且默认空（不再固定叫"新账户"）
    assert 'var name by remember { mutableStateOf("") }' in s, "名称默认值必须为空，不能固定「新账户」"
    assert '"确定新增"' in s, "缺确定新增按钮"
    assert 'AssetStore.Item("新账户"' not in s, "不得再硬编码新账户名"


# ---- 零回归 ----
def test_asof_row_centered_and_borders_removed():
    """A143：数据截至整行居中(总资产数字与投资账户之间)、可编辑保留；净资产块下/数据截至下两条暗线删除。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    asof = s.split('Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)', 1)[1].split("for (group in", 1)[0]
    assert "horizontalArrangement = Arrangement.Center" in asof, "数据截至未居中"
    assert "BasicTextField(" in asof and "onValueChange = { controller.updateAsOf(it) }" in asof, "数据截至日期仍须可编辑"
    assert "fun updateAsOf(v: String)" in _s(FINANCE_CTRL) and "AssetStore.saveAsOf(ctx, v)" in _s(FINANCE_CTRL)
    # 两条暗线：净资产块 Column、数据截至 Row 都不得再挂 bottomBorder(t.Line)。
    netpad = s.split("horizontalAlignment = Alignment.CenterHorizontally", 1)[0]
    assert "bottomBorder(t.Line)" not in netpad, "净资产块下的暗线未删除"
    assert "bottomBorder(t.Line)" not in asof, "数据截至下的暗线未删除"


def test_finance_still_isolated_and_data_local():
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    store = _s(STORE)
    assert "pageCount = { 5 }" not in s, "财务 2 页 Pager 不得混进结果页"
    assert "SharedPreferences" in store and "PREF" in store, "明细仍须只存本机（A6）"
    assert "pageCount = { 5 }" in _s(RESULTS), "既有 5 页 Pager 被改动"


# ---- 故障注入 ----
def test_guard_fails_when_fixed_new_account_name_returns():
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL))
        assert 'AssetStore.Item("新账户"' not in fake
        fake = fake.replace('var name by remember { mutableStateOf("") }', 'var name by remember { mutableStateOf("新账户") }')
        assert 'var name by remember { mutableStateOf("") }' in fake


def test_guard_fails_when_save_button_returns():
    with pytest.raises(AssertionError):
        fake = _code((_s(SCREEN) + _s(FINANCE_CTRL))) + '\nFinanceButton("保存到本机") {}\n'
        assert "保存到本机" not in fake


# ---- 5. A130：金额输入框——原始值 / 真光标 / 0 值占位 / 空值保持原值 ----
def test_amount_editor_uses_raw_value_not_formatted_string():
    """根因守卫：编辑态不得把带千分位的展示串当可解析数值。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "private fun plainAmount(v: Double): String" in s, "缺无千分位原始值生成"
    assert 'String.format(Locale.US, "%.2f", a)' in s, "原始值必须用 US locale 固定小数点"
    assert "private fun cleanAmountText(s: String): String" in s, "缺外部输入清洗"
    assert "var field by remember(item) { mutableStateOf(TextFieldValue(initial, TextRange(initial.length))) }" in s, \
        "编辑态必须是 TextFieldValue（带光标），不是普通字符串"
    # 旧写法一旦回归立刻红：展示串直接进 toDoubleOrNull 会静默变 0。
    for old in (
        "var text by remember { mutableStateOf(t.money(kotlin.math.abs(item.amount))) }",
        "text.toDoubleOrNull() ?: 0.0",
        'if (text == "0") k else text + k',
    ):
        assert old not in s, "已修复的清零写法回归：%s" % old


def test_amount_editor_has_real_cursor_without_thousands():
    """A145：取消千分位后编辑态直接显示原始值，仍保留真光标/可编辑。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "ThousandsTransformation" not in s, "A145：千分位变换已取消，不得残留"
    assert "visualTransformation" not in s, "A145：输入框不得再挂任何视觉变换"
    # A148：光标渐变裁剪收进框内，显示段仍用主题绿 t.Acc（不再纯色 SolidColor）。
    assert "cursorBrush = Brush.verticalGradient(" in s and "t.Acc" in s, "光标未用渐变裁剪或丢失主题绿"
    # A131：readOnly 模式不画光标，必须真可编辑 + 聚焦 + 收系统键盘。
    assert "readOnly = true" not in s, "readOnly 模式不绘制光标，点击后看不到光标位置"
    assert "val focusRequester = remember { FocusRequester() }" in s, "缺焦点请求器"
    assert "LocalSoftwareKeyboardController.current" in s, "缺系统键盘控制器"
    assert "focusRequester(focusRequester)" in s and "onFocusChanged" in s, \
        "输入框未接聚焦/收键盘逻辑，光标不可见或系统键盘会盖住自绘键盘"
    assert "fun refocus()" in s and "refocus()" in s, "按键后未把焦点还给输入框，光标会消失"
    assert "fun press(k: String)" in s, "缺自绘键盘按光标插入的处理"


def test_zero_placeholder_and_empty_confirm_keeps_original():
    """D2 推荐：0 值只显灰色占位；空/无效输入确定保持原值，真清零要显式输 0。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "if (field.text.isEmpty())" in s, "0 值未用空输入+占位实现"
    assert 'FTxt("0", t.BigSp, t.Sub.copy(alpha = 0.55f), FontWeight.Bold,' in s, \
        "占位 0 必须是灰色且弹层内用绝对值字号（A135），不能是真实内容"
    assert "val v = if (raw.isBlank()) null else raw.toDoubleOrNull()" in s, "空值解析未与 0 区分"
    assert "onConfirm(item.amount)" in s, "空/无效输入未保持原值"
    assert "if (value != item.amount)" in s, "数值不变时不应写本机/刷截止日"


# ---- 6. A132：分组折叠状态持久化（本机，A6） ----
def test_collapsed_groups_persist_locally():
    """折叠过的组再次进入仍是折叠；状态只存本机，不上云。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    store = _s(STORE)
    assert "private const val KEY_COLLAPSED" in store, "存储层缺折叠状态键"
    assert "fun loadCollapsed(ctx: Context): Set<String>" in store, "缺读回折叠状态"
    assert "fun saveCollapsed(ctx: Context, groups: Set<String>)" in store, "缺写回折叠状态"
    assert "remove(KEY_COLLAPSED)" in store, "reset 未清折叠状态"
    assert "AssetStore.loadCollapsed(ctx).forEach { this[it] = true }" in s, "进入页面未读回折叠状态"
    assert "AssetStore.saveCollapsed(" in s and "collapsed.filter { it.value }.keys.toSet()" in s, \
        "点击折叠未写回本机（只存折叠组）"


# ---- 7. A133：光标可见但系统键盘不弹（窗口 flag 动态切换） ----
def test_system_keyboard_suppressed_in_amount_mode_only():
    """金额态禁系统键盘但保留光标；改名态放行打中文；切换/销毁清 flag 恢复全局。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "android.view.WindowManager.LayoutParams.FLAG_ALT_FOCUSABLE_IM" in s, \
        "缺窗口级 FLAG_ALT_FOCUSABLE_IM——金额态必须从根上禁止系统键盘弹起"
    assert "filterIsInstance<android.app.Activity>().firstOrNull()?.window" in s, \
        "未拿到 Activity window，flag 加不到实际窗口上"
    assert "DisposableEffect(renameMode)" in s, "flag 未随改名态切换/销毁动态管理"
    # 三态断言：改名态 clear（放行键盘）、金额态 add（禁止键盘）、onDispose clear+hide（恢复全局）。
    assert "if (renameMode) w?.clearFlags(" in s, "改名态未清 flag，系统键盘弹不出中文"
    assert "else w?.addFlags(" in s, "金额态未加 flag，系统键盘仍会弹出盖住自绘键盘"
    assert "onDispose { w?.clearFlags(" in s and "keyboard?.hide()" in s, \
        "弹层销毁/切换未清 flag 并收键盘，会影响其他页面的输入"
    # 光标逻辑不能被这次改动误删：仍需真可编辑+聚焦+refocus。
    assert "readOnly = true" not in s, "A133 不得回退到 readOnly（那样光标又消失）"
    assert "cursorBrush = Brush.verticalGradient(" in s and "t.Acc" in s, "光标必须仍可见（A148 渐变裁剪）"


# ---- 8. A134：字体四级层级 + 弹层贴底限高、高度不变（用户 2026-12-08 拍板） ----
def test_editor_font_hierarchy_locked_in_tokens():
    tok = _s(TOKENS)
    # 字号：目标区 30sp > 表头 16sp > 数字 20sp > +/− 17sp / 确定 17sp > 功能 14sp。
    # A137：功能/确定字体改 Medium 500；A138：+/− 独立 17sp/500；A145：确定 15→17 对齐权威预览。
    for line in (
        "val EditorAmountSp = BigSp",
        "val EditorTitleSp = 16.sp",
        "val EditorKeySp = 20.sp",
        "val EditorFnSp = 14.sp",
        "val EditorSignSp = 17.sp",
        "val EditorConfirmSp = 17.sp",
        "val EditorKeyWeight = FontWeight.Normal",
        "val EditorFnWeight = FontWeight.Medium",
        "val EditorSignWeight = FontWeight.Medium",
        "val EditorConfirmWeight = FontWeight.Medium",
    ):
        assert line in tok, "字体层级令牌漂移：%s" % line


def test_editor_sheet_bottom_anchored_and_height_locked():
    """贴底、最多 58% 屏高、行高与 v60 一致——不许竖起来遮全屏。"""
    tok, scr = _s(TOKENS), (_s(SCREEN) + _s(FINANCE_CTRL))
    assert "const val EDITOR_SHEET_MAX_H_FRACTION = 0.58f" in tok, "缺弹层限高令牌"
    assert "val EditorSheetAlign: Alignment = Alignment.BottomCenter" in tok, "弹层未锁贴底"
    assert "contentAlignment = t.EditorSheetAlign" in scr, "弹层未用贴底令牌"
    assert "heightIn(max = (LocalConfiguration.current.screenHeightDp * t.EDITOR_SHEET_MAX_H_FRACTION).dp)" in scr, \
        "弹层未限高 58% 屏高"
    # A147：唯一允许 fillMaxHeight 的地方是数字键（吃满 44dp 行高，否则键帽只撑31dp 留 13dp 视觉间隙）；
    # 弹层内容容器本身不许 fillMaxHeight 遮全屏——用出现次数恰好 1 锁定，多一处即为容器回归。
    editor_src = scr[scr.index("internal fun AmountInputRow("):]
    assert editor_src.count("fillMaxHeight()") == 1, \
        "fillMaxHeight 只能出现在数字键（1 处），弹层容器用它会遮全屏"
    assert "Modifier.weight(1f).fillMaxHeight(), t.EditorKeySp" in scr, \
        "数字键未 fillMaxHeight，键帽吃不满行高会重现 v67 的 13dp 视觉大间隙"
    for token in ("t.EditorKeyHeight", "t.EditorFnHeight", "t.EditorConfirmHeight"):
        assert token in scr, "行高未锁 v60：%s" % token
    editor = scr[scr.index("internal fun AmountInputRow("):scr.index("private fun AddAccountDialog(")]
    for bad in ("height(58.dp)", "height(44.dp)", "padding(vertical = 3.dp)"):
        assert bad not in editor, "键帽高度回归到放大/旧写法：%s" % bad


def test_editor_uses_hierarchy_tokens_not_hardcoded_fonts():
    """字号/字重必须走令牌，禁止散落裸 24sp/700 造成再次跑偏。"""
    scr = (_s(SCREEN) + _s(FINANCE_CTRL))
    for token in ("t.EditorTitleSp", "t.EditorKeySp", "t.EditorKeyWeight",
                  "t.EditorFnSp", "t.EditorFnWeight", "t.EditorConfirmSp", "t.EditorConfirmWeight"):
        assert token in scr, "弹层未用层级令牌：%s" % token
    seg = scr[scr.index("internal fun AmountInputRow("):]
    assert "fontSize = 24.sp" not in seg and "24.sp" not in seg, "数字键 24sp 粗体写法回归"
    assert "FTxt(\"确定\", fs(t.BtnSp)" not in seg, "确定按钮未走层级令牌"


def test_guard_fails_when_editor_grows_fullscreen():
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL)).replace("contentAlignment = t.EditorSheetAlign", "contentAlignment = Alignment.TopCenter")
        assert "contentAlignment = t.EditorSheetAlign" in fake


def test_guard_fails_when_key_font_returns_bold():
    with pytest.raises(AssertionError):
        fake = _s(TOKENS).replace("val EditorKeyWeight = FontWeight.Normal", "val EditorKeyWeight = FontWeight.Bold")
        assert "val EditorKeyWeight = FontWeight.Normal" in fake


def test_guard_fails_when_formatted_string_returns():
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL)).replace(
            "var field by remember(item) { mutableStateOf(TextFieldValue(initial, TextRange(initial.length))) }",
            "var text by remember { mutableStateOf(t.money(kotlin.math.abs(item.amount))) }",
        )
        assert "var text by remember { mutableStateOf(t.money(kotlin.math.abs(item.amount))) }" not in fake


# ---- 9. A135：金额弹层逐像素对齐「目标态预览」（用户 2026-12-08 拍板：预览=目标，实机向它看齐）----
def test_editor_sheet_colors_match_target_preview():
    """底色/圆角/数字键色/描边/内边距令牌必须与确认的目标态预览逐字一致。"""
    tok = _s(TOKENS)
    for line in (
        "val EditorSheetBg = Color(0xFF14171A)",
        "val EditorSheetRadius = 14.dp",
        "val EditorInputRadius = 9.dp",
        "val EditorKeyBg = Color(0xFF20262A)",
        "val EditorKeyBorder = Color(0xFF394147)",
        "val EditorPadH = 14.dp",
    ):
        assert line in tok, "目标态预览令牌漂移：%s" % line


def test_editor_uses_absolute_font_sizes_not_scaled():
    """A135 核心：弹层内字号必须绝对值（不走 fs 屏宽缩放），否则实机又比预览大 15%。"""
    scr = (_s(SCREEN) + _s(FINANCE_CTRL))
    editor = scr[scr.index("internal fun AmountInputRow("):scr.index("private fun AddAccountDialog(")]
    for bad in ("fs(t.EditorTitleSp)", "fs(t.BigSp)", "fs(t.EditorKeySp)",
                "fs(t.EditorFnSp)", "fs(t.EditorConfirmSp)", "fs(size)"):
        assert bad not in editor, "弹层内仍有缩放字号（实机会偏大）：%s" % bad
    for line in (
        'FTxt("修改金额 · ${item.name}", t.EditorTitleSp',
        'FTxt(if (negative) "−" else "+", t.BigSp',
        'color = t.Txt, fontSize = t.BigSp',
    ):
        assert line in editor, "弹层字号未用绝对值：%s" % line
    # FinanceButton 内必须按 scale 分支，非弹层调用保持默认缩放（零回归）。
    assert "if (scale) fs(size) else size" in scr, "FinanceButton 缺 scale 开关"


def test_editor_key_has_border_and_sheet_uses_tokens():
    """数字键补 1px 描边环；底色/圆角/内边距全部走令牌，不散落裸值。"""
    scr = (_s(SCREEN) + _s(FINANCE_CTRL))
    editor = scr[scr.index("internal fun AmountInputRow("):scr.index("private fun AddAccountDialog(")]
    assert "t.EditorKeyBg" in editor and "t.EditorKeyBorder" in editor, "数字键未用底色/描边令牌"
    assert "t.EditorSheetBg" in editor and "t.EditorSheetRadius" in editor, "弹层未用底色/圆角令牌"
    assert "t.EditorPadH" in editor and "padding(horizontal = 16.dp, vertical = 14.dp)" not in editor, \
        "弹层左右内边距未从 16dp 改到 14dp 令牌"
    assert "Color(0xFF232C30)" not in editor, "数字键旧底色 #232C30 残留"


def test_guard_fails_when_editor_font_scaling_returns():
    """故障注入：弹层字号若退回 fs 缩放必须红。"""
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL)).replace(
            'FTxt("修改金额 · ${item.name}", t.EditorTitleSp',
            'FTxt("修改金额 · ${item.name}", fs(t.EditorTitleSp)',
        )
        editor = fake[fake.index("private fun AmountEditorDialog("):fake.index("private fun AddAccountDialog(")]
        assert "fs(t.EditorTitleSp)" not in editor


def test_guard_fails_when_key_border_removed():
    """故障注入：数字键描边被删必须红。"""
    with pytest.raises(AssertionError):
        fake = _s(TOKENS).replace("val EditorKeyBorder = Color(0xFF394147)", "val EditorKeyBorder = Color(0xFF000000)")
        assert "val EditorKeyBorder = Color(0xFF394147)" in fake


def test_delete_requires_confirmation():
    """A140：删除此账户必须二次确认——误触不得直接删。点删除只弹框，确认才 onDelete。"""
    s = (_s(SCREEN) + _s(FINANCE_CTRL))
    # 删除按钮点击只置 confirmDelete 标志，不得直接 onDelete。
    del_btn = s.split('FinanceButton("删除此账户"', 1)[1].split("}", 1)[0]
    assert "confirmDelete = true" in del_btn, "删除按钮点击未走确认流程"
    assert "onDelete()" not in del_btn, "删除按钮直接调用 onDelete（误触即删，禁止）"
    # 确认框存在，且确认按钮才真正调 onDelete；取消/关闭只清标志。
    assert "var confirmDelete by remember { mutableStateOf(false) }" in s, "缺确认框状态"
    assert "if (confirmDelete)" in s and "AlertDialog(" in s, "缺二次确认弹窗"
    confirm = s.split("confirmButton = {", 1)[1].split("dismissButton", 1)[0]
    assert "onDelete()" in confirm, "确认按钮未真正调用 onDelete"
    dismiss = s.split("dismissButton = {", 1)[1].split("containerColor", 1)[0]
    assert "onDelete()" not in dismiss, "取消按钮误调 onDelete"
    # 文案含账户名与不可恢复提示。
    assert "确定删除" in s and "不可恢复" in s, "确认框缺警示文案"


def test_guard_fails_when_delete_confirmation_removed():
    """故障注入：删除按钮退回直接 onDelete（A140 事故）必须红。"""
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL)).replace(
            't.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false, t.EditorFnTextOffsetY) { confirmDelete = true }',
            't.EditorFnSp, t.EditorFnWeight, t.EditorFnPadV, null, false, t.EditorFnTextOffsetY) { onDelete() }',
            1,
        )
        del_btn = fake.split('FinanceButton("删除此账户"', 1)[1].split("}", 1)[0]
        assert "onDelete()" not in del_btn


# ---- 10. A141：长按退格 1 秒清空目标金额（2026-12-08 用户截图红框）----
def test_backspace_long_press_clears_amount():
    """短按删一位不变；长按 1s 清空输入（显示灰色占位 0），拖动/提前松手取消。"""
    s, tok = (_s(SCREEN) + _s(FINANCE_CTRL)), _s(TOKENS)
    assert "val EditorLongPressClearMs = 1000L" in tok, "长按清空时长未固化为 1000ms 令牌"
    assert "onLongClick: (() -> Unit)? = null" in s, "FinanceButton 未支持长按回调"
    assert "val longClick by rememberUpdatedState(onLongClick)" in s, "长按回调未随重组更新"
    assert "Modifier.pointerInput(Unit)" in s and "awaitEachGesture" in s, "长按未在按钮上挂持久手势"
    assert "val scope = rememberCoroutineScope()" in s, "缺 Composable 协程作用域（awaitEachGesture 内无 launch 接收者，裸 launch 编译不过）"
    assert "scope.launch { delay(t.EditorLongPressClearMs)" in s, "长按定时器必须走 scope.launch（裸 launch 接收者不匹配）"
    assert "delay(t.EditorLongPressClearMs)" in s, "长按未用 1000ms 令牌"
    assert "timer.cancel(); if (!fired && tap) click()" in s, "短按/拖动取消逻辑缺失（会误删或误清）"
    key_row = s.split("keys.chunked(3)", 1)[1].split("Spacer", 1)[0]
    assert 'if (k == "⌫")' in key_row, "仅退格键可长按清空，其他键禁止"
    assert 'TextFieldValue("", TextRange(0))' in key_row, "长按未清空输入并复位光标"
    assert "refocus()" in key_row, "清空后未把焦点还给输入框（光标会消失）"
    assert "{ press(k) }" in key_row, "短按退格仍须删一位，不能被长按替代"


def test_guard_fails_when_backspace_long_press_disappears():
    """故障注入：去掉长按清空时长/退格回调必须红。"""
    with pytest.raises(AssertionError):
        fake = (_s(SCREEN) + _s(FINANCE_CTRL)).replace("delay(t.EditorLongPressClearMs)", "delay(100L)")
        assert "delay(t.EditorLongPressClearMs)" in fake
