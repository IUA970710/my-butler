"""APK 内置报告兜底守卫（2026-11-26）。

用户要求「直接给改过的 APK」：报告必须内置进 assets，断网/云端异常时
APP 仍能显示报告，而不是空白页。且内置版必须含弹窗修复标记。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main"
KT = APP / "java" / "com" / "example" / "butler" / "data" / "CloudData.kt"
ASSETS = APP / "assets" / "reports"


def test_app_bundles_all_three_reports():
    """三份报告必须内置进 APK assets，保证离线可用。"""
    for name in ("etf", "weather", "flight"):
        f = ASSETS / f"{name}.html"
        assert f.exists(), f"APK 缺少内置报告 {name}.html（离线会白屏）"
        assert f.stat().st_size > 1000, f"{name}.html 内容异常"


def test_bundled_etf_contains_modal_fixes():
    """内置 etf.html 必须含弹窗三连修复，确保装 APK 即生效。"""
    html = (ASSETS / "etf.html").read_text(encoding="utf-8")
    for token in (
        "void mChartBox.offsetWidth",
        "suppressClickUntil",
        "document.body.style.overflow='hidden'",
        "lineSpec(kind,key,true)",
    ):
        assert token in html, f"内置报告缺少弹窗修复 {token}"


def test_bundled_reports_match_cloud_artifacts():
    """内置版必须是完整可用的兜底版（结构等价），允许云端每日数据更新。

    2026-11-27 修正：原断言要求内置版与云端逐字一致，但报告每日更新、APK
    不可能每天重出，这条断言实际阻止了数据上云（APP 永远看旧数据）。
    改为校验"内置版含同款结构标记 + 体量相当"，既防残缺旧版，又不阻塞每日更新。
    """
    cloud = ROOT / "backend" / "data" / "reports"
    markers = {
        "etf": ("净申赎", "分位", "canvas"),
        "weather": ("骑行点", "骑行", "chart"),
        "flight": ("含税", "春秋", "龙江"),
    }
    for name in ("etf", "weather", "flight"):
        a = (ASSETS / f"{name}.html").read_text(encoding="utf-8").replace("\r\n", "\n")
        b = (cloud / f"{name}.html").read_text(encoding="utf-8").replace("\r\n", "\n")
        # A50：窗口从 58 天扩到 67 天（12-01 起点）后，云端 flight.html 增长约 15%，
        # 内置版是打包时的快照、按 A20 不为数据更新重出包，比例自然降到 0.86。
        # 下限设 0.8：仍能挡住"残缺半截"的坏内置版，又不阻塞每日数据增长。
        assert len(a) >= len(b) * 0.8, f"{name}.html 内置版体量明显小于云端，疑似残缺旧版"
        for token in markers[name]:
            assert token in a, f"{name}.html 内置版缺少结构标记 {token}"


def test_cloud_data_has_asset_fallback():
    """加载逻辑必须：云端优先，失败时用本地缓存，无缓存才用 assets 内置。"""
    src = KT.read_text(encoding="utf-8")
    assert "readBundledReport" in src, "缺少 assets 兜底读取函数"
    assert 'assets.open("reports/$name.html")' in src, "未从 assets 读取内置报告"
    # 只看 loadReportHtml 函数体：云端拉取在前、assets 兜底在后。
    # 注意 ensureFreshCache（升级刷新）也会调 readBundledReport，且理应在云端之前，
    # 所以不能用全文件首次出现位置判断——必须限定在 loadReportHtml 函数体内。
    fn = src[src.index("fun loadReportHtml"):]
    # A47（2026-11-29）：readRawSafe 改为带 try-catch 的 readRaw（为记录降级真实错误）。
    # A356 起读取带 preferFresh（新鲜源），A361 的显式新鲜消费点仍走同一个 readRaw，
    # "云端优先、assets 兜底"的顺序语义不变。只认这几种真实调用形态，避免匹配注释。
    cloud_markers = ("val html = readRaw(ctx, path, preferFresh)",
                     "val html = readRawSafe(ctx, path)", "val html = readRaw(ctx, path)")
    cloud_marker = next((m for m in cloud_markers if m in fn), None)
    assert cloud_marker is not None, "loadReportHtml 缺真实云端读取调用"
    i_cloud = fn.index(cloud_marker)
    i_asset = fn.index("readBundledReport(ctx, name)")
    assert i_cloud < i_asset, "loadReportHtml 内必须云端优先、assets 兜底，不能颠倒"
    assert "if (!f.exists() || f.length() == 0L)" in src, \
        "仅在无缓存时才用内置版，避免覆盖可能更新的缓存"


def test_no_nested_block_comments_in_kotlin():
    """Kotlin 块注释内不得出现 /*（如注释里写 assets/*.html）——
    会导致注释提前闭合、编译失败。括号计数检查抓不到这类错误。"""
    for kt in (APP / "java").rglob("*.kt"):
        s = kt.read_text(encoding="utf-8")
        i = 0
        while True:
            a = s.find("/*", i)
            if a < 0:
                break
            b = s.find("*/", a + 2)
            assert b >= 0, f"{kt.name} 存在未闭合块注释"
            assert s.find("/*", a + 2, b) < 0, \
                f"{kt.name} 第 {s[:a].count(chr(10)) + 1} 行块注释内嵌套 /*（编译会失败）"
            i = b + 2
