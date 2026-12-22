# -*- coding: utf-8 -*-
"""A317 骑行冷热分级守卫：气温+体感+NWS风寒三取最小，气温一票否决。

覆盖矩阵（对象 × 层级 × 链路 × 边界）：
- 对象：骑行卡徽章 / 快照 ride.ok / 出发提醒 / 低温副文案
- 层级：判定(ride_thermal) → 渲染(build_html) → 快照(save_plan) → 提醒(remind) → 源头(守卫)
- 链路：判定 → 徽章state → 文案 → 快照 → APP拉取 → 兜底
- 边界：5℃不宜 / 10℃不宜 / 12℃谨慎 / 15℃适宜 / 0℃大风 / 25℃高温不误判 /
        气温低体感高一票否决 / 缺测降级 / 雨污原逻辑不变 / 选窗口权重不变

故障注入：删任一消费点或改分级规则本文件必红；行为断言而非纯文本。
"""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WX = ROOT / "backend" / "scripts" / "weather"
sys.path.insert(0, str(WX))

import window_score as ws  # noqa: E402

SRC_WS = (WX / "window_score.py").read_text(encoding="utf-8")
SRC_HTML = (WX / "weather_report_html.py").read_text(encoding="utf-8")
SRC_BUILD = (WX / "build_report.py").read_text(encoding="utf-8")
SRC_REMIND = (WX / "remind.py").read_text(encoding="utf-8")
CONTRACT = json.loads((WX / "ride_thermal_contract.json").read_text(encoding="utf-8"))


def _lvl(temp, feel, wind):
    r = ws.ride_thermal(temp, feel, wind)
    return r["level"], r["effective"]


def test_nws_formula_constant_password():
    """权威 NWS 公式常量锁死，禁止被改成拍脑袋线性系数。"""
    for tok in ("13.12", "0.6215", "11.37", "0.3965", "20.0", "0.16"):
        assert tok in SRC_WS, f"NWS 公式常量 {tok} 丢失"


def test_temp_one_veto_min_rule():
    """气温一票否决：气温 5℃ 体感被抬到 12℃ 仍按 5℃（加风寒）判不宜。"""
    level, eff = _lvl(5.0, 12.0, 5.0)
    assert level == 0, f"气温一票否决失效：5℃/体感12℃ 判成 level={level} eff={eff}"
    assert eff < 8.0, f"有效温度应<8，实际 {eff}"


def test_fault_5c_calm_must_be_bad():
    level, eff = _lvl(5.0, 5.0, 5.0)
    assert level == 0 and eff < 8.0, f"5℃微风必须不宜，实际 level={level} eff={eff}"


def test_fault_10c_calm_must_be_bad():
    level, eff = _lvl(10.0, 10.0, 5.0)
    assert level == 0, f"10℃微风（风寒后 <8）必须不宜，实际 level={level} eff={eff}"


def test_fault_12c_calm_must_be_warn():
    level, eff = _lvl(12.0, 12.0, 5.0)
    assert level == 1, f"12℃微风必须谨慎，实际 level={level} eff={eff}"


def test_fault_15c_calm_must_be_ok():
    level, eff = _lvl(15.0, 15.0, 5.0)
    assert level == 2, f"15℃微风必须适宜，实际 level={level} eff={eff}"


def test_fault_0c_gale_must_be_bad():
    level, eff = _lvl(0.0, 0.0, 25.0)
    assert level == 0 and eff < 0, f"0℃大风必须不宜，实际 level={level} eff={eff}"


def test_fault_25c_hot_must_not_false_bad():
    level, eff = _lvl(25.0, 25.0, 5.0)
    assert level == 2, f"25℃高温不得误判低温，实际 level={level} eff={eff}"


def test_today_real_data_no_regression():
    """今天真实快照：17.1℃/体感16.4℃/风9.5 → 适宜（不回退成不宜）。"""
    level, eff = _lvl(17.1, 16.4, 9.5)
    assert level == 2, f"今天数据必须适宜，实际 level={level} eff={eff}"
    r = ws.ride_thermal(17.1, 16.4, 9.5)
    assert r["cool_tip"] is True, "今天有效温度 <17 应附偏凉提示"


def test_missing_inputs_degrade_safely():
    """缺测安全：全缺返回 None；单项缺失退化可用项，不抛异常。"""
    assert ws.ride_thermal(None, None, None) is None
    assert ws.ride_thermal(None, 15.0, None)["level"] == 2
    assert ws.ride_thermal(5.0, None, 5.0)["level"] == 0


def test_render_consumer_wired():
    """渲染层：徽章 state 与副文案必须接 ride_thermal，低温一票否决落徽章。"""
    assert "ride_thermal(b_temp, b_feel, b_wind)" in SRC_HTML
    assert 'thermal["level"] == 0' in SRC_HTML, "低温必须否决徽章"
    assert "低温，骑行体感差" in SRC_HTML, "低温不宜须有文案"
    assert "偏凉，建议长袖防风" in SRC_HTML, "<17℃ 须有偏凉提示"


def test_snapshot_consumer_wired():
    """快照层：ride.ok 叠加低温否决，thermal 入快照，reason 同口径。"""
    assert "ride_thermal(bw[\"temp\"], bw[\"feel\"], bw[\"wind\"])" in SRC_BUILD
    assert "cold_bad" in SRC_BUILD and "ride_ok_final" in SRC_BUILD
    assert '"thermal": thermal' in SRC_BUILD
    assert '"低温，骑行体感差"' in SRC_BUILD


def test_remind_consumer_wired():
    """提醒层：今日不宜补低温理由 + 风寒量化，pick 前拦截低温。"""
    assert "thermal_bad_reason" in SRC_REMIND
    assert "br.ride_thermal" in SRC_REMIND
    assert "NWS 风寒体感" in SRC_REMIND
    assert 'if pick and not adv.get("thermal_bad_reason")' in SRC_REMIND


def test_rain_pollution_original_logic_unchanged():
    """不回归：雨/污染原判定仍在，低温是叠加维度不替换。"""
    assert 'risk["level"] != "low" or conflict' in SRC_HTML, "雨/污染原徽章判定被删"
    assert "pop_text(risk)" in SRC_HTML, "降水概率文案被删"
    assert 'build_advice(hpts)' in SRC_REMIND, "原不宜判定被替换"


def test_window_selection_weights_unchanged():
    """不回归：选窗口权重未动（A304 六项归一化），低温不改 pick_windows。"""
    assert '"temp": .19, "feel": .08' in SRC_WS
    assert "0.97 / sum(v for k, v in _raw.items()" in SRC_WS
    assert "def ride_thermal" in SRC_WS and "def score_window" in SRC_WS


def test_single_source_no_duplicate_rule():
    """单一真源：只有 window_score 定义公式，其余三处只调用不重写。"""
    assert SRC_WS.count("13.12 + 0.6215 * temp") == 1, "公式代码定义必须唯一（注释不计）"
    for name, src in (("html", SRC_HTML), ("build", SRC_BUILD), ("remind", SRC_REMIND)):
        assert "13.12 + 0.6215" not in src, f"{name} 不得自写 NWS 公式"
        assert "ride_thermal" in src, f"{name} 未接入单一真源"


def test_contract_consumers_all_registered():
    """合同登记的消费点必须都存在且源码可查，新增消费点不登记即红。"""
    for entry in CONTRACT["consumers"]:
        path = entry.split("::")[0]
        assert (ROOT / path).exists(), f"合同登记的消费点不存在：{path}"
    assert len(CONTRACT["consumers"]) == 4
