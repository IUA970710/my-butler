# -*- coding: utf-8 -*-
"""A246 同类审计守卫（2026-12-15，用户「同步看一下还有没有同类型的问题」）。

A245 修了 ci_commit_results 默认路径的 untracked 收集，但同一根因
「提交收集范围漏文件 → 云端决策读旧值」还有三条未修路径：

  1. 显式 --files 路径（refresh-report / build-apk）绕过 STATE_FILES 自动纳入
     → state_return.json（返程去重/突破分水位）不上云；
  2. refresh-report.yml 用 `git diff --name-only HEAD` 收集报告，untracked 的
     新增报告 / 首次生成的 manifest 永远漏提交；
  3. scheduled.yml 的 git push 降级路径只 `git add backend/data/`，漏 flight state。

对象 × 层级 × 链路 × 边界：
  - 对象：默认路径 / 显式 --files / 降级 git push；runs / reports / state / notices
  - 层级：写入 → 收集 → 原子提交 → 云端读回 → 幂等与评分判定
  - 边界：untracked / .gitignore / 显式清单 / --no-notices / 故障注入
故障注入：清空 STATE_FILES 后显式路径必须不再含 state，证明守卫非假绿。
"""
import os
import sys
import subprocess

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ci_commit_results as cc  # noqa: E402

REFRESH_WF = os.path.join(ROOT, ".github", "workflows", "refresh-report.yml")
SCHED_WF = os.path.join(ROOT, ".github", "workflows", "scheduled.yml")


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _step(code, name):
    i = code.index(name)
    j = code.find("\n      - name: ", i + 5)
    block = code[i:j if j > 0 else len(code)]
    return "\n".join(l for l in block.splitlines() if not l.strip().startswith("#"))


def test_state_registry_covers_both_directions():
    """去程与返程水位都必须登记，只登记去程 = A241 同类漏层。"""
    assert cc.STATE_FILES, "STATE_FILES 不能为空"
    joined = " ".join(cc.STATE_FILES)
    assert "flight/state.json" in joined, "去程 state 未登记"
    assert "flight/state_return.json" in joined, \
        "返程 state_return 未登记 → 返程去重/突破分读旧水位"


def test_explicit_files_path_collects_all_states():
    """行为断言：显式 --files（refresh-report / build-apk）也必须带 state。"""
    files = cc.collect_files(["backend/data/app_update.json"], with_notices=False)
    for st in cc.STATE_FILES:
        assert st in files, "显式 --files 路径漏 %s → 云端评分读旧 state" % st
    assert cc.NOTICES_REL not in files, \
        "--no-notices 场景不得纳入旧通知（A84 不能被 A246 破坏）"


def test_build_apk_opts_out_of_state_to_avoid_stale_overwrite():
    """A248：build-apk 只回填 manifest，不能用 checkout 的旧 state 覆盖并发新水位。"""
    files = cc.collect_files(["backend/data/app_update.json"],
                             with_notices=False, with_state=False)
    assert not any(st in files for st in cc.STATE_FILES), \
        "--no-state 场景仍纳入 state → 会把 checkout 旧水位写回云端"
    assert cc.NOTICES_REL not in files, "--no-notices 语义被破坏"
    wf = _read(os.path.join(ROOT, ".github", "workflows", "build-apk.yml"))
    step = _step(wf, "- name: Sync version manifest")
    assert "--no-state" in step, \
        "build-apk 未 opt-out state → A246 无条件纳入会引入并发覆盖回归"


def test_default_path_collects_untracked_and_states():
    """默认路径：untracked runs + state 必须同时进清单。"""
    probe_rel = "backend/data/runs/_a246_probe.jsonl"
    probe = os.path.join(ROOT, probe_rel.replace("/", os.sep))
    try:
        os.makedirs(os.path.dirname(probe), exist_ok=True)
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        files = cc.collect_files()
        assert probe_rel in files, "默认路径未收 untracked runs（A245 回归）"
        for st in cc.STATE_FILES:
            assert st in files, "默认路径漏 %s" % st
    finally:
        if os.path.isfile(probe):
            os.remove(probe)


