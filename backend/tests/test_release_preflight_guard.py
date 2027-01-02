"""A141/A142 守卫：出包前置三道防线必须存在且可信。

背景（2026-12-08 收尾复盘第⑧问）：
  ②CI 有效率 27% → 本地==云端比对固化为出包前置（preflight_cloud_sync.py）
  ③MainActivity 828 行 → 拆 CloudSync/MainTheme，一次降到 622
  ④本地清单陈旧副本 → sync_manifest.py 出包前自动读回云端基线
守卫锁死这些机制，防止回退到"靠人肉比对/挤牙膏删行/手改本地清单"。
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
CI = ROOT / "tools" / "ci_build.py"


def _run(script: str, *args: str):
    return subprocess.run([sys.executable, str(TOOLS / script), *args],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=180)


def test_main_activity_split_and_line_budget():
    """A141：MainActivity 必须已拆分且远低于 800 行门禁（一次到位，不挤牙膏）。"""
    main = (APP / "MainActivity.kt").read_text(encoding="utf-8")
    lines = len(main.splitlines())
    assert lines <= 650, "MainActivity %d 行，拆分应一次降到 ≤650（当前 %d）" % (lines, lines)
    assert (APP / "CloudSync.kt").exists(), "云同步必须拆到 CloudSync.kt"
    assert (APP / "MainTheme.kt").exists(), "主题色/通知弹层必须拆到 MainTheme.kt"
    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    import _app_src
    full = _app_src.activity_all()
    assert "sync.loadCloudData(" in full, "AppRoot 必须通过 CloudSync 实例调同步"
    assert "sync.bump()" in full, "代次递增必须走 CloudSync.bump()"


def test_activity_all_helper_includes_split_files():
    """守卫读取口径必须含三份文件，否则代码搬个文件就假红。"""
    sys.path.insert(0, str(ROOT / "backend" / "tests"))
    import _app_src
    src = _app_src.activity_all()
    for anchor in ("class MainActivity", "fun loadCloudData(", "internal val DarkColors"):
        assert anchor in src, "activity_all 缺 %s（拆分源码未纳入守卫口径）" % anchor


def test_preflight_cloud_sync_exists_and_detects_unsynced():
    """A142②：前置守卫必须存在，且能拦截本地未推文件（故障注入：改一个文件后必须红）。"""
    p = TOOLS / "preflight_cloud_sync.py"
    assert p.exists(), "缺出包前置守卫 preflight_cloud_sync.py"
    s = p.read_text(encoding="utf-8")
    assert "contents" in s and "b64decode" in s, "必须走 contents API 取云端字节，不能只信台账"
    assert "offline" in s, "必须保留离线台账兜底"
    import os
    if os.environ.get("GITHUB_ACTIONS") == "true":
        # CI 里代码来自云端 checkout，preflight 的"本地==云端"比对无意义；
        # 且故障注入依赖 git credential/本地台账（CI 无），跳过联网执行部分。
        return
    # 故障注入：临时改一个关键文件，守卫必须红（改回后恢复）。
    # A176（2026-12-10）：用 --offline 台账模式——故障注入只需证明「改了能被拦」，
    # 台账指纹比对完全满足；默认联网模式每次打 219 次 contents API，在 preflight
    # 守卫里与显式云端同步 + verify cloud_report 三重调用，累计 700+ 请求触发
    # GitHub secondary rate limit 403，导致真实发布 asset 上传静默失败。零 API 不是
    # 削弱（拦截语义不变），只是不在故障注入里重复真实发布才需要的联网核验。
    probe = TOOLS / "sync_manifest.py"
    orig = probe.read_bytes()
    try:
        probe.write_bytes(orig + b"\n# preflight fault injection\n")
        r = _run("preflight_cloud_sync.py", "--offline")
        assert r.returncode != 0, "本地改了文件但前置守卫没拦截（假绿）"
        assert "sync_manifest.py" in r.stdout, "拦截信息未点名未推文件"
    finally:
        probe.write_bytes(orig)


def test_sync_manifest_exists_and_reads_cloud():
    """A142④：清单必须从云端读回基线，不许手改本地陈旧副本。"""
    p = TOOLS / "sync_manifest.py"
    assert p.exists(), "缺 sync_manifest.py"
    s = p.read_text(encoding="utf-8")
    assert "cloud_read.read_json" in s, "必须从云端读 app_update.json"
    assert "--notes" in s, "必须支持单独覆盖 notes"
    assert "--check" in s, "必须支持出包前核对"


def test_ci_build_wires_all_preflight_guards():
    """三道前置必须真的挂进 ci_build 触发路径，否则形同虚设。"""
    s = CI.read_text(encoding="utf-8")
    for fn in ("assert_local_cloud_synced()", "sync_manifest_baseline()",
               "assert_version_bump(", "assert_cloud_config_intact()"):
        assert fn in s, "ci_build 未接入 %s" % fn
    body = s[s.index("if not a.run:"):s.index("tok = github_token()")]
    for fn in ("assert_local_cloud_synced()", "sync_manifest_baseline()",
               "assert_version_bump(", "assert_cloud_config_intact()"):
        assert fn in body, "%s 未在触发 CI 前调用" % fn
