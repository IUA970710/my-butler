"""P1 财务统计守卫（2026-12-08 用户拍板）。

核心约束（用户最高优先级）：新功能不得影响任何已验证功能。
  - finance 走独立入口，绝不改既有 5 页 Pager / REPORT_KEYS / 通知跳转映射；
  - A6 财务明细只留本地：AssetStore 走 SharedPreferences，不上云；
  - 三条口径说明（退税/工资&投资收益/恒定净值）如实写入报告；
  - 数值锚点来自 Excel 真实单元格，不许编数；
  - 内置 assets + 云端产物双份存在（离线可用）。
"""
import json
import re
from pathlib import Path

from _screens_src import screens_src

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
KT = APP / "java" / "com" / "example" / "butler"
REPORTS = ROOT / "backend" / "data" / "reports"
FINANCE = REPORTS / "finance.html"
DATA = ROOT / "backend" / "data" / "finance_data.json"
MAIN = KT / "MainActivity.kt"
HOME = KT / "ui" / "ScreensHome.kt"
FINANCE_KT = KT / "ui" / "ScreensFinance.kt"
ASSET_KT = KT / "data" / "AssetStore.kt"


def _s(path):
    return path.read_text(encoding="utf-8")


# ---- 零回归：已验证功能不许被 finance 改动 ----
def test_finance_does_not_touch_report_pager():
    """finance 必须独立入口，5 页 Pager / 报告 key / A178 四页 Tab 保持原样。"""
    s = screens_src()
    results = s if isinstance(s, str) else "\n".join(s.values())
    assert "pageCount = { 5 }" in results, "5 页 Pager 被改动（finance 不得混入报告 tab）"
    assert 'arrayOf("weather", "etf", "flight", "flight_return")' in results, \
        "REPORT_KEYS 被改动（finance 不许进 WebView 池报告组）"
    assert '"▦ETF看板"' in results, "A178 四页 Tab 被改动"
    assert "if (page == 3) flightActiveKey else REPORT_KEYS[page - 1]" in results, \
        "机票页/通知跳转映射被改动"
    assert '"finance"' not in results, "finance 不得侵入既有报告页源码"
    assert "pageCount = { 6 }" not in results, "不得把 Pager 扩到 6 页"


def test_notice_target_mapping_unchanged():
    """通知点击直达映射保持三类，不因 finance 新增而改写。"""
    src = _s(MAIN)
    assert "Notifier.targetForTitle(n.title)" in src
    assert "jumpReport = when (d.target)" in src
    assert '"flight_return" -> 2' in src


def test_finance_entry_is_additive_only():
    """入口只在首页多一个按钮 + MainActivity 多一个 when 分支，不改既有分支。"""
    main = _s(MAIN)
    home = _s(HOME)
    # A253：财务页复用 AppRoot 提升池；入口分支仍只有一个，不插既有分支体
    assert "showFinance -> FinanceScreen(onBack = { showFinance = false }," in main \
        and "hoistedWebPool = reportWebHost.pool" in main, "财务页入口必须传提升池"
    assert main.index("showFinance -> FinanceScreen") < main.index("showUpdate && updateInfo"), \
        "finance 分支必须在 before showUpdate，不能插进既有分支体"
    assert "onOpenFinance = { showFinance = true }" in main
    assert "onOpenFinance: () -> Unit = {}" in home, "新参数必须有默认值（其他调用方零改动）"
    # A238（2026-12-13 用户审核通过并拍板出包）：描边大按钮 → 图标+主标题+副标题+箭头入口行。
    assert 'HomeEntryRow(0, "数据看板", "天气 · ETF · 执行记录", onOpenResults, cs)' in home, \
        "数据看板入口须为 A238 图标行含副标题"
    assert 'HomeEntryRow(1, "财务统计", "净资产 · 账户明细", onOpenFinance, cs)' in home, \
        "财务统计入口须为 A238 图标行含副标题"
    assert "（资产 · 投资净值）" not in home, "财务统计括号副文须删除（A179）"


# ---- A6 隐私：明细留本地 ----
def test_assets_stored_locally_only():
    src = _s(ASSET_KT)
    assert "getSharedPreferences" in src, "资产明细必须存本机 SharedPreferences"
    assert "不上传" in _s(FINANCE_KT) or "不上云" in _s(FINANCE_KT), "录入页需明示不上云"
    for token in ("CloudTaskStore.save", "loadReportHtml", "OkHttp", "URL("):
        assert token not in src, f"AssetStore 不得出现网络/云端写入 {token}"


