# -*- coding: utf-8 -*-
"""守卫：报告页不转圈卡死 + 无 ERR_FILE_NOT_FOUND（2026-11-28 P0 事故）。

用户 00:06 真机报三事：
1. 报告页 file:// 网页无法打开 net::ERR_FILE_NOT_FOUND；
2. 上一版本的旧三列 UI 在新版仍闪现；
3. 报告页点着点着中间一直转圈。

三条根因分别由本守卫 + test_signing_and_cache_guard 锁定：
- 转圈：Retrofit 无超时 → 跨境请求挂起；第一阶段 onCache 被 snap 非空条件挡住 → loading 不关。
- 旧版闪现 / ERR：见 test_signing_and_cache_guard 的缓存原子覆盖守卫。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
import _app_src
MAIN = _app_src.activity_all()
API = (APP / "data" / "GitHubApi.kt").read_text(encoding="utf-8")


def test_retrofit_has_explicit_timeouts():
    """GitHub 跨境请求必须有显式超时，否则 await 挂起 → 报告页永久转圈。"""
    assert "OkHttpClient.Builder()" in API, "GitHubApi 必须显式构造 OkHttpClient 设超时"
    for key in ("connectTimeout", "readTimeout", "callTimeout"):
        assert key in API, f"缺 {key}，网络挂起时无法收尾"
    assert ".client(client)" in API, "OkHttpClient 必须挂到 Retrofit.Builder 上，否则超时不生效"


def test_first_stage_cache_always_shown():
    """第一阶段必须无条件 onCache 上屏缓存并关 loading，不能被 snap 非空条件挡住。"""
    # 抓 loadCloudData 里第一阶段那段（onCache 调用在 coroutineScope 之前）
    seg = MAIN[MAIN.index("fun loadCloudData"):]
    seg = seg[:seg.index("coroutineScope {")]
    assert "onCache(" in seg, "第一阶段必须调用 onCache 上屏缓存"
    assert "snap?.tasks ?: emptyList()" in seg, \
        "snap 为空时也要上屏（旧逻辑因 snap 非空判断导致 loading 永不关闭）"
    # 旧的条件判断必须消失
    assert "if (snap != null && (snap.tasks.isNotEmpty()" not in seg, \
        "禁止用 snap 非空条件跳过 onCache——这是报告页永久转圈的根因"


def test_load_has_hard_timeout_fallback():
    """第二阶段并行拉取必须有整体硬超时，超时后 onDone 收起 loading。"""
    assert "withTimeoutOrNull" in MAIN, "并行拉取必须套整体硬超时"
    assert "25_000L" in MAIN, "硬超时值必须存在（25s）"
    assert "load timeout 25s" in MAIN, "超时分支必须打日志便于诊断"
    # 超时分支必须调用 onDone 收起 loading，且不能再继续往下走
    to = MAIN[MAIN.index("if (result == null)"):]
    # 超时分支完整块（到闭合大括号），确认 onDone 与 return@launch 都在其中
    block = to[:to.index("\n                }")]
    assert "onDone(" in block, "超时后必须 onDone 收起 loading"
    assert "return@launch" in block, "超时分支必须 return，不许重复 onDone"


def test_flight_return_report_is_cached_and_fetched_with_other_reports():
    """真机 v285 回归：返程任务启用时机票页动态切到 flight_return，但冷启动同步只备了 weather/etf/flight
    三份，reports 无 flight_return -> ReportPage 永久停在「机票监控·返程 报告尚未生成」占位（内置返程报告也读不到）。
    锁定 flight_return 必须同时进 cachedReports 秒开兜底与并行拉取/汇总，缺任一处即重现永久占位。"""
    import re
    sync_path = ROOT / "app/app/src/main/java/com/example/butler/CloudSync.kt"
    sync = sync_path.read_text(encoding="utf-8")
    scr = (APP / "ui/ScreensResults.kt").read_text(encoding="utf-8")
    keys = re.search(r'REPORT_KEYS = arrayOf\(([^)]*)\)', scr).group(1)
    assert '"flight_return"' in keys, "报告键总表丢了返程"
    cache_block = sync[sync.index("internal fun cachedReports"):sync.index("/**", sync.index("internal fun cachedReports"))]
    assert '"flight_return" to CloudData.cachedReportUri(ctx, "flight_return", degraded)' in cache_block, \
        "返程报告未进 cachedReports：无网/首屏秒开时 reports 无此键，返程页直接占位"
    fetch = sync[sync.index("val w = report(\"weather\")"):sync.index("val fetchedTasks")]
    assert 'val fr = report("flight_return")' in fetch, "冷启动并行拉取遗漏 flight_return"
    result_block = sync[sync.index("val reports = mapOf("):sync.index("if (gen == genAtStart)")]
    assert '"flight_return" to fr.await()' in result_block, "拉取结果汇总未写回 flight_return，applyCloud 后仍占位"
    # 故障注入：从汇总删掉返程键应被同一断言识别（防假绿）。
    broken = sync.replace('"flight_return" to fr.await()', '')
    rb = broken[broken.index("val reports = mapOf("):broken.index("if (gen == genAtStart)")]
    assert '"flight_return" to fr.await()' not in rb, "故障注入未生效：移除返程键后守卫仍应失败"
