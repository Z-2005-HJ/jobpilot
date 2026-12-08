"""建档模块：个人档案、简历导入、事实台账、能力盘点。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from jobpilot.db.base import session_scope
from jobpilot.db.models import CapabilityReportRow, Fact, Job, Profile
from jobpilot.domain.events import record
from jobpilot.domain.facts import confirm_fact
from jobpilot.parse.capability import CapabilityReport, assess_capability
from jobpilot.parse.resume import parse_resume
from jobpilot.web.common import facts_as_dicts, profile_view, render

router = APIRouter()

UPLOAD_DIR = Path("./data/uploads")
ALLOWED_SUFFIXES = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}


def _latest_capability() -> CapabilityReport | None:
    with session_scope() as session:
        row = (
            session.query(CapabilityReportRow)
            .order_by(CapabilityReportRow.created_at.desc())
            .first()
        )
        if row is None:
            return None
        raw = row.report_json
    try:
        return CapabilityReport.model_validate(json.loads(raw or "{}"))
    except ValueError:
        return None


@router.get("/profile", response_class=HTMLResponse)
def profile_page(
    request: Request,
    tab: str = "profile",
    imported: int = 0,
    manual: int = 0,
    error: str = "",
    saved: int = 0,
    assessed: int = 0,
) -> HTMLResponse:
    facts = facts_as_dicts()
    return render(
        request,
        "profile.html",
        active="profile",
        tab=tab,
        profile=profile_view(),
        facts=facts,
        confirmed_count=len([fact for fact in facts if fact["confirmed"]]),
        capability=_latest_capability(),
        imported=imported,
        manual=manual,
        error=error,
        saved=saved,
        assessed=assessed,
    )


@router.post("/profile/save")
def save_profile(
    name: str = Form(""),
    phone: str = Form(""),
    email: str = Form(""),
    city: str = Form(""),
    target_role: str = Form(""),
    salary_expect: str = Form(""),
    availability: str = Form(""),
    education: str = Form(""),
) -> RedirectResponse:
    with session_scope() as session:
        row = session.get(Profile, 1)
        if row is None:
            row = Profile(id=1)
            session.add(row)
        row.name = name
        row.phone = phone
        row.email = email
        row.city = city
        row.target_role = target_role
        row.salary_expect = salary_expect
        row.availability = availability
        row.education = education
    record(None, "profile_saved", {"name": name})
    return RedirectResponse("/profile?tab=profile&saved=1", status_code=303)


@router.post("/profile/import")
def import_resume(file: UploadFile = File(...)) -> RedirectResponse:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        return RedirectResponse("/profile?tab=import&error=format", status_code=303)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = UPLOAD_DIR / f"resume-{Path(file.filename or 'upload').stem}{suffix}"
    try:
        with target.open("wb") as handle:
            shutil.copyfileobj(file.file, handle)
        parsed = parse_resume(target)
    except Exception as exc:  # 解析失败必须留痕，但不阻塞建档
        record(None, "resume_import_failed", {"file": str(target), "error": str(exc)[:300]})
        return RedirectResponse("/profile?tab=import&error=parse", status_code=303)

    created = 0
    with session_scope() as session:
        for draft in parsed.facts:
            session.add(
                Fact(
                    module=draft.module,
                    action=draft.action,
                    object=draft.object,
                    scale=draft.scale,
                    period=draft.period,
                    result=draft.result,
                    metric=draft.metric,
                    source_ref_json=draft.source_ref.model_dump_json(),
                    confirmed=False,
                    extraction=draft.extraction,
                )
            )
            created += 1
    record(None, "resume_imported", {"file": str(target), "facts": created})
    return RedirectResponse(
        f"/profile?tab=facts&imported={created}&manual={parsed.needs_manual_count}",
        status_code=303,
    )


@router.post("/profile/facts/new")
def add_fact(
    module: str = Form("work"),
    action: str = Form(""),
    object: str = Form(""),
    scale: str = Form(""),
    period: str = Form(""),
    result: str = Form(""),
    metric: str = Form(""),
) -> RedirectResponse:
    with session_scope() as session:
        session.add(
            Fact(
                module=module or "work",
                action=action,
                object=object,
                scale=scale,
                period=period,
                result=result,
                metric=metric,
                source_ref_json=json.dumps({"file": "manual", "snippet": action}, ensure_ascii=False),
                confirmed=False,
                extraction="manual",
            )
        )
    return RedirectResponse("/profile?tab=facts&imported=1", status_code=303)


@router.post("/profile/facts/{fact_id}/confirm")
def confirm_fact_web(fact_id: str) -> RedirectResponse:
    confirm_fact(fact_id, "web")
    return RedirectResponse("/profile?tab=facts", status_code=303)


@router.post("/profile/capability")
def build_capability(role_class: str = Form("tech")) -> RedirectResponse:
    facts = facts_as_dicts()
    with session_scope() as session:
        jd_samples = [
            job.jd_text
            for job in session.query(Job).filter(Job.track == "premium").limit(3).all()
        ]
    report = assess_capability(role_class or "tech", facts, jd_samples)
    with session_scope() as session:
        session.add(CapabilityReportRow(role_class=report.role_class, report_json=report.model_dump_json()))
    record(None, "capability_assessed", {"role_class": report.role_class, "items": len(report.items)})
    return RedirectResponse("/profile?tab=capability&assessed=1", status_code=303)
