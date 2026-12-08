"""面试闭环：准备包、模拟追问、五维评分、复盘与训练任务。"""

from __future__ import annotations

import json

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from jobpilot.db.base import session_scope
from jobpilot.db.models import (
    InterviewReport,
    InterviewSession,
    InterviewTurn,
    Job,
    PrepPack,
    QuestionBankItem,
    RetroReport,
    TrainingTask,
)
from jobpilot.domain.types import InterviewReportView, PrepPackView
from jobpilot.interview.grade import grade_session
from jobpilot.interview.mock import analyze_answer, next_question
from jobpilot.interview.prep import build_prep_pack
from jobpilot.interview.questions import add_question
from jobpilot.interview.retro import retro, toggle_task
from jobpilot.web.common import render

router = APIRouter()

INITIAL_QUESTION = "请先做一个自我介绍，重点讲一个你最想让我们了解的项目。"


def _job_label(job_id: str) -> str:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return f"{job.company} · {job.title}" if job else job_id


def _latest_prep(job_id: str, round_no: int) -> PrepPackView | None:
    with session_scope() as session:
        row = (
            session.query(PrepPack)
            .filter(PrepPack.job_id == job_id, PrepPack.round == round_no)
            .order_by(PrepPack.created_at.desc())
            .first()
        )
        if row is None:
            return None
        raw = row.content_json
    try:
        return PrepPackView.model_validate(json.loads(raw))
    except ValueError:
        return None


def _latest_report(session_id: str) -> InterviewReportView | None:
    with session_scope() as session:
        row = (
            session.query(InterviewReport)
            .filter(InterviewReport.session_id == session_id)
            .order_by(InterviewReport.created_at.desc())
            .first()
        )
        if row is None:
            return None
        raw = row.report_json
    return InterviewReportView.model_validate(json.loads(raw))


def _latest_retro(session_id: str) -> dict[str, object] | None:
    with session_scope() as session:
        row = (
            session.query(RetroReport)
            .filter(RetroReport.session_id == session_id)
            .order_by(RetroReport.created_at.desc())
            .first()
        )
        if row is None:
            return None
        payload: dict[str, object] = json.loads(row.report_json)
        return payload


@router.get("/interview", response_class=HTMLResponse)
def interview_page(request: Request, graded: int = 0, retroed: int = 0) -> HTMLResponse:
    with session_scope() as session:
        sessions = [
            {
                "id": row.id,
                "job_id": row.job_id,
                "job": _job_label(row.job_id),
                "round": row.round,
                "status": row.status,
                "difficulty": row.difficulty,
                "style": row.interviewer_style,
                "created_at": row.created_at,
                "turns": session.query(InterviewTurn).filter(InterviewTurn.session_id == row.id).count(),
            }
            for row in session.query(InterviewSession).order_by(InterviewSession.created_at.desc()).all()
        ]
        jobs = [
            {"id": row.id, "label": f"{row.company} · {row.title}", "status": row.status}
            for row in session.query(Job).filter(Job.deleted_at.is_(None)).all()
        ]
        questions = [
            {
                "id": row.id,
                "company": row.company,
                "role": row.role,
                "round": row.round,
                "question": row.question,
                "tags": json.loads(row.tags_json or "[]"),
            }
            for row in session.query(QuestionBankItem).order_by(QuestionBankItem.created_at.desc()).all()
        ]
        training = [
            {
                "id": row.id,
                "title": row.title,
                "detail": row.detail,
                "due_date": row.due_date,
                "done": row.done,
            }
            for row in session.query(TrainingTask).order_by(TrainingTask.created_at.desc()).all()
        ]
    return render(
        request,
        "interview.html",
        active="interview",
        sessions=sessions,
        jobs=jobs,
        questions=questions,
        training=training,
        graded=graded,
        retroed=retroed,
    )


@router.post("/interview/new")
def create_session(
    job_id: str = Form(""),
    round_no: int = Form(1),
    difficulty: str = Form("senior"),
    interviewer_style: str = Form("warm"),
) -> RedirectResponse:
    if not job_id:
        return RedirectResponse("/interview?error=job", status_code=303)
    with session_scope() as session:
        row = InterviewSession(
            job_id=job_id,
            round=max(1, round_no),
            difficulty=difficulty,
            interviewer_style=interviewer_style,
            status="active",
        )
        session.add(row)
        session.flush()
        session_id = row.id
    return RedirectResponse(f"/interview/{session_id}", status_code=303)


