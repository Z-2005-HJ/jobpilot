"""回复监测：双校验匹配、分类、去重、待确认状态迁移、跟进起草、人机互斥。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy.orm import Session

from jobpilot.collect.extract import ChatItem, extract_chat_items
from jobpilot.db.base import session_scope
from jobpilot.db.models import FollowUp, HumanLock, InboundMessage, Job, TransitionProposal
from jobpilot.domain.events import record
from jobpilot.domain.state_machine import apply_transition as apply_status_transition
from jobpilot.domain.types import InboundClass, MatchResult

REJECTION_WORDS = ("不合适", "未通过", "抱歉", "遗憾", "不考虑", "已招满")
RESUME_WORDS = ("发一份简历", "简历附件", "补充简历", "发简历")
SYSTEM_WORDS = ("面试邀请", "面试通知", "平台公告", "系统消息", "自动回复", "邀你面试")


def classify(text: str) -> InboundClass:
    if any(word in text for word in REJECTION_WORDS):
        return InboundClass.REJECTION
    if any(word in text for word in RESUME_WORDS):
        return InboundClass.NEEDS_RESUME
    if any(word in text for word in SYSTEM_WORDS):
        return InboundClass.SYSTEM
    return InboundClass.HR_REPLY


def match_job(session: Session, msg: ChatItem) -> MatchResult:
    """同时满足 HR 姓名与公司名；任一不匹配即丢弃，不按最新会话猜测。"""
    candidates = session.query(Job).filter(Job.company == msg.company, Job.deleted_at.is_(None)).all()
    matched = [job for job in candidates if job.hr_name.strip() and job.hr_name.strip() == msg.hr_name.strip()]
    if len(matched) == 1:
        return MatchResult(matched=True, job_id=matched[0].id, reason="hr_and_company")
    if len(matched) > 1:
        return MatchResult(matched=False, reason="ambiguous_multiple_jobs")
    return MatchResult(matched=False, reason="hr_or_company_mismatch")


def message_fingerprint(msg: ChatItem) -> str:
    raw = f"{msg.conversation_id}|{msg.company}|{msg.hr_name}|{msg.text}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _propose(session: Session, job_id: str, message_id: str, classification: InboundClass, text: str) -> TransitionProposal | None:
    mapping = {
        InboundClass.HR_REPLY: "replied",
        InboundClass.REJECTION: "rejected",
        InboundClass.NEEDS_RESUME: "needs_resume",
        InboundClass.SYSTEM: "interviewing",
    }
    target = mapping[classification]
    job = session.get(Job, job_id)
    if job is None or job.status == target:
        return None
    proposal = TransitionProposal(
        job_id=job_id,
        message_id=message_id,
        from_status=job.status,
        to_status=target,
        reason=f"classification={classification.value}; text={text[:80]}",
    )
    session.add(proposal)
    session.flush()
    return proposal


def monitor_once(snapshot: Any, trace_id: str = "") -> list[dict[str, Any]]:
    """轮询一次会话列表；重复消息 0 写入。"""
    results: list[dict[str, Any]] = []
    items = extract_chat_items(snapshot.html)
    with session_scope() as session:
        for item in items:
            if item.direction != "in":
                continue
            fingerprint = message_fingerprint(item)
            exists = session.query(InboundMessage).filter(InboundMessage.fingerprint == fingerprint).first()
            if exists is not None:
                continue
            match = match_job(session, item)
            if not match.matched:
                record(
                    None,
                    "message_unmatched",
                    {"reason": match.reason, "company": item.company},
                    trace_id,
                    session=session,
                )
                continue
            classification = classify(item.text)
            message = InboundMessage(
                conversation_id=item.conversation_id,
                company=item.company,
                hr_name=item.hr_name,
                text=item.text,
                classification=classification.value,
                matched_job_id=match.job_id,
                fingerprint=fingerprint,
            )
            session.add(message)
            session.flush()
            proposal = _propose(session, match.job_id or "", message.id, classification, item.text)
            results.append(
                {
                    "message_id": message.id,
                    "job_id": match.job_id,
                    "classification": classification.value,
                    "proposal_id": proposal.id if proposal else None,
                }
            )
    return results


def apply_proposal(proposal_id: str, approved: bool, trace_id: str = "") -> bool:
    """用户确认后写入状态并追加事件；默认不自动写（REQ-S7-04）。"""
    with session_scope() as session:
        proposal = session.get(TransitionProposal, proposal_id)
        if proposal is None:
            raise ValueError(f"proposal not found: {proposal_id}")
        if proposal.status != "proposed":
            return False
        proposal.status = "applied" if approved else "rejected"
        session.flush()
        record(
            proposal.job_id,
            "transition_proposal_decided",
            {"proposal_id": proposal_id, "approved": approved},
            trace_id,
            session=session,
        )
        if not approved:
            return False
    if approved:
        apply_status_transition(proposal.job_id, proposal.to_status, trace_id, proposal.reason)
    return approved


def draft_followup(job_id: str, gateway: Any = None, trace_id: str = "") -> str:
    """只起草不发送；同一岗位最多 2 次（计数落库）。"""
    from jobpilot.domain.errors import GateBlockedError
    from jobpilot.llm.tasks import draft_followup as _draft
    from jobpilot.send.queue import job_view

    with session_scope() as session:
        count = session.query(FollowUp).filter(FollowUp.job_id == job_id).count()
        if count >= 2:
            raise GateBlockedError("followup_limit", "同一岗位最多 2 次跟进")
    text = _draft(job_view(job_id), [], gateway=gateway, trace_id=trace_id)
    with session_scope() as session:
        session.add(FollowUp(job_id=job_id, text=text, sent=False))
    return text


def acquire_human_lock(conversation_id: str, owner: str = "human") -> None:
    with session_scope() as session:
        lock = session.get(HumanLock, conversation_id) or HumanLock(conversation_id=conversation_id)
        lock.owner = owner
        lock.state = "human_controlled"
        session.add(lock)
    record(None, "human_lock_acquired", {"conversation_id": conversation_id, "owner": owner})


def release_human_lock(conversation_id: str) -> None:
    with session_scope() as session:
        lock = session.get(HumanLock, conversation_id)
        if lock is not None:
            lock.state = "agent_active"
            lock.owner = "agent"
    record(None, "human_lock_released", {"conversation_id": conversation_id})


def agent_can_act(conversation_id: str) -> bool:
    with session_scope() as session:
        lock = session.get(HumanLock, conversation_id)
        return lock is None or lock.state == "agent_active"


def replay_messages(job_id: str) -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = (
            session.query(InboundMessage)
            .filter(InboundMessage.matched_job_id == job_id)
            .order_by(InboundMessage.created_at.asc())
            .all()
        )
        return [
            {
                "id": row.id,
                "classification": row.classification,
                "text": row.text,
                "created_at": row.created_at.isoformat(),
                "detail": json.loads("{}"),
            }
            for row in rows
        ]
