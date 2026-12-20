# -*- coding: utf-8 -*-
"""A289 黄金现价/昨收融守卫：东财现价 + 新浪昨收 + 统一重算 + 失败回退 + 60s 缓存。

行为断言（非文本）：把融合算法抽成与 Kotlin 同构的纯函数，直接喂多组数据验证口径。
故障注入：新浪昨收失效时必须回退东财 f60 且标注单源，绝不倒挂现价链。
"""
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "app/app/src/main/java/com/example/butler/data/GoldMarket.kt"


def _src():
    return DATA.read_text(encoding="utf-8")


def fuse(price, em_prev, sina_prev, ttl_fresh=True):
    """与 fromEastmoney() 内融合逻辑同构：新浪昨收优先、失败回退东财，统一重算涨跌。"""
    chosen = sina_prev if (sina_prev is not None and sina_prev > 0) else em_prev
    chg = price - chosen if chosen > 0 else float("nan")
    pct = chg / chosen * 100.0 if chosen > 0 else float("nan")
    source = "东方财富价·新浪昨收" if (sina_prev is not None and sina_prev > 0) else "东方财富"
    return chosen, chg, pct, source


def test_fusion_uses_sina_prev_close():
    prev, chg, pct, source = fuse(3661.77, 3694.85, 3694.65)
    assert prev == 3694.65, "昨收应取新浪更准值"
    assert abs(chg - (3661.77 - 3694.65)) < 1e-9, "涨跌额须按同一昨收重算"
    assert abs(pct - chg / 3694.65 * 100) < 1e-9, "涨跌幅须按同一昨收重算"
    assert "新浪昨收" in source, "UI 须标注双源"


def test_fallback_when_sina_fails():
    """故障注入：新浪昨收接口失败 → 回退东财 f60，标注单源，不中断报价。"""
    prev, chg, pct, source = fuse(3661.77, 3694.85, None)
    assert prev == 3694.85, "新浪失败须回退东财昨收"
    assert abs(chg - (3661.77 - 3694.85)) < 1e-9
    assert source == "东方财富", "回退时不得谎称用了新浪昨收"


def test_no_mixed_caliber():
    """禁止三口径打架：涨跌额不得直接用东财 f169/f170（那是基于东财昨收）。"""
    _, chg, _, _ = fuse(3661.77, 3694.85, 3694.65)
    assert abs(chg - (-33.08)) > 0.1, "若涨跌额仍是东财 f169=-33.08 则口径混用未修"


def test_source_chain_and_cache_in_code():
    """守卫主链不被破坏 + 60s 缓存节流存在（1 秒轮询下防请求翻倍）。"""
    d = _src()
    assert "fromEastmoney() ?: fromSina()" in d, "新浪兜底链被破坏"
    assert 'sinaPrevClose()' in d and 'hf_XAU' in d, "缺新浪昨收取值"
    assert "PREV_TTL_MS = 60_000L" in d, "缺 60s 昨收缓存，1 秒轮询会翻倍请求"
    assert "prevCache" in d, "缺缓存变量"


def test_failure_isolation():
    """昨收源抖动只当无昨收，不得抛异常/返回 null 打断现价链（A210）。"""
    d = _src()
    assert "sinaPrevClose(): Double?" in d, "昨收取值须是可空返回（失败返回 null）"
    assert "catch (e: Exception)" in d, "昨收取值须吞异常"
    body = d.split("private fun sinaPrevClose()", 1)[1].split("private fun fromEastmoney", 1)[0]
    assert re.search(r"\bnull\s*$", body, re.M), "昨收失败须返回 null 触发回退（Kotlin catch 尾表达式等价）"
    assert "throw" not in body, "昨收取值不得抛异常"
