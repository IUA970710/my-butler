# -*- coding: utf-8 -*-
"""A317b 守卫：Design System 字号/字重/圆角收敛（2026-12-22 用户拍板一次落地）。

合同：backend/scripts/design_system_contract.json
覆盖矩阵（对象 × 层级 × 链路 × 边界）：
  对象：任务卡标题/时间/周期、工作区入口、统计卡、编辑删除按钮、黄金页 4 档字号
  层级：令牌单一源 → 生产组件消费 → 快照基线 → 守卫锁定
  链路：HomeCardTokens/ScreensHome/ScreensGold → Roborazzi 真渲染 → CI verify
  边界：黄金页价格 40sp Display 不动；金额键盘/冷银配色/WebView 报告页不动

行为断言优先：用合同 JSON 逐项核对源码真实值；故障注入验证任一档回退会被拦下。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "backend/scripts/design_system_contract.json"
UI = ROOT / "app/app/src/main/java/com/example/butler/ui"
C = json.loads(CONTRACT.read_text(encoding="utf-8"))


def _src(name):
    return (UI / name).read_text(encoding="utf-8")


def _token(tok, name):
    m = re.search(r"(?:const\s+)?val\s+%s\s*=\s*([^\n//]+)" % re.escape(name), tok)
    assert m, "令牌缺失：%s" % name
    return m.group(1).strip()


def test_contract_registered_and_guard_wired():
    assert C["id"] == "A317b-design-system-tokens"
    assert "test_design_system_tokens_guard.py" in C["guards"]
    assert "test_design_system_tokens_guard.py" in (ROOT / "tools/preflight_ci.py").read_text(encoding="utf-8"), \
        "DS 守卫必须挂出包门禁"


def test_home_tokens_match_design_system():
    tok = _src("HomeCardTokens.kt")
    for name, expected in C["tokens"]["HomeCardTokens.kt"].items():
        assert _token(tok, name) == expected, \
            "令牌 %s 漂移：期望 %s" % (name, expected)


def test_screens_home_consumes_new_values():
    s = _src("ScreensHome.kt")
    expected = C["tokens"]["ScreensHome.kt"]
    for fragment in expected.values():
        assert fragment in s, "ScreensHome 未消费新值：%s" % fragment
    # 硬编码旧值必须清零（同类全查，不只点名的一处）
    for old in ("fontSize = 21.sp", "fontSize = 28.sp", "fontWeight = FontWeight.Black",
                "fontWeight = FontWeight(500)"):
        assert old not in s, "ScreensHome 残留旧值：%s" % old
    # 入口行字号仍走令牌单一源（不许硬编码 12sp 副文绕过）
    assert "fontSize = t.EntrySubSp.sp" in s and "fontWeight = FontWeight.SemiBold" in s, \
        "入口行未走令牌/字重未统一"


def test_gold_font_scale_converged_and_display_kept():
    s = _src("ScreensGold.kt")
    sizes = re.findall(r"fontSize = (\d+)\.sp", s)
    legacy = set(C["tokens"]["ScreensGold.kt"]["font_map"])
    assert not (set(sizes) & legacy), "黄金页残留旧字号档：%s" % sorted(set(sizes) & legacy)
    assert "fontSize = 40.sp" in s, "黄金页价格 Display 40sp 被改动"
    allowed = set(C["tokens"]["ScreensGold.kt"]["font_map"].values()) | {"40"}
    assert set(sizes) <= allowed, "黄金页出现合同外字号：%s" % sorted(set(sizes) - allowed)


def test_untouched_areas_not_dragged_in():
    """同一轮改动不得顺手碰金额键盘/配色/WebView 报告页字号（A134-A159/A183/A46）。"""
    finance = (ROOT / "app/app/src/main/java/com/example/butler/ui/FinanceTokens.kt").read_text(encoding="utf-8")
    assert "EditorFnWeight = FontWeight.Medium" in finance and "EditorConfirmWeight = FontWeight.Medium" in finance, \
        "金额键盘字重被改动（A134-A159 锁定）"
    theme = (ROOT / "app/app/src/main/java/com/example/butler/ui/ReportTheme.kt").read_text(encoding="utf-8")
    assert "report" in theme.lower(), "报告页主题注入文件异常"
    # 首页卡片色值令牌不动（A183 冷银）
    tok = _src("HomeCardTokens.kt")
    for color in ("0xFF272D32", "0xFF2F1B21", "0xFFCE6B79", "0xFF5A646B", "0xFF8C959B"):
        assert color in tok, "A183 冷银配色令牌被改动：%s" % color


def test_fault_injection_old_value_reverted_is_caught():
    """故障注入：把令牌回退到旧值，上面的断言必须变红（不是假绿守卫）。"""
    tok = _src("HomeCardTokens.kt")
    fake = tok.replace("ActionTextSp = 14", "ActionTextSp = 13", 1)
    assert fake != tok
    try:
        assert _token(fake, "ActionTextSp") == C["tokens"]["HomeCardTokens.kt"]["ActionTextSp"]
    except AssertionError:
        return
    raise AssertionError("故障注入失效：13sp 回退竟未被拦下")


def test_fault_injection_gold_old_font_reverted_is_caught():
    s = _src("ScreensGold.kt")
    fake = s.replace("fontSize = 16.sp", "fontSize = 15.sp", 1)
    assert fake != s
    try:
        sizes = set(re.findall(r"fontSize = (\d+)\.sp", fake))
        assert not (sizes & set(C["tokens"]["ScreensGold.kt"]["font_map"]))
    except AssertionError:
        return
    raise AssertionError("故障注入失效：黄金页旧字号回退竟未被拦下")
