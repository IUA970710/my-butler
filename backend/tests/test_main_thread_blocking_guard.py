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
    """截取 onReportRefresh 回调体（从赋值到 onDismissNotice 之前）。"""
    start = SRC.index("onReportRefresh = { key ->")
    end = SRC.index("onDismissNotice = {", start)
    return SRC[start:end]


def test_refresh_offload_notice_branch_to_io():
    """A88：通知直达报告页的重拉原本已用 withContext(IO)，不得退化。"""
    body = _on_report_refresh_body()
    # 通知跳转（line ~300）是另一处，单独断言
    assert "withContext(Dispatchers.IO) {\n                            CloudData.loadReportHtml" in SRC or \
        "withContext(Dispatchers.IO) {" in SRC[SRC.index("A66"):SRC.index("A66") + 600], \
        "通知直达重拉必须在 IO 线程（A66 旧戳根治）"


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
    # 禁止旧形态：在主线程直接调用（withContext 之前、else 分支内）。
    # 剥离 // 注释再判断——注释里提到函数名是说明，不是调用。
    import re
    else_start = body.index("} else {")
    old_direct = "\n".join(
        re.sub(r"//.*$", "", ln) for ln in body[else_start:io_start].splitlines()
    )
    assert "loadReportHtml" not in old_direct, \
        "禁止在主线程直接调用 loadReportHtml（ANR 根因，A88）"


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
