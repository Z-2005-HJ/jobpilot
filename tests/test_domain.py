"""纯领域：评分封顶、闸门顺序、状态机、槽位、薪资、记忆、质量、意图。"""

from __future__ import annotations

from datetime import datetime

import pytest

from jobpilot.config import SendSettings
from jobpilot.domain.clock import SHANGHAI
from jobpilot.domain.gates import GATE_SEQUENCE, gate
from jobpilot.domain.intent import route_intent
from jobpilot.domain.memory import MemoryEntry, MemoryStore
from jobpilot.domain.quality import check_quality, compress_suggestions
from jobpilot.domain.salary import decode_salary
from jobpilot.domain.scoring import build_trace, compute_caps, explain, total_score
from jobpilot.domain.slots import SlotSession
from jobpilot.domain.state_machine import DELIVERY_TRANSITIONS, can_transition
from jobpilot.domain.types import DimensionScore, Evidence, ScoreDraft, ScoreTrace
from tests.helpers import make_spec

NOW = datetime(2026, 12, 3, 10, 0, tzinfo=SHANGHAI)  # 周四


def _draft(hard_verdict: str = "hit", all_miss: bool = False, orphan: bool = False) -> ScoreDraft:
    dims = []
    for name in ("hard", "skill", "experience", "project", "potential"):
        verdict = "miss" if all_miss else ("miss" if name == "hard" else "hit")
        if name == "hard":
            verdict = hard_verdict
        evidence = [
            Evidence(
                jd_text="" if orphan and name == "hard" else "要求：Python",
                fact_id="f1",
                verdict=verdict,
                reason="test",
            )
        ]
        dims.append(DimensionScore(name=name, score=18, evidence=evidence))
    return ScoreDraft(dimensions=dims, model_reported_total=100)


@pytest.mark.REQ_S3_02
@pytest.mark.INV_03
def test_program_sums_ignores_model_total() -> None:
    trace = build_trace("job-1", _draft())
    assert trace.total == 90
    assert trace.orphan_penalty == 0
    trace.dimensions[0].score = 99  # 超上限被裁剪
    assert total_score(trace) <= 100


@pytest.mark.REQ_S3_03
def test_hard_requirement_miss_applies_cap() -> None:
    trace = build_trace("job-1", _draft(hard_verdict="miss"))
    assert trace.total == 59
    assert any(cap.code == "HARD_REQUIREMENT_MISS" for cap in trace.caps)


@pytest.mark.REQ_S3_03
def test_all_miss_cap_and_orphan_penalty() -> None:
    trace = build_trace("job-1", _draft(all_miss=True))
    assert trace.total <= 49
    orphan = build_trace("job-1", _draft(hard_verdict="miss", orphan=True))
    assert orphan.orphan_penalty == 1
    assert orphan.needs_recheck is True
    assert orphan.total <= 50


@pytest.mark.REQ_S3_05
def test_explain_has_three_parts() -> None:
    trace = build_trace("job-1", _draft(hard_verdict="partial"))
    explanations = explain(trace)
    assert explanations
    assert all(item.jd_text or item.how_to_fill for item in explanations)


@pytest.mark.REQ_S6_01
@pytest.mark.INV_05
def test_gate_order_is_fixed() -> None:
    calls: list[str] = []

    def hook(name: str):
        def run() -> None:
            calls.append(name)
            return None

        return run

    decision = gate(
        NOW,
        SendSettings(rest_days=[], daily_cap=10, window_start="09:00", window_end="21:00"),
        0,
        hooks={name: hook(name) for name in GATE_SEQUENCE},
    )
    assert decision.allowed
    assert calls == list(GATE_SEQUENCE)


