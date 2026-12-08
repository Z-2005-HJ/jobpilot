"""渲染内核：同一份 JSON 稳定产出 DOCX + PDF + 校验报告；幂等键复用产物。"""

from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from jobpilot.domain.events import record
from jobpilot.domain.types import ResumeSpec
from jobpilot.render.docx_builder import build_docx
from jobpilot.render.dsl import (
    FONT_WHITELIST,
    STYLE_PRESETS,
    StylePreset,
    TemplateDSL,
    get_style,
    get_template,
)
from jobpilot.render.pdf_export import export_pdf
from jobpilot.render.verify import AtsReport, GeoReport, ats_extract, verify_pdf


class RenderReport(BaseModel):
    idem_key: str = ""
    template_id: str = "classic-single"
    docx_path: str = ""
    pdf_path: str = ""
    fidelity: str = "native"
    note: str = ""
    attempts: int = 0
    needs_manual: bool = False
    geo: GeoReport = Field(default_factory=GeoReport)
    ats: AtsReport = Field(default_factory=AtsReport)


def _slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value)[:80]


def _spec_hash(spec: ResumeSpec) -> str:
    return hashlib.sha256(spec.model_dump_json().encode("utf-8")).hexdigest()[:12]


def _report_path(out_dir: Path) -> Path:
    return out_dir / "report.json"


def _load_cached(out_dir: Path) -> RenderReport | None:
    path = _report_path(out_dir)
    if not path.exists():
        return None
    try:
        report = RenderReport.model_validate_json(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if Path(report.docx_path).exists() and Path(report.pdf_path).exists():
        return report
    return None


def _style_variant(style: StylePreset, attempt: int) -> StylePreset:
    if attempt == 0:
        return style
    return style.model_copy(
        update={
            "base_font_size": max(8.5, style.base_font_size - 0.5 * attempt),
            "line_spacing_pt": max(11.0, style.line_spacing_pt - 0.7 * attempt),
        }
    )


def render(
    spec: ResumeSpec,
    template_id: str = "classic-single",
    style: StylePreset | None = None,
    *,
    version_id: str | None = None,
    data_dir: str | Path = "./data",
    pdf_backend: str = "auto",
    font_whitelist: list[str] | None = None,
    keywords: list[str] | None = None,
    max_fix: int = 3,
    force: bool = False,
) -> RenderReport:
    """渲染入口。幂等键：render:{resume_version_id}:{template_id}。"""
    template = get_template(template_id)
    style = style or STYLE_PRESETS["navy"]
    key = f"render:{version_id or _spec_hash(spec)}:{template_id}"
    out_dir = Path(data_dir) / "renders" / _slug(key)
    cached = _load_cached(out_dir)
    if cached is not None and not force:
        return cached

    out_dir.mkdir(parents=True, exist_ok=True)
    whitelist = font_whitelist or FONT_WHITELIST
    attempts = max(1, max_fix)
    report = RenderReport(idem_key=key, template_id=template_id)
    for attempt in range(attempts):
        attempt_style = _style_variant(style, attempt)
        docx_path = out_dir / "resume.docx"
        build_docx(spec, template, attempt_style, docx_path)
        export = export_pdf(
            docx_path,
            spec,
            template,
            attempt_style,
            out_dir,
            backend=pdf_backend,
        )
        geo = verify_pdf(
            export.path,
            whitelist,
            (
                template.margin_top_mm,
                template.margin_bottom_mm,
                template.margin_left_mm,
                template.margin_right_mm,
            ),
        )
        report.attempts = attempt + 1
        report.docx_path = str(docx_path)
        report.pdf_path = str(export.path)
        report.fidelity = export.fidelity
        report.note = export.note
        report.geo = geo
        report.needs_manual = not geo.passed
        if geo.passed:
            break

    report.ats = ats_extract(
        Path(report.pdf_path),
        keywords or ["Python", "项目", "数据"],
        (spec.phone, spec.email),
    )
    _report_path(out_dir).write_text(report.model_dump_json(indent=2), encoding="utf-8")
    record(
        spec.job_id,
        "render_completed",
        {
            "idem_key": key,
            "needs_manual": report.needs_manual,
            "attempts": report.attempts,
            "fidelity": report.fidelity,
        },
        key,
    )
    return report


def _ordered_sections(spec: ResumeSpec, template: TemplateDSL) -> list[tuple[str, list[Any]]]:
    titles = {
        "summary": "个人简介",
        "work": "工作经历",
        "project": "项目经历",
        "education": "教育背景",
        "skill": "专业技能",
        "certificate": "证书荣誉",
    }
    by_title = {section.title: section.bullets for section in spec.sections}
    ordered: list[tuple[str, list[Any]]] = []
    for key in template.section_order:
        name = titles.get(key, key)
        if name in by_title:
            ordered.append((name, by_title[name]))
    for section in spec.sections:
        if section.title not in [name for name, _ in ordered]:
            ordered.append((section.title, section.bullets))
    return ordered


def render_preview(spec: ResumeSpec, template_id: str = "classic-single", style: StylePreset | None = None) -> str:
    """预览与导出同源数据；HTML 局部刷新返回。"""
    template = get_template(template_id)
    style = style or STYLE_PRESETS["navy"]
    parts: list[str] = [
        "<div class='resume-preview' style='"
        f"--accent:{html.escape(style.accent_color)};"
        f"--font:{html.escape(style.font_family)},serif;"
        f"--font-size:{style.base_font_size}pt;"
        f"--leading:{style.line_spacing_pt}pt;"
        "'>",
        f"<h1>{html.escape(spec.name or '姓名')}</h1>",
    ]
    contact = " | ".join(part for part in (spec.city, spec.phone, spec.email, spec.target_role) if part)
    parts.append(f"<p class='contact'>{html.escape(contact)}</p>")
    if spec.summary:
        parts.append("<h2>个人简介</h2>")
        parts.append(f"<p>{html.escape(spec.summary)}</p>")
    for name, bullets in _ordered_sections(spec, template):
        parts.append(f"<h2>{html.escape(name)}</h2>")
        parts.append("<ul>" + "".join(f"<li>{html.escape(b.text)}</li>" for b in bullets) + "</ul>")
    parts.append("</div>")
    return "".join(parts)


def preview_from_spec_json(spec_json: str, template_id: str = "classic-single") -> str:
    data: dict[str, Any] = json.loads(spec_json)
    return render_preview(ResumeSpec.model_validate(data), template_id)


def get_template_or_raise(template_id: str) -> TemplateDSL:
    return get_template(template_id)


def get_style_or_raise(style_id: str) -> StylePreset:
    return get_style(style_id)
