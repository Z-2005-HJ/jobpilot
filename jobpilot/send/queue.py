"""投递队列：四态 + 整批启停 + 单条移除。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from jobpilot.db.base import session_scope
from jobpilot.db.models import Job, QueueItem
from jobpilot.domain.events import record
from jobpilot.domain.types import JobView

QUEUE_STATES = ("pending", "sending", "sent", "failed")


def _ensure_items(session: Session, batch_id: str | None) -> list[QueueItem]:
    existing_query = session.query(QueueItem)
    if batch_id:
        existing_query = existing_query.filter(QueueItem.batch_id == batch_id)
    items: list[QueueItem] = list(existing_query.all())
    seen = {item.job_id for item in items}
    query = session.query(Job).filter(Job.deleted_at.is_(None), Job.status.in_(["ready", "approved"]))
    if batch_id:
        query = query.filter(Job.batch_id == batch_id)
    for job in query.all():
        if job.id in seen:
            continue
        item = QueueItem(job_id=job.id, batch_id=job.batch_id, state="pending")
        session.add(item)
        session.flush()
        items.append(item)
    return items


def build_queue(batch_id: str | None = None) -> list[QueueItem]:
    with session_scope() as session:
        return _ensure_items(session, batch_id)


def queue_view(batch_id: str | None = None) -> list[dict[str, object]]:
    items = build_queue(batch_id)
    with session_scope() as session:
        out: list[dict[str, object]] = []
        for item in items:
            row = session.get(QueueItem, item.id)
            job = session.get(Job, item.job_id)
            if row is None or job is None:
                continue
            out.append(
                {
                    "id": row.id,
                    "job_id": row.job_id,
                    "state": row.state,
                    "reason": row.reason,
                    "title": job.title,
                    "company": job.company,
                    "score": job.score,
                }
            )
        return out


def set_state(item_id: str, state: str, reason: str = "") -> None:
    if state not in QUEUE_STATES:
        raise ValueError(f"invalid queue state: {state}")
    with session_scope() as session:
        item = session.get(QueueItem, item_id)
        if item is None:
            raise ValueError(f"queue item not found: {item_id}")
        item.state = state
        item.reason = reason
        record(item.job_id, "queue_state_change", {"to": state, "reason": reason})


def remove_item(item_id: str) -> None:
    with session_scope() as session:
        item = session.get(QueueItem, item_id)
        if item is None:
            return
        job_id = item.job_id
        session.delete(item)
        record(job_id, "queue_item_removed", {"item_id": item_id})


def job_view(job_id: str) -> JobView:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        return JobView(
            id=job.id,
            title=job.title,
            company=job.company,
            city=job.city,
            salary_raw=job.salary_raw,
            salary_min=job.salary_min,
            salary_max=job.salary_max,
            jd_text=job.jd_text,
            track=job.track,
        )
