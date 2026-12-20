# -*- coding: utf-8 -*-
"""长龙航空官网低价日历渠道（2026-12-16 用户新增需求接入）。

数据源：官网首页真实调用的公开低价接口（Playwright 浏览器上下文内 fetch）
  POST https://www.loongair.cn/webhandler.ashx
  body（已实测核对，2026-12-16）：
    paras={"MethodName":"FlightService_LowPriceHandler","AppID":"ClientService",
           "Parameters":"{\\"DepartureAirport\\":\\"SZX\\",
                        \\"ifDepartureCitySearch\\":false,
                        \\"ArriveAirport\\":\\"HRB\\",
                        \\"ifArriveCitySearch\\":false,
                        \\"SaleChannel\\":1,\\"saleChannel\\":1,
                        \\"language\\":\\"zh-cn\\"}"}
  返回两层 JSON：外层 Result 是字符串，二次解析后取 Result.LowPrices[]：
    {DepartureDay, flightNo, lowPrice, LowPrice, Discount, goFromTo}
  实测一次返回 12-16~03-27 共 102 天，完整覆盖整段出行窗口。

WAF 处理：接口有网易易盾/动态签名校验，requests 直连返回 HTTP 403；
  用 Playwright 打开官网首页取得被 JS 注入的签名/会话后，在页面上下文内
  fetch 同源接口可稳定返回 200。会话被拒（403/非 JSON）时重建整套
  browser/context 重试（与 csair/longjiang 共用 resilience 上限与判定）。

价格口径：lowPrice 为票面价（如 12-18 GJ8188 ¥1000），系统统一再加 190
  基建燃油，不在此处加。
依赖：playwright + chromium；不可用时优雅降级，不影响其他渠道。
"""
import json
import re

NAME = 'loongair'
HOME = 'https://www.loongair.cn/'
API_PATH = '/webhandler.ashx'
TIMEOUT_MS = 20000   # A298：原 60000——WAF 拒绝时页面挂起 43s/次；本机实测 1.5s，20s 够用且快速失败
WARMUP_MS = 2500


def ready(cfg):
    s = (cfg.get('sources', {}).get(NAME) or {})
    if s.get('enabled') is False:
        return False, '配置 disabled'
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return False, '未安装 playwright（可选渠道）'
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, args=['--no-sandbox'])
            b.close()
    except Exception as e:
        return False, 'chromium 不可用：%s' % str(e)[:60]
    return True, ''


def _payload(frm, to):
    params = {
        'DepartureAirport': frm,
        'ifDepartureCitySearch': False,
        'ArriveAirport': to,
        'ifArriveCitySearch': False,
        'SaleChannel': 1,
        'saleChannel': 1,
        'language': 'zh-cn',
    }
    paras = {
        'MethodName': 'FlightService_LowPriceHandler',
        'AppID': 'ClientService',
        'Parameters': json.dumps(params),
    }
    return 'paras=' + json.dumps(paras)


def _new_ctx(b):
    """A298：复用已启动的 browser，仅新建 context（全新 cookie jar 过 WAF）。
    全网搜共识：browser.new_context() 廉价且隔离 cookie，chromium.launch() 才是重头。
    拦截图片/字体/媒体（低价接口只需 JSON，这些资源拖慢 domcontentloaded）。"""
    ctx = b.new_context(viewport={'width': 1440, 'height': 900})
    try:
        ctx.route('**/*', lambda route: (
            route.abort() if route.request.resource_type in ('image', 'font', 'media')
            else route.continue_()))
    except Exception:
        pass
    return ctx


def _open_ctx(p):
    """新建 browser + context（首次启动）；重建走 _new_ctx 复用 browser。"""
    b = p.chromium.launch(headless=True, args=['--no-sandbox', '--disable-gpu'])
    return b, _new_ctx(b)


def _post(ctx, frm, to):
    """打开官网首页让 JS 完成风控初始化，再在页面上下文内 fetch 低价接口。

    A288（2026-12-20 极致提速）：原固定 wait_for_timeout(2500) 盲等改为
    wait_for_load_state('load') + 短 std 兜底；load 触发即风控脚本就绪。
    后续 fetch 失败仍走 fetch() 的重建重试链（A99 同款），不牺牲稳定性。
    """
    page = ctx.new_page()
    try:
        page.goto(HOME, wait_until='domcontentloaded', timeout=TIMEOUT_MS)
        try:
            page.wait_for_load_state('load', timeout=WARMUP_MS)
        except Exception:
            pass  # 慢网络下 load 超时仍继续，失败由重建重试兜底
        res = page.evaluate(
            """async (body) => {
                const r = await fetch('/webhandler.ashx', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json; charset=UTF-8'},
                    body: body
                });
                return {status: r.status, text: await r.text()};
            }""",
            _payload(frm, to),
        )
        return int(res.get('status') or 0), str(res.get('text') or '')
    finally:
        try:
            page.close()
        except Exception:
            pass


