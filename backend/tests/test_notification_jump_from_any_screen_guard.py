import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
# -*- coding: utf-8 -*-
"""A321：任意顶层页面点通知栏弹窗都必须直达对应报告页。

事故现场（2026-12-22 23:31）：用户刚装 v155 在财务统计页测自动记账，
23:30 档机票比价通知（flight-hit-20261222233127）弹窗点开后没有跳转。

根因：MainActivity 顶层 when 分支里 showGold / showLocalConfig / showFinance /
showUpdate / showCloudEdit / showEdit 全部排在 showResults 之前；通知跳转
LaunchedEffect 只置 showResults=true 并清空 incomingNotice，未清这些互斥页状态，
导致通知被消费但 UI 仍停在原独立页（财务/黄金/配置/编辑），用户看到"点了没跳"。

本守卫锁定：
1) 动态解析 when 分支，找出所有排在 showResults 之前的顶层页状态；
2) 通知跳转 effect 内必须把这些状态全部置 false，且都早于 showResults=true；
3) 23:30 降级标题 + task_id=flight_hit 的 target 映射不得回退；
4) 两类故障注入（漏清一个状态、清状态晚于 showResults）必须被纯函数拦住。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "app/app/src/main/java/com/example/butler/MainActivity.kt"
NOTIFIER = ROOT / "app/app/src/main/java/com/example/butler/notify/Notifier.kt"


def _jump_block(main: str) -> str:
    # A379：通知直达编排已上提 AppRootController.handleIncomingNotice，效果等价。
    return _app_src_mod.approuter_effect()


def _earlier_top_level_states(main: str) -> list[str]:
    """从顶层 when 分支动态取出所有排在 showResults 之前的独立页状态。"""
    before = _app_src_mod.approuter_when()
    results_at = before.find("c.showResults ->")
    assert results_at > 0, "顶层 when 缺 showResults 分支"
    before = before[:results_at]
    states = []
    for name, cond in (("showGold", "c.showGold ->"), ("showLocalConfig", "c.showLocalConfig ->"),
                       ("showFinance", "c.showFinance ->"), ("showUpdate", "c.showUpdate &&"),
                       ("showCloudEdit", "c.showCloudEdit ->"), ("showEdit", "c.showEdit ->")):
        if cond in before:
            states.append(name)
    return states


def _assert_jump_closes_shadowing_screens(block: str, shadowing: list[str]) -> None:
    """被测纯函数：校验通知跳转块关闭了所有遮挡页，且顺序早于 showResults=true。"""
    assert len(shadowing) >= 6, f"顶层互斥页解析异常：{shadowing}"
    assert "showResults = true" in block, "通知跳转未打开结果页"
    results_at = block.find("showResults = true")
    for name in shadowing:
        reset = f"{name} = false"
        at = block.find(reset)
        assert at >= 0, f"通知跳转未关闭互斥页 {name}：停在财务/黄金/配置/编辑页点通知会没反应"
        assert at < results_at, f"{reset} 必须早于 showResults = true，否则首帧仍被旧页遮挡"


def test_notification_jump_closes_every_shadowing_screen():
    main = _app_src_mod.activity_all()
    _assert_jump_closes_shadowing_screens(_jump_block(main), _earlier_top_level_states(main))


def test_flight_hit_abbreviated_title_still_maps_to_flight():
    """23:30 降级标题「含税 ¥970（春秋航空） 共 3 天达标」+ task_id=flight_hit。"""
    src = NOTIFIER.read_text(encoding="utf-8")
    assert 'taskId == "flight_hit" || taskId.startsWith("flight_") -> "flight"' in src, \
        "flight_hit 的 task_id 映射丢失：降级标题不含「机票」二字会 fallback 到空 target"


def test_guard_fails_when_one_shadowing_screen_not_closed():
    """故障注入：漏关 showFinance，纯函数必须变红。"""
    main = _app_src_mod.activity_all()
    block = _jump_block(main)
    broken = block.replace("showFinance = false", "", 1)
    assert broken != block, "故障注入未生效：找不到 showFinance = false"
    try:
        _assert_jump_closes_shadowing_screens(broken, _earlier_top_level_states(main))
    except AssertionError:
        return
    raise AssertionError("故障注入未被识别：守卫是假绿")


def test_guard_fails_when_reset_happens_after_show_results():
    """故障注入：清状态晚于 showResults=true，纯函数必须变红。"""
    main = _app_src_mod.activity_all()
    block = _jump_block(main)
    marker = "showResults = true"
    idx = block.find(marker)
    assert idx > 0
    broken = block.replace("showGold = false", "", 1)
    broken = broken[:broken.find(marker) + len(marker)] + "\nshowGold = false\n" + \
        broken[broken.find(marker) + len(marker):]
    try:
        _assert_jump_closes_shadowing_screens(broken, _earlier_top_level_states(main))
    except AssertionError:
        return
    raise AssertionError("故障注入未被识别：守卫是假绿")
