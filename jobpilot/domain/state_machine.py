"""投递状态机：唯一实现，禁止旁路。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from jobpilot.db.base import session_scope
from jobpilot.db.models import Job
from jobpilot.domain.events import record

DELIVERY_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"ready", "filtered"},
    "ready": {"approved", "filtered", "pending"},
    "approved": {"sending", "ready", "error"},
    "sending": {"sent", "error"},
    "sent": {"replied", "needs_resume", "rejected", "interviewing"},
    "replied": {"interviewing", "needs_resume", "rejected"},
    "needs_resume": {"replied", "rejected", "sent"},
    "interviewing": {"offer", "rejected"},
    "error": {"sending", "ready"},
    "filtered": set(),
    "rejected": set(),
    "offer": set(),
}

TERMINAL_STATES = {"filtered", "rejected", "offer"}


def can_transition(current: str, target: str) -> bool:
    return target in DELIVERY_TRANSITIONS.get(current, set())


def apply_transition(
    job_id: str,
    target: str,
    trace_id: str = "",
    reason: str = "",
    *,
    session: Session | None = None,
) -> bool:
    """幂等迁移：相同状态直接返回 False，不重复写事件。"""

    def _apply(own: Session) -> bool:
        job = own.get(Job, job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        current = job.status
        if current == target:
            return False
        if not can_transition(current, target):
            raise ValueError(f"invalid transition: {current} -> {target}")
        job.status = target
        own.flush()
        record(
            job_id,
            "status_change",
            {"from": current, "to": target, "reason": reason},
            trace_id,
            session=own,
        )
        return True

    if session is not None:
        return _apply(session)
    with session_scope() as own:
        return _apply(own)


def replay_timeline(job_id: str) -> list[dict[str, object]]:
    """从 history 回放完整状态时间线（REQ-S7-05）。"""
    from jobpilot.domain.events import list_events

    timeline: list[dict[str, object]] = []
    for event in list_events(job_id=job_id):
        if event.action == "status_change":
            timeline.append(
                {
                    "event_id": event.id,
                    "trace_id": event.trace_id,
                    "detail": event.detail_json,
                    "created_at": event.created_at.isoformat(),
                }
            )
    return timeline
