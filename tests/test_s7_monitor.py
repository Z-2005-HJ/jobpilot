"""S7 回复监测：双校验、分类、去重、待确认迁移、跟进上限、人机互斥。"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.browser.cdp import PageSnapshot
from jobpilot.db.base import session_scope
from jobpilot.db.models import InboundMessage, Job, TransitionProposal
from jobpilot.domain.errors import GateBlockedError
from jobpilot.domain.state_machine import replay_timeline
from jobpilot.send.monitor import (
    acquire_human_lock,
    agent_can_act,
    apply_proposal,
    classify,
    draft_followup,
    monitor_once,
    release_human_lock,
)
from tests.helpers import add_fact, create_job

ROOT = Path(__file__).resolve().parent.parent


def _snapshot() -> PageSnapshot:
    return PageSnapshot(
        url="fixture://chat",
        title="消息",
        html=(ROOT / "fixtures" / "chat" / "chat.html").read_text(encoding="utf-8"),
    )


@pytest.mark.REQ_S7_01
@pytest.mark.REQ_S7_02
def test_dual_match_and_classification(db: Path) -> None:
    create_job(company="星海科技", hr_name="星海HR", status="sent")
    create_job(company="云帆网络", hr_name="云帆HR", status="sent")
    create_job(company="轻舟信息", hr_name="轻舟HR", status="sent")
    results = monitor_once(_snapshot(), "trace-monitor")
    assert len(results) == 3
    classes = {item["classification"] for item in results}
    assert classes == {"needs_resume", "system", "rejection"}
    with session_scope() as session:
        assert session.query(InboundMessage).count() == 3
    assert monitor_once(_snapshot(), "trace-monitor") == []


@pytest.mark.REQ_S7_02
def test_wrong_hr_name_is_dropped(db: Path) -> None:
    create_job(company="星海科技", hr_name="其他HR", status="sent")
    results = monitor_once(_snapshot(), "trace-unmatched")
    assert all(item["job_id"] != "" for item in results)
    assert not any(item["classification"] == "needs_resume" for item in results)


@pytest.mark.REQ_S7_04
@pytest.mark.INV_06
def test_proposal_needs_confirmation_and_is_idempotent(db: Path) -> None:
    job_id = create_job(company="星海科技", hr_name="星海HR", status="sent")
    monitor_once(_snapshot(), "trace-proposals")
    with session_scope() as session:
        proposal = session.query(TransitionProposal).filter(TransitionProposal.job_id == job_id).first()
        assert proposal is not None
        job = session.get(Job, job_id)
        assert job.status == "sent"  # 未确认前不写
        proposal_id = proposal.id
    assert apply_proposal(proposal_id, True, "trace-apply") is True
    assert apply_proposal(proposal_id, True, "trace-apply") is False
    with session_scope() as session:
        assert session.get(Job, job_id).status == "needs_resume"
    timeline = replay_timeline(job_id)
    assert any('"to": "needs_resume"' in str(item["detail"]) for item in timeline)


@pytest.mark.REQ_S7_03
def test_classifier_rules() -> None:
    assert classify("方便发一份简历吗") == "needs_resume"
    assert classify("很抱歉，您不合适") == "rejection"
    assert classify("面试邀请：周四下午") == "system"
    assert classify("你好，想了解一下你的经历") == "hr_reply"


@pytest.mark.REQ_S7_06
def test_followup_max_two(db: Path) -> None:
    job_id = create_job(status="sent")
    add_fact()
    assert draft_followup(job_id)
    assert draft_followup(job_id)
    with pytest.raises(GateBlockedError):
        draft_followup(job_id)


@pytest.mark.REQ_S7_07
def test_human_lock_excludes_agent(db: Path) -> None:
    acquire_human_lock("conv-1")
    assert not agent_can_act("conv-1")
    release_human_lock("conv-1")
    assert agent_can_act("conv-1")
