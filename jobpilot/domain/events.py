"""事件流水：history 只追加；任何状态变化必须同时写事件（INV-06）。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from jobpilot.db.base import session_scope
from jobpilot.db.models import History
from jobpilot.domain.pii import mask_obj


def record(
    job_id: str | None,
    action: str,
    detail: dict[str, Any] | None = None,
    trace_id: str = "",
    *,
    session: Session | None = None,
) -> None:
    """写一条事件。detail 在落库前脱敏。"""
    safe_detail = mask_obj(detail or {})
    row = History(
        job_id=job_id,
        action=action,
        detail_json=json.dumps(safe_detail, ensure_ascii=False, default=str),
        trace_id=trace_id,
    )
    if session is not None:
        session.add(row)
        session.flush()
        return
    with session_scope() as own:
        own.add(row)


def list_events(job_id: str | None = None, trace_id: str | None = None) -> list[History]:
    with session_scope() as session:
        query = session.query(History)
        if job_id is not None:
            query = query.filter(History.job_id == job_id)
        if trace_id is not None:
            query = query.filter(History.trace_id == trace_id)
        return list(query.order_by(History.id.asc()).all())
