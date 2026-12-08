"""今日任务聚合：每项可点回源实体（REQ-S9-02）。"""

from __future__ import annotations

from datetime import datetime

from jobpilot.db.base import session_scope
from jobpilot.db.models import (
    InterviewSession,
    Job,
    ResumeVersion,
    TrainingTask,
    TransitionProposal,
)
from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.types import TaskItem


def today_tasks(now: datetime | None = None) -> list[TaskItem]:
    now = now or now_shanghai()
    tasks: list[TaskItem] = []
    with session_scope() as session:
        for job in session.query(Job).filter(Job.status.in_(["ready", "approved"]), Job.deleted_at.is_(None)).all():
            tasks.append(
                TaskItem(
                    kind="send",
                    title=f"确认投递：{job.company} · {job.title}",
                    source_type="job",
                    source_id=job.id,
                    priority=1,
                )
            )
        for job in session.query(Job).filter(Job.status == "pending", Job.deleted_at.is_(None)).all():
            has_version = (
                session.query(ResumeVersion).filter(ResumeVersion.job_id == job.id).first() is not None
            )
            if not has_version:
                tasks.append(
                    TaskItem(
                        kind="tailor",
                        title=f"改简历：{job.company} · {job.title}",
                        source_type="job",
                        source_id=job.id,
                        priority=2,
                    )
                )
        for proposal in session.query(TransitionProposal).filter(TransitionProposal.status == "proposed").all():
            tasks.append(
                TaskItem(
                    kind="confirm_reply",
                    title=f"确认状态迁移：{proposal.from_status} → {proposal.to_status}",
                    source_type="proposal",
                    source_id=proposal.id,
                    priority=1,
                )
            )
        for interview in session.query(InterviewSession).filter(InterviewSession.status == "active").all():
            tasks.append(
                TaskItem(
                    kind="interview_prep",
                    title=f"准备第 {interview.round} 轮面试",
                    source_type="interview",
                    source_id=interview.id,
                    priority=1,
                )
            )
        for task in session.query(TrainingTask).filter(TrainingTask.done.is_(False)).all():
            tasks.append(
                TaskItem(
                    kind="training",
                    title=task.title,
                    source_type="training",
                    source_id=task.id,
                    priority=3,
                )
            )
    return sorted(tasks, key=lambda item: (item.priority, item.kind))
