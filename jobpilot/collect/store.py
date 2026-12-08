"""岗位入库与去重：公司 + 岗位 + 地点 / URL 指纹。"""

from __future__ import annotations

from sqlalchemy import or_
from sqlalchemy.orm import Session

from jobpilot.collect.extract import JobCard, url_fingerprint
from jobpilot.db.base import session_scope
from jobpilot.db.models import Job
from jobpilot.domain.events import record
from jobpilot.domain.salary import decode_salary, parse_salary_range


def find_existing(session: Session, card: JobCard) -> Job | None:
    query = session.query(Job).filter(
        Job.company == card.company,
        Job.title == card.title,
        Job.city == card.city,
        Job.deleted_at.is_(None),
    )
    existing = query.first()
    if existing is not None:
        return existing
    if card.url:
        return session.query(Job).filter(Job.url == card.url, Job.deleted_at.is_(None)).first()
    return None


def upsert_job(card: JobCard, *, source: str = "boss_collect", batch_id: str | None = None) -> tuple[str, bool]:
    decoded = decode_salary(card.salary_raw)
    salary_min, salary_max = parse_salary_range(decoded.text if decoded.ok else "")
    with session_scope() as session:
        existing = find_existing(session, card)
        if existing is not None:
            return existing.id, False
        job = Job(
            title=card.title,
            company=card.company,
            city=card.city,
            salary_raw=card.salary_raw,
            salary_min=salary_min,
            salary_max=salary_max,
            url=card.url,
            hr_name=card.hr_name,
            hr_title=card.hr_title,
            hr_active=card.hr_active,
            source=source,
            batch_id=batch_id,
            track="volume" if source == "boss_collect" else "premium",
            status="pending",
            jd_text="",
        )
        session.add(job)
        session.flush()
        record(
            job.id,
            "job_collected",
            {"fingerprint": url_fingerprint(card.url, card.company, card.title, card.city)},
            f"collect:{batch_id}",
            session=session,
        )
        return job.id, True


def list_jobs(status: str | None = None, track: str | None = None, limit: int = 100) -> list[Job]:
    with session_scope() as session:
        query = session.query(Job).filter(Job.deleted_at.is_(None))
        if status:
            query = query.filter(Job.status == status)
        if track:
            query = query.filter(Job.track == track)
        return list(query.order_by(Job.created_at.desc()).limit(limit).all())


def update_job_jd(job_id: str, jd_text: str, title: str = "", company: str = "", city: str = "") -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            from jobpilot.domain.errors import FactNotFoundError

            raise FactNotFoundError(f"job not found: {job_id}")
        job.jd_text = jd_text
        if title:
            job.title = title
        if company:
            job.company = company
        if city:
            job.city = city


def find_by_company_and_title(company: str, title: str = "") -> list[Job]:
    with session_scope() as session:
        query = session.query(Job).filter(Job.company == company, Job.deleted_at.is_(None))
        if title:
            query = query.filter(Job.title.contains(title))
        return list(query.all())


def find_by_statuses(statuses: list[str]) -> list[Job]:
    with session_scope() as session:
        return list(session.query(Job).filter(Job.status.in_(statuses), Job.deleted_at.is_(None)).all())


def find_job(job_id: str) -> Job | None:
    with session_scope() as session:
        return session.query(Job).filter(or_(Job.id == job_id)).first()
