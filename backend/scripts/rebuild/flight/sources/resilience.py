# -*- coding: utf-8 -*-
"""A73+/A99 官网渠道韧性：三家航司共享的"临时拒绝"判定与统一常量。

背景（为什么必须有这个模块）：
  A73（2026-12-01）南航 405 事故只在 csair.py 里加了会话重建，龙江/春秋
  同一抓取框架却没同步 → 2026-12-02 龙江官网返回 HTTP 400 整源降级，
  66 天窗口龙江一条报价没有。根因是"按报错修一个点、没按同类修一类"。
  本模块把判定抽成三家共享的唯一实现，新增渠道也必须接它，杜绝再漏。

设计原则：
  1. 判定是纯函数、零依赖，守卫可直接行为断言（不依赖慢速 playwright）。
  2. 只把"值得重建/重试"的临时拒绝纳入；业务错误不重建。
  3. 重建上限统一 MAX_CTX_REBUILD=2（含首次共 3 套会话/请求）。
  4. 恢复成功时 note 不带 "HTTP " 字样，失败留 "HTTP <code>" 让降级横幅亮起。
"""
MAX_CTX_REBUILD = 2

# 官网 WAF / 限流 / 会话失效类临时状态码；400 也纳入——A99 龙江事故实证
# 官网要求动态头，缺会话时返回 400（不是 403/405），旧判定会漏。
TRANSIENT_STATUS = (400, 403, 405, 429)


def is_transient_http_failure(status, text=None):
    """是否值得重建会话/重试的临时失败。

    - 显式临时状态码（400/403/405/429）→ True
    - 2xx 但响应体不是 JSON（WAF 拦截页/验证码页）→ True
    - 其它 4xx/5xx（如 500、404）→ False（非会话类，重建无益）
    """
    try:
        code = int(status)
    except (TypeError, ValueError):
        return False
    # A111：明确的业务错误不重建——"出发日期不能为过去"是日期参数问题，
    # 换会话/动态头都救不了，重建 2 次纯属浪费（还会拖慢整轮抓价）。
    # check.py 已改用 CST 今天避免生成过去日期；这里是第二道防线。
    body = str(text or '')
    if any(k in body for k in ('出发日期不能为过去', 'OJ-01-0017')):
        return False
    if code in TRANSIENT_STATUS:
        return True
    if 200 <= code < 300:
        return not body.lstrip().startswith('{')
    return False


def exhausted_note(airline, probe, status, rebuilds, cap=MAX_CTX_REBUILD):
    """重建上限用尽后的降级 note——必须留 HTTP 字样让渠道横幅亮起。"""
    return '%s 官网返回 HTTP %d，重建 %d/%d 次仍失败' % (
        airline, status, rebuilds, cap)
