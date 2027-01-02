import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
"""通知点击直达报告页守卫。

背景：跳转逻辑（jumpReport + EXTRA_TARGET）早已存在，但测试弹窗/首页通知卡两处入口
漏传 target，导致用户点通知只弹"知道了"详情窗、不跳报告页。用户 2026-11-27 拍板：
点通知栏弹窗直接跳对应详情页。闭环约束：标题→报告标签的映射只有 Notifier 一处真源，
所有入口共用；target 非空时直达报告页、不显示中间 AlertDialog。
"""
from _screens_src import screens_src
from pathlib import Path

# backend/tests/ -> 项目根
ROOT = Path(__file__).resolve().parents[2]
APP_SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"


def _read(rel: str) -> str:
    p = APP_SRC / rel
    assert p.exists(), f"缺少文件: {p}"
    return p.read_text(encoding="utf-8")


def test_single_target_mapping_in_notifier():
    """标题→target 映射只能在 Notifier 一处定义，且覆盖三类通知。"""
    src = _read("notify/Notifier.kt")
    assert "fun targetForTitle" in src, "Notifier 必须有唯一映射函数 targetForTitle"
    for token in ('contains("ETF") -> "etf"', 'contains("机票") -> "flight"',
                  '"天气"', '"窗口复核"', '"窗口核准"', '"weather"', 'else -> ""'):
        assert token in src, f"targetForTitle 映射缺少 {token}（未知标题必须兜底空串）"


def test_pollworker_uses_shared_mapping():
    """真实通知入口必须调用共享映射，禁止散落重复的 when contains。"""
    src = _read("notify/PollWorker.kt")
    assert "Notifier.targetForNotice(n.task_id, n.title)" in src
    assert "n.title.contains(" not in src, "PollWorker 不得保留散落的标题映射"


def test_all_notice_entries_pass_target():
    """测试弹窗、首页通知卡两个入口都必须带 target，否则点通知只弹窗不跳。"""
    src = _app_src_mod.read('MainActivity.kt')
    # 测试弹窗入口 Notifier.show 必须传 target
    assert "target = Notifier.targetForNotice(n.task_id, n.title)" in src, (
        "测试弹窗入口未传 target"
    )
    # 两处共用 → 源码里至少出现两次（测试入口 + 通知卡）
    assert src.count("Notifier.targetForNotice(n.task_id, n.title)") >= 2, (
        "通知卡入口 onOpenNotice 未传 target（应共用 targetForTitle）"
    )
    assert "IncomingNotice(n.title, n.body, n.created_at," in src, (
        "onOpenNotice 必须使用带 target 的 IncomingNotice 构造"
    )


def test_target_nonblank_jumps_directly_without_dialog():
    """target 非空 → 直接跳报告页并清掉中间详情窗（用户拍板：直达详情页）。"""
    src = _app_src_mod.read('MainActivity.kt')
    assert "d.target.isNotBlank()" in src, "必须有 target 非空判定"
    assert "showResults = true" in src, "target 非空必须打开结果页"
    assert "incomingNotice.value = null" in src, "直达时须清掉 AlertDialog，不弹中间窗"
    # 跳转目标覆盖三类
    for token in ('"etf" -> 1', '"flight" -> 2', 'else -> 0'):
        assert token in src, f"跳转映射缺少 {token}"


def test_jump_token_forces_page_switch_when_results_already_open():
    """2026-11-28 回归修复：结果页已在组合中时，initialPage 不再生效。
    必须用 jumpToken 令牌 + LaunchedEffect 强制瞬切 scrollToPage（A180 禁动画闪帧），
    否则结果页内点测试弹窗→点通知栏不跳对应详情页。"""
    main = _app_src_mod.read('MainActivity.kt')
    screens = screens_src()
    # MainActivity：声明令牌 + 两条跳转路径都递增 + 传给 ResultsScreen
    assert "var jumpToken by mutableStateOf(0)" in main, "AppRootController 缺 jumpToken 状态"
    assert "jumpToken++" in main, "通知跳转未递增令牌"
    assert "jumpToken = c.jumpToken" in main, "jumpToken 未传给 ResultsScreen"
    # ResultsScreen：接收令牌 + 用 LaunchedEffect 强制切页
    assert "jumpToken: Int = 0" in screens, "ResultsScreen 缺 jumpToken 参数"
    assert "LaunchedEffect(jumpToken)" in screens, "结果页未监听 jumpToken"
    assert "pagerState.scrollToPage(startPage)" in screens, "令牌变化未强制瞬切（A180 禁动画闪帧）"
    # A180/A324：已彻底取消通知详情弹窗（A324），带 target 直达永不再闪中间窗。
    assert "NoticeDetailDialog" not in main, "A324：通知详情弹窗应完全移除，杜绝闪窗"
    assert "if (showResults) requestResultsPage(" in main, \
        "跳转前未用非阻塞 requestScrollToPage 设定首帧（A180/A182/A332）"
    assert "resultsPagerState.requestScrollToPage(page)" in main, \
        "requestScrollToPage 回调须注入 AppRootController"
    # A182（2026-12-10 用户反馈"点查看详情不跳、等半天又跳"）：Pager 未 attach 时
    # suspend 的 scrollToPage 会挂起，showResults/incomingNotice 清理都不执行 → 卡死。
    assert "resultsPagerState.scrollToPage(resultStartPage)" not in main, \
        "禁止在 Pager attach 前用 suspend scrollToPage（A182 卡死回归）"
    assert "showResults = true" in main and \
        "if (showResults) requestResultsPage(" in main, \
        "必须先设定目标首帧再 showResults，否则首帧旧页闪现"
    assert "jumpToken++" in main, "首次进入须靠 jumpToken 瞬切直达目标页（A332 禁未 attach 跨页滚动）"
    assert "jumpToken > 0" in screens, "令牌=0（普通进入）时不得覆盖用户当前页"


def test_test_notice_injects_visible_card_for_swipe_verify():
    """2026-11-28：测试弹窗须往执行动态注入一条可见测试卡，
    否则执行动态 0 条、用户无法真机验证左滑删除。仅内存态，不写云端。"""
    src = _app_src_mod.read('MainActivity.kt')
    assert "val testCard = NoticeRow(" in src, "测试弹窗未构造测试卡"
    assert 'id = "test-${System.currentTimeMillis()}"' in src, "测试卡 id 缺 test- 前缀（会与真实通知去重冲突）"
    assert 'notices = listOf(testCard) + notices' in src, "测试卡未注入执行动态列表首位"
    assert 'filterNot { it.id.startsWith("test-") }' in src, "重复点测试弹窗应先移除旧测试卡，避免堆叠"
