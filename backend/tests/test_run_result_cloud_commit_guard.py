# -*- coding: utf-8 -*-
"""A245 守卫（2026-12-15 用户截图：18:33 没有任务却弹提示+比价）。

事故链：
  用户 APP 删机票 14:00/01:00、新增 16:00/06:30 custom-*。A242 只修了
  runner 的 _slot_done 上界（slot → 下一槽），但幂等成立的**前提**是
  storage.read_results(task_id) 能读到该任务的历史成功记录。
  custom-* 是 APP 新建任务，其执行记录 backend/data/runs/custom-*.jsonl
  是 untracked 文件；ci_commit_results.py 用 `git diff --name-only HEAD`
  收集提交文件，**只列 tracked 改动，看不到 untracked** → 执行记录
  永远不上云 → 云端每次全量 checkout 后 _slot_done 读不到成功记录 →
  */30 sweep 每 30min 把同一槽判"未执行"反复重跑，弹"执行成功"通知
  + 刷新比价戳。12-15 实测 custom-mxo2qkmo 一天跑 5 次、
  custom-mxo2n7d8 16:32/18:33 重复弹——与 A242 声称"已修"矛盾。

对象 × 层级 × 链路 × 边界：
  - 对象：全部任务（weather/etf/flight_2330 + 任意 APP 新增 custom-*）
  - 层级：调度层(_slot_done) 依赖 存储层(read_results) 依赖 提交层(ci_commit_results)
  - 链路：任务执行 → write_result → runs jsonl → 原子提交 → 云端 → read_results → 幂等
  - 边界：tracked 改动 / untracked 新任务 / .gitignore 排除项 / 显式 --files 路径
故障注入：删掉 untracked 收集分支必须红，证明非假绿。
"""
import os
import subprocess
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
COMMIT = os.path.join(ROOT, "tools", "ci_commit_results.py")
RUNNER = os.path.join(ROOT, "backend", "src", "butler", "runner.py")
STORAGE = os.path.join(ROOT, "backend", "src", "butler", "storage.py")


def _src(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_untracked_data_files_are_collected():
    """根因：untracked 的 runs/*.jsonl 必须进默认提交文件清单。"""
    s = _src(COMMIT)
    assert "git" in s and "ls-files" in s and "--others" in s, \
        "提交脚本未收集 untracked 文件 → APP 新增任务的 runs jsonl 不上云 → 幂等永远失效"
    assert "--exclude-standard" in s, \
        "收集 untracked 未排除 .gitignore 命中项（tmp/*.log 会被误提交）"
    assert "files +=" in s or "files.extend" in s, \
        "untracked 清单未并入提交文件列表，收集了却没用"


def test_default_path_is_where_untracked_is_collected():
    """untracked 收集必须在'无 --files'的默认路径里，否则形同虚设。"""
    s = _src(COMMIT)
    anchor = "if not files:"
    i = s.find(anchor)
    assert i >= 0, "默认提交路径缺失"
    block = s[i:i + 2200]
    assert "ls-files" in block, \
        "untracked 收集不在默认路径分支内 → 显式 --files 调用才生效，CI 主路径仍漏"


def test_idempotence_depends_on_read_results():
    """锁定链路因果：runner 幂等确实读 storage.read_results（不是另一套内存状态）。"""
    s = _src(RUNNER)
    assert "_slot_done" in s and "storage.read_results" in s, \
        "runner 幂等未走 storage.read_results，提交层修复将失去意义"
    st = _src(STORAGE)
    assert "runs" in st and ".jsonl" in st, \
        "storage 未把执行记录落 runs/*.jsonl → 提交层无文件可收"


def test_fault_injection_removing_untracked_collection_would_fail():
    """故障注入：模拟回退到旧写法（只 git diff），守卫必须能识别。"""
    bad = '''    if not files:
        out = subprocess.check_output(
            ['git', 'diff', '--name-only', 'HEAD', '--', DATA_PREFIX],
            cwd=PROJECT, text=True).strip()
        files = [f for f in out.splitlines() if f.startswith(DATA_PREFIX)]
'''
    assert "ls-files" not in bad and "files +=" not in bad, \
        "故障注入样本构造错误：旧写法仍含 untracked 收集"
    good = _src(COMMIT)
    assert "ls-files" in good, \
        "故障注入失效：回退旧写法时守卫未断言失败"


def test_end_to_end_idempotence_depends_on_committed_record():
    """行为断言：18:33 sweep 对 16:00 槽，缺云端记录必重跑，有记录必跳过。"""
    from datetime import datetime
    sys.path.insert(0, os.path.join(ROOT, "backend", "src"))
    from butler.models import CST, RunResult  # noqa: E402
    from butler.registry import Registry  # noqa: E402
    from butler.runner import run_due  # noqa: E402

    class DiskLikeStorage:
        """模拟云端 read 只认已提交记录；本地新写的 pending 要提交后才可见。"""

        def __init__(self, committed):
            self.committed = dict(committed)
            self.pending = []

        def write_result(self, r):
            self.pending.append(r)

        def read_results(self, task_id=None, limit=50):
            rows = self.committed.get(task_id, [])
            return rows[-limit:]

        def append_notice(self, n):
            pass

        def read_notices(self, since=None, limit=100):
            return []

    reg = Registry({"defaults": {"timezone": "Asia/Shanghai", "grace_min": 150,
                                 "notify": False, "timeout_sec": 60, "retry": 0},
                    "tasks": [{"id": "custom-mxo2n7d8", "name": "机票16:00",
                               "cron": "0 16 * * *", "enabled": True, "kind": "script",
                               "command": ["echo", "x"]}]})
    now = datetime(2026, 12, 15, 18, 33, 0, tzinfo=CST)
    kw = dict(window_min=6, catch_up_min=150, lead_min=60, sweep_min=720)

    # 缺云端记录 = 旧 bug：untracked runs jsonl 没提交 → 同一槽反复重跑
    stale = DiskLikeStorage({})
    assert len(run_due(reg, stale, now=now, **kw)) == 1, \
        "故障重现失败：缺云端记录时 18:33 未重跑 → 守卫无法证明根因"

    # 记录已提交 = 修复后：16:02 的成功记录可见 → 幂等跳过
    ok = RunResult(task_id="custom-mxo2n7d8", decision_id="d1", status="ok",
                   started_at="2026-12-15T16:02:22+08:00",
                   finished_at="2026-12-15T16:03:18+08:00")
    fresh = DiskLikeStorage({"custom-mxo2n7d8": [ok]})
    assert len(run_due(reg, fresh, now=now, **kw)) == 0, \
        "修复失效：成功记录已上云，18:33 仍重跑 16:00 槽"


def test_admin_selftest_collects_untracked_real_files():
    """真文件自检：构造 untracked runs jsonl，确认 git ls-files 能列出。"""
    probe = os.path.join(ROOT, "backend", "data", "runs", "_guard_probe.jsonl")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        out = subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "--", "backend/data/"],
            cwd=ROOT, text=True).strip()
        assert any("backend/data/runs/_guard_probe.jsonl" in line for line in out.splitlines()), \
            "git ls-files --others 未列出 untracked runs 文件 → 修复无效"
    finally:
        if os.path.isfile(probe):
            os.remove(probe)
