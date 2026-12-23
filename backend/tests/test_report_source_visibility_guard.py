# -*- coding: utf-8 -*-
"""A47 报告来源可观测守卫（2026-11-29 P0 夜间机票任务事故）。

事故：23:30 任务已跑、云端报告更新到 23:09，但 APP 拉取失败静默降级到 APK
内置版 15:48，用户误以为任务没跑/时间戳坏了。根因是"降级不可见 + 三份报告
被同一 25s 超时绑死 + manifest 用 UTC 戳"。本守卫锁死三条根治点。
"""
from _screens_src import screens_src
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
CLOUD = (APP / "data" / "CloudData.kt").read_text(encoding="utf-8")
import _app_src
MAIN = _app_src.activity_all()
SCREENS = screens_src()
MANIFEST = (ROOT / "backend" / "scripts" / "shared" / "artifact_manifest.py").read_text(encoding="utf-8")


def test_report_meta_model_exists():
    assert "data class ReportMeta" in CLOUD, "必须有 ReportMeta(source, stamp) 数据模型"
    assert "reportMetas" in CLOUD and "ConcurrentHashMap" in CLOUD, \
        "报告来源必须线程安全记录（三份报告并发拉取）"
    assert "fun reportMeta(" in CLOUD, "UI 必须能读到每份报告的来源"


def test_degradation_is_not_silent():
    assert "云端拉取失败" not in CLOUD or "Log.w" in CLOUD, \
        "降级必须打日志，不许静默吞"
    assert 'android.util.Log.w("ButlerReport"' in CLOUD, \
        "CloudData 降级路径必须打 ButlerReport 警告日志"
    assert "source = \"云端最新\"" in CLOUD, "成功拉取必须标记云端最新"
    assert "APK 内置版" in CLOUD and "本地缓存" in CLOUD, \
        "两种降级来源都要能区分"


def test_stamp_extracted_from_rendered_html():
    assert "更新时间" in CLOUD and "Regex(" in CLOUD, \
        "必须从实际展示的 HTML 里提取更新时间作为数据新鲜度"
    assert r"\\d{4}-\\d{2}-\\d{2}" in CLOUD, "戳正则必须匹配 年-月-日（Kotlin 源码里反斜杠需双写）"


def test_ui_shows_degradation_banner():
    assert "reportMetaState" in SCREENS, "报告页必须持有来源状态"
    assert "reportMetaState.source.contains(\"失败\")" in SCREENS, \
        "降级时必须在报告页显示警示横幅"
    assert "reportMetaState.stamp" in SCREENS, "横幅必须展示真实数据戳"
    assert "errorContainer" in SCREENS, "降级必须用错误色提醒用户"


def test_cached_fallback_marks_source_and_epoch():
    """A47 补漏（2026-11-30 截图）：超时/异常走 cachedReportUri 时旧实现
    不写 reportMeta → 横幅不显示，用户看到内置旧戳却以为云端已更新。"""
    assert "degraded: Boolean = false" in CLOUD, '缓存 URI 必须能区分秒开与失败兜底'
    assert "本地缓存（云端拉取失败）" in CLOUD, '失败兜底必须标记来源为失败'
    assert "metaEpoch" in CLOUD and "metaEpoch" in SCREENS, \
        'file:// URI 不变时也必须靠 epoch 触发横幅重组'
    assert "LaunchedEffect(reports, refreshing, metaEpoch)" in SCREENS, \
        'A332：降级靠 metaEpoch 驱动红横幅重组，URI 不得带 epoch 后缀触发重复 loadUrl'
    assert 'reportFileUri(ctx, name, "-d${metaEpoch()}")' not in CLOUD, \
        'A332：降级 URI 带 epoch 后缀会重复 loadUrl 致首次进报告页白屏卡顿'
    assert "AtomicInteger" in CLOUD, 'epoch 并发递增必须原子'
    assert "cachedReports(degraded = true)" in MAIN, '硬超时/异常路径必须标记降级'


def test_report_loads_have_independent_timeout():
    assert "withTimeoutOrNull(18_000L)" in MAIN, \
        "每份报告必须独立 18s 超时，不许被 25s 全局超时绑死"
    assert "report $name timeout" in MAIN, "报告超时必须打日志"
    assert 'report("weather")' in MAIN and 'report("etf")' in MAIN and 'report("flight")' in MAIN, \
        "三份报告都必须走独立超时路径"


def test_manifest_stamp_is_cst():
    assert "timezone(datetime.timedelta(hours=8))" in MANIFEST, \
        "manifest generated_at 必须 CST(+08:00)，禁止裸 now() 的 UTC 戳"
    assert "'generated_at': datetime.datetime.now()" not in MANIFEST, \
        "裸 now() 已禁止（云端 UTC 会盖成 15:48）"


def test_scheduled_workflow_rebuilds_manifest():
    """A47-2：scheduled 任务改了 reports/*.html 后必须重建 manifest。

    2026-11-29 23:09 flight_2330 更新了报告但没重建 manifest → manifest sha 陈旧 →
    v28 构建 preflight（test_artifact_freshness）红灯。refresh-report.yml 早有此步，
    scheduled.yml 漏了，本守卫锁死两条写链都必须重建。
    """
    scheduled = (ROOT / ".github" / "workflows" / "scheduled.yml").read_text(encoding="utf-8")
    refresh = (ROOT / ".github" / "workflows" / "refresh-report.yml").read_text(encoding="utf-8")
    assert "artifact_manifest.py write" in scheduled, \
        "scheduled.yml 必须在 Commit results 前重建 manifest，否则报告戳更新但 sha 陈旧"
    assert "artifact_manifest.py write" in refresh, \
        "refresh-report.yml 必须重建 manifest（既有机制不许回退）"
