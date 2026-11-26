"""循证建议契约守卫：产品铁律「没查证就不给建议」的代码化。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from butler.health import (  # noqa: E402
    Advice, AdviceEngine, BodyProfile, EvidenceRef, HealthLog,
    EvidenceRegistry, select_best,
)


class _FakeEvidence:
    """测试用依据仓库，只认 ids 集合内的键。"""
    def __init__(self, ids):
        self.ids = set(ids)

    def get(self, evidence_id):
        return EvidenceRef(id=evidence_id, source="test") if evidence_id in self.ids else None

    def all(self):
        return []


def test_profile_never_guesses_missing_body_data():
    """缺省身体数据必须为空——绝不臆测年龄/身高/体重。"""
    p = BodyProfile()
    assert p.age is None and p.height_cm is None and p.weight_kg is None


def test_advice_requires_evidence_id_field():
    a = Advice(id="a", title="t", body="b")
    assert a.evidence_ids == []  # 空证据的候选会被闸门拦下，不允许默认塞依据


def test_select_best_drops_unbacked_even_if_score_higher():
    """得分再高，无据 / 依据不可解析的候选也不能进前端。"""
    ev = _FakeEvidence({"e1"})
    backed = Advice(id="a", title="有据", body="b", evidence_ids=["e1"], score=1.0)
    unbacked = Advice(id="b", title="无据", body="b", evidence_ids=["missing"], score=99.0)
    empty = Advice(id="c", title="空据", body="b", score=100.0)
    assert select_best([unbacked, empty, backed], ev) is backed


def test_select_best_silent_when_nothing_backed():
    assert select_best([Advice(id="x", title="t", body="b", score=999)], _FakeEvidence(set())) is None


def test_contracts_expose_extension_points():
    for protocol, method in ((AdviceEngine, "evaluate"), (EvidenceRegistry, "get")):
        assert hasattr(protocol, method)
    log = HealthLog(id="l1", kind="workout", logged_at="2026-11-26T08:00:00+08:00")
    assert log.items == [] and log.photo_ref == ""  # 拍照/勾选均可落地
