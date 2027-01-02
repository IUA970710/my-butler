# -*- coding: utf-8 -*-
"""守卫：A88（2026-12-01 P0）——刷新回调不得在主线程做阻塞网络 IO。

事故：用户 v40 实测「下拉 ETF 卡两秒 + 系统『昊动没有响应』ANR 弹窗 + 云端任务读取失败」。
根因两条：
  1. onReportRefresh 的 ETF/机票分支在 lifecycleScope.launch（主线程）直接调用
     CloudData.loadReportHtml → readRaw → GitHubApi.readContentBlocking(runBlocking)，
     阻塞网络最长 20s → 主线程无响应 → ANR。A83 恢复 ETF/机票下拉后此路径才被触发。
  2. CloudTaskStore.load() 失败吞异常返回空列表，loadCloudData 把空列表当成功结果
     写进快照覆盖云端 6 个任务 → 云端任务页显示「读取失败」（网络其实正常）。

本守卫用行为级文本断言锁住两处修复，防止回退。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = (ROOT / "app" / "app" / "src" / "main" / "java" / "com" /
        "example" / "butler" / "MainActivity.kt")
import _app_src
SRC = _app_src.activity_all()


def _on_report_refresh_body() -> str:
    """截取 onReportRefresh 实际执行体（A379 解耦后上提到 AppRootController.refreshReport）。"""
    start = SRC.index("fun refreshReport(key: String) {")
    end = SRC.index("fun forceRefreshFlight(", start)
    return SRC[start:end]


def test_refresh_offload_notice_branch_to_io():
    """A88：通知直达报告页的重拉原本已用 withContext(IO)，不得退化。"""
    body = _on_report_refresh_body()
    # 通知跳转（line ~300）是另一处，单独断言
    assert "withContext(Dispatchers.IO) {\n                            CloudData.loadReportHtml" in SRC or \
        "withContext(Dispatchers.IO) {" in SRC[SRC.index("A66"):SRC.index("A66") + 600], \
        "通知直达重拉必须在 IO 线程（A66 旧戳根治）"


def assert_no_main_thread_load(else_body: str):
    """A88 纯函数：else 分支内每一处 loadReportHtml 调用都必须被 withContext(IO) 包裹。

    A296（2026-12-20）机票降级分支新增第二处 loadReportHtml（ok=false 仍拉一次报告），
    守卫从"只允许第一处"升级为"逐点检查全部调用"，意图更强而非放宽——
    任一处裸调用（主线程阻塞网络）都会红。
    """
    lines = else_body.splitlines()
    for i, ln in enumerate(lines):
        head = ln.split("loadReportHtml")[0]
        if "loadReportHtml" not in ln or "//" in head:
            continue  # 纯注释里提到函数名是说明，不是调用
        # 同行包裹（单行形态）或紧邻上一行以 withContext 开头（多行形态）才算 IO 线程。
        # 不向上看两行——否则前一处调用的 withContext 会掩盖后一处的裸调用（故障注入证伪）。
        same_line = "withContext(Dispatchers.IO)" in ln
        prev_line = (lines[i - 1].strip().startswith("withContext(Dispatchers.IO)")
                     if i > 0 else False)
        assert same_line or prev_line, \
            "禁止在主线程直接调用 loadReportHtml（ANR 根因，A88）：%s" % ln.strip()


def test_refresh_etf_flight_branch_offloaded_to_io():
    """A88 P0：ETF/机票下拉分支必须切 IO 线程，禁止主线程阻塞网络。"""
    body = _on_report_refresh_body()
    assert "A88" in body, "必须标注 A88 依据"
    # 修复形态：val html = withContext(Dispatchers.IO) { CloudData.loadReportHtml(...) }
    assert "val html = withContext(Dispatchers.IO) {" in body, \
        "ETF/机票刷新必须在 IO 线程调用 loadReportHtml（否则 ANR）"
    io_start = body.index("val html = withContext(Dispatchers.IO) {")
    io_end = body.index("}", io_start)
    io_block = body[io_start:io_end]
    assert "CloudData.loadReportHtml" in io_block, \
        "withContext(IO) 块内必须实际调用 loadReportHtml"
    else_start = body.index("} else {")
    assert_no_main_thread_load(body[else_start:])


def test_fault_injection_bare_load_turns_red():
    """故障注入：裸调用必须红——证明 assert_no_main_thread_load 非假绿。"""
    good = """val h = withContext(Dispatchers.IO) { CloudData.loadReportHtml(ctx, key) }
val html = withContext(Dispatchers.IO) { CloudData.loadReportHtml(ctx, key) }"""
    assert_no_main_thread_load(good)  # 两处都在 IO 块内，放行
    bad = """val h = withContext(Dispatchers.IO) { CloudData.loadReportHtml(ctx, key) }
val html = CloudData.loadReportHtml(ctx, key)"""  # 第二处裸调用（A296 降级若漏 withContext 的形态）
    try:
        assert_no_main_thread_load(bad)
    except AssertionError:
        return  # 如期变红
    raise AssertionError("故障注入未变红——守卫是假绿")


def test_empty_task_result_does_not_overwrite_cache():
    """A88 P0：任务拉取结果为空时保留缓存，禁止写空快照覆盖云端任务。"""
    assert "A88" in SRC, "MainActivity 必须标注 A88 依据"
    assert "val fetchedTasks = t.await()" in SRC, "必须先取原始拉取结果"
    assert "val cachedTasks = snap?.tasks ?: emptyList()" in SRC, \
        "snap 是 CloudSnapshot? 可空，必须先空安全解包（否则 Kotlin 编译失败：Only safe calls allowed）"
    assert "fetchedTasks.isEmpty() && cachedTasks.isNotEmpty()" in SRC, \
        "拉取为空但缓存有数据时必须保留缓存任务"
    assert "cachedTasks else fetchedTasks" in SRC, "空结果必须回退到缓存 tasks"
    # 禁止旧形态：直接 val tasks = t.await()（无缓存兜底）
    assert "val tasks = t.await()" not in SRC, \
        "禁止把空拉取结果当成功结果（会覆盖云端任务，导致读取失败假象）"
    # 禁止对可空 snap 直接 .tasks（Kotlin 编译错误，CI 会红；本地 Python 守卫不编译 Kotlin）
    import re
    direct = [ln for ln in SRC.splitlines()
              if re.search(r'(?<![?\w])snap\.tasks', ln)]
    assert not direct, "禁止对可空 snap 直接 .tasks（Kotlin 编译失败）：%s" % direct
