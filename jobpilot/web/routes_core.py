"""工作台 / 岗位库 / 事实台账 / 队列 / 运营复盘 / 自由指令。"""

from __future__ import annotations

import json

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact, InterviewSession, Job, Offer, ResumeDoc, ResumeVersion
from jobpilot.domain.intent import route_intent
from jobpilot.domain.types import ResumeSpec
from jobpilot.ops.dashboard import funnel, offer_compare, reconcile_dashboard, weekly_report
from jobpilot.ops.observability import availability_report
from jobpilot.ops.tasks import today_tasks
from jobpilot.ops.versions import failure_trend, version_alignment
from jobpilot.render.renderer import render_preview
from jobpilot.send.queue import queue_view
from jobpilot.web.common import facts_as_dicts, job_rows, render

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request) -> HTMLResponse:
    with session_scope() as session:
        jobs = session.query(Job).filter(Job.deleted_at.is_(None)).all()
        job_count = len(jobs)
        premium_jobs = [job for job in jobs if job.track == "premium"]
        volume_jobs = [job for job in jobs if job.track == "volume"]
        sessions = session.query(InterviewSession).all()
        versions = session.query(ResumeVersion).count()
        studio_count = session.query(ResumeDoc).count()
    premium_funnel = funnel("premium")
    volume_funnel = funnel("volume")
    combined = {
        key: getattr(premium_funnel, key) + getattr(volume_funnel, key)
        for key in ("applied", "replied", "interview", "offer")
    }
    applied = combined["applied"]
    funnel_view = {
        **combined,
        "pct": {
            key: round(combined[key] * 100 / applied) if applied else 0
            for key in combined
        },
    }
    return render(
        request,
        "dashboard.html",
        active="dashboard",
        reconcile=reconcile_dashboard(),
        premium=premium_funnel,
        volume=volume_funnel,
        funnel=funnel_view,
        weekly=weekly_report(),
        tasks=today_tasks(),
        job_count=job_count,
        premium_count=len(premium_jobs),
        volume_count=len(volume_jobs),
        interview_count=len(sessions),
        version_count=versions,
        studio_count=studio_count,
        recent=job_rows(limit=5),
    )


@router.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, status: str = "", track: str = "") -> HTMLResponse:
    return render(
        request,
        "jobs.html",
        active="jobs",
        jobs=job_rows(track=track, status=status),
        status=status,
        track=track,
    )


@router.get("/facts", response_class=HTMLResponse)
def facts_page(request: Request) -> HTMLResponse:
    facts = facts_as_dicts()
    needs_manual = len([fact for fact in facts if fact["extraction"] == "vision"])
    return render(
        request,
        "facts.html",
        active="facts",
        facts=facts,
        needs_manual=needs_manual,
        confirmed_count=len([fact for fact in facts if fact["confirmed"]]),
    )


@router.post("/facts/{fact_id}/confirm", response_class=HTMLResponse)
def confirm_fact_route(request: Request, fact_id: str) -> HTMLResponse:
    from jobpilot.domain.facts import confirm_fact

    confirm_fact(fact_id, "web")
    return facts_page(request)


@router.get("/queue", response_class=HTMLResponse)
def queue_page(request: Request) -> HTMLResponse:
    return render(request, "queue.html", active="queue", items=queue_view())


@router.post("/queue/approve", response_class=HTMLResponse)
def approve_queue(request: Request) -> HTMLResponse:
    from jobpilot.send.sender import approve_batch

    approve_batch()
    return queue_page(request)


@router.get("/preview/{version_id}", response_class=HTMLResponse)
def preview(request: Request, version_id: str) -> HTMLResponse:
    with session_scope() as session:
        version = session.get(ResumeVersion, version_id)
        spec_json = version.spec_json if version else "{}"
    spec = ResumeSpec.model_validate(json.loads(spec_json or "{}"))
    return HTMLResponse(render_preview(spec, spec.template_id))


@router.get("/workbench", response_class=HTMLResponse)
def workbench(request: Request) -> HTMLResponse:
    return render(request, "workbench.html", active="workbench", decision=None, text="")


@router.post("/workbench", response_class=HTMLResponse)
def workbench_command(request: Request, text: str = Form("")) -> HTMLResponse:
    decision = route_intent(text)
    return render(request, "partials/intent_result.html", decision=decision, text=text)


@router.get("/ops", response_class=HTMLResponse)
def ops_page(request: Request, city: str = "", keyword: str = "") -> HTMLResponse:
    with session_scope() as session:
        offers = session.query(Offer).all()
        facts = session.query(Fact).count()
        interviews = session.query(InterviewSession).count()
        query = session.query(Job).filter(Job.deleted_at.is_(None), Job.salary_min.is_not(None))
        if city:
            query = query.filter(Job.city.contains(city))
        if keyword:
            query = query.filter(Job.title.contains(keyword))
        salary_jobs = query.all()
        samples = [
            {
                "company": job.company,
                "title": job.title,
                "city": job.city,
                "salary": job.salary_raw,
                "low": job.salary_min,
                "high": job.salary_max,
            }
            for job in salary_jobs[:8]
        ]
        lows = sorted(int(job.salary_min) for job in salary_jobs if job.salary_min is not None)
        highs = sorted(int(job.salary_max) for job in salary_jobs if job.salary_max is not None)
    salary_ref = {
        "count": len(salary_jobs),
        "low": lows[0] if lows else None,
        "high": highs[-1] if highs else None,
        "median_low": lows[len(lows) // 2] if lows else None,
        "median_high": highs[len(highs) // 2] if highs else None,
        "samples": samples,
    }
    return render(
        request,
        "ops.html",
        active="ops",
        weekly=weekly_report(),
        premium=funnel("premium"),
        volume=funnel("volume"),
        reconcile=reconcile_dashboard(),
        offers=offer_compare(offers),
        availability=availability_report(),
        versions=version_alignment(),
        failures=failure_trend(),
        fact_count=facts,
        interview_count=interviews,
        salary_ref=salary_ref,
        city=city,
        keyword=keyword,
    )


@router.post("/ops/offers")
def create_offer(
    company: str = Form(""),
    role: str = Form(""),
    salary: str = Form(""),
    growth: int = Form(3),
    stability: int = Form(3),
    commute: int = Form(3),
    team: int = Form(3),
    industry: int = Form(3),
) -> RedirectResponse:
    with session_scope() as session:
        session.add(
            Offer(
                company=company,
                role=role,
                salary=salary,
                growth=growth,
                stability=stability,
                commute=commute,
                team=team,
                industry=industry,
            )
        )
    return RedirectResponse("/ops", status_code=303)
