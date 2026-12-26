# -*- coding: utf-8 -*-
"""A351 守卫：重点盯 2027-01-12 深圳→哈尔滨龙江航空，含税跌破 ¥1000 在机票页置顶特殊提醒。

锁行为不锁文案：精确日期/航司/含税口径（票面+单段机建燃油）、严格小于 1000、
基于原始 offers（非当日最低的龙江也能命中）、返程隔离、A4 inline style 铁律、
以及 check.py 到 body_html 的真实接线。纯报告渲染改动，不进判定与通知渠道。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLIGHT = ROOT / "backend" / "scripts" / "rebuild" / "flight"
sys.path.insert(0, str(FLIGHT))
sys.path.insert(0, str(ROOT / "backend" / "scripts" / "shared"))

import report_html as RH  # noqa: E402


def _cfg():
    return json.loads((FLIGHT / "config.json").read_text(encoding="utf-8"))


def _offer(date="2027-01-12", airline="LT", price=790, **kw):
    o = {"date": date, "airline": airline, "price": price, "source": "longjiang"}
    o.update(kw)
    return o


def test_watch_hit_uses_exact_date_airline_and_tax_inclusive_below_1000():
    cfg = _cfg()
    fee = int(RH.pricing.budget(cfg)["fee"])
    assert fee == 200
    assert RH.WATCH_DATE == "2027-01-12" and RH.WATCH_AIRLINE == "LT"
    assert RH.WATCH_PRICE_BELOW == 1000
    hit = RH.watch_alert_from_offers(cfg, offers=[_offer(price=799)])
    assert hit and hit["total"] == 999 and hit["fare"] == 799
    html = RH.watch_alert_html(cfg, hit)
    assert "专项盯价命中" in html and "龙江航空" in html and "2027-01-12" in html
    assert "¥999" in html and "<style" not in html and "display:grid" not in html


def test_watch_boundary_is_strictly_below_1000():
    cfg = _cfg()
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(price=800)]) is None
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(price=801)]) is None
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(price=799)]) is not None


def test_watch_ignores_other_dates_and_airlines():
    cfg = _cfg()
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(airline="9C", price=700)]) is None
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(date="2027-01-11", price=700)]) is None
    assert RH.watch_alert_from_offers(cfg, offers=[_offer(date="2027-01-13", price=700)]) is None


def test_watch_uses_raw_offers_when_longjiang_is_not_daily_cheapest():
    cfg = _cfg()
    rows = [{"date": "2027-01-12", "airline": "9C", "total": 900, "fare": 700, "fee": 200}]
    offers = [_offer(airline="9C", price=700), _offer(airline="LT", price=780, flight_no="LT6678")]
    hit = RH.watch_alert_from_offers(cfg, offers=offers, rows=rows)
    assert hit and hit["total"] == 980 and hit["flight_no"] == "LT6678"


def test_watch_rows_fallback_and_return_route_isolation():
    cfg = _cfg()
    rows = [{"date": "2027-01-12", "airline": "LT", "total": 980, "fare": 780, "fee": 200}]
    assert RH.watch_alert_from_offers(cfg, rows=rows)["total"] == 980
    old = RH.IS_RETURN
    try:
        RH.IS_RETURN = True
        assert RH.watch_alert_from_offers(cfg, offers=[_offer(price=700)], rows=rows) is None
    finally:
        RH.IS_RETURN = old
    ret = dict(cfg); ret["route"] = dict(cfg["route"], **{"from": "HRB", "to": "SZX"})
    assert RH.watch_alert_from_offers(ret, offers=[_offer(price=700)]) is None


def test_watch_banner_is_top_of_body_and_wired_from_check():
    cfg = _cfg()
    rows = [{"date": "2027-01-12", "airline": "LT", "total": 980, "fare": 780, "fee": 200,
             "days": 17, "days_to_eve": 24, "level": "watch", "level_label": "【关注】",
             "leg": "直飞/经停", "source": "longjiang", "flight_no": "", "dep_time": ""}]
    hit = RH.watch_alert_from_offers(cfg, offers=[_offer(price=780)], rows=rows)
    body = RH.body_html(cfg, rows, {}, "", "", None, hit)
    assert body.index("专项盯价命中") < body.index("预算"), "专项提醒未置顶"
    assert RH.watch_alert_html(cfg, None) == ""
    check_src = (FLIGHT / "check.py").read_text(encoding="utf-8")
    report_src = (FLIGHT / "report_html.py").read_text(encoding="utf-8")
    assert "watch_alert_from_offers(cfg, offers=offers, rows=rows)" in check_src
    assert "offers=offers)" in check_src
    assert "watch_alert_from_offers, watch_alert_html" in check_src
    assert "+ watch_alert_html(cfg, watch_hit)" in report_src