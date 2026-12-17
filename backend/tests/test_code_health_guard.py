"""A69 守卫：代码健康哨兵与守卫失效自测必须可用、可信。

背景（2026-11-30 用户：「防止代码持续恶化但我这边无感知」）：
  收尾复盘第 9 问要报数字，工具本身必须先被锁住——
  否则哨兵报假数字比不报更糟（实测第一版 AST 判定把 513 虚报成 898）。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"


def _run(script: str, *args: str):
    return subprocess.run([sys.executable, str(TOOLS / script), *args],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=180)


def test_code_health_reports_json_with_required_metrics():
    """哨兵必须输出可机读 JSON，关键指标齐全。"""
    p = _run("code_health.py", "--json")
    assert p.returncode == 0, p.stderr[:300]
    d = json.loads(p.stdout)
    for key in ("measured_at", "tests", "giants", "config", "delta_vs_baseline"):
        assert key in d, "哨兵 JSON 缺 %s" % key
    for key in ("test_files", "guard_files", "assertions", "static_assertions", "static_ratio"):
        assert key in d["tests"], "tests 缺 %s" % key
    assert d["tests"]["assertions"] > 0
    assert d["tests"]["static_assertions"] <= d["tests"]["assertions"]


def test_static_assertion_detection_uses_container_not_needle():
    """AST 判定必须看 membership 的容器，不能把 needle 当源码文本（曾虚报 898 vs 513）。"""
    sys.path.insert(0, str(TOOLS))
    import code_health as ch

    def make(src: str) -> ast.Compare:
        return ast.parse("assert %s" % src).body[0].test

    # 容器是源码文本 → 静态断言
    assert ch._is_static(make("'foo' in src")) is True
    assert ch._is_static(make("'foo' in src[i:j]")) is True
    # needle 是文本但容器是真实行为集合 → 行为断言，不能算静态
    assert ch._is_static(make("'src' in real_list")) is False
    assert ch._is_static(make("src in {'a': 1}")) is False
    # 非 membership 一律不算
    assert ch._is_static(make("src == expected")) is False


def test_giant_threshold_locked_at_800():
    """巨型文件阈值 800 行是收尾哨兵的口径，不能悄悄改。"""
    sys.path.insert(0, str(TOOLS))
    import code_health as ch
    assert ch.GIANT_LINES == 800
    g = ch.scan_giants()
    assert g["threshold"] == 800
    assert isinstance(g["files"], list)


def test_gradle_ci_speed_settings_locked():
    """CI 提速配置必须存在（2026-11-30 调研：收益确定、风险极低）。"""
    props = (ROOT / "app/gradle.properties").read_text(encoding="utf-8")
    for key in ("org.gradle.configuration-cache=true", "org.gradle.caching=true",
                "org.gradle.parallel=true"):
        assert key in props, "gradle.properties 缺 %s" % key
    yml = (ROOT / ".github/workflows/build-apk.yml").read_text(encoding="utf-8")
    assert "--build-cache" in yml, "CI 未启用 --build-cache"


def test_ci_build_preflight_version_and_config_locked():
    """发布前两道前置（版本号递增 + 云端配置完整）必须存在且按顺序调用。"""
    src = (ROOT / "tools/ci_build.py").read_text(encoding="utf-8")
    assert "def assert_version_bump" in src
    assert "def assert_cloud_config_intact" in src
    i_ver = src.index("        assert_version_bump(a.allow_rebuild)")
    i_cfg = src.index("        assert_cloud_config_intact()")
    assert i_ver < i_cfg, "必须先查版本号再查云端配置"
    assert i_ver < src.index("dispatch(a.repo, tok, op)"), "前置必须在触发构建之前"


def test_rebuild_report_syncs_weather_plan_not_only_html():
    """天气重算必须同步 weather_plan.json，否则本地 plan 与 headline 不一致。"""
    src = (ROOT / "tools/rebuild_report.py").read_text(encoding="utf-8")
    assert "weather_plan.json" in src, "rebuild_report 没同步 weather_plan.json"
    assert 'if "weather" in names' in src, "plan 同步未限定天气任务"


def test_guard_failure_selftest_all_scenarios_will_turn_red():
    """三个关键守卫的故障注入必须都能让它红（防"永远绿的摆设"）。"""
    p = _run("guard_failure_selftest.py")
    assert p.returncode == 0, p.stdout[-400:] + p.stderr[-200:]
    for line in p.stdout.splitlines():
        if "PASS(会红)" not in line and "FAIL(未红" not in line:
            continue
        assert "FAIL(未红" not in line, "守卫失效自测失败：%s" % line
    assert p.stdout.count("PASS(会红)") >= 3


def test_guard_failure_selftest_does_not_mutate_real_repo():
    """失效自测只在临时目录变异，真实源文件必须保持不变。"""
    import hashlib

    def sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]

    targets = [
        ROOT / "app/app/src/main/java/com/example/butler/data/CloudTaskStore.kt",
        ROOT / "docs/需求硬约束清单.md",
        ROOT / "tools/local_morning/run_local.py",
    ]
    before = [sha(p) for p in targets]
    _run("guard_failure_selftest.py")
    after = [sha(p) for p in targets]
    assert before == after, "失效自测污染了真实仓库文件"
