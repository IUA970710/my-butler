# -*- coding: utf-8 -*-
"""官网航班列表精查层（2026-12-17 方案B / A257）：根治低价日历混入中转联程价。

背景（用户实锤）：海航官网低价日历 lowPriceSearchForJson.do 的 ¥720（12-22）
  是 GS7910+HU7628 中转联程，不是直飞/经停。用户硬约束（A252）「只看直飞/
  经停，剔除中转」从源头被绕过——因为低价日历是「日期→含中转的最低价」，
  而五家官网源的 transfers 全硬写 0，A252 的 drop_connections 对它无效。

两级筛选（性能关键）：
  1. 低价日历（各 sources/*.py）一次请求覆盖整窗，给出每天的展示最低价；
  2. 只对「票面 ≤ 预算票价上限」的候选日调官网航班列表，拿当天真实航班，
     只留直飞/经停（transfers=0），取最低经济舱票面价，替换虚低的中转价。
  严密性：低价日历价必然 ≤ 任何直飞/经停价（它是含中转的全渠道最低）。
  若它都超预算，直飞/经停更不可能达标 → 无需精查，零漏报。

价格口径：官网列表经济舱价标注「不含税费」→ 仍是票面价，系统统一加 190，
  与本模块无关；本模块只负责把「中转虚低价」换成「真实直飞/经停票面价」。

按航司分发：_query_<code>(cfg, date) -> [flight, ...]
  flight = {flight_no, transfers, stop, price, dep_time, duration_min}
  新增航司只需加一个查询器 + @_register(code)，不动主流程。
"""
import re

NAME = 'flightlist'
_QUERY = {}


def _register(code):
    def deco(fn):
        _QUERY[code] = fn
        return fn
    return deco


def supported():
    """已接入官网航班列表精查的航司代码。"""
    return tuple(sorted(_QUERY))


def ready(cfg):
    """playwright 可用才算就绪（航班列表页需浏览器渲染 + 过 WAF）。"""
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False, '未安装 playwright（航班列表精查不可用）'
    return True, ''


# 海航结果页每班卡片的 DOM 提取脚本（page.evaluate 用）。2026-12-17 实测确认：
#   .flight-info 是一班航班的行程块（起飞/到达/经停或中转/航班号），
#   其祖先 .row-control 同时含「经济舱 + 价格」。此前用纯文本行解析会把
#   到达时间误当起飞、把中转标识归到上一班（720 被错判成直飞），故改 DOM。
_HAINAIN_CARD_JS = r"""() => {
  const out = [];
  document.querySelectorAll('.flight-info').forEach(fi => {
    const t = fi.innerText || '';
    const dep = (t.match(/(\d{1,2}:\d{2})/) || [])[1];
    const nos = [...t.matchAll(/(?:HU|GS|CN)\s?\d{3,4}/g)]
      .map(m => m[0].replace(/\s/g, ''));
    const stopM = t.match(/经停[:：]\s*([^|\n]+)/);
    const connM = t.match(/中转(\d+)次/);
    let card = fi.parentElement;
    for (let k = 0; k < 3 && card; k++) {
      if ((card.innerText || '').includes('经济舱')) break;
      card = card.parentElement;
    }
    const ct = (card && card.innerText) || '';
    let price = null;
    const ecoIdx = ct.indexOf('经济舱');
    if (ecoIdx >= 0) {
      const m = ct.slice(ecoIdx).match(/[￥¥]\s*(\d+)/);
      if (m) price = +m[1];
    }
    out.push({dep_time: dep, nos: [...new Set(nos)],
              stop: stopM ? stopM[1].trim() : null,
              transfers: connM ? +connM[1] : 0, price});
  });
  return out.filter(x => x.nos.length && x.price);
}"""


def parse_hainan_cards(rows):
    """把 DOM 提取的航班字典规范化为统一 flight 结构（纯函数，便于测试）。"""
    out = []
    for r in rows or []:
        nos = r.get('nos') or []
        out.append({
            'dep_time': r.get('dep_time'),
            'flight_no': nos[0] if nos else None,
            'all_flight_nos': nos,
            'stop': r.get('stop'),
            'transfers': int(r.get('transfers') or 0),
            'price': r.get('price'),
        })
    return [f for f in out if f['price']]


@_register('HU')
def _query_hainan(cfg, date):
    """海航官网 flightSearch.do → searchResults.do，抓当日真实航班列表。"""
    from playwright.sync_api import sync_playwright
    frm, to = cfg['route']['from_city'], cfg['route']['to_city']
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            page = b.new_page(viewport={'width': 1440, 'height': 1200}, locale='zh-CN')
            page.goto('https://new.hnair.com/hainanair/ibe/common/flightSearch.do',
                      timeout=60000, wait_until='domcontentloaded')
            page.wait_for_timeout(2000)

            def fill(sel, val):
                loc = page.locator(sel)
                loc.click()
                loc.fill(val)
                page.wait_for_timeout(700)

            fill('#Search-OriginDestinationInformation-Origin-location_input_location', frm)
            page.get_by_text(frm, exact=True).first.click()
            page.wait_for_timeout(300)
            fill('#Search-OriginDestinationInformation-Destination-location_input_location', to)
            page.get_by_text(to, exact=True).first.click()
            page.wait_for_timeout(300)
            dp = page.locator('input.calendar-input.depart-input').first
            dp.click()
            dp.fill(date)
            dp.press('Tab')
            page.wait_for_timeout(300)
            page.get_by_text('搜索航班', exact=True).first.click()
            page.wait_for_timeout(12000)
            rows = page.evaluate(_HAINAIN_CARD_JS)
            return parse_hainan_cards(rows)
        finally:
            b.close()


