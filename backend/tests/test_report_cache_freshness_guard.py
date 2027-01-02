# -*- coding: utf-8 -*-
"""守卫：A95（2026-12-01）——升级时内置版报告覆盖缓存导致数据倒退。

事故：用户 v43 升级后报「ETF 数据不是最新的，下拉刷新也没更新，过一分钟自己好了」。
真根因三处：
  1. ensureFreshCache 每次升级都无条件用 APK 内置版覆盖缓存，而内置版是打包时快照
     （v43 内置 ETF=11-29 12:26、云端已 12-01 09:20），升级后首屏倒退两天；
  2. GitHub Contents API 边缘缓存约 60s（A44），下拉拉到"写入前"旧响应会覆盖本地新数据，
     用户看到"下拉没更新、过一分钟边缘缓存过期才变新"；
  3. toast 无条件说"已重拉最新报告"，内容其实没变，误导诊断。

修法：缓存非空即保留（仅缺失/0 字节才用内置版兜底）；云端响应戳比缓存旧则拒绝覆盖；
toast 按真实结果分三种文案。本守卫锁住三处，防回退。
"""
import re
from pathlib import Path
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
CLOUD = (JAVA / "data" / "CloudData.kt").read_text(encoding="utf-8")
MAIN = (JAVA / "MainActivity.kt").read_text(encoding="utf-8")


def _ensure_fresh_cache_body() -> str:
    start = CLOUD.index("private fun ensureFreshCache")
    return CLOUD[start:CLOUD.index("private fun stampOf", start)]


def _load_report_body() -> str:
    start = CLOUD.index("fun loadReportHtml")
    return CLOUD[start:]


def _refresh_body() -> str:
    # A379 解耦：报告刷新/toast 口径上提到 AppRootController.refreshReport。
    src = _app_src_mod.read('MainActivity.kt')
    start = src.index("fun refreshReport(key: String)")
    return src[start:src.index("// ---- 通知流 ----", start)]


def test_a95_upgrade_keeps_usable_cache():
    """升级时缓存非空不得被内置版覆盖；只在缓存缺失/0 字节才写内置版。"""
    body = _ensure_fresh_cache_body()
    assert "A95" in body, "ensureFreshCache 必须标注 A95 依据"
    assert "val cacheUsable = f.exists() && f.length() > 0L" in body, \
        "必须用 缓存存在且非空 判定可用性"
    assert "if (!cacheUsable)" in body, \
        "只有缓存不可用才进入内置版兜底分支"
    # 禁止旧形态：无条件 atomicWrite 内置版（不包在 !cacheUsable 里）。
    # 定位 readBundledReport 调用，确认它所在的 if 块是 !cacheUsable。
    i = body.index("readBundledReport(ctx, name)")
    before = body[max(0, i - 120):i]
    assert "if (!cacheUsable)" in before, \
        "readBundledReport 必须在 !cacheUsable 分支内，禁止升级无条件覆盖缓存"
    # 版本戳仍必须推进，否则每次启动都重复判断
    assert "Preferences.setReportCacheVersion(ctx, name, code)" in body


def test_a95_preserves_p0_guardrails():
    """A95 改动不得破坏 2026-11-27 P0 事故的三条防护。"""
    assert "if (f.exists()) f.delete()" not in CLOUD, \
        "禁止先删缓存再重建（ERR_FILE_NOT_FOUND 根因）"
    assert "tmp.renameTo(target)" in CLOUD, "atomicWrite 必须保持 rename 原子覆盖"
    assert "getReportCacheVersion(ctx, name)" in CLOUD, "版本键必须按报告名隔离"


def test_a95_stale_cloud_response_rejected():
    """云端响应戳比本地缓存旧时必须拒绝覆盖，防止 CDN 陈旧响应刷回旧数据。"""
    body = _load_report_body()
    assert "A95" in body, "loadReportHtml 必须标注 A95 依据"
    for frag in (
        "val fetchedStamp = stampOf(fetched)",
        "val cachedStamp = if (cachedText != null) stampOf(cachedText) else \"\"",
        "fetchedStamp < cachedStamp",
        "val isStale =",
        "if (isStale)",
        "云端响应较旧，已保留新数据",
    ):
        assert frag in body, "缺 %r：倒退保护/来源标注不完整" % frag
    # 倒退分支不得写文件
    i = body.index("if (isStale)")
    stale_block = body[i:body.index("source =", i)]
    assert "atomicWrite" not in stale_block, "倒退分支禁止 atomicWrite 覆盖缓存"


def test_a95_toast_reports_real_result():
    """toast 必须区分 已是最新 / 已更新 / 云端较旧 三种真实结果。"""
    body = _refresh_body()
    assert "val before = reports[key]" in body, "必须记录刷新前 URI 才能判断是否变化"
    assert "html != before" in body, "必须用 URI 变化判断内容是否真更新"
    for frag in ('"已是最新$stamp"', '"已更新到最新$stamp"', "云端响应较旧，已保留本地新数据"):
        assert frag in body, "toast 缺真实结果文案 %r" % frag
    # 剥离 // 注释再判断——注释里引用旧文案是说明，不是实际 toast 调用。
    code_only = "\n".join(re.sub(r"//.*$", "", ln) for ln in body.splitlines())
    assert "已重拉最新报告" not in code_only, "禁止无条件声称已重拉最新（误导诊断）"


def _stamp(html: str) -> str:
    """Python 等价模型：与 CloudData.stampOf 同正则。"""
    m = re.search(r"更新时间[:：]\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})", html)
    return m.group(1) if m else ""


def test_a95_stamp_comparison_model_behaviour():
    """行为断言：新旧数据戳比较须正确判定倒退/前进/相等/无戳四种情形。"""
    new = "<html>更新时间：2026-12-01 09:20</html>"
    old = "<html>更新时间：2026-11-29 12:26</html>"
    # 真实事故数据：云端新 vs 内置旧
    assert _stamp(new) > _stamp(old), "模型判定失败：云端新戳应大于内置旧戳"
    # 倒退：拉到旧响应，戳更小 → 应拒写（对应 isStale=true）
    assert _stamp(old) < _stamp(new), "模型判定失败：旧响应应识别为倒退"
    # 相等：同刻重算，戳相同 → isStale=false，应允许覆盖
    same = "<html>更新时间：2026-12-01 09:20 内容已重算</html>"
    assert _stamp(same) == _stamp(new), "模型判定失败：同戳应相等"
    # 无戳：不参与比较，不误判为倒退
    assert _stamp("<html>no stamp</html>") == "", "模型判定失败：无戳应返回空串"
