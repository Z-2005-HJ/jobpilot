"""Web 接入层公共组件：模板、导航上下文、数据读取辅助。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from jobpilot.config import get_settings
from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact, InterviewSession, Job, Profile, QueueItem
from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.types import ProfileView
from jobpilot.send.safety import get_lock, sent_today

TEMPLATE_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))
templates.env.policies["json.dumps_kwargs"] = {"ensure_ascii": False}

STATUS_LABELS = {
    "pending": "待处理",
    "ready": "待确认",
    "approved": "已确认",
    "sending": "发送中",
    "sent": "已投递",
    "replied": "已回复",
    "needs_resume": "待补简历",
    "interviewing": "面试中",
    "offer": "Offer",
    "rejected": "已拒",
    "filtered": "已淘汰",
    "error": "失败",
}

TRACK_LABELS = {"premium": "精投", "volume": "海投"}
STATE_LABELS = {"pending": "待发送", "sending": "发送中", "sent": "已发送", "failed": "失败"}
VERDICT_LABELS = {"hit": "命中", "partial": "部分命中", "miss": "未命中"}
DIMENSION_LABELS = {
    "hard": "硬性条件",
    "skill": "技能匹配",
    "experience": "经验相关",
    "project": "项目深度",
    "potential": "潜力",
}
LEVEL_LABELS = {"have": "已具备", "partial": "部分具备", "missing": "缺失"}
WEEKDAY_LABELS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _status_label(value: str) -> str:
    return STATUS_LABELS.get(value, value or "-")


def _track_label(value: str) -> str:
    return TRACK_LABELS.get(value, value or "-")


def _state_label(value: str) -> str:
    return STATE_LABELS.get(value, value or "-")


def _verdict_label(value: str) -> str:
    return VERDICT_LABELS.get(value, value or "-")


def _dimension_label(value: str) -> str:
    return DIMENSION_LABELS.get(value, value or "-")


def _level_label(value: str) -> str:
    return LEVEL_LABELS.get(value, value or "-")


def _datetime_label(value: datetime | None) -> str:
    if value is None:
        return "-"
    return value.strftime("%m-%d %H:%M")


templates.env.filters["status_label"] = _status_label
templates.env.filters["track_label"] = _track_label
templates.env.filters["state_label"] = _state_label
templates.env.filters["verdict_label"] = _verdict_label
templates.env.filters["dimension_label"] = _dimension_label
templates.env.filters["level_label"] = _level_label
templates.env.filters["datetime_label"] = _datetime_label


def render(request: Request, name: str, **context: Any) -> HTMLResponse:
    context.setdefault("nav", nav_context())
    return templates.TemplateResponse(request=request, name=name, context=context)


def profile_view() -> ProfileView:
    with session_scope() as session:
        row = session.get(Profile, 1)
        if row is None:
            return ProfileView()
        return ProfileView(
            name=row.name,
            phone=row.phone,
            email=row.email,
            city=row.city,
            target_role=row.target_role,
            salary_expect=row.salary_expect,
            availability=row.availability,
            education=row.education,
        )


def facts_as_dicts(*, confirmed_only: bool = False) -> list[dict[str, Any]]:
    with session_scope() as session:
        query = session.query(Fact).order_by(Fact.created_at.asc())
        if confirmed_only:
            query = query.filter(Fact.confirmed.is_(True))
        return [
            {
                "id": fact.id,
                "module": fact.module,
                "action": fact.action,
                "object": fact.object,
                "scale": fact.scale,
                "period": fact.period,
                "result": fact.result,
                "metric": fact.metric,
                "confirmed": fact.confirmed,
                "extraction": fact.extraction,
                "source_ref": fact.source_ref_json,
            }
            for fact in query.all()
        ]


def nav_context() -> dict[str, Any]:
    now = now_shanghai()
    cfg = get_settings()
    with session_scope() as session:
        jobs = session.query(Job).filter(Job.deleted_at.is_(None)).all()
        facts = session.query(Fact).all()
        queue = session.query(QueueItem).all()
        interviews = session.query(InterviewSession).filter(InterviewSession.status == "active").all()
        profile = session.get(Profile, 1)
        premium_pending = len([job for job in jobs if job.track == "premium" and job.status in ("pending", "ready")])
        volume_pending = len([job for job in jobs if job.track == "volume" and job.status in ("ready", "approved")])
        queue_pending = len([item for item in queue if item.state in ("pending", "sending")])
        interview_count = len(interviews)
        fact_total = len(facts)
        fact_confirmed = len([fact for fact in facts if fact.confirmed])
        profile_ready = bool(profile and profile.name)
        profile_name = profile.name if profile is not None else ""
    locked_until, lock_reason = get_lock()
    return {
        "today": now.strftime("%Y-%m-%d"),
        "weekday": WEEKDAY_LABELS[now.weekday()],
        "fact_total": fact_total,
        "fact_confirmed": fact_confirmed,
        "premium_pending": premium_pending,
        "volume_pending": volume_pending,
        "queue_pending": queue_pending,
        "interview_active": interview_count,
        "profile_ready": profile_ready,
        "profile_name": profile_name,
        "sent_today": sent_today(now),
        "daily_cap": cfg.send.daily_cap,
        "locked_until": locked_until,
        "lock_reason": lock_reason,
        "provider": cfg.llm.provider,
    }


def job_rows(
    *,
    track: str = "",
    status: str = "",
    limit: int | None = None,
) -> list[dict[str, Any]]:
    with session_scope() as session:
        query = session.query(Job).filter(Job.deleted_at.is_(None))
        if track:
            query = query.filter(Job.track == track)
        if status:
            query = query.filter(Job.status == status)
        query = query.order_by(Job.created_at.desc())
        if limit:
            query = query.limit(limit)
        return [
            {
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "city": job.city,
                "salary": job.salary_raw,
                "track": job.track,
                "status": job.status,
                "score": job.score,
                "source": job.source,
                "batch_id": job.batch_id,
                "created_at": job.created_at,
            }
            for job in query.all()
        ]