def test_gitignore_items_are_excluded():
    """tmp/ 被 .gitignore 排除，不得因 A245 修复误提交缓存垃圾。"""
    rel = "backend/data/tmp/_a246_probe.tmp"
    path = os.path.join(ROOT, rel.replace("/", os.sep))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("junk")
        files = cc.collect_files()
        assert rel not in files, "git ls-files 未带 --exclude-standard → 缓存垃圾上云"
    finally:
        if os.path.isfile(path):
            os.remove(path)


def test_refresh_report_collects_untracked_reports_and_states():
    """refresh-report 显式路径必须并收集 untracked 报告 + 双向 state。"""
    code = _step(_read(REFRESH_WF), "- name: Commit refreshed report")
    assert "git" in code and "ls-files" in code and "--others" in code, \
        "refresh-report 仍用 git diff 单收集 → 新增报告文件不上云（A245 同类）"
    assert "--exclude-standard" in code, "untracked 收集未排除 .gitignore 项"
    for st in cc.STATE_FILES:
        assert st in code, "refresh-report 显式清单漏 %s" % st
    assert "ci_commit_results.py" in code, "必须走原子提交（A70）"


def test_scheduled_fallback_collects_states():
    """降级 git push 路径不能只 add backend/data/，漏掉 flight state。"""
    code = _step(_read(SCHED_WF), "- name: Commit results")
    assert "git add backend/data/" in code, "降级路径缺失（现有守卫已锁，勿删）"
    for st in cc.STATE_FILES:
        assert st in code, "降级路径漏 %s → 原子工具异常时水位静默漏云" % st


def test_untracked_report_probe_is_visible_to_git():
    """真文件自检：git ls-files 确实能列出 untracked 报告，YAML 收集写法有效。"""
    rel = "backend/data/reports/_a246_probe.html"
    path = os.path.join(ROOT, rel.replace("/", os.sep))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("<html></html>")
        out = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard",
             "--", "backend/data/reports/"],
            cwd=ROOT, text=True).strip()
        assert rel in out.splitlines(), "untracked 报告收集写法无效"
    finally:
        if os.path.isfile(path):
            os.remove(path)


def test_every_workflow_caller_declares_state_intent():
    """A248：四个调用方逐一声明 state 职责；新增调用方不登记即红。"""
    import glob
    callers = set()
    for path in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
        if "ci_commit_results.py" in _read(path):
            callers.add(os.path.basename(path))
    known = {"build-apk.yml", "refresh-report.yml", "scheduled.yml", "watchdog.yml"}
    assert callers == known, \
        "调用方集合变化 %s → 新调用方必须声明 state 意图并补进本守卫" % (callers ^ known)

    build = _step(_read(os.path.join(ROOT, ".github", "workflows", "build-apk.yml")),
                  "- name: Sync version manifest")
    assert "--no-state" in build, "build-apk 不写 state 却未 opt-out（并发旧水位覆盖）"

    watchdog = _step(_read(os.path.join(ROOT, ".github", "workflows", "watchdog.yml")),
                     "- name: Alert on cron-job.org failure")
    assert "--no-state" in watchdog, "watchdog 只写 notices 却未 opt-out（同 build-apk 风险）"

    refresh = _step(_read(REFRESH_WF), "- name: Commit refreshed report")
    assert "--no-state" not in refresh, "refresh-report 重算 flight 后必须写 state"
    for st in cc.STATE_FILES:
        assert st in refresh, "refresh-report 显式清单漏 %s" % st

    sched = _step(_read(SCHED_WF), "- name: Commit results")
    assert "--no-state" not in sched, "scheduled 任务会写 state，不能 opt-out（A43/A111 回归）"


def test_fault_injection_empty_state_registry_is_detected():
    """故障注入：清空 STATE_FILES 后守卫的核心断言必须随之失败。"""
    original = cc.STATE_FILES
    try:
        cc.STATE_FILES = []
        files = cc.collect_files(["backend/data/reports/weather.html"], with_notices=False)
        assert not any("state" in f for f in files), \
            "故障注入样本仍含 state → 注入失败"
        assert not all(st in files for st in original), \
            "故障注入后守卫断言仍成立 → 守卫是假绿，未真正绑定 STATE_FILES"
    finally:
        cc.STATE_FILES = original