@router.get("/interview/{session_id}", response_class=HTMLResponse)
def interview_detail(request: Request, session_id: str, prepped: int = 0) -> HTMLResponse:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None:
            return HTMLResponse("session not found", status_code=404)
        job = session.get(Job, row.job_id)
        turns = [
            {
                "id": turn.id,
                "idx": turn.idx,
                "question": turn.question,
                "answer": turn.answer,
                "analysis": json.loads(turn.analysis_json or "{}"),
            }
            for turn in session.query(InterviewTurn)
            .filter(InterviewTurn.session_id == session_id)
            .order_by(InterviewTurn.idx.asc())
            .all()
        ]
        training = [
            {"id": task.id, "title": task.title, "detail": task.detail, "due_date": task.due_date, "done": task.done}
            for task in session.query(TrainingTask).order_by(TrainingTask.created_at.desc()).all()
        ]
    pending = turns[-1] if turns and not turns[-1]["answer"] else None
    return render(
        request,
        "interview_detail.html",
        active="interview",
        session=row,
        job=job,
        turns=turns,
        pending=pending,
        prep=_latest_prep(row.job_id, row.round),
        report=_latest_report(session_id),
        retro=_latest_retro(session_id),
        training=training,
        prepped=prepped,
    )


@router.post("/interview/{session_id}/prep")
def prepare(session_id: str) -> RedirectResponse:
    with session_scope() as session:
        row = session.get(InterviewSession, session_id)
        if row is None:
            return RedirectResponse("/interview", status_code=303)
        job_id, round_no = row.job_id, row.round
    try:
        build_prep_pack(job_id, round_no)
    except Exception as exc:
        from jobpilot.domain.events import record

        record(job_id, "prep_pack_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/interview/{session_id}", status_code=303)
    return RedirectResponse(f"/interview/{session_id}?prepped=1", status_code=303)


@router.post("/interview/{session_id}/answer")
def answer(session_id: str, answer_text: str = Form("")) -> RedirectResponse:
    text = answer_text.strip()
    if not text:
        return RedirectResponse(f"/interview/{session_id}", status_code=303)
    with session_scope() as session:
        rows = (
            session.query(InterviewTurn)
            .filter(InterviewTurn.session_id == session_id)
            .order_by(InterviewTurn.idx.asc())
            .all()
        )
        analysis = analyze_answer(text)
        if not rows:
            turn = InterviewTurn(
                session_id=session_id,
                idx=0,
                question=INITIAL_QUESTION,
                answer=text,
                analysis_json=analysis.model_dump_json(),
            )
            session.add(turn)
            session.flush()
            question, index = turn.question, turn.idx
        else:
            last = rows[-1]
            if not last.answer:
                last.answer = text
                last.analysis_json = analysis.model_dump_json()
                question, index = last.question, last.idx
            else:
                question = next_question(last.question, text, last.idx + 1)
                index = last.idx + 1
                session.add(
                    InterviewTurn(
                        session_id=session_id,
                        idx=index,
                        question=question,
                        answer=text,
                        analysis_json=analysis.model_dump_json(),
                    )
                )
                question, index = question, index
        followup = next_question(question, text, index + 1)
        session.add(InterviewTurn(session_id=session_id, idx=index + 1, question=followup, answer=""))
    return RedirectResponse(f"/interview/{session_id}", status_code=303)


@router.post("/interview/{session_id}/grade")
def grade(session_id: str) -> RedirectResponse:
    with session_scope() as session:
        empty = (
            session.query(InterviewTurn)
            .filter(InterviewTurn.session_id == session_id, InterviewTurn.answer == "")
            .all()
        )
        for row in empty:
            session.delete(row)
    grade_session(session_id)
    return RedirectResponse(f"/interview/{session_id}?graded=1", status_code=303)


@router.post("/interview/{session_id}/retro")
def retro_web(session_id: str) -> RedirectResponse:
    retro(session_id)
    return RedirectResponse(f"/interview/{session_id}?retroed=1", status_code=303)


@router.post("/interview/training/{task_id}/toggle")
def toggle_training(task_id: str, done: int = Form(1)) -> RedirectResponse:
    toggle_task(task_id, bool(done))
    return RedirectResponse("/interview", status_code=303)


@router.post("/interview/questions")
def add_question_web(
    question: str = Form(""),
    company: str = Form(""),
    role: str = Form(""),
    round_no: int = Form(1),
    tags: str = Form(""),
) -> RedirectResponse:
    if question.strip():
        add_question(
            question.strip(),
            company=company.strip(),
            role=role.strip(),
            round_no=max(1, round_no),
            tags=[tag.strip() for tag in tags.split(",") if tag.strip()],
        )
    return RedirectResponse("/interview", status_code=303)
