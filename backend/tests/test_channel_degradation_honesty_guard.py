# -*- coding: utf-8 -*-
"""A242 守卫：渠道降级横幅必须自解释「为什么刷新还是降级」。

2026-12-15 用户截图争议：南航 405 降级，下拉刷新仍显示降级，误以为没生效。
根因不是 bug——A73 设计上兜底只补票不改 status，刷新只重读报告不重抓价。
但旧横幅只说「可能漏掉更低票价」，没说兜底结果、也没说刷新语义 → 用户困惑。

本守卫锁定三条（判定强度只增不减）：
  1. 横幅必须保留（A50 不允许静默），不得因"用户嫌烦"删掉
  2. 必须逐家披露兜底是否补到票（含"兜底也无该航司报价"字样）
  3. 必须说明刷新只重读、不改变渠道可达性

故障注入：把新文案换回旧版必须红。
"""
import os
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "scripts", "rebuild", "flight"))

REPORT_HTML = os.path.join(ROOT, "backend", "scripts", "rebuild", "flight", "report_html.py")


def _src():
    with open(REPORT_HTML, encoding="utf-8") as f:
        return f.read()


def test_degradation_banner_still_present():
    src = _src()
    assert "渠道降级提醒" in src, "A50 不允许静默：降级横幅被删"
    assert "本报告可能漏掉更低票价" in src, "降级风险提示被删"


def test_banner_discloses_fallback_result():
    src = _src()
    assert "兜底已补" in src, "未披露兜底补票数"
    assert "兜底也无该航司报价" in src, "兜底 0 条时未说明"


def test_banner_explains_refresh_semantics():
    src = _src()
    assert "刷新只重读已生成报告" in src, "未说明刷新不重抓价，用户会反复下拉"


def test_behaviour_fallback_zero_and_positive():
    import report_html as rh
    cfg = {"sources": {
        "csair": {"enabled": True}, "spring": {"enabled": True},
        "longjiang": {"enabled": True}, "travelpayouts": {"enabled": True}}}
    # 南航官网 405 + 兜底 0 条
    st0 = {"csair": "官网返回非 JSON（HTTP 405）",
           "travelpayouts_fallback_cz": "csair 官网失败兜底：CZ 0 天（0 条）"}
    h0 = rh.channel_health_html(cfg, st0)
    assert "南方航空" in h0 and "兜底也无该航司报价" in h0, h0[:400]
    assert "刷新只重读" in h0
    # 兜底补到 3 条
    st1 = dict(st0, travelpayouts_fallback_cz="csair 官网失败兜底：CZ 3 天（3 条）")
    h1 = rh.channel_health_html(cfg, st1)
    assert "兜底已补 3 条" in h1, h1[:400]
    # 全部在线 → 无横幅
    assert rh.channel_health_html(cfg, {"csair": "官网低价日历 13 天",
                                        "spring": "官网低价日历 52 天",
                                        "longjiang": "官网低价日历 51 天"}) == ''
