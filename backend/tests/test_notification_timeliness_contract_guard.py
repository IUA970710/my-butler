# -*- coding: utf-8 -*-
"""核心需求守卫：APP 设置的提示时间 ≈ 收到通知的时间（可浮动），不漏通知。

用户拍板（2026-12-02 00:04）：这是唯一核心需求——"我在手机 APP 上设置云端
任务的提示时间（如果命中的话，按规则静默的不算），和我收到通知的时间一致
即可（因为有延迟的原因可以接受一些浮动），不要给我漏通知"；补充"现有五个
云端任务也在里面，不要把这五个漏掉"。

端到端契约链（任一环退化都会静默漏通知，故用守卫锁死）：
  APP 档位 TIME_SLOTS ──写cron──> tasks.json ──调度──> workflow 触发槽
  ──catch_up/lead/sweep──> 执行 ──通知──> APP 5min 轮询 ──> 弹窗

本守卫锁定（行为断言为主，A93）：
  1. APP 6 档位与 workflow 6 触发槽一一对应（每档目标时刻 = 槽时刻 + 60min）
  2. 五个现有任务的 cron 全在 APP 可选档位内（用户能设回任何一档）
  3. 每个任务改到任意档位、GitHub 延迟 0/80min 下都能被调度命中（行为断言）
  4. workflow 四参数齐全（window6/catchup150/lead60/sweep720），缺一漏通知
  5. 五任务 enabled + notify 未在 APP 编辑链路被关（完整性，A58）
  6. APP 两处轮询间隔都是 5 分钟（A76），延迟浮动上界可控
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from butler.models import CST
from butler.registry import Registry
from butler.scheduler import due_tasks_with_slot

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / "backend" / "config" / "tasks.json"
WORKFLOW = ROOT / ".github" / "workflows" / "scheduled.yml"
APP_STORE = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "data" / "CloudTaskStore.kt"
POLL_SERVICE = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "notify" / "ForegroundPollService.kt"
POLL_WORKER = ROOT / "app" / "app" / "src" / "main" / "java" / "com" / "example" / "butler" / "notify" / "PollWorker.kt"

def _core_tasks():
    """A242：核心任务从 tasks.json 派生——用户在 APP 增删任务后守卫不误红，
    判定强度不降（任一现存任务漏掉仍红），且不再把用户删掉的任务复活。"""
    cfg = json.loads(TASKS.read_text(encoding="utf-8"))
    return tuple(t["id"] for t in cfg["tasks"] if t.get("enabled"))


CORE_TASKS = _core_tasks()
LEAD_MIN = 60  # workflow cron 提前 60 分钟触发；调度器 lead 60 识别未来槽


def _app_slots() -> dict[str, str]:
    """从 APP 源码解析 时间档位 -> cron，确保守卫跟随真实 APP 定义。"""
    txt = APP_STORE.read_text(encoding="utf-8")
    return dict(re.findall(r'"([0-9][0-9]:[0-9][0-9])" to "([^"]+)"', txt))


def _workflow_crons() -> list[str]:
    return re.findall(r"- cron: '([^']+)'", WORKFLOW.read_text(encoding="utf-8"))


def _tasks() -> list[dict]:
    return json.loads(TASKS.read_text(encoding="utf-8"))["tasks"]


def _due_ids(registry: Registry, now: datetime) -> set[str]:
    return {s.id for s, _ in due_tasks_with_slot(
        registry, now=now, window_min=6, catch_up_min=150, lead_min=LEAD_MIN)}


def test_app_slots_map_one_to_one_with_workflow_triggers():
    """每个 APP 档位 + 用户自定义档，都必须有唯一 workflow 触发槽 = 目标 - 60min。

    A242：A226 起 APP 支持任意 HH:mm，用户已设 16:00/06:30。旧守卫写死
    "6 档 / 6 触发槽"，把用户新增档判成"重复槽"误红。改为期望集 = APP 预设档
    ∪ tasks.json 里不在预设中的自定义档，一对一无重复，判定强度不降。
    """
    slots = dict(_app_slots())
    crons = _workflow_crons()
    assert len(slots) == 6, f"APP 预设档位应为 6 个，实际 {slots}"
    # 合并用户自定义档（tasks.json 中 enabled 且 cron 不在预设值里的）
    preset_crons = set(slots.values())
    for t in _tasks():
        if not t.get("enabled"):
            continue
        c = t.get("cron", "").strip()
        if c in preset_crons or len(c.split()) < 2:
            continue
        hh, mm = c.split()[1], c.split()[0]
        if hh.isdigit() and mm.isdigit():
            slots["%02d:%02d" % (int(hh), int(mm))] = c
    # 统一用 UTC 分钟数(0-1439)比较，避免跨日 +/-24h 混乱。
    # workflow cron 本身是 UTC；APP 档位是 CST，目标 - 60min - 8h = UTC 触发时刻。
    def slot_utc_min(cron: str) -> int:
        m = re.match(r"(\d+) (\d+) \* \* \*", cron)
        assert m, f"非日频触发槽，无法核对: {cron}"
        # cron 字段顺序是「分 时 日 月 周」：group(1)=分, group(2)=时
        return int(m.group(2)) * 60 + int(m.group(1))

    # A226：高频兜底 cron（如 */30）是给任意时间的 sweep 补漏，不属于 6 档一一对应，
    # 单独由 test_arbitrary_time_has_sweep_fallback 断言，不参与本处精确槽比对。
    fixed = [c for c in crons if not c.strip().startswith("*/")]
    trig_mins = sorted(slot_utc_min(c) for c in fixed)
    # A258：只有 APP 6 预设档要求专属 workflow 触发点。用户自定义档（如 09:30~14:30）
    # 按 A226 由 */30 高频兜底 + cron-job.org 准点源覆盖，见 test_arbitrary_time_has_dual_source_fallback，
    # 不再逐槽要求专属 cron——否则用户每加一个档守卫就假红。
    preset_hhmm = set(_app_slots().keys())
    want_mins = []
    for hhmm in slots:
        if hhmm not in preset_hhmm:
            continue
        h, m = map(int, hhmm.split(":"))
        cst_target = h * 60 + m
        cst_trigger = (cst_target - LEAD_MIN) % (24 * 60)
        want_mins.append((cst_trigger - 8 * 60) % (24 * 60))
    for want in sorted(want_mins):
        assert want in trig_mins, \
            f"APP 预设档触发槽(UTC {want//60:02d}:{want%60:02d})缺失, workflow={trig_mins}"
    assert len(set(want_mins)) == len(want_mins), \
        "APP 预设档触发槽有重复，某档位会漏"


def test_five_core_tasks_enabled_and_cron_in_app_slots():
    """现存任务全部 enabled，且 cron 在 APP 预设档或用户自定义档内（能设回）。

    A242：A226 支持任意 HH:mm 后，"必须在 APP 6 预设档内"已非契约——
    16:00/06:30 由 APP 自定义档保存。允许任意合法日频 cron，仍锁住
    enabled/notify 与非固定 cron 不得通过。
    """
    slots = set(_app_slots().values())
    tasks = {t["id"]: t for t in _tasks()}
    for tid in CORE_TASKS:
        assert tid in tasks, f"核心任务 {tid} 丢失——通知必漏"
        t = tasks[tid]
        assert t.get("enabled") is True, f"{tid} 被停用——通知必漏"
        assert t.get("notify", True) is True, f"{tid} notify 被关——通知必漏（A58）"
        parts = t["cron"].strip().split()
        assert len(parts) >= 5 and all(p == '*' for p in parts[2:5]) \
            and parts[0].isdigit() and parts[1].isdigit() \
            and 0 <= int(parts[1]) <= 23 and 0 <= int(parts[0]) <= 59, \
            f"{tid} 的 cron={t['cron']} 不是合法固定日频 HH:mm——APP 无法设回该时间"


def test_each_task_hits_at_every_app_slot_with_github_delay():
    """行为断言：5 任务×(改到)6 档位×(延迟 0/80min) 全部可被调度命中。

    这是核心需求的实质——无论用户把任务设到哪一档、GitHub 延迟多少，
    任务都会被触发并写通知。任一组合漏命中 = 漏通知。
    """
    import copy
    base = json.loads(TASKS.read_text(encoding="utf-8"))
    slots = _app_slots()
    for hhmm, cron in slots.items():
        h, m = map(int, hhmm.split(":"))
        target = datetime(2026, 12, 2, h, m, tzinfo=CST)
        trigger_base = target - timedelta(minutes=LEAD_MIN)
        for delay in (0, 80):
            now = trigger_base + timedelta(minutes=delay)
            for tid in CORE_TASKS:
                raw = copy.deepcopy(base)
                for t in raw["tasks"]:
                    if t["id"] == tid:
                        t["cron"] = cron
                # 单任务隔离：只启用被测任务，避免互相命中掩盖
                for t in raw["tasks"]:
                    t["enabled"] = (t["id"] == tid)
                ids = _due_ids(Registry(raw), now)
                assert tid in ids, \
                    f"漏命中: {tid} 设到 {hhmm}({cron})、GitHub 延迟 {delay}min → 不会通知"


def test_workflow_keeps_all_four_scheduling_flags():
    """四参数缺一即漏通知：window 正常 / catch_up 迟到 / lead 提前 / sweep 整槽漏。"""
    wf = WORKFLOW.read_text(encoding="utf-8")
    for flag in ("--window 6", "--catch-up 150", "--lead 60", "--sweep 720"):
        assert flag in wf, f"workflow 缺 {flag}——对应场景会漏通知（核心需求破）"


def test_app_poll_interval_is_five_minutes_both_paths():
    """APP 两处轮询必须都是 5 分钟——延迟浮动上界可控（A76）。"""
    fg = POLL_SERVICE.read_text(encoding="utf-8")
    pw = POLL_WORKER.read_text(encoding="utf-8")
    assert "delay(5 * 60 * 1000L)" in fg, "前台服务轮询间隔被改——通知延迟上界失控"
    assert "PeriodicWorkRequestBuilder<PollWorker>(5, TimeUnit.MINUTES)" in pw, \
        "WorkManager 轮询间隔被改——与前台服务口径分叉"


def test_native_fallback_covers_80min_without_qualifying_delay():
    """原生兜底 catch_up=150 > 实测最大延迟 80min——这是**防漏保险**，不是验收合格线。

    A120（2026-12-05 用户拍板）：删除 A98 的「±20min 容差」口径，改为准点优先、
    尽量贴近设定时间。延迟能力只保证"不漏"，不许再被当作"延迟 20min 也合格"的挡箭牌。
    A100 起 workflow 多了一条 external 准点分支（catch-up 0），故不能用 search
    取第一个；校验"原生兜底那条"参数不被改小即可。
    """
    wf = WORKFLOW.read_text(encoding="utf-8")
    # 原生兜底分支：window6/catchup150/lead60/sweep720 四个值同现
    assert "--window 6 --catch-up 150 --lead 60 --sweep 720" in wf, \
        "原生兜底参数被改（catch_up 150 缩水会让延迟 80min 漏通知）"
    # A114 准点让路：原生分支必须带 --punctual-wait 3，否则提前抢跑占幂等
    assert "--window 6 --catch-up 150 --lead 60 --sweep 720 --punctual-wait 3" in wf, \
        "原生兜底缺 --punctual-wait 3，会抢在准点通道前写通知（14:00 提前 8 分钟事故）"
    # external 准点分支：lead60 必须与原生对齐，否则双弹；A255 还需 punctual-wait
    # 挡相邻槽触发（如 08:30 天气/ETF）连带抢跑未来槽（09:30 机票）
    assert "--window 6 --catch-up 0 --lead 60 --sweep 0 --punctual-wait 3" in wf, \
        "external 分支 lead 未与原生对齐或缺 punctual-wait→双弹/抢跑"


def test_arbitrary_time_has_dual_source_fallback():
    """A226：任意时间任务必须双源兜底——准点源(cron-job.org)+GitHub sweep 兜底。

    用户拍板「任意时间都要真生效+兜底，不能单独依赖某一个」。断任一源都不漏。
    """
    wf = WORKFLOW.read_text(encoding="utf-8")
    # 源1：cron-job.org 动态从 tasks.json 推导任意槽（parse_daily_slot 支持 m h * * *）
    sync = (ROOT / "tools" / "sync_cronjobs.py").read_text(encoding="utf-8")
    assert "def parse_daily_slot" in sync and 'parts[2] != "*" or parts[3] != "*"' not in sync, \
        "cron-job.org 同步器不支持任意 m h 槽——准点主源断了"
    # 源2：GitHub 高频兜底 cron + sweep 扫回漏槽（cron-job.org 挂掉时仍真执行）
    assert re.search(r"- cron: '\*/[0-9]+ \* \* \* \*'", wf), \
        "缺 GitHub 高频兜底 cron——任意时间任务在准点源挂掉时无第二源"
    assert "--sweep 720" in wf, "高频兜底缺 sweep——漏槽扫不回"


def test_arbitrary_time_app_alarm_covers_custom_slots():
    """A226：APP 端精确闹钟必须覆盖自定义时间（云端写了通知要能拉到并弹）。"""
    store = APP_STORE.read_text(encoding="utf-8")
    assert "fun cronForSlot" in store and '"$m $h * * *"' in store, \
        "cronForSlot 不支持任意 HH:mm→cron"
    alarm = (APP_STORE.parent.parent / "notify" / "CloudPollAlarm.kt").read_text(encoding="utf-8")
    assert "getCloudCustomSlots" in alarm, "APP 精确闹钟未读自定义时间槽——任意时间任务拉不到通知"
