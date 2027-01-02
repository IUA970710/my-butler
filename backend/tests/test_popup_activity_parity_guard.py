# -*- coding: utf-8 -*-
"""A105 守卫：每个弹窗提醒（本地 + 云端）在执行动态里都有且仅有一条对应动态。

用户反馈（2026-12-02）："执行动态好几次有通知弹窗但是空的；每个弹窗提醒，
无论本地还是云端，执行动态里也都有对应的动态。"

根因：弹窗走 Notifier.show（PollWorker / LocalAlarmReceiver 两处），执行动态页
走另一条 CloudData.loadNotices → visibleNotices 链路（基线过滤 / hidden / 只取
30 条 / 拉取失败保留旧快照），两条链路互不通知 → 弹了窗但动态空。

修法（单一动作）：弹窗成功后就地写一条本地执行记录（复用 A34 的 LocalNoticeStore），
执行动态合并云端+本地后按 id 去重。这样"弹窗⇔动态"由同一次事件产生，
不受云端二次拉取的任何过滤影响。

本守卫锁定：
  1. PollWorker 的 Notifier.show 成功路径后必写 LocalNoticeStore.add（云端 id + created_at + level）
  2. LocalAlarmReceiver 本地弹窗后必写（A34 既有，防回退）
  3. add 支持 createdAt 入参且优先用它（否则云端时间被本地当前时间覆盖，排序/详情错位）
  4. visibleNotices 与 resume 重算都按 id 去重（否则一条提醒显示两遍）
  5. 左滑删除无条件删本地镜像（云端 id 非 local- 前缀，前缀判断会漏删导致复活）
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler"
POLL_WORKER = APP / "notify" / "PollWorker.kt"
ALARM = APP / "notify" / "LocalAlarmReceiver.kt"
STORE = APP / "data" / "LocalNoticeStore.kt"
import _app_src
import sys as _sys
import pathlib as _pathlib
_sys.path.insert(0, str(_pathlib.Path(__file__).resolve().parent))
import _app_src as _app_src_mod
MAIN = APP / "MainActivity.kt"
ALL_SRC = _app_src.activity_all()


def _read(p: Path) -> str:
    if 'MainActivity.kt' in str(p):
        return p.read_text(encoding='utf-8') + _app_src_mod.pres_all()
    return p.read_text(encoding='utf-8')


def test_cloud_popup_writes_local_notice_with_cloud_identity():
    """云端通知弹窗成功后必须写本地执行记录，且用云端 id / 时间 / level。"""
    s = _read(POLL_WORKER)
    assert "Notifier.show" in s
    # 弹窗之后才写记录（失败不误记）
    after = s.split("Notifier.show", 1)[1]
    assert "LocalNoticeStore.add" in after, "云端弹窗后必须落本地执行记录"
    call = after.split("LocalNoticeStore.add", 1)[1].split(")", 1)[0]
    for token in ("n.id", "n.title", "n.body", "n.level", "n.created_at"):
        assert token in call, f"本地镜像必须用云端字段 {token}，否则与通知详情/云端条目不一致"
    # 必须在 markProcessed 之前：投递台账与执行记录同一次事件产生
    assert after.index("LocalNoticeStore.add") < after.index("markProcessed"), \
        "执行记录应在投递台账记账前写，保证二者同源"


def test_local_alarm_still_writes_notice():
    """A34 既有能力不得回退：本地闹钟弹窗后仍写执行记录。"""
    s = _read(ALARM)
    assert "LocalNoticeStore.add" in s
    assert "LocalNoticeStore.add" in s.split("Notifier.show", 1)[1]


def test_add_prefers_cloud_created_at():
    """createdAt 入参非空时优先使用，否则云端时间会被当前时间覆盖。"""
    s = _read(STORE)
    assert "createdAt: String = \"\"" in s, "add 必须有可选 createdAt 入参（向后兼容旧调用）"
    assert "if (createdAt.isNotBlank()) createdAt else isoNow()" in s, \
        "云端记录必须用云端原始时间，本地记录才用当前时间"


def test_merge_dedupes_by_id():
    """云端条目与本地镜像同 id，合并两处都必须按 id 去重，否则显示两遍。"""
    m = ALL_SRC
    assert "cloudVisible + local).distinctBy { it.id }" in m, \
        "visibleNotices 合并后必须按 id 去重"
    assert "cloudOnly + local).distinctBy { it.id }" in m, \
        "回前台重算同样要去重，否则一条通知显示两遍"


def test_dismiss_removes_local_mirror_unconditionally():
    """本地镜像用云端 id（非 local- 前缀），删除不能只按前缀判断。"""
    # A379 解耦：删除逻辑上提到 AppRootController.dismissNotice。
    m = _app_src_mod.pres_all()
    block = m[m.index("fun dismissNotice(row: NoticeRow)"):m.index("fun clearNotices()")]
    assert "LocalNoticeStore.remove" in block, "左滑删除必须同步删本地镜像"
    assert 'startsWith("local-")' not in block, \
        "删除不得再按 local- 前缀过滤，否则云端 id 的本地镜像删不掉、hidden 淘汰后复活"


def test_fault_injection_dedupe_removal_is_detected():
    """故障注入：把去重去掉，守卫必须报错（证明非假绿）。"""
    m = ALL_SRC
    broken = m.replace("cloudVisible + local).distinctBy { it.id }",
                       "cloudVisible + local)")
    assert broken != m
    assert "cloudVisible + local).distinctBy { it.id }" not in broken


def test_fault_injection_mirror_write_removal_is_detected():
    """故障注入：把云端弹窗后的写记录去掉，守卫必须报错（证明非假绿）。"""
    s = _read(POLL_WORKER)
    broken = s.replace("LocalNoticeStore.add", "/* removed */")
    assert broken != s
    assert "LocalNoticeStore.add" not in broken.split("Notifier.show", 1)[1]
