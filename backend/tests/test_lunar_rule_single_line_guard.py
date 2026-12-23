"""农历生日周期标签单行不换行守卫（A322，2026-12-23 用户真机截图反馈）。

真机现象：「农历3月27日 · 每年」在「日」处断行，导致「日 · 每年」掉到第二行。
根因：时间+周期行与右侧编辑/删除按钮（164dp）共享同一 Row，周期标签只分到约 100dp；
      A317b 把周期字号 13→14sp 后放不下，只能自动折行。
修法：仅农历任务把周期标签移到时间下一行独占文字列宽度（约 179dp，14sp 不换行不省略）；
      非农历卡片布局像素不动，HomeCard_task.png 基线零变更。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = (ROOT / "app/app/src/main/java/com/example/butler/ui/ScreensHome.kt").read_text(encoding="utf-8")
SHOT = (ROOT / "app/app/src/test/java/com/example/butler/ui/HomeCardSnapshotTest.kt").read_text(encoding="utf-8")


def _lunar_branch():
    start = HOME.index("if (task.isLunar)")
    return HOME[start:HOME.index("val dueText", start)]


def test_lunar_label_never_wraps():
    seg = _lunar_branch()
    assert "timeText()" in seg and "ruleText()" in seg, "农历须时间独占一行、周期独占一行"
    assert "maxLines = 1" in HOME and "softWrap = false" in HOME, "规则标签必须单行不换行"
    assert "overflow = TextOverflow.Ellipsis" in HOME, "极端窄屏须省略而非溢出压住按钮"


def test_non_lunar_layout_unchanged():
    """A317b 拍板的非农历卡片时间+周期同行布局与 14sp 字号像素不动。"""
    seg = _lunar_branch()
    assert 'Row(verticalAlignment = Alignment.CenterVertically)' in seg, "非农历仍同行"
    assert "Text(ruleLabel(task), fontSize = 14.sp" in HOME, "A317b 14sp 不动"
    assert "if (task.isLunar) 1" not in HOME, "故障注入：禁止用缩字号替代布局修复"


def test_lunar_rule_text_is_single_line_string():
    assert '"农历${task.lunarMonth}月${task.lunarDay}日 · 每年"' in HOME, "农历标签文本格式不动"


def test_snapshot_covers_lunar_card():
    assert "lunarTaskCard_singleLine_renderedFromRealCode" in SHOT, "须有农历卡真渲染快照验收"
    assert "HomeCard_lunar.png" in SHOT