def test_finance_report_has_no_account_details():
    html = _s(FINANCE)
    for detail in ("231560.42", "8214.36", "示例甲欠", "出租屋押金", "京东白条"):
        assert detail not in html, f"资产明细 {detail} 不得进云端报告（A6）"
    assert "只存本机不上云" in html, "报告须明示隐私边界"


# ---- 数据与口径 ----
def test_finance_data_anchors_real_excel_values():
    d = json.loads(_s(DATA))
    k = d['kpi']
    assert k['profit_lifetime'] == 48215.63, "投资以来总收益锚点错（2026 A1=48215.63）"
    assert k['profit_this_year'] == -13720.84, "2026 收益锚点错（E8）"
    assert k['profit_2025'] == 61284.35, "2025 全年收益锚点错（col80）"
    assert k['return_rate_2026'] == -3.28
    assert len(d['profit_curve']['dates']) > 100, "收益曲线点数异常"
    assert len(d['asset_curve']['dates']) > 30, "资产曲线点数异常"
    assert d['profit_curve']['anchor']['value'] == 58234.17, "跨年锚点应为 2025 末合计 58234.17"


def test_three_confirmed_notes_present():
    d = json.loads(_s(DATA))
    notes = " ".join(d['notes'])
    assert "736.42" in notes and "2,148.65" in notes and "缴税全额退回" in notes
    assert "工资与投资收益合并" in notes and "离职后无工资" in notes
    assert "零钱通" in notes and "理财通" in notes and "收益不再累积" in notes
    html = _s(FINANCE)
    assert "2,148.65" in html and "工资&amp;投资收益" in html


def test_report_has_exactly_one_stamp():
    html = _s(FINANCE)
    assert len(re.findall(r"更新时间：\d{4}-\d{2}-\d{2} \d{2}:\d{2}", html)) == 1


def test_report_bundled_for_offline():
    bundled = APP / "assets" / "reports" / "finance.html"
    assert bundled.exists(), "APK 缺 finance.html，断网会白屏"
    assert bundled.stat().st_size > 3000
    assert _s(bundled) == _s(FINANCE), "内置版必须与云端产物一致（静态报告，无每日更新）"


def test_version_bumped():
    import json
    import re
    g = _s(ROOT / "app" / "app" / "build.gradle.kts")
    # 根治「每次出包手改硬编码版本号」反复踩的坑（v61/v63 各红一次）：
    # 改为相对断言——gradle 必须 >= 云端清单版本+1（发布前）或 == 清单（CI 回填后），
    # 且与 test_app_update_guard 口径一致。空改出同版本会被 gradle<=清单 抓住。
    gradle_code = int(re.search(r"versionCode\s*=\s*(\d+)", g).group(1))
    manifest_code = int(json.loads(_s(ROOT / "backend" / "data" / "app_update.json"))["versionCode"])
    assert gradle_code in (manifest_code, manifest_code + 1), \
        "gradle 版本须等于或高于清单 1（漏升版本 APP 不会提示更新）"


def test_screenshot_snapshot_aggregate_only():
    """2026-12-08 截图更新链路：账户总额可上云，逐笔持仓/账号明细禁止上云。"""
    d = json.loads(_s(DATA))
    snap = d['account_snapshot']
    assert snap['total'] == 237294.86, "两账户合计 228560.34+8734.52"
    assert [a['total'] for a in snap['accounts']] == [228560.34, 8734.52]
    assert snap['as_of'] == '2026-12-08 12:17', "须标记截图时刻，不许当实时行情"
    html = _s(FINANCE)
    for token in ("最新账户余额（截图识别）", "228,560.34", "8,734.52", "237,294.86", "逐笔持仓与账号不上云"):
        assert token in html, f"快照卡片缺 {token}（用户无法在 APP 查证）"
    # 故障注入防线：逐笔持仓、账号尾号、平台昵称一律不得进云端
    for leak in ("中信证券", "立讯精密", "168420.00", "15720.00", "628****3041", "231560.42"):
        assert leak not in html, f"明细 {leak} 泄漏到云端（违 A6）"
    assert "截图识别" in html and "更新时间：2026-12-08 12:20" in html, "戳须前进，否则 APP 拒绝覆盖旧缓存"
