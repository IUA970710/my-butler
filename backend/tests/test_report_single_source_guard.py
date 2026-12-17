# -*- coding: utf-8 -*-
"""A46 报告单一生成源守卫。

架构欠账：报告曾存在「本地手动重算 + 云端定时重算」双环境分叉，A43 的
state.json 缺失导致云端全 40 分就是它炸出来的。根治后：
  - 云端 refresh-report.yml 是唯一报告写入源；
  - 本地只通过 tools/rebuild_report.py 触发云端 dispatch + 拉回产物，
    不再直接调 check.py / daily_update.py / build_report.py 生成报告；
  - workflow 仍保留 fetch→stamp→manifest→commit 全链路，门禁不降级。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
WF = ROOT / ".github" / "workflows" / "refresh-report.yml"


def test_rebuild_report_tool_exists_and_guards():
    """本地报告重建必须走工具，且工具自带自检禁止本地重算路径。"""
    p = TOOLS / "rebuild_report.py"
    assert p.exists(), "缺少 tools/rebuild_report.py（本地应触发云端，不直接重算）"
    src = p.read_text(encoding="utf-8")
    assert "refresh-report.yml" in src, "工具必须触发云端 refresh-report.yml"
    assert "workflow_dispatch" in src, "工具必须走 dispatch"
    assert "def check(" in src, "工具必须有 --check 自检"
    # A52（2026-11-30 Windows 实测）：write_text 会把云端报告 \n 转 \r\n，
    # 落盘 sha 与云端清单不符导致同步失败；必须按原字节写。
    assert "dest.write_bytes(text.encode(\"utf-8\"))" in src, \
        "拉回报告必须按原始字节写入，禁止 write_text 的 CRLF 转换"
    # 工具代码（非 docstring）不得调用本地生成器
    code = "\n".join(l for l in src.splitlines()
                     if not l.strip().startswith("#") and '"""' not in l)
    for bad in ("check.py " + "--dry", "daily_update.py " + "--force"):
        assert bad not in code, "工具禁止本地直接重算: %s" % bad


def test_workflow_is_single_write_source():
    """云端 workflow 必须保留完整写入链：生成 → 盖章 → manifest → commit。"""
    wf = WF.read_text(encoding="utf-8")
    assert "workflow_dispatch" in wf, "必须保留手动触发入口供本地工具调用"
    assert "task_id" in wf, "dispatch 必须带 task_id 输入"
    # A240（2026-12-15）：commit 环节由裸 git push 改为 ci_commit_results.py 原子提交，
    # 判定强度不降反升（见 test_refresh_commit_step_is_atomic_and_fails_loud）。
    for token in ("check.py --dry --force", "daily_update.py --force",
                  "stamp_update_time.py", "artifact_manifest.py write",
                  "ci_commit_results.py"):
        assert token in wf, "云端写入链缺 %s（单一源门禁降级）" % token
    # A43 退化门禁必须保留，否则 state 再丢时又会推全 40 分坏报告
    assert "FLIGHT_SCORE_DEGENERATE" in wf, "机会分全同分退化门禁不得删除"


def test_scheduled_chain_stamps_before_manifest():
    """A22（2026-11-30 用户截图）：scheduled 写链此前漏盖章，
    天气云端报告无「更新时间」，APP 退到 APK 内置旧戳。"""
    # WF 常量指向 refresh-report.yml；这里必须检查另一条写链 scheduled.yml
    wf = (ROOT / '.github' / 'workflows' / 'scheduled.yml').read_text(encoding="utf-8")
    assert "stamp_update_time.py all" in wf, 'scheduled 必须对三页报告统一盖章'
    i_stamp = wf.index("stamp_update_time.py all")
    i_manifest = wf.index("artifact_manifest.py write")
    assert i_stamp < i_manifest, '盖章必须在 manifest 重建之前（否则 sha 记的是盖章前版本）'
    stamp_step = wf[wf.index("- name: Stamp report update time"):
                    wf.index("- name: Rebuild artifact manifest")]
    # 只看 YAML 指令行（注释里提到 continue-on-error 不算）
    assert '        continue-on-error: true' not in stamp_step, \
        '盖章失败必须红灯，不许把未盖章报告静默入库'


def test_refresh_commit_step_is_atomic_and_fails_loud():
    """A240（2026-12-15 报告静默丢失事故）：refresh-report 的 commit 步骤
    原用裸 git push + continue-on-error: true，撞 watchdog 并发提交被拒
    non-fast-forward 后吞掉失败，job 仍 success → rebuild_report.py 同步回
    旧报告还误报成功。A70 明令禁止该模式。本守卫锁死原子写链四要素。"""
    wf = WF.read_text(encoding="utf-8")
    i = wf.index("- name: Commit refreshed report")
    j = wf.find("\n      - name: ", i + 5)
    step = wf[i:j if j > 0 else len(wf)]
    # 只看 YAML 指令行（注释里复盘提到旧模式不算）
    code = "\n".join(l for l in step.splitlines() if not l.strip().startswith("#"))
    assert "ci_commit_results.py" in code, "报告写链必须走原子提交工具（A70）"
    assert "continue-on-error" not in code, "push 失败必须红灯，不许吞掉"
    assert "git push" not in code, "禁止裸 git push（并发提交必撞 non-fast-forward）"
    assert "--no-notices" in code, "本 workflow 不写通知，须防旧 notices 覆盖云端（A84）"
    assert "flight/state.json" in code, "A43 机会榜快照必须随报告一起提交"


def test_no_local_direct_recalc_in_tools():
    """发布/刷新工具链里不得再出现本地直接重算报告的调用。"""
    for p in TOOLS.glob("*.py"):
        if p.name == "rebuild_report.py":
            continue
        src = p.read_text(encoding="utf-8", errors="ignore")
        code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
        for bad in ("python check.py --dry --force", "python daily_update.py --force"):
            assert bad not in code, "%s 仍有本地重算入口 %s" % (p.name, bad)
