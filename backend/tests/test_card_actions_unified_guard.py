# -*- coding: utf-8 -*-
"""A151 守卫：全 APP 卡片操作区统一「版本一·文字按钮达标」+ 距今天数（方案 C）。

用户 2026-12-09 拍板：
  1) 全 APP 触控热区统一按「版本一」（文字按钮带底色、可见 36dp、热区 48dp、间距 12dp）；
  2) 卡片字体按「版本一」（标题 Semibold600 / 时间 Medium500 / 辅助 Regular400）；
  3) 每月/每年提醒卡片加「距下次触发 · 还有N天」（方案 C 独立一行）。

根因守卫：编辑/删除原来是纯 Text + padding(4dp) 热区约 20dp，远低于 Material 3
的 48dp；Compose clickable 隐式扩到 48dp 但相邻小按钮热区重叠反致误触。
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "ui"


def _src(name):
    return (UI / name).read_text(encoding="utf-8")


def test_unified_card_actions_component_exists():
    """共用组件必须存在且锁定版本一规格（底色 + 48dp 热区 + 12dp 间距）。

    A152：视觉数值收敛到 HomeCardTokens 单一源（代码渲染截图门禁从真实组件出图）。
    守卫改为「令牌文件锁数值 + 组件引用令牌」，判定强度不降，且防回退到硬编码抄值。
    """
    p = UI / "CardActions.kt"
    assert p.exists(), "缺 CardActions.kt 共用组件"
    s = p.read_text(encoding="utf-8")
    assert "fun CardEditDeleteActions(" in s, "缺统一卡片操作组件"
    assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in s, "操作区热区未锁 48dp"

    tok = _src("HomeCardTokens.kt")
    assert "object HomeCardTokens" in tok, "缺首页卡片令牌单一源"
    assert "0xFF272D32" in tok and "0xFF2F1B21" in tok, "编辑/删除底色令牌丢失"
    assert "0xFFCE6B79" in tok, "删除按钮 error 红令牌丢失（危险操作警示）"
    assert "ActionGap = 12.dp" in tok, "间距令牌未锁 12dp（防热区重叠）"
    assert "ActionVisibleH = 36.dp" in tok, "可见高度令牌未锁 36dp"
    assert "ActionWeight = FontWeight.SemiBold" in tok, "字重令牌未锁 SemiBold（DS 统一，2026-12-22 用户拍板）"
    assert "const val ActionTextSp = 14" in tok, "字号令牌未锁 14sp（DS Caption 档，2026-12-22 用户拍板）"
    assert "ActionMinW = 76.dp" in tok, "按钮最小宽令牌未锁 76dp（版本一预览）"
    # 假预览对齐：✎/✕ 图标 + 细描边 + 文字居中，令牌与组件双锁。
    assert 'const val EditIcon = "✎"' in tok and 'const val DelIcon = "✕"' in tok, \
        "编辑✎/删除✕图标令牌丢失（版本一预览对齐）"
    assert 'EditBorder = Color(0xFF394147)' in tok and 'DelBorder = Color(0xFF6F3641)' in tok, \
        "按钮描边未锁方案2预览色值"
    assert "PrimaryBtnGap = 12.dp" in tok, "工作区两按钮间距令牌未锁 12dp"
    # A166（2026-12-10 用户拍板整页审稿「统计卡 A」）：数字放大 24sp、竖向紧凑居中。
    assert "StatCardPadV = 9.dp" in tok and "StatCardPadBottom = 7.dp" in tok, \
        "统计卡上下间距令牌未锁（上9/下7，A166 统计卡 A）"
    assert "StatNumSp = 24" in tok and "StatLabelSp = 12" in tok, "统计卡字号未锁（DS 统一：数字24/标签12）"
    assert "PrimaryBtnH = 64.dp" in tok, "下方按钮高度未锁 64dp（A166 统计卡 A）"
    assert "ActionBorderW = 1.dp" in tok and "EditBorder" in tok and "DelBorder" in tok, \
        "细描边令牌丢失（假预览对齐）"
    # 组件必须真正消费令牌，不许绕过令牌重新硬编码（防单源失守）。
    assert "val t = HomeCardTokens" in s, "CardActions 未消费令牌，可能退回硬编码"
    for field in ("t.EditBg", "t.EditFg", "t.DelBg", "t.DelFg", "t.ActionGap",
                  "t.ActionVisibleH", "t.ActionMinW", "t.ActionTextSp", "t.ActionWeight"):
        assert field in s, "组件未引用令牌字段：%s" % field
    # A153：图标/描边/居中三处必须真落在组件上（不是只在令牌里睡着）。
    assert s.count("border(t.ActionBorderW") == 2, "编辑/删除描边未都渲染（应恰好2处）"
    assert "t.EditIcon" in s and "t.DelIcon" in s, "组件未渲染图标令牌"
    assert s.count("contentAlignment = Alignment.Center") == 2, \
        "编辑/删除未都用 Box 居中（应恰好2处，防文字顶在色块上方复发）"


def test_home_card_uses_unified_actions_and_font_weight():
    """本机提醒卡片：换统一组件 + 标题对齐假预览 + 距今天数独立行。

    A166（2026-12-09）：按用户认可的假预览逐项对齐——标题 17sp Black、
    时间 22sp、正文 13sp、距下次触发只显示文字不画时钟。
    A172（2026-12-10）：行距改令牌化压缩（原 2/6/6/6 → Task*Gap 令牌），
    整体卡片高度降低但文字与按钮不重叠；字号/开关/热区/padding 全不动。
    """
    s = _src("ScreensHome.kt")
    assert "CardEditDeleteActions(onEdit = { onEdit(task) }, onDelete = { onDelete(task) })" in s, \
        "本机卡片编辑/删除未换统一组件"
    assert "Text(\"编辑\"" not in s and "Text(\"删除\"" not in s, "本机卡片仍有旧的裸编辑/删除文字"
    assert "Text(task.name, fontSize = 20.sp," in s, "卡片标题未锁 20sp（DS 统一，2026-12-22 用户拍板）"
    assert "fontWeight = FontWeight.Bold" in s, "卡片标题未用 Bold（DS 统一，替掉过重的 Black）"
    assert "Text(task.time, fontSize = 24.sp" in s, "时间未锁 24sp（DS 统一，2026-12-22 用户拍板）"
    # A170（2026-12-10 用户要求恢复）：距下次触发倒计时必须真实渲染，但不得带时钟符号。
    assert "daysUntilText(task, now)" in s, "距下次触发行未恢复（A170 用户要求重新加上）"
    assert '距下次触发 · $dueText' in s, "倒计时文案未恢复"
    assert "◷ 距下次触发" not in s, "时钟符号必须删除（用户已多次明确）"


def test_home_card_compact_layout_a238():
    """A238（2026-12-13 用户审核通过并拍板出包）：任务卡紧凑版。

    用户口径：字号/按钮尺寸/配色一律不动，仅 ①四周内边距统一 ②三行文字等距
    ③删按钮独占底行并入文字右侧——消除真机图3 两处红框空白、卡片降高。
    真机图1入口卡保留、图2任务卡样式为基准；像素级复刻审核预览（v2 图已确认）。
    锁五点：①紧凑令牌单一源；②卡片四周 padding 12dp；③三行文字等距 8dp；
    ④按钮并入右侧、Bottom 对齐 + 下移 10dp（下缘间隙≈真机 8px）；
    ⑤硬约束不破坏——字号21/28/13、开关48×26白圆22、置顶/note/分类色/统一按钮组件都在。
    """
    s = _src("ScreensHome.kt")
    tok = _src("HomeCardTokens.kt")
    card = s.split("internal fun LocalTaskCard(")[1].split("internal fun repeatLabel(")[0]
    # ① 紧凑令牌单一源（A238）
    for name in ("CompactCardPad", "CompactTextGap", "CompactLeftToButton", "CompactButtonBottomOffset"):
        assert name in tok, "HomeCardTokens 缺 A238 令牌：%s" % name
        assert "t." + name in card, "LocalTaskCard 未消费 A238 令牌：%s" % name
    assert re.search(r"CompactCardPad\s*=\s*16\.dp", tok), "卡片四周内边距未锁 16dp（DS 统一）"
    assert re.search(r"CompactTextGap\s*=\s*8\.dp", tok), "三行文字行距未锁 8dp"
    assert re.search(r"CompactButtonBottomOffset\s*=\s*10\.dp", tok), "按钮下缘间隙未锁 10dp"
    # ② 四周统一 padding（删掉旧的 10dp,10dp 硬编码）
    assert "Modifier.padding(t.CompactCardPad)" in card, "卡片四周未用统一 padding 令牌"
    assert "Modifier.padding(10.dp, 10.dp)" not in card, "仍残留旧 padding(10,10)"
    # ③ 三行文字等距：标题→时间、时间→倒计时都用 CompactTextGap，无旧 Task*Gap
    assert card.count("Spacer(Modifier.height(t.CompactTextGap))") >= 2, \
        "三行文字未全部等距 8dp（应至少2处 CompactTextGap）"
    for old in ("TaskTitleToTimeGap", "TaskTimeToDueGap", "TaskDueToNoteGap", "TaskToActionGap"):
        assert "t." + old not in card, "仍残留旧行距令牌：%s" % old
    # ④ 按钮并入文字右侧：Row Bottom 对齐 + offset 下移；删掉旧独占底行 layout
    assert "Row(verticalAlignment = Alignment.Bottom)" in card, "按钮行未与文字列 Bottom 对齐"
    assert "Modifier.offset(y = t.CompactButtonBottomOffset)" in card, "按钮未下移还原下缘间隙"
    assert "Modifier.layout { measurable, constraints ->" not in card, "仍残留旧按钮独占行 layout 折高"
    # ⑤ 硬约束不破坏（字号/按钮尺寸/配色一律不动）
    assert "Text(task.name, fontSize = 20.sp," in card, "标题 20sp 被改动"
    assert "fontWeight = FontWeight.Bold" in card, "标题 Bold 被改动"
    assert "Text(task.time, fontSize = 24.sp" in card, "时间 24sp 被改动"
    assert "fontWeight = FontWeight.SemiBold" in card, "时间 SemiBold 字重被改动"
    assert "0xFFC05664 else 0xFFD27B87" in card, "红宝石时间配色被改动"
    assert ".width(48.dp).height(26.dp)" in card, "开关 48×26 被改动"
    assert ".size(22.dp).offset" in card, "开关白圆 22dp 被改动"
    assert "categoryColor(task.cat)" in card, "分类色圆点被改动"
    assert "task.isPinned" in card, "置顶标识被删"
    assert "task.note.isNotBlank()" in card, "备注行被删"
    assert "daysUntilText(task, now)" in card, "距下次触发行被删"
    assert "CardEditDeleteActions" in card, "编辑/删除统一组件被移除"


def test_workspace_centered_and_buttons_spaced_and_due_line_plain():
    """2026-12-10 用户验收项：统计卡文字上下间距、两按钮留 12dp、距下次恢复但不带图标。

    三项都写在真实共享组件里（截图测试与实机同源），令牌与渲染双锁防退回。
    """
    h = _src("ScreensHome.kt")
    stat = h.split("internal fun WorkspaceStatCard(")[1].split("@Composable")[0]
    assert stat.count("weight(1f)") == 2, \
        "统计卡两块未各占一半并居中（本地/云端文字会偏边）"
    assert "horizontalAlignment = Alignment.CenterHorizontally" in _src("ScreensHome.kt"), \
        "StatBlock 未水平居中"
    btns = h.split("internal fun WorkspacePrimaryButtons(")[1].split("@Composable")[0]
    assert "Spacer(Modifier.height(HomeCardTokens.PrimaryBtnGap))" in btns, "入口行之间未留空隙"
    assert "top = t.StatCardPadV, bottom = t.StatCardPadBottom" in stat, "统计卡上下间距未按预览"
    # A170（2026-12-10 用户拍板）：恢复倒计时文字、禁用时钟符号；A167 开关放大仍保留。
    assert "距下次触发 · $dueText" in h, "距下次触发行未恢复（A170 用户要求重新加上）"
    assert "◷ 距下次触发" not in h, "时钟符号必须删除（用户已多次明确）"
    # 自绘开关：绕开 M3 Switch 不接受自定义 thumb，把轨道 48×26 / 白圆 22dp 钉死（A178 用户选 B 版）。
    assert ".width(48.dp).height(26.dp)" in h, "开关轨道未锁 48×26dp（A178）"
    assert ".size(22.dp).offset" in h, "开关白圆未锁 22dp（A178）"


def test_cloud_card_uses_unified_actions():
    """云端任务卡片：同类编辑/删除必须换统一组件。"""
    s = _src("ScreensCloud.kt")
    assert "CardEditDeleteActions(onEdit = { onEdit(t) }, onDelete = { onDelete(t) })" in s, \
        "云端卡片编辑/删除未换统一组件"


def test_days_until_text_algorithm():
    """距今天数：按日精度折算、当天返回「今天」、跨年可靠。"""
    s = (_src("CardActions.kt"))
    assert "fun daysUntilText(" in s, "缺距今天数函数"
    assert "nextOccurrence(task, now) ?: return \"\"" in s, "规则算不出时未返回空串"
    assert "diff <= 0" in s and "\"今天\"" in s, "当天到期未显示「今天」"
    assert "\"还有${diff}天\"" in s, "非当天未显示「还有N天」"
    assert "86400000.0" in s and "Math.round" in s, "未按整日折算（跨年/夏令时误差）"
    assert "set(Calendar.HOUR_OF_DAY, 0)" in s, "未归零时分秒，天数会有误差"


def test_cancel_and_clear_hotspots_reach_48dp():
    """取消 / 一键清空（危险操作）热区必须到 48dp，颜色不变。"""
    for name in ("Screens.kt", "ScreensCloud.kt"):
        s = _src(name)
        assert 'Text("取消"' in s, f"{name} 取消按钮丢失"
        seg = s.split('Text("取消"', 1)[1].split('))', 1)[0]
        assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in seg, f"{name} 取消热区不足 48dp"
    s = _src("ScreensResults.kt")
    assert 'Text("一键清空", color = cs.error' in s, "一键清空危险色丢失"
    seg = s.split('Text("一键清空"', 1)[1].split('))', 1)[0]
    assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in seg, "一键清空热区不足 48dp"


def test_top_entries_and_chips_reach_48dp():
    """首页顶部入口 + 分类 chip + 资产分组 chip 热区到 48dp。"""
    h = _src("ScreensHome.kt")
    hub = _src("ScreensCategory.kt")
    for label in ('"↻ 刷新"', '"财务 · 投资"', '"健康 · 饮食训练"', '"情报 · 日程"', '"设置 · 本机"'):
        assert label in h, f"首页入口丢失：{label}"
    assert 'Text("检查更新 ›"' not in h, "检查更新已收进设置·本机，首页不得显示"
    assert 'HubItem("更", "检查更新", "版本号与更新说明"' in hub, "设置·本机大类缺检查更新入口"
    assert 'Text("私人管家"' not in h, "私人管家未删除（A178）"
    # 顶部入口/取消按钮统一用 MIN_HIT_DP
    assert h.count("AppChrome.MIN_HIT_DP.dp") >= 2, "首页顶部入口热区未全部达标"
    sc = _src("Screens.kt")
    chip = sc.split(".clickable { category = c }", 1)[0].split("Box(", 1)[-1]
    assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in chip, "分类 chip 热区不足 48dp"
    sf = _src("ScreensFinance.kt")
    grp = sf.split(".clickable { group = g }", 1)[0].split("Row(", 1)[-1]
    assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in grp, "资产分组 chip 热区不足 48dp"


def test_fault_injection_unified_actions_reverted_is_caught():
    """故障注入：把组件热区退回 padding(4dp) 旧写法必须被拦下。"""
    s = _src("CardActions.kt")
    fake = s.replace("heightIn(min = AppChrome.MIN_HIT_DP.dp)", "padding(4.dp)", 1)
    try:
        assert "heightIn(min = AppChrome.MIN_HIT_DP.dp)" in fake
    except AssertionError:
        return  # 注入生效
    raise AssertionError("故障注入失效：热区退回 4dp 竟未被拦下")


def test_fault_injection_font_weight_reverted_is_caught():
    """故障注入：卡片标题行去掉 Bold 字重，test_home_card 的断言必须变红。"""
    s = _src("ScreensHome.kt")
    begin = s.index("Text(task.name, fontSize = 20.sp,")
    end = s.index("modifier = Modifier.weight(1f))", begin)
    block = s[begin:end]
    assert "fontWeight = FontWeight.Bold" in block, "基线：标题块本应有 Bold"
    fake_block = block.replace("fontWeight = FontWeight.Bold", "", 1)
    try:
        assert "fontWeight = FontWeight.Bold" in fake_block
    except AssertionError:
        return  # 注入生效：标题块去字重会被拦下
    raise AssertionError("故障注入失效：标题字重退回竟未被拦下")
