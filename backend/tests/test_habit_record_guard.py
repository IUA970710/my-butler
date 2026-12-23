"""执行记录与智能提醒守卫（2026-12-21）。

Kotlin 行为断言由 HabitTrackerTest.kt（17 项）覆盖；本守卫做源码级闭环，
锁定"用户拍板的需求"不会被后续改动悄悄回退，并守住零回归边界：

- 拍板参数：开窗达标线 3 天/周、90 天滚动、打钩嵌卡片右侧、仅页内不推通知
- 动态逻辑：W(适宜窗口)门槛先于催办；"转好抓紧"判定必须在 W 门槛之前（否则被吞）
- 三项共用一套 W/E 规则（非只骑行）；评分层 window_score.py 不得被本功能改动
- 影响面：仅 weather WebView 注册桥，其他页零影响；不改服务端 HTML/manifest
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app/app/src/main/java/com/example/butler"
TRACKER = APP / "data/HabitTracker.kt"
INJECT = APP / "ui/HabitInject.kt"
PREFS = APP / "data/Preferences.kt"
POOL = APP / "ui/WebViewPool.kt"
TEST = ROOT / "app/app/src/test/java/com/example/butler/data/HabitTrackerTest.kt"
SCORE = ROOT / "backend/scripts/weather/window_score.py"

T = TRACKER.read_text(encoding="utf-8")
I = INJECT.read_text(encoding="utf-8")
P = PREFS.read_text(encoding="utf-8")
W = POOL.read_text(encoding="utf-8")
TST = TEST.read_text(encoding="utf-8")


# ---------- 拍板参数 ----------
def test_vent_threshold_is_three_days():
    assert "const val VENT_MIN = 3" in T, "开窗达标线必须是每周 3 天（用户 12-21 拍板）"


def test_keep_90_days():
    assert "const val KEEP_DAYS = 90" in T
    assert "HabitTracker.prune" in I or "prune(days" in I, "注入层必须走 90 天滚动淘汰"


def test_habit_log_local_only():
    assert "KEY_HABIT_LOG" in P, "记录必须落本地 SharedPreferences"
    assert "habit_log" in P


# ---------- 动态逻辑：W 门槛 + 转好优先级 ----------
def test_window_gate_exists():
    assert "if (w < min)" in T, "必须有 W(适宜窗口) 门槛，天气没给机会时不催次数"
    assert "windowMin(key)" in T


def test_turn_good_detected_before_window_gate():
    """回归锚点：转好提示必须在 W 门槛之前，否则转好当天 W=1 被当'没机会'吞掉。"""
    turn_good = T.index("todayOk && priorNotOk")
    gate = T.index("if (w < min)")
    assert turn_good < gate, "转好判定必须放在 W 门槛之前（A 事故：被吞掉）"


def test_three_activities_share_one_rule():
    assert 'val ACTIVITIES = listOf(KEY_RIDE, KEY_VENT, KEY_DRY)' in T
    # 提醒循环必须遍历 ACTIVITIES，而非只写死骑行
    assert "for (key in ACTIVITIES)" in T, "三项必须共用一套 W/E 规则"


def test_weather_not_suitable_never_nags_count():
    """源码证据：w<min 分支内 continue，不产生'适宜窗口/只记录了'催办文案。"""
    gate = T.index("if (w < min)")
    seg = T[gate:gate + 600]
    assert "continue" in seg, "W 不足时必须 continue 跳过催办"
    assert "只记录了" not in seg, "W 不足分支不得出现催办文案"


# ---------- 零回归边界 ----------
def test_score_layer_untouched():
    """评分层仍含 A304/A305 关键常量，未被本功能改写。"""
    s = SCORE.read_text(encoding="utf-8")
    assert "VENT_WEIGHTS" in s and ".30" in s
    assert "100.0 - 3.0 * _wind" in s, "骑行风速单调递减逻辑不得被改"


def test_only_weather_webview_gets_bridge():
    assert 'if (key == "weather") addJavascriptInterface' in W, "JS 桥只能注册在天气 WebView，其他页零影响"
    assert 'if (key == "weather") HabitInject.inject' in W


def test_no_server_html_change_needed():
    # 注入层靠 evaluateJavascript 叠加 DOM，不改服务端模板
    assert "evaluateJavascript(script" in I
    assert "hd-habit-summary" in I, "概览块幂等 id"


def test_inject_is_idempotent():
    assert "getElementById('hd-habit-'+key)" in I, "勾选圈幂等（重复注入只更新）"
    assert "getElementById('hd-habit-summary-wrap')" in I


def test_checkbox_in_card_right_side():
    assert "right:12px;top:36px" in I, "勾选圈钉在主文案行右侧（top:36px），避开副文案末行"
    assert "bottom:12px" not in I, "禁止回到 bottom 定位——真机实测会压住副文案末尾（用户 12-21 二次反馈）"
    assert "col.style.paddingRight" in I, "须给勾选圈留位，避免压住副文案"


# ---------- 故障注入 ----------
def test_malformed_log_lines_dropped():
    assert "HabitDay.parse(it)" in I, "坏行必须经 parse 过滤，不让脏数据进统计"
    assert "mapNotNull" in I


def test_kotlin_behavior_tests_present():
    """行为断言覆盖面：17 项含各对象×场景。"""
    for kw in ["weatherNeverSuitable_noNag", "weatherGaveChance_butNoRide",
               "ventThreshold_isThreeDays", "tooMuchRide_nagsRest",
               "turnGoodAfterBadStreak", "dryStale_nagsHigh", "prune_keepsOnlyRecent90Days"]:
        assert kw in TST, f"缺行为测试 {kw}"


# ---------- 前端文案：只有提醒与建议，无解释性/自述语言 ----------
def test_no_explanatory_meta_language_in_reminders():
    """用户 12-21 拍板：前端只放提醒和建议，不放'已按天气跳过/不计入'等自述。

    逐条检查产出文案的字面量（引号内中文串），命中黑名单词即失败。
    """
    banned = ["已按天气跳过", "不计入", "只记录了", "适宜窗口，只", "（降雨）",
              "动态生成", "按天气适宜窗口", "W=", "判定口径"]
    import re
    # 只取 Kotlin 字符串字面量里的中文文案（引号包裹），排除注释/标识符。
    literals = re.findall(r'"([^"\\]*[\u4e00-\u9fff][^"\\]*)"', T)
    for lit in literals:
        for word in banned:
            assert word not in lit, f"前端文案含解释性语言「{word}」: {lit}"


def test_no_explanatory_footer_in_summary():
    """概览块底部不得有'提醒如何生成'这类解释性脚注。"""
    banned = ["提醒按天气", "动态生成", "天气不宜时不催次数"]
    for word in banned:
        assert word not in I, f"概览块含解释性脚注「{word}」"


# ---------- 双主题一致性（2026-12-21 用户指出深浅不一致） ----------
def test_dark_theme_checkbox_uses_dark_background():
    """深色主题未勾选圈不得用白底；三态都须按 DARK 分支取色。"""
    for marker in ["on:DARK?", "off:DARK?", "bg:DARK?"]:
        assert marker in I, f"勾选圈缺主题分支 {marker}"
    assert "done?STYLE[key].on:STYLE[key].bg" in I, "未勾选态须用主题背景色，不能写死白底"
    assert "STYLE[k].bg" in I, "点击切回未勾选也须用主题背景色"
    assert "bg:DARK?'#1b2128':'#ffffff'" in I, "白底只允许出现在浅色分支"


def test_dark_theme_reminder_colors_are_dark():
    """深色主题提醒条须深色底+亮字，避免浅色块嵌深色卡。"""
    assert "if (dark) Triple" in I, "提醒条必须按 dark 分支取色"
    for light, dark in [("#fff2f0", "#3a2226"), ("#fff8e8", "#3a3020"),
                        ("#eef7ff", "#1e2c38")]:
        assert light in I and dark in I, f"提醒条缺深浅配对 {light}/{dark}"
    for fg in ["#ffb9bd", "#ffd893", "#a9d6f5"]:
        assert fg in I, f"深色提醒条缺亮字色 {fg}"


# ---------- 真机排版：文案避让 + 概览字号（2026-12-21 用户截图反馈） ----------
def test_advice_text_wraps_around_checkbox():
    """副文案末尾不得被勾选圈压住：文案块自身要留位并允许换行。"""
    assert "col.style.paddingRight = '48px'" in I, "td 级留位保留"
    assert "td2.style.paddingRight = '46px'" in I, "文案块须单独留右侧空间"
    assert "td2.style.whiteSpace = 'normal'" in I, "须显式允许换行"
    assert "td2.style.wordBreak = 'break-word'" in I, "长串须可断行"


def test_summary_typography_matches_preview():
    """概览字号/间距向审稿预览靠拢，避免真机过小过紧。"""
    assert "padding:8px 6px" in I and "font-size:16px;font-weight:800" in I, "统计格数字须放大"
    assert "font-size:10px;color:$sub;line-height:1.3;margin-top:2px" in I, "统计标签须放大"
    assert "padding:9px 10px;font-size:12px;line-height:1.6" in I, "提醒条字号/行高须放大"
    assert "border-left:4px solid" in I and "margin-top:8px;'>" in I, "提醒条间距须放大"


# ---------- 防误触：撤销条（业内成熟案例：NN/g + Material + Apple HIG） ----------
def test_checkbox_uses_undo_bar_not_confirm_dialog():
    """可逆操作立即执行 + 3.5s 撤销条；打钩/取消均可撤销，不做事前确认弹窗。"""
    assert "showUndo(k, nd ? '已记录' : '已取消')" in I, "打钩与取消都要可撤销"
    assert "btn.textContent = '撤销'" in I, "撤销条须带撤销按钮"
    assert "window.hdHabitUndoTimer" in I and "}, 3500);" in I, "撤销窗口 3.5s（用户 12-21 反馈 10s 太久）"
    assert "}, 10000);" not in I, "禁止 10s 长撤销窗口"
    assert "confirm(" not in I.lower(), "禁止事前确认弹窗（可逆操作反模式）"


def test_tap_highlight_stays_inside_rounded_box():
    """Android WebView 默认点击高亮溢出圆角，须透明化并改用内缩动效。"""
    assert "-webkit-tap-highlight-color:transparent" in I, "须关掉系统高亮"
    assert ".hd-habit-box:active{transform:scale(.92)" in I, "须用内缩动效替代"
    assert "outline:none" in I, "须去掉焦点外框"


# ---------- A322（2026-12-23）：HTML5 隐式 tbody 导致徽章全空、连续不宜误报 ----------
def test_suitability_uses_tbody_safe_ancestor():
    """HTML5 解析会在 table 与 tr 间自动补 tbody，固定三层 parentElement 会停在 table。"""
    assert "td.parentElement.closest('td')" in I, "必须用 closest('td') 定位卡片文案列"
    assert "td.parentElement.parentElement.parentElement" not in I, "禁止回退到脆弱三层 parentElement 链"


def test_suitability_badge_contract_blocks_empty_write():
    """入口契约：三枚徽章全部合法才回写，DOM 变化宁可不写也不污染历史为 000。"""
    assert "var BADGE = {'适宜':1,'谨慎':1,'不建议':1}" in I
    assert "if(BADGE[badges.ride] && BADGE[badges.vent] && BADGE[badges.dry]){\n    window.butlerHabit.setSuitability(badges.ride, badges.vent, badges.dry);" in I, \
        "故障注入：回写适宜性必须在 BADGE 契约内，禁止无条件调用"


def test_tbody_dom_resolution_behavior():
    """纯函数行为断言：有/无隐式 tbody 两种 DOM，closest('td') 都落到含徽章的卡片列；
    同时故障注入验证旧三层链在 tbody 下确实失守（证明修复非空转）。"""
    def node(tag, badge=None, parent=None):
        return {"tag": tag, "badge": badge, "parent": parent}

    def resolve_fixed(chain):
        cur = chain[0]["parent"]              # td.parentElement
        while cur and cur["tag"] != "td":     # closest('td')
            cur = cur["parent"]
        return cur

    for with_tbody in (True, False):
        card_td = node("td", badge="适宜")
        table = node("table", parent=card_td)
        mid = node("tbody" if with_tbody else "tr", parent=table)
        tr = node("tr", parent=mid)
        title_td = node("td", parent=tr)
        chain = [title_td, tr, mid, table, card_td]
        assert resolve_fixed(chain) is card_td, "定位必须落到含徽章的卡片文案列"
        if with_tbody:
            old = chain[3]                    # 旧 td.parentElement.parentElement.parentElement
            assert old is table and old["badge"] is None, \
                "故障注入：旧三层链在 HTML5 tbody 下必须读不到徽章"
