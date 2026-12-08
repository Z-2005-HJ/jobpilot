"""PDF 导出：Word COM（主）→ LibreOffice（降级）→ reportlab（保真度下降并显式标记）。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jobpilot.domain.types import ResumeSpec
from jobpilot.render.dsl import StylePreset, TemplateDSL


@dataclass(frozen=True)
class PdfExportResult:
    path: Path
    backend: str
    fidelity: str
    note: str = ""


def convert_with_word(docx_path: Path, out_dir: Path) -> PdfExportResult:
    import pythoncom  # type: ignore[import-not-found]
    import win32com.client  # type: ignore[import-not-found]

    pythoncom.CoInitialize()
    word = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        document = word.Documents.Open(str(docx_path), ReadOnly=True)
        pdf_path = out_dir / (docx_path.stem + ".pdf")
        document.SaveAs(str(pdf_path), FileFormat=17)
        document.Close(False)
        return PdfExportResult(path=pdf_path, backend="word_com", fidelity="native")
    finally:
        if word is not None:
            word.Quit()
        pythoncom.CoUninitialize()


def convert_with_soffice(docx_path: Path, out_dir: Path, soffice: str) -> PdfExportResult:
    subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    pdf_path = out_dir / (docx_path.stem + ".pdf")
    if not pdf_path.exists():
        raise RuntimeError("soffice did not produce pdf")
    return PdfExportResult(
        path=pdf_path,
        backend="libreoffice",
        fidelity="degraded",
        note="缺少 Office，使用 LibreOffice 导出，保真度下降",
    )


def build_pdf_reportlab(
    spec: ResumeSpec,
    template: TemplateDSL,
    style: StylePreset,
    out_path: Path,
) -> PdfExportResult:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        font_name = "STSong-Light"
    except Exception:
        font_name = "Helvetica"

    base = ParagraphStyle(
        "Body",
        fontName=font_name,
        fontSize=style.base_font_size,
        leading=style.line_spacing_pt,
        textColor=colors.HexColor("#111827"),
    )
    heading_style = ParagraphStyle(
        "Heading",
        parent=base,
        fontSize=style.base_font_size * style.heading_scale,
        leading=style.line_spacing_pt + 4,
        textColor=colors.HexColor(style.accent_color),
        spaceBefore=6,
        spaceAfter=2,
    )
    title_style = ParagraphStyle(
        "Title",
        parent=heading_style,
        fontSize=style.base_font_size + 8,
        leading=style.line_spacing_pt + 8,
    )
    story = [Paragraph(spec.name or "姓名", title_style), Spacer(1, 2)]
    contact = " | ".join(part for part in (spec.city, spec.phone, spec.email, spec.target_role) if part)
    if contact:
        story.append(Paragraph(contact, base))
    if spec.summary:
        story.append(Paragraph("个人简介", heading_style))
        story.append(Paragraph(spec.summary, base))

    section_titles = {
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
        name = section_titles.get(key, key)
        if name in by_title:
            ordered.append((name, by_title[name]))
    for section in spec.sections:
        if section.title not in [name for name, _ in ordered]:
            ordered.append((section.title, section.bullets))
    for name, bullets in ordered:
        story.append(Paragraph(name, heading_style))
        for bullet in bullets:
            story.append(Paragraph(f"• {bullet.text}", base))

    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output),
        pagesize=A4,
        topMargin=template.margin_top_mm * mm,
        bottomMargin=template.margin_bottom_mm * mm,
        leftMargin=template.margin_left_mm * mm,
        rightMargin=template.margin_right_mm * mm,
        title=spec.name,
        author="JobPilot",
    )
    document.build(story)
    return PdfExportResult(
        path=output,
        backend="reportlab",
        fidelity="degraded",
        note="Word/LibreOffice 不可用，使用 reportlab 渲染，保真度下降",
    )


def export_pdf(
    docx_path: Path,
    spec: ResumeSpec,
    template: TemplateDSL,
    style: StylePreset,
    out_dir: Path,
    backend: str = "auto",
    soffice_path: str = "",
) -> PdfExportResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    if backend in ("auto", "word") and sys.platform == "win32":
        try:
            return convert_with_word(docx_path, out_dir)
        except Exception:
            if backend == "word":
                raise
    if backend in ("auto", "libreoffice"):
        soffice = soffice_path or shutil.which("soffice") or shutil.which("soffice.exe") or ""
        if soffice:
            return convert_with_soffice(docx_path, out_dir, soffice)
        if backend == "libreoffice":
            raise RuntimeError("LibreOffice not found")
    return build_pdf_reportlab(spec, template, style, out_dir / (docx_path.stem + ".pdf"))
