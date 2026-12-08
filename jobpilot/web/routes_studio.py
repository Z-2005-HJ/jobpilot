"""简历工坊：我的简历列表、A4 实时编辑器、自动保存 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from jobpilot.db.base import session_scope
from jobpilot.db.models import ResumeDoc
from jobpilot.domain.events import record
from jobpilot.domain.resume_doc import (
    FONT_LABELS,
    TEMPLATE_PRESETS,
    THEME_COLORS,
    ResumeDocContent,
    ResumeDocPayload,
    ResumeDocStyle,
    default_content,
    default_modules,
    default_style,
    module_filled,
)
from jobpilot.web.common import profile_view, render

router = APIRouter()


def _load_payload(row: ResumeDoc) -> ResumeDocPayload:
    try:
        style = ResumeDocStyle.model_validate_json(row.style_json or "{}")
    except ValueError:
        style = default_style(row.template_id)
    try:
        content = ResumeDocContent.model_validate_json(row.content_json or "{}")
    except ValueError:
        content = default_content()
    if not content.modules:
        content.modules = default_modules()
    return ResumeDocPayload(title=row.title, style=style, content=content)


def _doc_view(row: ResumeDoc, payload: ResumeDocPayload) -> dict[str, Any]:
    modules = payload.content.modules or []
    filled = len([module for module in modules if module_filled(payload.content, module.key)])
    preset = TEMPLATE_PRESETS.get(payload.style.template_id, TEMPLATE_PRESETS["classic"])
    return {
        "id": row.id,
        "title": row.title,
        "template_name": preset.name,
        "template_desc": preset.desc,
        "accent": preset.accent,
        "layout": preset.layout,
        "dark": preset.dark,
        "filled": filled,
        "total": len(modules),
        "updated_at": row.updated_at,
        "created_at": row.created_at,
    }


@router.get("/studio", response_class=HTMLResponse)
def studio_list(request: Request) -> HTMLResponse:
    with session_scope() as session:
        rows = session.query(ResumeDoc).order_by(ResumeDoc.updated_at.desc()).all()
        docs = [_doc_view(row, _load_payload(row)) for row in rows]
    return render(
        request,
        "studio.html",
        active="studio",
        docs=docs,
        presets=list(TEMPLATE_PRESETS.values()),
    )


@router.post("/studio/new")
def studio_create(template_id: str = Form("classic"), title: str = Form("我的简历")) -> RedirectResponse:
    style = default_style(template_id)
    content = default_content(profile_view())
    with session_scope() as session:
        row = ResumeDoc(
            title=(title.strip() or "我的简历")[:64],
            template_id=style.template_id,
            style_json=style.model_dump_json(),
            content_json=content.model_dump_json(),
        )
        session.add(row)
        session.flush()
        doc_id = row.id
    record(None, "resume_doc_created", {"doc_id": doc_id, "template_id": style.template_id})
    return RedirectResponse(f"/studio/{doc_id}", status_code=303)


@router.get("/studio/{doc_id}", response_class=HTMLResponse)
def studio_editor(request: Request, doc_id: str) -> HTMLResponse:
    with session_scope() as session:
        row = session.get(ResumeDoc, doc_id)
        if row is None:
            return HTMLResponse("resume not found", status_code=404)
        payload = _load_payload(row)
        updated_at = row.updated_at
    return render(
        request,
        "studio_editor.html",
        active="studio",
        doc_id=doc_id,
        doc=payload.model_dump(mode="json"),
        updated_at=updated_at,
        presets=[preset.model_dump() for preset in TEMPLATE_PRESETS.values()],
        colors=THEME_COLORS,
        fonts=FONT_LABELS,
    )


@router.put("/api/studio/{doc_id}")
def studio_save(doc_id: str, payload: ResumeDocPayload) -> JSONResponse:
    with session_scope() as session:
        row = session.get(ResumeDoc, doc_id)
        if row is None:
            return JSONResponse({"ok": False, "error": "not_found"}, status_code=404)
        row.title = payload.title.strip()[:64] or "我的简历"
        row.template_id = payload.style.template_id
        row.style_json = payload.style.model_dump_json()
        row.content_json = payload.content.model_dump_json()
        session.flush()
        updated_at = row.updated_at.isoformat()
    record(None, "resume_doc_saved", {"doc_id": doc_id, "template_id": payload.style.template_id})
    return JSONResponse({"ok": True, "updated_at": updated_at})


@router.post("/studio/{doc_id}/rename")
def studio_rename(doc_id: str, title: str = Form("我的简历")) -> RedirectResponse:
    with session_scope() as session:
        row = session.get(ResumeDoc, doc_id)
        if row is not None:
            row.title = title.strip()[:64] or "我的简历"
    return RedirectResponse("/studio", status_code=303)


@router.post("/studio/{doc_id}/duplicate")
def studio_duplicate(doc_id: str) -> RedirectResponse:
    with session_scope() as session:
        row = session.get(ResumeDoc, doc_id)
        if row is None:
            return RedirectResponse("/studio", status_code=303)
        clone = ResumeDoc(
            title=f"{row.title} 副本"[:64],
            template_id=row.template_id,
            style_json=row.style_json,
            content_json=row.content_json,
        )
        session.add(clone)
        session.flush()
        new_id = clone.id
    record(None, "resume_doc_duplicated", {"from": doc_id, "to": new_id})
    return RedirectResponse(f"/studio/{new_id}", status_code=303)


@router.post("/studio/{doc_id}/delete")
def studio_delete(doc_id: str) -> RedirectResponse:
    with session_scope() as session:
        row = session.get(ResumeDoc, doc_id)
        if row is not None:
            session.delete(row)
    record(None, "resume_doc_deleted", {"doc_id": doc_id})
    return RedirectResponse("/studio", status_code=303)
