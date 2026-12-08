"""DOCX 生成：python-docx，确定性核心属性，固定磅值行距。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from jobpilot.domain.types import ResumeBullet, ResumeSpec
from jobpilot.render.dsl import StylePreset, TemplateDSL

FIXED_TIME = datetime(2026, 1, 1, 0, 0, 0)

SECTION_TITLES = {
    "summary": "个人简介",
    "work": "工作经历",
    "project": "项目经历",
    "education": "教育背景",
    "skill": "专业技能",
    "certificate": "证书荣誉",
}


def _set_font(run: Any, name: str, size: float, bold: bool = False, color: str | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color.lstrip("#"))
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def _fixed_line_spacing(paragraph: Any, points: float) -> None:
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    paragraph.paragraph_format.line_spacing = Pt(points)


def _set_columns(section: Any, columns: int) -> None:
    sect_pr = section._sectPr
    cols = sect_pr.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sect_pr.append(cols)
    cols.set(qn("w:num"), str(columns))
    cols.set(qn("w:space"), "360")


def _ordered_sections(spec: ResumeSpec, template: TemplateDSL) -> list[tuple[str, list[ResumeBullet]]]:
    by_title = {section.title: section for section in spec.sections}
    ordered: list[tuple[str, list[ResumeBullet]]] = []
    for key in template.section_order:
        name = SECTION_TITLES.get(key, key)
        section = by_title.get(name) or by_title.get(key)
        if section is not None:
            ordered.append((name, section.bullets))
    for section in spec.sections:
        if section.title not in [name for name, _ in ordered]:
            ordered.append((section.title, section.bullets))
    return ordered


def build_docx(
    spec: ResumeSpec,
    template: TemplateDSL,
    style: StylePreset,
    out_path: str | Path,
) -> Path:
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    document = Document()

    section = document.sections[0]
    section.page_width = Mm(template.page_width_mm)
    section.page_height = Mm(template.page_height_mm)
    section.top_margin = Mm(template.margin_top_mm)
    section.bottom_margin = Mm(template.margin_bottom_mm)
    section.left_margin = Mm(template.margin_left_mm)
    section.right_margin = Mm(template.margin_right_mm)
    if template.columns > 1:
        _set_columns(section, template.columns)

    normal = document.styles["Normal"]
    normal.font.name = style.font_family
    normal.font.size = Pt(style.base_font_size)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), style.font_family)

    title = document.add_paragraph()
    _fixed_line_spacing(title, style.line_spacing_pt + 6)
    _set_font(title.add_run(spec.name or "姓名"), style.font_family, style.base_font_size + 8, bold=True, color=style.accent_color)

    contact = document.add_paragraph()
    _fixed_line_spacing(contact, style.line_spacing_pt)
    contact_text = " | ".join(part for part in (spec.city, spec.phone, spec.email, spec.target_role) if part)
    _set_font(contact.add_run(contact_text), style.font_family, style.base_font_size - 0.5)

    if spec.summary:
        heading = document.add_paragraph()
        _fixed_line_spacing(heading, style.line_spacing_pt)
        _set_font(
            heading.add_run(SECTION_TITLES["summary"]),
            style.font_family,
            style.base_font_size * style.heading_scale,
            bold=True,
            color=style.accent_color,
        )
        body = document.add_paragraph()
        _fixed_line_spacing(body, style.line_spacing_pt)
        _set_font(body.add_run(spec.summary), style.font_family, style.base_font_size)

    for name, bullets in _ordered_sections(spec, template):
        heading = document.add_paragraph()
        _fixed_line_spacing(heading, style.line_spacing_pt)
        _set_font(
            heading.add_run(name),
            style.font_family,
            style.base_font_size * style.heading_scale,
            bold=True,
            color=style.accent_color,
        )
        for bullet in bullets:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.left_indent = Mm(4)
            _fixed_line_spacing(paragraph, style.line_spacing_pt)
            _set_font(paragraph.add_run(f"• {bullet.text}"), style.font_family, style.base_font_size)

    props = document.core_properties
    props.author = "JobPilot"
    props.created = FIXED_TIME
    props.modified = FIXED_TIME
    props.last_modified_by = "JobPilot"
    props.revision = 1
    document.save(str(output))
    return output
