"""更新时间反馈守卫（2026-11-28 用户新需求）。

用户反馈：机票详情页「更新时间：YYYY-MM-DD HH:MM」非常好，下拉刷新后时间前进
就知道刷新生效；天气 / ETF 没有这个反馈。要求三页统一。

锁死四件事：
  1) 三份 APP 报告产物都必须有且仅有 1 处「更新时间：YYYY-MM-DD HH:MM」；
  2) 注入脚本幂等（重复盖章不叠加）、北京时区、格式正确；
  3) 云端重算 workflow 必须在 manifest 重建之前盖章，否则清单 sha 对不上；
  4) 注入脚本不改三套生成器源码（避免 manifest 指纹连锁失效）。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / 'backend' / 'data' / 'reports'
STAMP_SCRIPT = ROOT / 'backend' / 'scripts' / 'shared' / 'stamp_update_time.py'
WORKFLOW = ROOT / '.github' / 'workflows' / 'refresh-report.yml'
STAMP_RE = re.compile(r'更新时间：\d{4}-\d{2}-\d{2} \d{2}:\d{2}')


def test_all_three_reports_have_exactly_one_update_time():
    for name in ('weather', 'etf', 'flight'):
        html = (REPORTS / (name + '.html')).read_text(encoding='utf-8')
        hits = STAMP_RE.findall(html)
        assert len(hits) == 1, '%s 更新时间应恰好 1 处，实际 %d 处' % (name, len(hits))


def test_stamp_format_is_minute_precision():
    # 与机票既有口径一致：到分钟即可，不需秒。
    stamp = STAMP_SCRIPT.read_text(encoding='utf-8')
    assert "'%Y-%m-%d %H:%M'" in stamp, '时间戳须为 YYYY-MM-DD HH:MM'


def test_stamp_uses_beijing_timezone():
    stamp = STAMP_SCRIPT.read_text(encoding='utf-8')
    assert 'timedelta(hours=8)' in stamp, '必须显式用北京时区，否则云端 UTC 会差 8 小时'


def test_stamp_is_idempotent():
    """重复注入只替换时间部分，不叠加多行。"""
    sys.path.insert(0, str(STAMP_SCRIPT.parent))
    import stamp_update_time as sut
    original = sut.STAMP_RE.sub(r'\g<1>2026-11-28 00:00', sut.STAMP_RE.sub(r'\g<1>2026-11-28 00:00', (REPORTS / 'flight.html').read_text(encoding='utf-8')))
    # 用临时文件模拟：盖两次，时间戳出现次数仍为 1。
    import tempfile
    import os
    with tempfile.TemporaryDirectory() as td:
        fake = os.path.join(td, 'flight.html')
        with open(fake, 'w', encoding='utf-8') as f:
            f.write(original)
        real_reports = sut.REPORTS
        try:
            sut.REPORTS = td
            sut.stamp_one('flight', '2026-11-28 12:00')
            sut.stamp_one('flight', '2026-11-28 13:00')
        finally:
            sut.REPORTS = real_reports
        with open(fake, encoding='utf-8') as f:
            out = f.read()
        assert len(STAMP_RE.findall(out)) == 1, '重复盖章叠加了多行'
        assert '更新时间：2026-11-28 13:00' in out, '未替换为最新时间'


def test_workflow_stamps_before_manifest_rebuild():
    wf = WORKFLOW.read_text(encoding='utf-8')
    i_stamp = wf.find('stamp_update_time.py')
    i_manifest = wf.find('artifact_manifest.py write')
    assert i_stamp >= 0, 'workflow 未接入盖章脚本：刷新后用户看不到时间前进'
    assert i_manifest >= 0, 'workflow 未重建 manifest'
    assert i_stamp < i_manifest, '必须先盖章再重建 manifest，否则清单 sha 是盖章前的，freshness 守卫会失败'


def test_stamp_does_not_touch_generators():
    # 注入是产物后置处理，不改三套生成器源码，避免 manifest 指纹连锁失效。
    stamp = STAMP_SCRIPT.read_text(encoding='utf-8')
    for gen in ('build_report.py', 'make_html.py', 'check.py'):
        assert gen not in stamp, '盖章脚本不应引用生成器 %s' % gen
