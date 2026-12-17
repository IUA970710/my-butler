# -*- coding: utf-8 -*-
"""ETF 落地产物守卫（A46 合并：原 v18/v19/v20 三份各读一次 HTML → 统一读一次）。

三个版本的关键修复标记全部保留，断言失败时仍标明来源版本便于定位。
内置版逐字节一致断言已删除——每日数据更新会让云端/内置版天然不同，
该断言会阻塞数据上云，与 test_bundled_report_guard 的结构等价口径冲突。
内置版结构正确性由 test_bundled_report_guard 覆盖。

[GUARD-REMOVED 2026-11-29 A46]
删了什么：v18/v19/v20 三份版本守卫各自的 ETF 落地检查 + 逐字节一致断言
为什么：三份重复读同一 HTML；逐字节断言阻塞云端每日数据上云（与结构等价口径冲突）
谁覆盖：本文件 test_landed_report_reflects_all_version_fixes + test_bundled_report_guard.py
自验：python tools/audit_selfcheck.py --pattern '逐字节一致' --glob '*.py' → v19/v20 两处同款均已删，本处仅留删除理由
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ETF = ROOT / "backend" / "data" / "reports" / "etf.html"
DAILY = ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py"
REFRESH_WF = ROOT / ".github" / "workflows" / "refresh-report.yml"


def test_cloud_fetch_timeout_aborts_instead_of_partial_rebuild():
    """A58b：云端抓数超时不能再带着残缺数据进 make_html（实测 IndexError）。"""
    src = DAILY.read_text(encoding="utf-8")
    assert "timeout_sec=300" in src, "fetch_all 云端预算未放宽到 300s"
    assert "if code == -2:" in src and "return 1" in src, \
        "抓数超时仍继续重建——会用残缺数据覆盖好报告"
    wf = REFRESH_WF.read_text(encoding="utf-8")
    assert "timeout-minutes: 25" in wf, "放宽抓数预算后 workflow 仍 12min 会误杀"


def test_landed_report_reflects_all_version_fixes():
    if not ETF.exists():
        return
    html = ETF.read_text(encoding="utf-8")

    # v18
    for token in ("font-size:22px;font-weight:700", "touch-action:none!important",
                  "new ResizeObserver", "retry<3", "2024-01-01 至今"):
        assert token in html, "落地报告缺 v18 修复 %s" % token
    i = html.index("const DATA=") + len("const DATA=")
    data, _ = json.JSONDecoder().raw_decode(html[i:])
    for k in ("hs300", "sse50", "chinext"):
        assert data[k]["fusion"][0]["date"] >= "2024-01-01", \
            "v18: %s 融合图起点应已裁到 2024，横坐标不再过密" % k

    # v19
    assert "opt.devicePixelRatio=Math.min(window.devicePixelRatio||1,1.5)" in html, \
        "落地报告缺 v19 DPR 限幅"
    assert "inertia" not in html, "落地报告残留 v19 禁用项 inertia"
    for token in ('id="mLatest"', "function jumpToLatest(",
                  "opt.plugins.tooltip.enabled=false"):
        assert token in html, "落地报告缺 v19 修复 %s" % token

    # v20
    for token in ('maximum-scale=1, user-scalable=no',
                  'transitions:{zoom:{animation:{duration:180',
                  'speed:0.045', 'function showLatestTip(', 'function ensureModalZoom(',
                  "bindFootButton('mLatest',jumpToLatest)",
                  "@media (hover:hover){.modal-foot button:hover{background:#e8eef6}}",
                  "matchMedia('(pointer:coarse)').matches"):
        assert token in html, "落地报告缺 v20 修复 %s" % token



def test_f13_flow_date_matches_market_date_no_partial_report():
    """F13（2026-12-11）：净申赎日期落后行情日期=云端残缺报告，用户看到"净申赎截至12-01"。

    根因：份额抓数（境内交易所接口）在境外 runner 超时，行情却抓到了最新，
    make_html 用不同源的两个日期且不加校验，静默推出残缺报告覆盖云端好数据。
    落地报告两个日期必须一致（容忍周末/假日差 3 天内的自然日差）。
    """
    if not ETF.exists():
        return
    import re
    from datetime import date
    html = ETF.read_text(encoding='utf-8')
    m_market = re.search(r'行情/份额截至\s*(\d{4})-(\d{2})-(\d{2})', html)
    m_flow = re.search(r'净申赎截至\s*(\d{4})-(\d{2})-(\d{2})', html)
    assert m_market and m_flow, "落地报告缺行情/净申赎日期标签"
    d_market = date(*(int(x) for x in m_market.groups()))
    d_flow = date(*(int(x) for x in m_flow.groups()))
    gap = (d_market - d_flow).days
    assert 0 <= gap <= 3,         "净申赎日期 %s 落后行情 %s 达 %d 天——残缺报告，禁止落地（F13）" % (d_flow, d_market, gap)


def test_f13_make_html_derives_both_dates_from_data():
    """F13：生成脚本必须从 dashboard 数据推两个日期，不得写死，便于数据新鲜度真实反映。"""
    mk = (ROOT / 'backend' / 'scripts' / 'rebuild' / 'make_html.py').read_text(encoding='utf-8')
    assert 'market_latest' in mk and 'flow_latest' in mk, "日期标签未从数据推导"
    assert "__FLOWDATE__" in mk and "__DATE__" in mk, "日期占位符缺失"


# ==================== A195 / F14 净申赎残缺根治守卫（2026-12-11）====================

FETCH_ALL = ROOT / "backend" / "scripts" / "rebuild" / "fetch_all.py"
DAILY = ROOT / "backend" / "scripts" / "rebuild" / "daily_update.py"
REFRESH_WF = ROOT / ".github" / "workflows" / "refresh-report.yml"


def test_f14_shares_fetch_has_serial_retry_rounds():
    """F14：沪市份额补抓必须有失败后的串行重试轮，瞬时限流不能导致整批留空。"""
    src = FETCH_ALL.read_text(encoding='utf-8')
    assert 'sse retry round' in src, \
        "沪市份额缺串行重试轮——瞬时限流会让整批留空（A195/F14）"
    assert 'time.sleep(0.4)' in src, "重试轮缺节流间隔，无法规避上交所瞬时限流"
    assert 'missing = [d for d in todo if not sse.get(d)]' in src, \
        "重试未针对第一轮仍缺的交易日，等于空转"


def test_f14_daily_update_has_coverage_guard_before_rebuild():
    """F14：重建前必须有份额覆盖门禁，不足则先补抓、再不足则拒绝重建。"""
    src = DAILY.read_text(encoding='utf-8')
    assert 'def shares_coverage()' in src, "缺份额覆盖检测函数"
    assert 'def shares_coverage_ok(' in src, "缺份额覆盖判定函数"
    assert 'F14 份额覆盖不足' in src and "run('fetch_all.py', 'shares'" in src, \
        "份额覆盖不足时未补抓 shares"
    assert '拒绝重建' in src and 'return 2' in src, \
        "份额仍残缺时未拒绝重建（会产出残缺报告）"
    # 门禁必须在重建调用之前
    guard_pos = src.index('shares_coverage_ok')
    rebuild_pos = src.index("run('build_dashboard.py')")
    assert guard_pos < rebuild_pos, "F14 门禁必须在 build_dashboard 之前"


def test_f14_workflow_has_retry_and_final_date_gate():
    """F14：云端 workflow 必须①重建失败重试 ②commit 前独立校验日期一致性。"""
    wf = REFRESH_WF.read_text(encoding='utf-8')
    assert 'ETF rebuild attempt' in wf and 'attempt/3' in wf, "ETF 重建无重试"
    assert 'ETF_BLOCKED_BY_COVERAGE_GUARD' in wf, "门禁拦截未打可观测标记"
    assert 'Guard ETF report date consistency' in wf, "commit 前无独立日期闸门"
    assert '残缺报告，拒绝 commit' in wf, "日期闸门未真正拦截残缺"
