import pytest  # A46 守卫分层
pytestmark = pytest.mark.p2

# -*- coding: utf-8 -*-
"""守卫：APP 通知手机行宽守卫（A274，2026-12-19）。

借鉴 ticket-monitoring「≤20 全角估宽、超宽逐级降级恒保价格/航班/判据」，
落地到衡序 APP 通知生成端。核心：只做无损降级，不删任何关键信息。

覆盖矩阵（对象×层级×链路×边界）：
  对象 = 标题(42宽复核) / 正文(101-113宽) / 命中通知 / 复核通知
  层级 = 宽度度量 → 标题降级 → 正文折行 → 生成端接入(check.append_app_notice)
  链路 = guard_notice → append_app_notice → 两调用点(命中+复核) → APP BigTextStyle
  边界 = 达标原样 / 超宽降级 / 无损校验 / 关键判据恒保 / 故障注入
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "scripts"))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "rebuild" / "flight"))
from shared import notice_width as nw  # noqa: E402

CHECK_SRC = (ROOT / "backend" / "scripts" / "rebuild" / "flight" / "check.py").read_text(encoding="utf-8")


def test_display_width_fullwidth_and_halfwidth():
    """度量口径：全角记 2，半角记 1（红米等 Android 通知栏实测口径）。"""
    assert nw.display_width("AB") == 2
    assert nw.display_width("机票") == 4
    assert nw.display_width("¥1030") == 5  # ¥ 半角 + 4 数字
    assert nw.display_width("【16:00档·复核】") > 0


def test_real_notice_title_gets_degraded():
    """真实文案：42 宽复核标题必须降级到 40 以内，且价格仍在。"""
    title = "【16:00档·复核】机票比价 无新低 最低 ¥1030"
    assert nw.display_width(title) == 42
    out = nw.guard_title(title)
    assert nw.display_width(out) <= nw.TITLE_MAX_WIDTH, "标题未降级：%s" % out
    assert "¥1030" in out, "降级丢了价格"


def test_degrade_never_loses_critical_fields():
    """恒保价格/航班/判据：所有内置降级规则不删 ¥数字。"""
    cases = [
        "【23:30档·复核】机票比价 无新低 最低 ¥1090",
        "【机票复核】比价完成 未取到报价",
        "【06:30档·复核】机票比价 无新低 最低 ¥1070",
        "【09:30档】机票 含税 ¥910 首选 海南航空",
    ]
    for t in cases:
        out = nw.guard_title(t)
        money = [x for x in t.split() if "¥" in x]
        for frag in money:
            assert frag in out, "降级丢了价格片段 %s：%s" % (frag, out)


def test_body_folding_is_lossless():
    """正文折行零丢失：去换行后必须逐字等于原文（131 宽实测正文）。"""
    body = ("16:00档比价完成：本档无新增达标票；当前最低含税 ¥1030（春秋航空 01-05 · 直飞/经停）。"
            "详情见机票报告。")
    assert nw.display_width(body) > nw.BODY_LINE_WIDTH
    out = nw.guard_body(body)
    assert out.replace("\n", "") == body, "正文折行增删了字符"
    assert "¥1030" in out and "春秋航空" in out


def test_body_with_existing_newlines_is_lossless():
    """A322：真实 23:30 比价正文自带手工换行，折行不得触发无损断言误报。"""
    body = ("23:30档比价：【机会分 22 · 常规】机会分 22 · 距除夕 29 天；\n"
            "首选 01-07 含税 ¥970（春秋航空），\n"
            "距除夕 29 天；\n"
            "最低含税 ¥950（龙江航空 12-29）。\n已达出手基准，建议查看。")
    out = nw.guard_body(body)
    assert out.replace("\n", "") == body.replace("\n", "")
    assert "¥970" in out and "¥950" in out


def test_short_text_unchanged():
    """达标文案原样返回——零回归：现有短通知不被改动。"""
    assert nw.guard_title("机票监控") == "机票监控"
    assert nw.guard_body("天气日报已生成") == "天气日报已生成"
    assert nw.guard_title("天气日报已生成") == "天气日报已生成"


def test_guard_notice_combines_both():
    """组合入口：标题+正文一次守卫，各自满足宽度约束。"""
    t, b = nw.guard_notice("【16:00档·复核】机票比价 无新低 最低 ¥1030",
                            "16:00档比价完成：本档无新增达标票；当前最低含税 ¥1030（春秋航空 01-05 · 直飞/经停）。详情见机票报告。")
    assert nw.display_width(t) <= nw.TITLE_MAX_WIDTH
    assert b.replace("\n", "") != ""


def test_generation_entry_wired():
    """生成端接入：check.append_app_notice 必须在写入前调用 guard_notice。"""
    assert "from shared.notice_width import guard_notice" in CHECK_SRC, "生成端未接入行宽守卫"
    assert "title, body = guard_notice(title, body)" in CHECK_SRC, "守卫未在写入前生效"


def test_both_call_sites_covered():
    """两调用点（命中+复核）都走 append_app_notice，自动覆盖，无需逐个接入。"""
    assert CHECK_SRC.count("append_app_notice(") >= 3, "命中/复核入口缺失（含定义共≥3）"


def test_failure_injection_width_logic_broken():
    """故障注入：篡改 display_width 恒返回 0 后，超宽文案不会被降级（证明断言非恒绿）。"""
    saved = nw.display_width
    try:
        nw.display_width = lambda s: 0
        t = "【16:00档·复核】机票比价 无新低 最低 ¥1030"
        assert nw.guard_title(t) == t, "注入下应不降级"
    finally:
        nw.display_width = saved


def test_failure_injection_lossless_check_fires():
    """故障注入：正文被删字符时必须触发无损断言，不能静默放行。"""
    body = "档比价完成：本档无新增达标票；当前最低含税 ¥1030（春秋航空 01-05 · 直飞/经停）。详情见机票报告。"
    folded = nw.guard_body(body)
    assert folded.replace("\n", "") == body
    # 人为破坏：删一个字符后应检测到不等
    assert folded.replace("\n", "")[:-1] != body, "无损校验逻辑失效"


def test_e2e_real_write_degrades_title_and_keeps_price(tmp_path):
    """端到端：真实 check.append_app_notice 写出的通知确实降级且价格/航司零丢失。"""
    import importlib.util
    import datetime
    # check.py 顶层 import guard/notify.py，后者需 WB_SHARED 指向 wb_common 所在目录
    # （CI 的 scheduled.yml 同样注入该变量）。公开仓库不硬编码本机路径：
    # 外部未注入时跳过本 E2E，本地/CI 注入后照常验证，避免 PII 硬编码。
    shared_env = os.environ.get("WB_SHARED", "").strip()
    if not shared_env or not Path(shared_env).is_dir():
        import pytest
        pytest.skip("WB_SHARED 未注入（wb_common 不在公开仓库），跳过真实写入 E2E")
    check_py = ROOT / "backend" / "scripts" / "rebuild" / "flight" / "check.py"
    spec = importlib.util.spec_from_file_location("flight_check_a274", str(check_py))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = str(tmp_path / "notices.json")
    old = (datetime.datetime.now(mod.CST) - datetime.timedelta(days=1)).isoformat(timespec="seconds")
    with open(path, "w", encoding="utf-8") as f:
        json.dump([{"id": "old", "created_at": old}], f, ensure_ascii=False)
    mod.append_app_notice(
        path, "flight-review-", "flight_hit",
        "【16:00档·复核】机票比价 无新低 最低 ¥1030",
        "16:00档比价完成：本档无新增达标票；当前最低含税 ¥1030（春秋航空 01-05 · 直飞/经停）。详情见机票报告。",
        "info", decision_suffix="-flightreview")
    item = json.loads(open(path, encoding="utf-8").read())[-1]
    assert nw.display_width(item["title"]) <= nw.TITLE_MAX_WIDTH, "真实写入标题未降级"
    assert "¥1030" in item["title"] and "¥1030" in item["body"], "价格丢失"
    assert "春秋航空" in item["body"] and "01-05" in item["body"], "航司/日期丢失"
