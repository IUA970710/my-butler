# -*- coding: utf-8 -*-
"""A241 同类推广完整性守卫（对象 × 层级）。

复发事故：
  A73（12-01）只给南航配 fallback_airline=CZ；
  A99（12-02）用户点名后我把「会话重建」抽成三家共享 resilience.py，
  守卫只锁这一层，就宣布「三家防护完成」；
  A240（12-15）春秋 HTTP 502 掉线，兜底层仍只有南航 CZ → 未补发。

根因不是没做三家，而是「同类」只按对象枚举，没按层级枚举。
本守卫把 promotion_contract.json 作为唯一权威清单，逐对象 × 逐层验证，
并做故障注入证明守卫不是假绿。新增航司/新增保护层必须同步登记，否则红灯。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
SOURCES = FLIGHT / "sources"
TESTS = ROOT / "backend" / "tests"
CONTRACT = FLIGHT / "promotion_contract.json"
CONFIGS = (FLIGHT / "config.json", FLIGHT / "config.template.json")
# 基础设施模块：不是可配置渠道，不参与「对象 × 层级」枚举
# 横切基础设施（非航司渠道，不登记进推广合同的 sources 集合）：
#   flightlist.py = A257 官网航班列表精查层，对所有航司候选日统一生效，
#   它自身不是一条渠道，故与 resilience.py 一样排除在「渠道模块 == 合同登记」断言外。
INFRA_MODULES = {"__init__.py", "resilience.py", "flightlist.py"}


def _contract() -> dict:
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def verify(contract: dict, root: Path = ROOT) -> None:
    """纯函数：可被故障注入复用。任一层缺一家即断言失败。"""
    flight = root / "backend" / "scripts" / "rebuild" / "flight"
    sources = flight / "sources"
    tests = root / "backend" / "tests"
    cfg_tpl = json.loads((flight / "config.template.json").read_text(encoding="utf-8"))
    cfg_local = json.loads((flight / "config.json").read_text(encoding="utf-8"))

    # 0. 配置源集合 == 合同源集合（新增源必须先登记，不能悄悄裸奔）
    registered = set(contract["sources"])
    assert set(cfg_tpl["sources"]) == registered, (
        "config.template.json 与推广合同的源集合不一致（新增源未登记）",
        set(cfg_tpl["sources"]) ^ registered,
    )

    # 1. 源文件集合 == 合同登记模块（新增 source/*.py 必须登记并走全层）
    modules = {p.name for p in sources.glob("*.py")} - INFRA_MODULES
    assert modules == {v["module"] for v in contract["sources"].values()}, (
        "sources/*.py 与推广合同模块不一致（新模块未登记）",
        modules ^ {v["module"] for v in contract["sources"].values()},
    )

    required = set(contract["official_required_layers"])
    assert required <= {
        "source_retry_resilience", "fallback_in_config_json",
        "fallback_in_config_template_json", "coverage_in_channel_guard",
        "coverage_in_three_airlines_guard",
    }, "出现未实现的新层级，守卫无法验证，必须先扩展 verify()"

    guard_text = {}
    for layer, fname in contract["layer_guards"].items():
        path = tests / fname
        assert path.is_file(), "推广合同引用的守卫不存在: %s" % fname
        guard_text[layer] = path.read_text(encoding="utf-8")

    for name, spec in contract["sources"].items():
        mod_path = sources / spec["module"]
        assert mod_path.is_file(), "登记模块不存在: %s" % spec["module"]
        if spec["kind"] != "official":
            continue
        code = spec.get("fallback_airline")
        assert code, "%s 在推广合同缺 fallback_airline（兜底层漏配）" % name
        src = mod_path.read_text(encoding="utf-8")

        # ① 重试层：三家必须都接 resilience（A99 层）
        if "source_retry_resilience" in required:
            assert "resilience" in src, "%s 未接入 resilience（重试层漏配）" % name

        # ②③ 兜底层：本地 + 模板双份都必须配齐（A240 层）
        for layer, cfg in (("fallback_in_config_json", cfg_local),
                           ("fallback_in_config_template_json", cfg_tpl)):
            if layer in required:
                assert cfg["sources"][name].get("fallback_airline") == code, (
                    "%s 在 %s 缺 fallback_airline=%s（兜底层漏配）" % (name, layer, code)
                )

        # ④⑤ 守卫层：渠道守卫锁兜底码，三家守卫锁重试层对象；各自只验自己那层
        if "coverage_in_channel_guard" in required:
            text = guard_text["coverage_in_channel_guard"]
            assert name in text and "'%s'" % code in text, (
                "coverage_in_channel_guard 未覆盖 %s/%s（兜底守卫层漏配）" % (name, code)
            )
        if "coverage_in_three_airlines_guard" in required:
            text = guard_text["coverage_in_three_airlines_guard"]
            assert name in text, (
                "coverage_in_three_airlines_guard 未覆盖 %s（重试守卫层漏配）" % name
            )


def test_all_official_airlines_cover_every_required_layer():
    verify(_contract())


def test_contract_is_in_sync_with_guards_and_configs():
    """合同本身漂移也要红：层级清单/守卫映射不能为空。"""
    c = _contract()
    assert len(c["official_required_layers"]) == 5
    assert set(c["layer_guards"]) == {
        "coverage_in_channel_guard", "coverage_in_three_airlines_guard"
    }
    assert {v["kind"] for v in c["sources"].values()} == {"official", "aggregate"}


def test_guard_fails_when_one_airline_fallback_is_removed():
    """故障注入：删掉春秋兜底层必须红——证明守卫不是只读了合同自说自话。"""
    bad = copy.deepcopy(_contract())
    del bad["sources"]["spring"]["fallback_airline"]
    try:
        verify(bad)
    except AssertionError as exc:
        assert "spring" in str(exc) and "兜底层" in str(exc)
    else:
        raise AssertionError("故障注入未红：删掉春秋兜底层守卫仍通过")


def test_guard_fails_when_a_new_source_module_is_unregistered():
    """故障注入：配置里出现未登记的新渠道必须红（堵住下次「只加不推广」）。"""
    bad = copy.deepcopy(_contract())
    bad["sources"]["new_airline"] = {
        "kind": "official", "module": "new_airline.py", "fallback_airline": "XX"
    }
    try:
        verify(bad)
    except AssertionError as exc:
        assert ("源集合不一致" in str(exc) or "模块不存在" in str(exc)), exc
    else:
        raise AssertionError("故障注入未红：未登记新渠道守卫仍通过")
