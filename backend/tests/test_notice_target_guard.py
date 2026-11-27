"""通知点击直达报告页守卫。

背景：跳转逻辑（jumpReport + EXTRA_TARGET）早已存在，但测试弹窗/首页通知卡两处入口
漏传 target，导致用户点通知只弹"知道了"详情窗、不跳报告页。用户 2026-11-27 拍板：
点通知栏弹窗直接跳对应详情页。闭环约束：标题→报告标签的映射只有 Notifier 一处真源，
所有入口共用；target 非空时直达报告页、不显示中间 AlertDialog。
"""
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
    assert "Notifier.targetForTitle(n.title)" in src
    assert "n.title.contains(" not in src, "PollWorker 不得保留散落的标题映射"


def test_all_notice_entries_pass_target():
    """测试弹窗、首页通知卡两个入口都必须带 target，否则点通知只弹窗不跳。"""
    src = _read("MainActivity.kt")
    # 测试弹窗入口 Notifier.show 必须传 target
    assert "target = Notifier.targetForTitle(n.title)" in src, (
        "测试弹窗入口未传 target"
    )
    # 两处共用 → 源码里至少出现两次（测试入口 + 通知卡）
    assert src.count("Notifier.targetForTitle(n.title)") >= 2, (
        "通知卡入口 onOpenNotice 未传 target（应共用 targetForTitle）"
    )
    assert "IncomingNotice(n.title, n.body, n.created_at," in src, (
        "onOpenNotice 必须使用带 target 的 IncomingNotice 构造"
    )


def test_target_nonblank_jumps_directly_without_dialog():
    """target 非空 → 直接跳报告页并清掉中间详情窗（用户拍板：直达详情页）。"""
    src = _read("MainActivity.kt")
    assert "d.target.isNotBlank()" in src, "必须有 target 非空判定"
    assert "showResults = true" in src, "target 非空必须打开结果页"
    assert "incomingNotice.value = null" in src, "直达时须清掉 AlertDialog，不弹中间窗"
    # 跳转目标覆盖三类
    for token in ('"etf" -> 1', '"flight" -> 2', 'else -> 0'):
        assert token in src, f"跳转映射缺少 {token}"
