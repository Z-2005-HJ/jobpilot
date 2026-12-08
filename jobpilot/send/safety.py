"""风控落库与平台锁：命中即停，当日不再自动启动（INV-11）。"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from typing import Any

from jobpilot.db.base import session_scope
from jobpilot.db.models import Delivery, RiskEvent, SafetyState
from jobpilot.domain.clock import SHANGHAI, today_shanghai
from jobpilot.domain.events import record


def record_risk(event_type: str, detail: dict[str, Any] | None = None, trace_id: str = "") -> str:
    with session_scope() as session:
        event = RiskEvent(event_type=event_type, detail_json=json.dumps(detail or {}, ensure_ascii=False))
        session.add(event)
        session.flush()
        event_id = event.id
    record(None, "risk_event", {"event_type": event_type, "event_id": event_id}, trace_id)
    return event_id


def lock_until_next_day(reason: str, now: datetime | None = None) -> datetime:
    """锁到 Asia/Shanghai 次日 00:00，确保当日不再自动启动。"""
    now = now or datetime.now(tz=SHANGHAI)
    next_day = today_shanghai(now) + timedelta(days=1)
    locked_until = datetime.combine(next_day, time(0, 0), tzinfo=SHANGHAI)
    with session_scope() as session:
        state = session.get(SafetyState, 1) or SafetyState(id=1)
        state.reason = reason
        state.locked_until = locked_until
        session.add(state)
    record(None, "platform_locked", {"reason": reason, "locked_until": locked_until.isoformat()})
    return locked_until


def get_lock() -> tuple[datetime | None, str]:
    with session_scope() as session:
        state = session.get(SafetyState, 1)
        if state is None:
            return None, ""
        locked_until = state.locked_until
        if locked_until is not None and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=SHANGHAI)
        return locked_until, state.reason


def unlock_platform(operator: str = "user") -> None:
    with session_scope() as session:
        state = session.get(SafetyState, 1) or SafetyState(id=1)
        state.reason = ""
        state.locked_until = None
        session.add(state)
    record(None, "platform_unlocked", {"operator": operator})


def sent_today(now: datetime | None = None) -> int:
    """额度以数据库为准；进程重启不丢（INV-07）。"""
    day = today_shanghai(now).isoformat()
    with session_scope() as session:
        rows = (
            session.query(Delivery)
            .filter(Delivery.status.in_(["delivered", "sent"]), Delivery.sent_at.isnot(None))
            .all()
        )
        return len([row for row in rows if row.sent_at and today_shanghai(row.sent_at).isoformat() == day])
