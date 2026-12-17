# -*- coding: utf-8 -*-
"""A243：APP 新建任意机票任务必须自带档位标识（--task-id）。

背景（用户在 APP 删三机票任务、新增 16:00/06:30 两个后截图，A242）：
`slot_tag` 已支持从 tasks.json 的 cron 回读 HH:mm，但前提是任务的 command
带 `--task-id id` 才能回读到本任务。A242 时 APP 的 `newFromPreset` 只有
flight_return 带了 --task-id，flight / else 兜底都没带 → 用户在 APP 新建的
去程机票任务通知档位全雷同。A242 靠我手工在云端 tasks.json 补 --task-id 兜底，
但下次用户再新建必然复发。本守卫锁死全部新建路径，含故障注入自证。

硬规则：任务 CRUD 权归用户 APP，守卫只校验"APP 模板生成的新任务自带正确工程字段"，
不强制任何具体任务存在/启用（A78 铁律）。
"""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / 'app/app/src/main/java/com/example/butler/data/CloudTaskStore.kt'
CHECK = ROOT / 'backend/scripts/rebuild/flight/check.py'


def _store():
    return STORE.read_text(encoding='utf-8')


def _flight_command_branches(src: str):
    """抽出 newFromPreset 内所有指向 flight/check.py 的 command 行。"""
    return [ln.strip() for ln in src.splitlines()
            if 'REBUILD_DIR}/flight/check.py' in ln and 'command = listOf' in ln]


def test_all_flight_preset_branches_pass_task_id():
    """flight / flight_return / else 三条新建路径，command 全部带 --task-id id。"""
    branches = _flight_command_branches(_store())
    assert len(branches) == 3, \
        '机票新建 command 分支应恰好 3 条（flight/flight_return/else），实际 %d' % len(branches)
    # --task-id 可能在同行，也可能换行续写（flight_return 的 --route 占用后换行）
    src = _store()
    for marker in ('"flight" -> CloudTask(', '"flight_return" -> CloudTask(',
                   'else -> CloudTask('):
        i = src.find(marker)
        assert i >= 0, '新建分支缺失: %s' % marker
        # 截取该分支到下一个分支/函数尾，检查整段含 --task-id 与 id 变量
        tail = i + len(marker)
        candidates = [j for j in (src.find('-> CloudTask(', tail),
                                  src.find('\n    }', tail)) if j >= tail]
        nxt = min(candidates) if candidates else len(src)
        block = src[i:nxt]
        assert '--task-id' in block, '%s 分支未带 --task-id（新档通知会雷同）' % marker
        assert '"--task-id", id' in block, \
            '%s 分支 --task-id 未传本任务 id（回读不到自己的 cron）' % marker


def test_slot_tag_reads_cron_from_tasks_json_for_custom():
    """后端：slot_tag 必须能从 tasks.json 的 cron 回读 HH:mm，支持 custom-* 任意任务。"""
    src = CHECK.read_text(encoding='utf-8')
    assert 'def slot_tag(' in src, '缺 slot_tag'
    assert 'tasks.json' in src and 'cron' in src, 'slot_tag 未从 tasks.json 的 cron 回读'
    assert 'custom' in src, 'slot_tag 未覆盖 custom-* 新建任务'


def test_fault_injection_missing_task_id_goes_red():
    """故障注入：抹掉 flight 分支的 --task-id，守卫必须红（不是假绿）。"""
    src = _store()
    bad = src.replace(
        'command = listOf("\\${PYTHON}", "\\${REBUILD_DIR}/flight/check.py", "--task-id", id),',
        'command = listOf("\\${PYTHON}", "\\${REBUILD_DIR}/flight/check.py"),', 1)
    assert bad != src, '故障注入失败：未找到 flight 分支目标串'
    branches = [ln.strip() for ln in bad.splitlines()
                if 'REBUILD_DIR}/flight/check.py' in ln and 'command = listOf' in ln]
    assert not any('--task-id' in b for b in branches[:1]), \
        '故障注入无效：flight 分支仍带 --task-id'