def verify_offers(cfg, offers, threshold=None):
    """对候选日（票面≤threshold）精查，返回 (offers, note)。

    - 精查成功且当日有直飞/经停：用真实最低票面价替换虚低的中转日历价；
    - 精查成功但当日无直飞/经停：剔除该报价（它就是中转虚低价）；
    - 精查失败（WAF/超时）：保留原报价，标失败数——不把已验证的功能修坏。
    """
    if threshold is None:
        threshold = (float(cfg.get('budget', {}).get('total_max', 1000))
                     - float(cfg.get('fees', {}).get('direct', 190)))
    ok, why = ready(cfg)
    if not ok:
        return offers, '精查不可用（%s）' % why
    cache, out = {}, []
    replaced = dropped = failed = 0
    for o in offers:
        code = str(o.get('airline') or '').upper()
        date = o.get('date')
        try:
            price = float(o.get('price') or 0)
        except (TypeError, ValueError):
            price = 0
        if code not in _QUERY or not date or price > threshold:
            out.append(o)
            continue
        key = (code, date)
        if key not in cache:
            try:
                cache[key] = _QUERY[code](cfg, date)
            except Exception:
                cache[key] = None
        flights = cache[key]
        if flights is None:
            failed += 1
            out.append(o)
            continue
        direct = [f for f in flights if f.get('transfers', 0) == 0 and f.get('price')]
        if not direct:
            dropped += 1
            continue
        best = min(direct, key=lambda f: f['price'])
        if best['price'] != price:
            replaced += 1
        no = dict(o)
        no['price'] = float(best['price'])
        no['flight_no'] = best.get('flight_no') or o.get('flight_no')
        no['stop'] = best.get('stop')
        no['transfers'] = 0
        no['source'] = str(o.get('source') or '') + '+flightlist'
        out.append(no)
    note = ('精查%d班日 替换%d 剔除无直飞经停%d 失败%d'
            % (len(cache), replaced, dropped, failed))
    return out, note


def _hainan_sample_rows():
    """纯数据样例：DOM 提取后的航班字典（用于自测，不依赖浏览器）。"""
    return [
        {'dep_time': '06:40', 'nos': ['HU7763'], 'stop': '青岛', 'transfers': 0, 'price': 1260},
        {'dep_time': '13:40', 'nos': ['GS7910', 'HU7628'],
         'stop': None, 'transfers': 1, 'price': 720},
    ]


def self_test():
    """纯函数自测：DOM 规范化 + 中转剔除 + 故障注入。"""
    rows = _hainan_sample_rows()
    parsed = parse_hainan_cards(rows)
    assert len(parsed) == 2, parsed
    assert parsed[0]['transfers'] == 0 and parsed[0]['price'] == 1260
    assert parsed[0]['flight_no'] == 'HU7763' and parsed[0]['stop'] == '青岛'
    assert parsed[1]['transfers'] == 1 and parsed[1]['price'] == 720
    assert parse_hainan_cards([]) == [] and parse_hainan_cards(None) == []
    # verify_offers：中转虚低价候选日 → 替换为真实直飞/经停价
    cfg = {'budget': {'total_max': 1000}, 'fees': {'direct': 200}}
    offers = [{'date': '2026-12-22', 'airline': 'HU', 'price': 720, 'source': 'hainan'}]
    orig = _QUERY.get('HU')
    _QUERY['HU'] = lambda c, d: parse_hainan_cards(_hainan_sample_rows())
    try:
        out, note = verify_offers(cfg, offers, threshold=810)
        assert len(out) == 1 and out[0]['price'] == 1260.0, (out, note)
        assert out[0]['transfers'] == 0 and 'flightlist' in out[0]['source']
        # 故障注入：当日无直飞/经停 → 剔除虚低中转价
        _QUERY['HU'] = lambda c, d: parse_hainan_cards(
            [{'dep_time': '07:30', 'nos': ['HU7702'], 'stop': None,
              'transfers': 1, 'price': 720}])
        out2, note2 = verify_offers(cfg, offers, threshold=810)
        assert out2 == [], (out2, note2)
        assert '剔除无直飞经停1' in note2, note2
        # 故障注入：查询异常 → 保留原报价不误删
        def boom(c, d):
            raise RuntimeError('WAF')
        _QUERY['HU'] = boom
        out3, note3 = verify_offers(cfg, offers, threshold=810)
        assert out3 == offers and '失败1' in note3, (out3, note3)
    finally:
        if orig is not None:
            _QUERY['HU'] = orig
        else:
            _QUERY.pop('HU', None)
    return True


if __name__ == '__main__':
    import sys
    if '--check' in sys.argv:
        self_test()
        print('flightlist self-test OK (parse + 中转剔除 + 故障注入)')
    else:
        print('supported:', supported())
