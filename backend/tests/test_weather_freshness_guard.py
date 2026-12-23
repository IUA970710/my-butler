"""天气日报冷启动新鲜度守卫（A322，2026-12-23 用户反馈「今天天气日报怎么没更新」）。

现象：云端 08:35 已生成 12-23 天气报告并写通知，真机冷启动后缓存仍停在 12-22 20:39，
      手动点刷新立刻拿到 12-23 08:35。
根因：三报告并行拉取共享 GitHub Contents API 无 ref 的 s-maxage=60 边缘缓存键，
      且冷启动任一报告瞬时超时无重试 → 静默停留在昨日缓存。
修法：①readContent 显式 ref=master 走独立缓存键；②单报告 18s 超时后 2s 退避单次重试。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API = (ROOT / "app/app/src/main/java/com/example/butler/data/GitHubApi.kt").read_text(encoding="utf-8")
SYNC = (ROOT / "app/app/src/main/java/com/example/butler/CloudSync.kt").read_text(encoding="utf-8")
DATA = (ROOT / "app/app/src/main/java/com/example/butler/data/CloudData.kt").read_text(encoding="utf-8")


def test_read_content_uses_independent_cache_key():
    assert 'getContent("Bearer $token", ACCEPT, VERSION, parts[0], parts[1], path, "master")' in API, \
        "APP 读必须显式 ref=master，避开工具链共享的 CDN 边缘缓存"
    assert "s-maxage=60" in API, "须记录根因，避免后人去掉 ref"


def test_cold_start_report_has_bounded_single_retry():
    assert "var uri = withTimeoutOrNull(18_000L)" in SYNC, "首轮 18s 超时上限不动"
    assert "kotlinx.coroutines.delay(2_000L)" in SYNC, "2s 退避后再试一次"
    assert "uri = withTimeoutOrNull(18_000L)" in SYNC, "须有单次重试"
    assert SYNC.count("withTimeoutOrNull(18_000L)") == 2, "故障注入：禁止无限重试"
    assert "while (" not in SYNC[SYNC.index("fun report(name: String)"):SYNC.index("val w = report(\"weather\")")], \
        "故障注入：单报告拉取不得改成循环"


def test_stale_cloud_response_still_rejected():
    """A95/A47 不回归：云端响应戳比本地缓存旧时不得覆盖。"""
    assert "fetchedStamp < cachedStamp" in DATA, "禁止用陈旧云端响应刷回旧报告"
    assert "atomicWrite(f, fetched)" in DATA, "更新须走原子 rename，不删文件"
