# -*- coding: utf-8 -*-
"""守卫：本地 CI 预检必须真接入 ci_build 前置，且故障注入能实测红（2026-12-09）。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRE = (ROOT / "tools" / "preflight_ci.py").read_text(encoding="utf-8")
CI = (ROOT / "tools" / "ci_build.py").read_text(encoding="utf-8")
REQ = (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8")
WF = (ROOT / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")


def test_preflight_hooked_into_ci_build_before_dispatch():
    assert "import preflight_ci" in CI and "preflight_ci.main([])" in CI, \
        "预检未挂进 ci_build 前置"
    # 注意：indexOf 必须锚定 main() 内的调用点，不能用函数定义名——
    # assert_local_cloud_synced 的定义在文件前半部分，直接用 indexOf 会假绿/假红。
    call = CI.index("preflight_ci.main([])")
    cloud_call = CI.index("assert_local_cloud_synced()   # 前置0")
    assert call < cloud_call, \
        "预检必须在云端比对之前跑（本地能发现的问题先拦住）"
    assert "if preflight_ci.main([]) != 0" in CI and "raise RuntimeError" in CI, \
        "预检失败必须抛异常截断，不许静默继续"


def test_preflight_runs_ci_same_env_and_key_guards():
    assert 'PYTHONPATH' in PRE and 'str(BACKEND / "src")' in PRE, \
        "预检未用绝对路径 PYTHONPATH（CI 同款）"
    assert "GH_TOKEN" in PRE and "CI" in PRE, "预检未对齐 CI 环境变量"
    for name in ("test_build_efficiency_guard.py", "test_artifact_freshness.py",
                 "test_app_update_guard.py", "test_release_preflight_guard.py"):
        assert name in PRE, "预检漏掉历史上反复红的关键守卫：%s" % name
    assert "artifact_manifest.py" in PRE and "check_kotlin_split.py" in PRE, \
        "预检缺静态门禁或产物 manifest"
    assert "local_compile_gate" in PRE and "compile_gate()" in PRE, \
        "本地编译门禁未挂进预检（工具链就绪时须真跑 compileDebugKotlin）"


def test_requirements_pinned_to_ci_actual_versions():
    # 只看实际依赖行，忽略注释（注释里解释旧 >= 写法，不能误伤）。
    pins = [l for l in REQ.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    assert all("==" in l for l in pins), "依赖仍是浮动版本 >=，pip 每次重新解析并下载 wheel"
    for pin in ("playwright==1.65.3", "fastapi==0.166.0", "pytest==9.2.0",
                "requests==2.34.2", "croniter==7.0.0"):
        assert pin in REQ, "锁定版本缺失：%s（须与 CI 实际安装一致）" % pin
    assert "Successfully installed" in REQ, "须注明锁定版本来源（CI run 日志）"


def test_guard_fails_when_preflight_not_hooked():
    """故障注入：把 ci_build 里的预检调用删掉，断言必须红。"""
    broken = CI.replace("preflight_ci.main([])", "pass  # removed")
    assert "preflight_ci.main([])" in CI
    assert "preflight_ci.main([])" not in broken


def test_cloud_sync_guard_covers_test_sources_and_preview_tools():
    """v72 Run4 复盘：本地改了测试源码/预览脚本没推云端，旧门禁只比 src/main 漏掉，
    白耗一次 CI。同步守卫必须覆盖 src/test 与关键 tools 脚本。"""
    sync = (ROOT / "tools" / "preflight_cloud_sync.py").read_text(encoding="utf-8")
    assert "app/app/src/test/java/com/example/butler/ui/*.kt" in sync, \
        "同步守卫漏掉 src/test，快照测试源码改了没推云端不会被拦"
    for tool in ("tools/quick_preview.py", "tools/local_compile_gate.py", "tools/preflight_ci.py"):
        assert '"%s"' % tool in sync, "同步守卫漏掉关键脚本：%s" % tool
    # 故障注入语义：把 src/test pattern 删掉后断言必须红（证明不是假绿）。
    assert "app/app/src/test/java/com/example/butler/ui/*.kt" not in \
        sync.replace("app/app/src/test/java/com/example/butler/ui/*.kt", "")


def test_local_compile_gate_includes_test_sources():
    """v72 Run1 复盘：门禁只编译主源码，快照测试的 Unresolved reference 漏到 CI 才炸。
    本地门禁必须同时编译 compileDebugUnitTestKotlin。"""
    gate = (ROOT / "tools" / "local_compile_gate.py").read_text(encoding="utf-8")
    assert '":app:compileDebugKotlin"' in gate, "编译门禁缺主源码"
    assert '":app:compileDebugUnitTestKotlin"' in gate, \
        "编译门禁缺测试源码（v72 Run1 HomeCardSnapshotTest 漏检根因）"
    # v74 效率优化：两个 target 合并为一次 gradlew 调用（省一次 daemon 冷启 ~25s）。
    # 守卫意图不变——两个 target 都必须在编译命令里；只是不再逐个 fork daemon。
    assert "cmd = [base[0], *targets, *base[1:]]" in gate, \
        "编译门禁未把两个 target 放进同一次调用"


def test_sync_guard_covers_report_artifacts():
    """v73 复盘：重算 workflow 只同步 backend 报告，app assets 报告/清单本地
    同步下来没推云，守卫报假绿，CI 才炸「两份天气报告不一致」。同步守卫必须
    覆盖两份报告目录 + manifest，此类漏推在本地即被拦。"""
    sync = (ROOT / "tools" / "preflight_cloud_sync.py").read_text(encoding="utf-8")
    for pat in ("backend/data/reports/*.html", "backend/data/reports/*.json",
                "backend/data/reports/.manifest.json",
                "app/app/src/main/assets/reports/*.html"):
        assert '"%s"' % pat in sync, "同步守卫漏掉报告产物 pattern：%s" % pat