@pytest.mark.REQ_S6_01
def test_gate_stops_at_first_block() -> None:
    decision = gate(
        NOW,
        SendSettings(rest_days=[], daily_cap=10, window_start="09:00", window_end="21:00"),
        0,
        locked_until=datetime(2026, 12, 4, 0, 0, tzinfo=SHANGHAI),
    )
    assert not decision.allowed
    assert decision.gate == "risk_lock"
    assert decision.checked == ["risk_lock"]

    quota = gate(
        NOW,
        SendSettings(rest_days=[], daily_cap=2, window_start="09:00", window_end="21:00"),
        2,
    )
    assert quota.gate == "daily_quota"
    assert quota.checked == list(GATE_SEQUENCE)

    rest = gate(
        datetime(2026, 11, 30, 10, 0, tzinfo=SHANGHAI),  # 周一
        SendSettings(rest_days=[0], daily_cap=10, window_start="09:00", window_end="21:00"),
        0,
    )
    assert rest.gate == "rest_day"


@pytest.mark.INV_06
def test_state_machine_transitions() -> None:
    assert can_transition("approved", "sending")
    assert not can_transition("pending", "sent")
    assert not can_transition("filtered", "ready")
    assert DELIVERY_TRANSITIONS["sent"] >= {"replied", "needs_resume", "rejected"}


@pytest.mark.REQ_S1_04
@pytest.mark.REQ_S1_05
def test_slot_machine_skip_and_revise() -> None:
    session = SlotSession()
    question = session.next_question()
    assert question is not None and question.slot == "action"
    session.answer("action", "重构")
    session.answer("object", "支付系统")
    session.revise("action", "优化")
    assert session.values["action"] == "优化"
    assert session.values["object"] == "支付系统"
    for _ in range(3):
        session.answer("scale", "没有")
    assert "scale" in session.pending_fill
    assert not session.complete


@pytest.mark.REQ_S5_02
def test_salary_decode_three_layers() -> None:
    assert decode_salary("20-35K").ok
    static = decode_salary(chr(0xE033) + chr(0xE031) + "-" + chr(0xE034) + chr(0xE036) + chr(0xE03B))
    assert static.ok and static.text == "20-35K"
    dynamic = decode_salary(chr(0xE100) + "-" + chr(0xE101) + "K", {chr(0xE100): "1", chr(0xE101): "8"})
    assert dynamic.ok and dynamic.source == "dynamic"
    failed = decode_salary(chr(0xE100) + "-" + chr(0xE101) + "K")
    assert failed.ok is False and failed.unknown


def test_memory_conflict_resolution() -> None:
    store = MemoryStore()
    store.add(MemoryEntry(kind="preference", key="city", value="上海", confidence=0.5))
    store.add(MemoryEntry(kind="preference", key="city", value="杭州", confidence=0.6))
    store.add(MemoryEntry(kind="blacklist", key="company", value="外包公司", explicit=True))
    resolved, conflicts = store.resolve("preference")
    assert resolved["city"] == "杭州"
    assert conflicts and conflicts[0].key == "city"
    assert store.blacklist() == {"外包公司"}


def test_quality_checks_and_compression() -> None:
    spec = make_spec()
    spec.sections[0].bullets[0].text = "负责一些相关工作，参与各类项目"
    issues = check_quality(spec)
    codes = {issue.code for issue in issues}
    assert {"no_metric", "weak_verb", "filler"} <= codes
    assert compress_suggestions(spec)


def test_intent_router() -> None:
    assert route_intent("把这家改成精投").action == "set_premium"
    assert route_intent("帮我投递这批").requires_approval
    unknown = route_intent("今天天气怎么样")
    assert unknown.action == "clarify" and unknown.clarify_question


def test_trace_score_serialization() -> None:
    trace: ScoreTrace = build_trace("job-1", _draft())
    assert trace.model_dump()["total"] == 90
    assert compute_caps(_draft())[1] == 0

def test_pii_mask_preserves_entity_ids() -> None:
    from jobpilot.domain.pii import PIIVault
    from jobpilot.llm.pii import mask_messages
    from jobpilot.llm.prompts import Msg

    fact_id = "8ee15112565646bd8dad6c5ed2c9df55"
    masked = mask_messages([Msg(role="user", content=f'{{"id": "{fact_id}", "phone": "13800001111"}}')], PIIVault())
    assert fact_id in masked[0].content
    assert "13800001111" not in masked[0].content
    assert "[PHONE_1]" in masked[0].content
