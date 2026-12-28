# -*- coding: utf-8 -*-
"""SC-20261228-TASKBOARD-REALTIME / TIME-SELFCHECK：用户长期工作方式已固化。

这两条是执行规则而非APP运行功能：守卫用户级权威记忆/全局规则确实含即时看板与>20分钟耗时自检，
并锁住第一次自检的实际优化证据，防止只口头记住或以后删掉。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()
MEM = HOME / "WorkBuddy/hengxu-shared/deepseek-handoff/raw/用户级MEMORY.md"
AGENTS = HOME / ".dsh/AGENTS.md"
LESSON = ROOT / "docs/耗时自检教训.md"


def test_user_memory_and_agents_have_realtime_board_rule():
    for p in (MEM, AGENTS):
        s = p.read_text(encoding="utf-8")
        assert "开发任务超20分钟必须耗时自检 + 任务看板实时更新（长期生效）" in s, p
        assert "开工/收尾" in s and "批量刷新" in s and "in_progress" in s and "completed" in s
        assert "todo_write" in s and "状态改变当步更新" in s
        # 故障注入：旧A358只开工/收尾刷新的做法必须被明确禁止，不能把规则删成空话。
        broken = s.replace("禁止把完成状态攒到收尾一次批量刷新", "完成状态可攒到收尾刷新")
        assert "禁止把完成状态攒到收尾一次批量刷新" in s and "禁止把完成状态攒到收尾一次批量刷新" not in broken


def test_user_memory_and_agents_have_20min_self_audit_rule():
    for p in (MEM, AGENTS):
        s = p.read_text(encoding="utf-8")
        assert "实际耗时超过20分钟" in s or "实际耗时超20分钟" in s or "实际耗时超过20分钟" in s or "耗时超过20分钟" in s or "超过20分钟必须自检" in s
        assert "量化各阶段" in s and "可避免浪费" in s and "收尾前" in s and "最终汇报" in s
        assert "A358从08:52:55实测基线到09:16:02最终交接至少23分07秒" in s
        assert "33.4s+127.0s+124.3s" in s and "约160s" in s
        assert "发布前先做云端同步/凭据快失败" in s


def test_lessons_are_not_just_a_memory_note_but_real_optimization_evidence():
    s = LESSON.read_text(encoding="utf-8")
    for frag in ("A358 / v258 通知提速首轮复盘", "至少 **23分07秒**", "33.4s", "127.0s", "124.3s", "约160s", "凭证快失败", "116ms（0.1s）", "SC-20261228-TASKBOARD-REALTIME", "SC-20261228-TIME-SELFCHECK"):
        assert frag in s, frag
    # 优化不是纸面承诺：真实守卫检查发布预检在门禁/构建之前且缺凭据快失败。
    ff = (ROOT / "backend/tests/test_release_preflight_failfast_guard.py").read_text(encoding="utf-8")
    assert "check_publish_credentials(a.dry_run)" in (ROOT / "tools/release_local.py").read_text(encoding="utf-8")
    assert "test_missing_gitee_or_github_stops_before_expensive_steps" in ff
