"""A96 守卫：check_kotlin_split.py 第5项（跨文件可见性）必须真实有效，且已接入 CI 门禁。

背景：A94 拆分 Screens.kt 时文档声称 5 项检查、实现仅 4 项，且从未接入任何门禁——
静态工具写文档不等于它真能拦错。本守卫用故障注入验证第5项"会红"、正常代码"不误报"，
并锁定 CI 在 Playwright 下载前调用该工具。行为断言为主（A93）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "check_kotlin_split.py"
WORKFLOW = ROOT / ".github" / "workflows" / "build-apk.yml"

sys.path.insert(0, str(ROOT / "tools"))
import check_kotlin_split as ck  # noqa: E402


@pytest.fixture
def split_pair(tmp_path):
    """两个拆分文件：A 定义符号，B 引用。"""
    a, b = tmp_path / "A.kt", tmp_path / "B.kt"
    return a, b


def test_private_cross_file_reference_turns_red(split_pair):
    """故障注入：顶层 private 被其他文件引用 → 必报错（否则门禁是摆设）。"""
    a, b = split_pair
    a.write_text("package x\nprivate fun helper() {}\n", encoding="utf-8")
    b.write_text("package x\nfun caller() { helper() }\n", encoding="utf-8")
    errs = ck.check_visibility([a, b])
    assert errs, "跨文件 private 引用未被抓到——第5项是摆设"
    assert any("helper" in e and "private" in e for e in errs), errs


def test_internal_and_public_do_not_false_positive(split_pair):
    """internal/public 顶层符号跨文件引用合法，不许误报。"""
    a, b = split_pair
    a.write_text(
        "package x\ninternal fun helper() {}\npublic fun shared() {}\n",
        encoding="utf-8",
    )
    b.write_text("package x\nfun caller() { helper(); shared() }\n", encoding="utf-8")
    assert ck.check_visibility([a, b]) == [], "合法可见性被误报"


def test_same_name_private_in_both_files_not_false_positive(split_pair):
    """两文件各自定义同名 private 符号，属各自私有，不算跨文件引用。"""
    a, b = split_pair
    a.write_text("package x\nprivate val TAG = 1\n", encoding="utf-8")
    b.write_text("package x\nprivate val TAG = 2\nfun f() = TAG\n", encoding="utf-8")
    assert ck.check_visibility([a, b]) == [], "各自私有同名被误报"


def test_script_end_to_end_exit_code_on_broken_split(split_pair):
    """端到端：坏样本跑脚本必须非 0 退出（CI 才能据此终止构建）。"""
    a, b = split_pair
    a.write_text("package x\nprivate fun helper() {}\n", encoding="utf-8")
    b.write_text("package x\nfun caller() { helper() }\n", encoding="utf-8")
    p = subprocess.run(
        [sys.executable, str(TOOL), str(a), str(b)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert p.returncode == 1, f"坏样本未让脚本失败: stdout={p.stdout} stderr={p.stderr}"
    assert "KOTLIN SPLIT CHECK FAIL" in p.stdout, p.stdout


def test_real_screens_files_pass_all_five_checks():
    """真实拆分产物必须通过全部 5 项——防止新改动引入悬空注解/跨文件 private。"""
    files = sorted((ROOT / "app/app/src/main/java/com/example/butler/ui").glob("Screens*.kt"))
    assert len(files) >= 2, "拆分文件缺失"
    p = subprocess.run(
        [sys.executable, str(TOOL), *map(str, files)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=60,
    )
    assert p.returncode == 0, f"真实文件未通过静态检查: {p.stdout} {p.stderr}"
    assert "KOTLIN SPLIT CHECK OK" in p.stdout


def test_ci_gate_runs_before_playwright_download():
    """CI 必须在下载 Playwright（150MB）之前跑静态检查，失败即早停。"""
    import yaml

    d = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = d["jobs"]["build"]["steps"]
    names = [s.get("name", "") for s in steps]
    i_gate = next((i for i, n in enumerate(names) if "Kotlin split static check" in n), None)
    i_pw = next((i for i, n in enumerate(names) if "Cache Playwright" in n), None)
    i_pre = next((i for i, n in enumerate(names) if "Preflight guards" in n), None)
    i_install = next((i for i, n in enumerate(names) if "Install Playwright browsers" in n), None)
    assert i_gate is not None, "CI 未接入 Kotlin split 静态门禁"
    assert i_pw is not None, "CI 缺 Playwright 缓存步骤"
    assert i_gate < i_pw, "静态门禁必须在 Playwright 下载之前，否则失败时白耗下载"
    # A105：全量守卫含真实浏览器渲染用例，必须在浏览器装好之后跑（提前跑会
    # "Executable doesn't exist" 红灯）；早停只由前面的 Kotlin 静态检查负责。
    assert i_pre is not None and i_install is not None and i_install < i_pre, \
        "全量守卫必须在 Install Playwright browsers 之后，否则浏览器用例必失败"
    pre_run = steps[i_pre].get("run", "")
    assert "akshare" in pre_run and "pyyaml" in pre_run, \
        "全量守卫需装 akshare/fetch_all.py + pyyaml/workflow 解析，否则全新 CI 环境 ModuleNotFoundError"
    assert sum(1 for n in names if "Cache Playwright" in n) == 1, \
        "Playwright 缓存步骤只能有一个，重复会触发守卫顺序断言混乱"
    gate_run = steps[i_gate].get("run", "")
    assert "check_kotlin_split.py" in gate_run and "Screens*.kt" in gate_run, gate_run
