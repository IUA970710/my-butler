"""健康数据与循证建议的扩展契约（预留层，未接入运行时）。

产品铁律（代码化）：
  1. 任何建议必须绑定至少一条可解析的权威依据（文献 / 实验 / 机构指南）；
  2. 依据可不前端展示，但开发阶段必须可追溯；前端只输出得分最高的那一条；
  3. 身体档案缺省为空，绝不臆测用户数据。

本模块只提供数据契约与闸门函数，不产生副作用。后续新增「饮食/训练记录、
身体数据监测、补剂提醒」时，按 TaskSpec 接入 executor 即可，无需改动本层。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from .model_base import DictModel
from .timeutil import iso, now_cst


@dataclass
class EvidenceRef(DictModel):
    """一条权威依据。无此对象即无建议。"""
    id: str                       # 稳定键，如 "ACSM-2022-resistance"
    source: str                   # 文献 / 机构 / 实验名称
    url: str = ""
    published: str = ""           # 发表年份或日期
    strength: str = "moderate"    # high | moderate | low | insufficient
    summary: str = ""             # 依据要点（可仅开发期可见）


@dataclass
class BodyProfile(DictModel):
    """量身定制所需的身体数据档案。缺省留空，不猜、不填默认值。"""
    age: int | None = None
    sex: str = ""
    height_cm: float | None = None
    weight_kg: float | None = None
    goal: str = ""                # fat_loss | endurance | strength | ...
    conditions: list[str] = field(default_factory=list)   # 禁忌 / 慢病
    updated_at: str = ""


@dataclass
class HealthLog(DictModel):
    """一次饮食 / 训练 / 身体指标记录（拍照或勾选后的落地形态）。"""
    id: str
    kind: str                     # meal | workout | body_metric
    logged_at: str
    category: str = ""            # strength | cardio | protein | supplement | ...
    items: list[str] = field(default_factory=list)
    photo_ref: str = ""           # 本地 / 云端图片引用
    amount: float | None = None
    unit: str = ""
    note: str = ""


@dataclass
class Advice(DictModel):
    """前端唯一输出物；evidence_ids 供开发期追溯，不展示也可。"""
    id: str
    title: str
    body: str
    level: str = "info"           # info | warn | error
    evidence_ids: list[str] = field(default_factory=list)
    score: float = 0.0            # 多候选排序分，取最高者
    created_at: str = field(default_factory=lambda: iso(now_cst()))


class EvidenceRegistry(Protocol):
    """依据仓库接口：后续可落本地 JSON 或云端库。"""
    def get(self, evidence_id: str) -> EvidenceRef | None: ...
    def all(self) -> list[EvidenceRef]: ...


class AdviceEngine(Protocol):
    """建议引擎接口：输入身体档案 + 行为记录 + 环境上下文，输出候选。

    实现约束：每条 Advice 的 evidence_ids 必须非空且能在 EvidenceRegistry 中
    解析；无证据候选须在实现内丢弃，不允许流向前端。
    """
    def evaluate(self, profile: BodyProfile, logs: list[HealthLog],
                 context: dict[str, Any]) -> list[Advice]: ...


def select_best(candidates: list[Advice], evidence: EvidenceRegistry) -> Advice | None:
    """循证闸门：丢弃无依据或依据不可解析的候选，只返回得分最高的一条。

    这是「没查证就不给建议」的最后一道闸；即使上层引擎实现有疏漏，
    前端也拿不到无据建议。无有效候选时返回 None（静默，不硬凑建议）。
    """
    valid = [
        a for a in candidates
        if a.evidence_ids and all(evidence.get(eid) is not None for eid in a.evidence_ids)
    ]
    return max(valid, key=lambda a: a.score) if valid else None