def _rows_from_text(text):
    """解析两层 JSON，返回 (LowPrices 列表, 错误说明)。"""
    try:
        outer = json.loads(text)
    except Exception:
        return None, '长龙官网返回非 JSON'
    if str(outer.get('ErrorCode')) not in ('0', 'None', ''):
        return None, '长龙官网返回错误码：%s' % str(outer.get('ErrorCode'))[:40]
    inner_raw = outer.get('Result')
    if isinstance(inner_raw, str):
        try:
            inner = json.loads(inner_raw)
        except Exception:
            return None, '长龙官网 Result 非 JSON'
    elif isinstance(inner_raw, dict):
        inner = inner_raw
    else:
        return None, '长龙官网 Result 缺失'
    body = inner.get('Result') if isinstance(inner.get('Result'), dict) else inner
    rows = (body or {}).get('LowPrices')
    if rows is None:
        return None, '长龙官网无 LowPrices 字段'
    return rows, ''


def fetch(cfg, dates):
    """返回 (offers, note)。offer.price = 票面价（系统统一再加 190）。"""
    # A299：collect 已做过 ready() 探测（含 chromium 启动），本轮直接复用，省一次 launch。
    _pre = globals().get('_check_ready_precheck')
    ok, why = _pre if _pre else ready(cfg)
    if not ok:
        return [], why
    if not dates:
        return [], '窗口无日期'
    try:
        from . import resilience
        from .resilience import is_transient_http_failure, MAX_CTX_REBUILD
    except ImportError:
        import resilience
        from resilience import is_transient_http_failure, MAX_CTX_REBUILD
    frm, to = cfg['route']['from'], cfg['route']['to']
    want = set(dates)
    offers, notes = [], []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b, ctx = _open_ctx(p)
            try:
                rows, rebuilds = None, 0
                while True:
                    try:
                        status, text = _post(ctx, frm, to)
                    except Exception as e:
                        if rebuilds < MAX_CTX_REBUILD:
                            rebuilds += 1
                            # 恢复路径文案不得含 OFFLINE_MARKERS 触发词（尤其
                            # "异常"）——否则重试成功后 note 残留该词，横幅误亮、
                            # 还会触发不必要的聚合兜底。真正耗尽仍由下行"异常"
                            # 或 exhausted_note 的 "HTTP " 让横幅亮起。
                            notes.append('页面加载失败，重建重试 %d/%d'
                                         % (rebuilds, MAX_CTX_REBUILD))
                            # A298：复用 browser，仅换 context（新 cookie jar），不重新 launch。
                            try:
                                ctx.close()
                            except Exception:
                                pass
                            ctx = _new_ctx(b)
                            continue
                        notes.append('长龙官网页面加载异常（重建 %d/%d 次仍失败）：%s'
                                     % (rebuilds, MAX_CTX_REBUILD,
                                        str(e)[:80]))
                        break
                    if is_transient_http_failure(status, text):
                        if rebuilds < MAX_CTX_REBUILD:
                            rebuilds += 1
                            # 不带 HTTP code：恢复时横幅不误亮，仅耗尽才由
                            # exhausted_note 留 HTTP 字样（与 csair/longjiang 同口径）。
                            notes.append('会话被拒，重建重试 %d/%d'
                                         % (rebuilds, MAX_CTX_REBUILD))
                            # A298：同上，复用 browser 只换 context。
                            try:
                                ctx.close()
                            except Exception:
                                pass
                            ctx = _new_ctx(b)
                            continue
                        notes.append(resilience.exhausted_note(
                            '长龙航空', dates[0], status, rebuilds))
                        snippet = ' '.join((text or '').split())[:160]
                        if snippet:
                            notes.append('响应片段: %s' % snippet)
                        break
                    if status != 200:
                        notes.append('长龙官网接口 HTTP %d' % status)
                        break
                    got, err = _rows_from_text(text)
                    if err:
                        notes.append(err)
                        break
                    if rebuilds:
                        notes.append('重建 %d 次后恢复' % rebuilds)
                    rows = got
                    break
                seen = set()
                for it in (rows or []):
                    d = str(it.get('DepartureDay') or '')[:10]
                    try:
                        price = float(it.get('lowPrice') or it.get('LowPrice') or 0)
                    except (TypeError, ValueError):
                        continue
                    if d not in want or price <= 0 or d in seen:
                        continue
                    seen.add(d)
                    # A257（2026-12-17）：低价日历 flightNo 在联程日返回多段
                    # （如 01-01 "GJ8787,GJ8188" = 截图里 GS+GJ 中转 ¥910），
                    # 旧代码硬标 transfers=0 让 A252 的 drop_connections 漏掉中转。
                    # 按航班号段数还原真实换乘次数：N 段 → transfers=N-1。
                    fno = str(it.get('flightNo') or '').strip()
                    segs = len([s for s in re.split(r'[,+/]', fno) if s.strip()])
                    transfers = max(0, segs - 1)
                    offers.append({
                        'date': d,
                        'price': price,
                        'airline': 'GJ',
                        'flight_no': fno,
                        'transfers': transfers,
                        'dep_time': '',
                        'duration_min': 0,
                        'gate': '长龙官网低价日历',
                        'whitelisted': True,
                        'source': NAME,
                        'url': HOME,
                    })
                notes.append('官网低价日历 %d 天（窗口 %s~%s）'
                             % (len(offers), dates[0], dates[-1]))
            finally:
                try:
                    b.close()
                except Exception:
                    pass
    except Exception as e:
        notes.append('异常 %s：%s' % (type(e).__name__, str(e)[:100]))
    return offers, '；'.join(notes) or '无数据'
