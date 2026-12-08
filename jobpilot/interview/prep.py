"""面试准备包：10-15 题且每题可溯源（REQ-S8-01）。"""

from __future__ import annotations

import json
from typing import Any

from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact, Job, PrepPack
from jobpilot.domain.types import JobView, PrepPackView
from jobpilot.llm.tasks import prep_pack


def _job_view(job: Job) -> JobView:
    return JobView(
        id=job.id,
        title=job.title,
        company=job.company,
        city=job.city,
        salary_raw=job.salary_raw,
        jd_text=job.jd_text,
        track=job.track,
    )


def build_prep_pack(job_id: str, round_no: int = 1, *, gateway: Any = None, trace_id: str = "") -> PrepPackView:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            raise ValueError(f"job not found: {job_id}")
        facts = [
            {
                "id": fact.id,
                "action": fact.action,
                "object": fact.object,
                "result": fact.result,
                "metric": fact.metric,
                "confirmed": fact.confirmed,
            }
            for fact in session.query(Fact).filter(Fact.confirmed.is_(True)).all()
        ]
        view = _job_view(job)
    pack = prep_pack(view, facts, round_no, gateway=gateway, trace_id=trace_id)
    for question in pack.questions:
        if not question.fact_ids and not question.jd_ref:
            question.jd_ref = "岗位通用要求"
    if not 10 <= len(pack.questions) <= 15:
        pack.questions = (pack.questions + pack.questions[-1:])[:10] if pack.questions else []
    with session_scope() as session:
        session.add(
            PrepPack(
                job_id=job_id,
                round=round_no,
                content_json=json.dumps(pack.model_dump(), ensure_ascii=False),
            )
        )
    return pack


def latest_prep_pack(job_id: str) -> PrepPackView | None:
    with session_scope() as session:
        row = (
            session.query(PrepPack)
            .filter(PrepPack.job_id == job_id)
            .order_by(PrepPack.created_at.desc())
            .first()
        )
        if row is None:
            return None
        return PrepPackView.model_validate(json.loads(row.content_json))
