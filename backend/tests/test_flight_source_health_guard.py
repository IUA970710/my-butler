# -*- coding: utf-8 -*-
"""A50 守卫（2026-11-30 事故级）：机票渠道健康 + 窗口起点 + 云端环境一致性。

事故复盘：云端 scheduled.yml 漏装 playwright → 龙江/南航静默跳过，报告只有春秋
单源；同时 config.window.start=12-10 把龙江官网 12-02 ¥700、12-05 ¥600 整段排除，
本该【立即购入】的票从未进入系统。用户看报告以为三家都在盯，实际只有一家。

本守卫锁定四类回归：
  1. 窗口起点不得晚于 2026-12-01（防低价日期再被排除）
  2. 报告必须有渠道降级显式告警（防单源静默）
  3. 后端 requirements + 两条写链 workflow 必须都装 playwright/chromium
  4. config.json 与 config.template.json 必须同步（云端从 template 生成）
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / 'backend/scripts/rebuild/flight/check.py'
CFG = ROOT / 'backend/scripts/rebuild/flight/config.json'
TPL = ROOT / 'backend/scripts/rebuild/flight/config.template.json'
REQ = ROOT / 'backend/requirements.txt'
SCHED = ROOT / '.github/workflows/scheduled.yml'
REFRESH = ROOT / '.github/workflows/refresh-report.yml'
DEPS = ROOT / 'tools/ci_ensure_deps.sh'


def _cfg(path):
    import json
    return json.loads(path.read_text(encoding='utf-8'))


def test_window_start_covers_early_december():
    """窗口起点不得晚于 12-01——12-02 ¥700/12-05 ¥600 曾因此漏报。"""
    for path in (CFG, TPL):
        cfg = _cfg(path)
        start = cfg['window']['start']
        assert start <= '2026-12-01', (
            '%s 窗口起点 %s 晚于 12-01，会再次排除龙江低价日期' % (path.name, start))


def test_config_and_template_in_sync():
    """云端从 template 生成 config，两者窗口/航司不一致会让本地云端口径分叉。"""
    cfg, tpl = _cfg(CFG), _cfg(TPL)
    assert cfg['window'] == tpl['window'], '窗口配置不同步'
    assert cfg['airlines'] == tpl['airlines'], '航司白名单不同步'


def test_channel_health_detects_offline_sources():
    """单源运行时必须识别出掉线渠道，禁止静默通过。"""
    import sys
    sys.path.insert(0, str(CHECK.parent))
    import check
    cfg = _cfg(CFG)
    status = {
        'longjiang': '未安装 playwright（可选渠道）',
        'spring': '官网低价日历 58 天（58 条）',
        'csair': '未安装 playwright（可选渠道）',
        'hainan': '官网低价日历 57 天（57 条）',
        'loongair': '官网低价日历 102 天（102 条）',
    }
    online, offline = check.channel_health(cfg, status)
    assert online == ['spring', 'hainan', 'loongair'], online
    assert {name for name, _ in offline} == {'龙江航空', '南方航空'}, offline
    html = check.channel_health_html(cfg, status)
    assert '2/5' in html and '龙江航空' in html and '南方航空' in html, html
    assert check.channel_health_html(cfg, {
        'longjiang': '49 条', 'spring': '58 条', 'csair': '58 条',
        'hainan': '57 条', 'loongair': '102 条'}) == ''


def test_report_renders_channel_degradation_banner():
    """报告正文必须调用渠道健康横幅，且无报价分支也要显示。"""
    # 拆分后横幅函数落在 report_html.py，拼接后统一断言。
    src = CHECK.read_text(encoding='utf-8') \
        + (CHECK.parent / 'report_html.py').read_text(encoding='utf-8')
    assert 'def channel_health_html' in src, '缺少渠道健康横幅函数'
    assert src.count('channel_health_html(cfg, status)') >= 2, (
        '必须在有报价和无报价两条分支都渲染渠道告警')


def test_all_write_chains_install_playwright():
    """两条报告写链都跑 check.py，必须都经共用脚本装 playwright + chromium。"""
    req = REQ.read_text(encoding='utf-8')
    assert 'playwright' in req, 'requirements.txt 缺 playwright（本地有云端没有的根源）'
    deps = DEPS.read_text(encoding='utf-8')
    assert 'playwright install --with-deps chromium' in deps, \
        '共用脚本缺 chromium 完整安装兜底，缓存 miss 时三源会静默降级'
    for path in (SCHED, REFRESH):
        yml = path.read_text(encoding='utf-8')
        assert 'bash tools/ci_ensure_deps.sh' in yml, (
            '%s 未走共用依赖脚本，龙江/南航渠道会静默降级' % path.name)


def test_akshare_install_has_xml_build_deps():
    """A52（2026-11-30 云端重算失败）：akshare 拉 lxml，Python 3.13 无 wheel 时
    源码构建缺 libxml2/libxslt 头文件 → Install dependencies 红灯、报告断更。
    A299：头文件改为条件补装（pip 失败或 import 失败才 apt），但兜底不能删。"""
    deps = DEPS.read_text(encoding='utf-8')
    assert 'libxml2-dev' in deps and 'libxslt1-dev' in deps, \
        '共用脚本缺 lxml 源码构建依赖兜底，akshare 安装会失败'
    assert "import lxml.html" in deps, 'pip 成功但 lxml 不可导入时未触发补装'
    req = REQ.read_text(encoding='utf-8')
    assert 'akshare' in req, 'requirements.txt 缺 akshare（ETF 抓数）'


def test_handoff_has_cloud_read_mode():
    """交接必须有云端实读比对——verify 只比本地指纹看不见云端被改。"""
    src = (ROOT / 'tools/handoff.py').read_text(encoding='utf-8')
    assert 'def cmd_cloud' in src, '缺少云端实读比对模式'
    assert 'api.github.com/repos' in src, 'cloud 模式必须真正访问 GitHub API'
    assert '"cloud"' in src, 'cloud 模式未注册到 CLI'
