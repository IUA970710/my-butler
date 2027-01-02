"""首启弹窗串行化 + 加载异常兜底守卫。

事故背景（2026-11-26）：
  首启同时弹通知权限框、精确闹钟设置页、PushGuide、冷启动通知详情——多个框叠加，
  用户眼花。且 loadCloudData 异常时 onDone(emptyList...) 清空 UI，复现"云端任务 0"。

闭环约束：
  1) 权限→精确闹钟串行（权限回调里再触发精确闹钟），startupFlowDone 标记链完成。
  2) Compose 弹窗（PushGuide）必须等 startupFlowDone。
  3) A324 起冷启动通知详情弹窗已取消（见 test_no_notice_detail_dialog_guard.py）；
     PushGuide 仍须等通知跳转处理完（incomingNotice == null），避免并发。
  4) 加载异常兜底保留缓存（onDone 不写死 emptyList）。
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import _app_src
SRC = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "MainActivity.kt"


def _read():
    return _app_src.activity_all()


def test_startup_flow_serialized():
    src = _read()
    assert "startupFlowDone" in src, "必须有启动引导链完成标记"
    # 精确闹钟在权限回调里触发，而不是与权限并发
    assert "registerForActivityResult" in src
    seg = src[src.index("private val requestNotif"):src.index("private val incomingNotice")]
    assert "ensureExactAlarm()" in seg, "权限回调里再触发精确闹钟（两级系统 UI 串行）"
    assert "startupFlowDone.value = true" in seg, "权限回调完成后标记引导链结束"


def test_compose_dialogs_wait_for_startup_flow():
    src = _read()
    assert "startupDialogShown" not in src, "A324：冷启动通知详情弹窗已取消，不得回潮"
    assert "startupFlowDone.value && incomingNotice.value == null" in src, \
        "PushGuide 要等引导链且通知跳转已处理"


def test_push_guide_waits_for_notice_jump():
    src = _read()
    # A379 解耦：PushGuide 条件上提到 AppRootController.maybeShowPushGuide，
    # 必须排除 incomingNotice（通知直达优先，避免并发弹窗）。
    seg = src[src.index("fun maybeShowPushGuide()"):]
    seg = seg[:seg.index("\n    }")]
    assert "incomingNotice.value == null" in seg, "通知跳转处理期间不弹 PushGuide"


def test_load_failure_keeps_cache():
    import _app_src
    src = _app_src.activity_all()
    # catch 块不允许直接 onDone(emptyList(), emptyList(), ...) 清空 UI
    catch_start = src.index('Log.w("ButlerCloud", "load failed')
    catch_body = src[catch_start:catch_start + 600]
    assert "onDone(emptyList(), emptyList()" not in catch_body, "异常不能清空 UI（云端任务 0 老问题）"
    assert "s?.tasks" in catch_body and "s?.notices" in catch_body, "异常兜底必须用缓存快照 s"
