# -*- coding: utf-8 -*-
"""A154 守卫：本地一键预览必须与 CI 解耦（用户核心诉求=迭代效率）。

用户 2026-12-09 19:59 明确指出："每次预览都触发 CI 要 5 分钟，和真机验证差不多，
预览没意义。核心需求是提升效率。" 因此看预览=本地 Roborazzi 秒级渲染，
CI 门禁=出包时一次性保险，两者物理解耦。本守卫防回退。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
QP = (ROOT / "tools" / "quick_preview.py").read_text(encoding="utf-8")


def test_quick_preview_does_not_touch_ci_or_push():
    """预览脚本不得触发 CI / 推送 / 出包——否则又退回 5 分钟一轮。"""
    for banned in ("ci_build", "git_atomic_push", "dispatch", "workflow_dispatch",
                   "publish_gitee", "assembleDebug"):
        assert banned not in QP, "预览脚本混入耗时动作：%s（预览必须纯本地）" % banned


def test_quick_preview_keeps_daemon_and_record_mode():
    """必须保留 daemon（热启动）+ record 模式（直接出图，不做 verify 比对）。"""
    # 只看命令行构造段，别扫文档注释（注释里写了"不加 --no-daemon"会被误伤）。
    cmd_src = QP.split("cmd = [str(gradlew)", 1)[-1].split("return subprocess.run", 1)[0]
    assert "--no-daemon" not in cmd_src, "预览脚本命令行不该关 daemon（关了每次冷启动慢 10s+）"
    assert "testDebugUnitTest" in QP and "HomeCardSnapshotTest" in QP and "FinanceCursorSnapshotTest" in QP, \
        "预览只应跑截图测试类，不跑全量守卫"
    assert "roborazzi.test.record=true" in QP, "预览须用 record 模式出新图"
    assert "roborazzi.test.verify=true" not in QP, "预览不该做 verify（那是 CI 门禁的事）"


def test_quick_preview_syncs_to_delivery_dir():
    """出图后自动同步到工作区交付目录，用户能直接看到。"""
    assert "DELIVER" in QP and "shutil.copy2" in QP, \
        "预览图未自动同步到交付目录，用户还得手动找图"
