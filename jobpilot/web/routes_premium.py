"""精投模块：上传 JD → 评分解释 → 定制简历 → 确认投递。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from jobpilot.db.base import session_scope
from jobpilot.db.models import GreetingDraft, Job, ResumeVersion, ScoreTrace
from jobpilot.domain.events import record
from jobpilot.domain.filtering import detect_injection
from jobpilot.domain.scoring import explain
from jobpilot.domain.state_machine import apply_transition
from jobpilot.domain.types import JobView
from jobpilot.domain.types import ScoreTrace as ScoreTraceModel
from jobpilot.llm.tasks import generate_greeting, score_job, tailor_resume
from jobpilot.parse.jd import (
    parse_jd_image,
    parse_jd_link,
    parse_jd_pdf,
    parse_jd_text,
)
from jobpilot.render.versions import create_version
from jobpilot.send.greeting import validate_greeting
from jobpilot.web.common import facts_as_dicts, job_rows, profile_view, render

router = APIRouter()

UPLOAD_DIR = Path("./data/uploads")

GREETING_CHECK_LABELS = {
    "company_name": "含公司名",
    "job_keyword": "含岗位关键词",
    "match_highlight": "含事实亮点",
    "no_fabricated_number": "无编造数字",
    "length_limit": "长度≤120",
    "no_sensitive_words": "无敏感词",
    "no_placeholder": "无占位符",
    "no_bad_chars": "无乱码",
    "has_punctuation": "语气完整",
}


def _job_view(job: Job) -> JobView:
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


def _store_trace(job_id: str, trace: ScoreTraceModel) -> None:
    with session_scope() as session:
        row = session.get(ScoreTrace, job_id) or ScoreTrace(job_id=job_id)
        row.trace_json = trace.model_dump_json()
        row.prompt_version = trace.prompt_version
        session.add(row)
        job = session.get(Job, job_id)
        if job is not None:
            job.score = trace.total
            job.score_trace_id = trace.prompt_version


def _auto_score(job_id: str) -> None:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        view = _job_view(job)
    trace = score_job(view, facts_as_dicts())
    _store_trace(job_id, trace)


@router.get("/premium", response_class=HTMLResponse)
def premium_page(request: Request, error: str = "", created: int = 0) -> HTMLResponse:
    return render(
        request,
        "premium.html",
        active="premium",
        jobs=job_rows(track="premium"),
        facts_confirmed=len([fact for fact in facts_as_dicts() if fact["confirmed"]]),
        error=error,
        created=created,
    )


@router.post("/premium/jd")
def create_premium_job(
    text: str = Form(""),
    link: str = Form(""),
    file: UploadFile | None = File(None),
) -> RedirectResponse:
    parsed = None
    filename = file.filename if file is not None else ""
    try:
        if file is not None and filename:
            suffix = Path(filename).suffix.lower()
            if suffix not in {".pdf", ".png", ".jpg", ".jpeg", ".webp"}:
                return RedirectResponse("/premium?error=format", status_code=303)
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            target = UPLOAD_DIR / f"jd-{Path(filename).stem}{suffix}"
            with target.open("wb") as handle:
                shutil.copyfileobj(file.file, handle)
            parsed = parse_jd_pdf(target) if suffix == ".pdf" else parse_jd_image(target)
        elif link.strip():
            parsed = parse_jd_link(link.strip())
        elif text.strip():
            parsed = parse_jd_text(text.strip())
        else:
            return RedirectResponse("/premium?error=empty", status_code=303)
    except Exception as exc:
        record(None, "premium_jd_failed", {"error": str(exc)[:300]})
        return RedirectResponse("/premium?error=parse", status_code=303)

    with session_scope() as session:
        job = Job(
            title=parsed.title or "未命名岗位",
            company=parsed.company or "目标公司",
            city=parsed.city,
            salary_raw=parsed.salary_raw,
            salary_min=parsed.salary_min,
            salary_max=parsed.salary_max,
            url=link.strip(),
            jd_text=parsed.jd_text,
            jd_snapshot_path=parsed.snapshot_path,
            source="premium_upload",
            track="premium",
            status="pending",
        )
        session.add(job)
        session.flush()
        job_id = job.id
    try:
        _auto_score(job_id)
    except Exception as exc:
        record(job_id, "premium_score_failed", {"error": str(exc)[:300]})
    return RedirectResponse(f"/premium/{job_id}?created=1", status_code=303)


@router.get("/premium/{job_id}", response_class=HTMLResponse)
def premium_detail(request: Request, job_id: str, greeting: str = "", created: int = 0, error: str = "") -> HTMLResponse:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return HTMLResponse("job not found", status_code=404)
        view = _job_view(job)
        trace_row = session.get(ScoreTrace, job_id)
        trace_raw = trace_row.trace_json if trace_row else ""
        versions = [
            {
                "id": row.id,
                "template_id": row.template_id,
                "source": row.source_of_edit,
                "pdf_path": row.pdf_path,
                "created_at": row.created_at,
            }
            for row in session.query(ResumeVersion)
            .filter(ResumeVersion.job_id == job_id)
            .order_by(ResumeVersion.created_at.desc())
            .all()
        ]
        draft_row = (
            session.query(GreetingDraft).filter(GreetingDraft.job_id == job_id).first()
        )
        draft = None
        if draft_row is not None:
            try:
                issues = json.loads(draft_row.issues_json or "[]")
                checks = json.loads(draft_row.checks_json or "{}")
            except ValueError:
                issues, checks = [], {}
            draft = {
                "text": draft_row.selected,
                "original": draft_row.original,
                "issues": issues,
                "checks": checks,
                "reviewed": draft_row.reviewed,
            }
    trace = None
    explanations = []
    if trace_raw:
        trace = ScoreTraceModel.model_validate(json.loads(trace_raw))
        fact_texts = {
            fact["id"]: " ".join(
                [fact["action"], fact["object"], fact["scale"], fact["result"], fact["metric"]]
            )
            for fact in facts_as_dicts()
        }
        explanations = explain(trace, fact_texts)
    return render(
        request,
        "premium_detail.html",
        active="premium",
        job=view,
        trace=trace,
        explanations=explanations,
        versions=versions,
        draft=draft,
        check_labels=GREETING_CHECK_LABELS,
        greeting=greeting,
        injection=detect_injection(view.jd_text),
        created=created,
        error=error,
    )


@router.post("/premium/{job_id}/score")
def rescore(job_id: str) -> RedirectResponse:
    try:
        _auto_score(job_id)
    except Exception as exc:
        record(job_id, "premium_score_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/premium/{job_id}?error=score", status_code=303)
    return RedirectResponse(f"/premium/{job_id}", status_code=303)


@router.post("/premium/{job_id}/tailor")
def tailor(job_id: str, template_id: str = Form("classic-single")) -> RedirectResponse:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return RedirectResponse("/premium?error=missing", status_code=303)
        view = _job_view(job)
    try:
        spec = tailor_resume(view, profile_view(), facts_as_dicts(), template_id=template_id)
        create_version(job_id, spec, template_id, source_of_edit="ai")
    except Exception as exc:
        record(job_id, "premium_tailor_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/premium/{job_id}?error=tailor", status_code=303)
    if job_status(view.id) == "pending":
        apply_transition(view.id, "ready", f"tailor:{job_id}", "resume_ready")
    return RedirectResponse(f"/premium/{job_id}?created=1", status_code=303)


def _save_greeting(job_id: str, text: str, *, reviewed: bool) -> None:
    """落库三段式招呼语：原稿、当前选择、质检建议、是否人工确认。"""
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return
        check = validate_greeting(text, _job_view(job), facts_as_dicts())
        row = session.query(GreetingDraft).filter(GreetingDraft.job_id == job_id).first()
        if row is None:
            row = GreetingDraft(job_id=job_id, original=text)
            session.add(row)
        elif not row.original:
            row.original = text
        row.selected = text
        row.issues_json = json.dumps(check.violations, ensure_ascii=False)
        row.checks_json = json.dumps(check.checks, ensure_ascii=False)
        row.reviewed = reviewed


@router.post("/premium/{job_id}/greeting")
def greeting(job_id: str) -> RedirectResponse:
    with session_scope() as session:
        job = session.get(Job, job_id)
        if job is None:
            return RedirectResponse("/premium?error=missing", status_code=303)
        view = _job_view(job)
    try:
        text = generate_greeting(view, profile_view(), facts_as_dicts())
        _save_greeting(job_id, text, reviewed=False)
    except Exception as exc:
        record(job_id, "premium_greeting_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/premium/{job_id}?error=greeting", status_code=303)
    record(job_id, "greeting_generated", {"length": len(text)})
    return RedirectResponse(f"/premium/{job_id}?greeting=generated", status_code=303)


@router.post("/premium/{job_id}/greeting/confirm")
def confirm_greeting(job_id: str, text: str = Form("")) -> RedirectResponse:
    cleaned = text.strip()
    if not cleaned:
        return RedirectResponse(f"/premium/{job_id}?error=greeting_empty", status_code=303)
    try:
        _save_greeting(job_id, cleaned, reviewed=True)
    except Exception as exc:
        record(job_id, "greeting_confirm_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/premium/{job_id}?error=greeting", status_code=303)
    record(job_id, "greeting_confirmed", {"length": len(cleaned)})
    return RedirectResponse(f"/premium/{job_id}?greeting=confirmed", status_code=303)


@router.post("/premium/{job_id}/approve")
def approve(job_id: str) -> RedirectResponse:
    try:
        with session_scope() as session:
            job = session.get(Job, job_id)
            status = job.status if job else ""
        if status == "pending":
            apply_transition(job_id, "ready", f"premium:{job_id}", "ready_for_approve")
            status = "ready"
        if status == "ready":
            apply_transition(job_id, "approved", f"premium:{job_id}", "premium_approved")
    except Exception as exc:
        record(job_id, "premium_approve_failed", {"error": str(exc)[:300]})
        return RedirectResponse(f"/premium/{job_id}?error=approve", status_code=303)
    return RedirectResponse(f"/premium/{job_id}", status_code=303)


def job_status(job_id: str) -> str:
    with session_scope() as session:
        job = session.get(Job, job_id)
        return job.status if job else ""
