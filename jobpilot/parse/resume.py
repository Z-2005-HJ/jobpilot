"""简历解析：PDF 文本层 / DOCX / 图片视觉兜底；每条结果带出处。"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from jobpilot.domain.types import FactDraft, ParsedBlock, ParsedResume, SourceRef
from jobpilot.llm.gateway import Gateway
from jobpilot.llm.prompts import build_messages, prompt_version

SECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "education": ("教育", "学历", "学校", "本科", "硕士"),
    "work": ("工作经历", "工作经验", "实习经历", "任职"),
    "project": ("项目经历", "项目经验", "项目"),
    "skill": ("技能", "专业技能", "技术栈"),
    "certificate": ("证书", "资格证", "荣誉"),
}

HEADING_RE = re.compile(r"^\s*(教育背景|教育经历|工作经历|工作经验|实习经历|项目经历|项目经验|专业技能|技能|证书|荣誉)\s*[:：]?\s*$")
METRIC_RE = re.compile(r"\d+(?:\.\d+)?(?:%|万|人|倍|天|个月|年|k|K|元|次)")
PERIOD_RE = re.compile(r"(20\d{2}[./年-]\d{1,2}?\s*[-~至]\s*(?:20\d{2}[./年-]\d{1,2}|至今)|\d+\s*个月)")
SCALE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:人|万|条|台|个)")
ACTION_WORDS = ("负责", "主导", "搭建", "重构", "优化", "设计", "实现", "推动", "落地", "分析", "管理", "开发", "上线")


class VisionDraft(BaseModel):
    sections: dict[str, list[str]] = Field(default_factory=dict)


def _section_of(line: str) -> str | None:
    stripped = line.strip()
    for name, keywords in SECTION_KEYWORDS.items():
        if any(keyword in stripped for keyword in keywords) and (
            HEADING_RE.match(stripped) or len(stripped) <= 12
        ):
            return name
    return None


def _split_action_object(text: str) -> tuple[str, str]:
    for action in ACTION_WORDS:
        if action in text:
            head, _, tail = text.partition(action)
            return action, tail.strip(" ，,、") or text
    return text[:4], text


def _line_to_fact(line: str, section: str, ref: SourceRef, extraction: str) -> FactDraft:
    metric = METRIC_RE.search(line)
    period = PERIOD_RE.search(line)
    scale = SCALE_RE.search(line)
    action, obj = _split_action_object(line)
    return FactDraft(
        module=section,
        action=action,
        object=obj,
        scale=scale.group(0) if scale else "",
        period=period.group(0) if period else "",
        result=line.strip(),
        metric=metric.group(0) if metric else "",
        source_ref=ref,
        extraction=extraction,  # type: ignore[arg-type]
    )


def _blocks_to_resume(file: str, blocks: list[ParsedBlock], extraction: str) -> ParsedResume:
    sections: dict[str, list[str]] = {key: [] for key in SECTION_KEYWORDS}
    facts: list[FactDraft] = []
    current = "work"
    needs_manual = 0
    for block in blocks:
        for raw_line in block.source_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            heading = _section_of(line)
            if heading is not None:
                current = heading
                block.section = heading
                continue
            sections.setdefault(current, []).append(line)
            if current in ("work", "project") and len(line) >= 4:
                ref = SourceRef(
                    file=file,
                    page=block.page,
                    char_start=block.char_span[0],
                    char_end=block.char_span[1],
                    snippet=line[:120],
                )
                facts.append(_line_to_fact(line, current, ref, extraction))
            elif len(line) < 4:
                block.status = "needs_manual"
                needs_manual += 1
    total = max(1, len(blocks))
    ok = len([b for b in blocks if b.status != "needs_manual"])
    return ParsedResume(
        file=file,
        blocks=blocks,
        sections=sections,
        facts=facts,
        needs_manual_count=needs_manual,
        success_rate=ok / total,
    )


def _parse_pdf(path: Path) -> list[ParsedBlock]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    blocks: list[ParsedBlock] = []
    for page_no, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        blocks.append(
            ParsedBlock(
                page=page_no,
                char_span=(0, len(text)),
                source_text=text,
                status="text" if text.strip() else "needs_manual",
            )
        )
    return blocks


def _parse_docx(path: Path) -> list[ParsedBlock]:
    from docx import Document

    document = Document(str(path))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    return [ParsedBlock(page=1, char_span=(0, len(text)), source_text=text, status="text")]


def _vision_parse(path: Path, gateway: Gateway) -> tuple[list[ParsedBlock], str]:
    result = gateway.complete_sync(
        tier="heavy",
        schema=VisionDraft,
        messages=build_messages("parse_resume_vision", {"file": str(path), "extraction": "vision"}),
        trace_id=f"vision:{path.stem}",
        stage="S1",
        prompt_version=prompt_version("parse_resume_vision"),
    )
    lines: list[str] = []
    for section, items in result.value.sections.items():
        lines.append(section)
        lines.extend(items)
    text = "\n".join(lines)
    return [ParsedBlock(page=1, char_span=(0, len(text)), source_text=text, status="vision")], "vision"


def parse_resume(path: str | Path, gateway: Gateway | None = None) -> ParsedResume:
    """三种格式统一入口；扫描件走视觉模型并标注 extraction=vision。"""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(str(file_path))
    suffix = file_path.suffix.lower()
    extraction = "text"
    if suffix == ".pdf":
        blocks = _parse_pdf(file_path)
        if not any(block.source_text.strip() for block in blocks):
            blocks, extraction = _vision_with_fallback(file_path, gateway)
    elif suffix == ".docx":
        blocks = _parse_docx(file_path)
    elif suffix in (".png", ".jpg", ".jpeg", ".webp"):
        blocks, extraction = _vision_with_fallback(file_path, gateway)
    else:
        raise ValueError(f"unsupported resume format: {suffix}")
    return _blocks_to_resume(file_path.name, blocks, extraction)


def _vision_with_fallback(path: Path, gateway: Gateway | None) -> tuple[list[ParsedBlock], str]:
    if gateway is None:
        text = ""
        return [ParsedBlock(page=1, char_span=(0, 0), source_text=text, status="needs_manual")], "vision"
    return _vision_parse(path, gateway)
