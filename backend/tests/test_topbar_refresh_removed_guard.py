"""结果页顶栏「刷新」按钮移除守卫（2026-11-28 用户指令）。

用户：报告页已有下拉刷新（带更新时间前进反馈），顶栏那个「刷新」只拉缓存、
意义重复，取消掉。首页「↻ 刷新」、检查更新、下拉刷新都必须保留。

锁死：
  1) 结果页顶栏无「刷新」Text、无 onReload 参数/实现；
  2) 顶栏「测试弹窗」已按 A80 删除；「检查更新」按 A178 只留首页，报告页顶栏删除；
  3) 报告页下拉刷新 onReportRefresh 仍在（A22 时间前进依赖它）；
  4) 首页「↻ 刷新」仍在（用户没要求删）。
"""
from _screens_src import screens_src
import pytest  # A46 守卫分层
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
pytestmark = pytest.mark.p2

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCREENS = screens_src()  # A94
MAIN = ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler' / 'MainActivity.kt'


def test_results_topbar_no_refresh_button():
    # [GUARD-REMOVED 2026-11-29 A46]
    # 删了什么：顶栏刷新负向存在性断言的第二条（原拆两份文件各扫一次）
    # 为什么：代码删了就没回归风险，同一断言扫两遍无增量价值
    # 谁覆盖：本函数 test_results_topbar_no_refresh_button 一条同时扫 MainActivity 与 Screens
    # 自验：python tools/audit_selfcheck.py --pattern 'onReload' --glob '*.kt' → 生产代码中无残留实现（仅本注释留痕）
    s = SCREENS
    assert 'onReload' not in _app_src_mod.activity_all(), 'MainActivity 仍残留 onReload 实现'
    assert 'onReload' not in s, 'Screens 仍残留 onReload'
    fn = s[s.index('fun ResultsScreen'):]
    fn = fn[:fn.index('\n@Composable')] if '\n@Composable' in fn else fn
    assert 'Text("刷新"' not in fn, '结果页顶栏「刷新」按钮未移除'


def test_other_topbar_entries_kept():
    s = SCREENS
    # A80（2026-12-01 用户拍板）：测试弹窗按钮已移除（验证链路多次跑通、基本没用）。
    assert 'Text("测试弹窗"' not in s, '测试弹窗入口应已按 A80 移除'
    assert 'A80' in s, '测试弹窗移除依据标注缺失'
    # A178（2026-12-10 用户拍板）：报告页顶栏检查更新删除，入口只在首页。
    assert '"检查中…" else "检查更新"' not in s, '报告页顶栏检查更新必须删除'
    home = (ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler'
            / 'ui' / 'ScreensHome.kt').read_text(encoding='utf-8')
    assert 'Text("检查更新 ›"' not in home, '2026-12-23：检查更新收进设置·本机，首页不再显示'
    hub = (ROOT / 'app' / 'app' / 'src' / 'main' / 'java' / 'com' / 'example' / 'butler'
           / 'ui' / 'ScreensCategory.kt').read_text(encoding='utf-8')
    assert 'HubItem("更", "检查更新", "版本号与更新说明"' in hub, '设置·本机大类缺检查更新入口'


def test_pull_to_refresh_and_home_refresh_kept():
    s = SCREENS
    assert 'onReportRefresh' in s, '报告页下拉刷新被误删（A22 更新时间前进依赖它）'
    assert '"↻ 刷新"' in s, '首页刷新入口被误删（用户未要求删首页）'
