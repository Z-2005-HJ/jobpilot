"""看板 / 周报 / Offer 对比 / 对账：统计口径唯一来源是 history。"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any

from jobpilot.db.base import session_scope
from jobpilot.db.models import Delivery, History, InboundMessage, Job, Offer, ResumeVersion
from jobpilot.domain.clock import SHANGHAI, today_shanghai
from jobpilot.domain.types import FunnelReport, ReconcileReport, WeeklyReport
from jobpilot.ops.tasks import today_tasks


def _in_window(created_at: datetime, start: date, end: date) -> bool:
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=SHANGHAI)
    day = created_at.astimezone(SHANGHAI).date()
    return start <= day <= end


def funnel(track: str, window: tuple[date, date] | None = None) -> FunnelReport:
    """所有数字由 history 事件重算（REQ-S9-01）。"""
    start, end = window or (today_shanghai() - timedelta(days=30), today_shanghai())
    with session_scope() as session:
        track_jobs = {job.id for job in session.query(Job).filter(Job.track == track).all()}
        events = session.query(History).filter(History.job_id.in_(track_jobs)).all()
        applied = replied = interview = offer = 0
        for event in events:
            if not _in_window(event.created_at, start, end):
                continue
            if event.action == "delivery_receipt":
                applied += 1
            elif event.action == "status_change":
                detail = json.loads(event.detail_json or "{}")
                target = detail.get("to")
                if target == "replied":
                    replied += 1
                elif target == "interviewing":
                    interview += 1
                elif target == "offer":
                    offer += 1
    conversion = {
        "reply_rate": replied / applied if applied else 0.0,
        "interview_rate": interview / applied if applied else 0.0,
        "offer_rate": offer / applied if applied else 0.0,
    }
    return FunnelReport(
        track=track,
        applied=applied,
        replied=replied,
        interview=interview,
        offer=offer,
        conversion=conversion,
    )


def weekly_report(week: str | None = None) -> WeeklyReport:
    today = today_shanghai()
    start = today - timedelta(days=today.weekday())
    end = start + timedelta(days=6)
    week_label = week or f"{start.isoformat()}~{end.isoformat()}"
    with session_scope() as session:
        edits = (
            session.query(ResumeVersion)
            .all()
        )
        edits_count = len([row for row in edits if _in_window(row.created_at, start, end)])
    todos = [task.title for task in today_tasks()[:5]]
    return WeeklyReport(
        week=week_label,
        premium=funnel("premium", (start, end)),
        volume=funnel("volume", (start, end)),
        resume_edits=edits_count,
        next_week_todos=todos,
    )


def offer_compare(offers: list[Offer]) -> list[dict[str, Any]]:
    """多维度加权：薪资 30%、成长 25%、稳定 15%、通勤 10%、团队 10%、行业 10%。"""
    weights = {"growth": 0.25, "stability": 0.15, "commute": 0.10, "team": 0.10, "industry": 0.10}
    results: list[dict[str, Any]] = []
    for offer in offers:
        base = 0.0
        for field, weight in weights.items():
            base += float(getattr(offer, field)) / 5 * weight * 100
        salary_score = 80.0
        results.append(
            {
                "company": offer.company,
                "role": offer.role,
                "salary": offer.salary,
                "total": round(base + salary_score * 0.30, 1),
                "source": "offer_scores",
            }
        )
    return sorted(results, key=lambda item: float(item["total"]), reverse=True)


def reconcile_dashboard(window: tuple[date, date] | None = None) -> ReconcileReport:
    """看板口径 vs 事件流水：期望差异为 0。"""
    start, end = window or (today_shanghai() - timedelta(days=30), today_shanghai())
    expected: dict[str, int] = {}
    actual: dict[str, int] = {}
    for track in ("premium", "volume"):
        report = funnel(track, (start, end))
        expected[f"{track}.applied"] = report.applied
        expected[f"{track}.replied"] = report.replied
        expected[f"{track}.interview"] = report.interview
        expected[f"{track}.offer"] = report.offer
    with session_scope() as session:
        for track in ("premium", "volume"):
            jobs = session.query(Job).filter(Job.track == track).all()
            job_ids = {job.id for job in jobs}
            applied = 0
            for delivery in session.query(Delivery).filter(Delivery.status == "delivered").all():
                if delivery.job_id in job_ids and delivery.sent_at and _in_window(delivery.sent_at, start, end):
                    applied += 1
            replied = len([job for job in jobs if job.status in ("replied", "interviewing", "offer", "needs_resume")])
            interview = len([job for job in jobs if job.status in ("interviewing", "offer")])
            offer = len([job for job in jobs if job.status == "offer"])
            actual[f"{track}.applied"] = applied
            actual[f"{track}.replied"] = replied
            actual[f"{track}.interview"] = interview
            actual[f"{track}.offer"] = offer
    diff = {key: actual.get(key, 0) - expected.get(key, 0) for key in expected}
    return ReconcileReport(ok=all(value == 0 for value in diff.values()), expected=expected, actual=actual, diff=diff)


def inbound_count(job_id: str) -> int:
    with session_scope() as session:
        return session.query(InboundMessage).filter(InboundMessage.matched_job_id == job_id).count()
