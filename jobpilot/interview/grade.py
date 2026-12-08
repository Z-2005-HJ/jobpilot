"""面试评分：五维 + 逐题点评 + 弱项清单；分数程序汇总。"""

from __future__ import annotations

import json

from jobpilot.db.base import session_scope
from jobpilot.db.models import InterviewReport, InterviewSession, InterviewTurn
from jobpilot.domain.types import InterviewReportView
from jobpilot.interview.mock import rule_report


def grade_session(session_id: str) -> InterviewReportView:
    with session_scope() as session:
        rows = (
            session.query(InterviewTurn)
            .filter(InterviewTurn.session_id == session_id)
            .order_by(InterviewTurn.idx.asc())
            .all()
        )
        turns = [
            {"question": row.question, "answer": row.answer, "star_missing": json.loads(row.analysis_json or "{}").get("star_missing", [])}
            for row in rows
        ]
        report = rule_report(turns, session_id)
        session.add(
            InterviewReport(
                session_id=session_id,
                report_json=json.dumps(report.model_dump(), ensure_ascii=False),
            )
        )
        interview = session.get(InterviewSession, session_id)
        if interview is not None:
            interview.status = "graded"
    return report


def latest_report(session_id: str) -> InterviewReportView | None:
    with session_scope() as session:
        row = (
            session.query(InterviewReport)
            .filter(InterviewReport.session_id == session_id)
            .order_by(InterviewReport.created_at.desc())
            .first()
        )
        if row is None:
            return None
        return InterviewReportView.model_validate(json.loads(row.report_json))
