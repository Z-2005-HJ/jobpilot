"""五项几何校验 + ATS 反解（REQ-S2-02 / REQ-S2-04）。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

BAD_CHAR_RE = re.compile(r"[\ufffd\ue000-\uf8ff]")
PHONE_RE = re.compile(r"1[3-9]\d{9}")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


class GeoCheck(BaseModel):
    name: str
    passed: bool
    measured: str = ""
    expected: str = ""


class GeoReport(BaseModel):
    passed: bool = False
    pages: int = 0
    fingerprint: str = ""
    checks: list[GeoCheck] = Field(default_factory=list)


class AtsReport(BaseModel):
    readable: bool = False
    keyword_hit_rate: float = 0.0
    missing_keywords: list[str] = Field(default_factory=list)
    bad_chars: int = 0
    contact_detected: bool = False
    text_length: int = 0


def _fitz_document(pdf_path: Path) -> Any:
    import pymupdf

    return pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]


def structural_fingerprint(pdf_path: Path) -> tuple[str, int]:
    """逐页文本行 + 坐标的稳定哈希（用于 10 次渲染一致性）。"""
    document = _fitz_document(pdf_path)
    hasher = hashlib.sha256()
    for page in document:
        data = page.get_text("dict")
        for block in data.get("blocks", []):
            for line in block.get("lines", []):
                text = "".join(span.get("text", "") for span in line.get("spans", []))
                bbox = line.get("bbox", (0, 0, 0, 0))
                hasher.update(text.encode("utf-8"))
                hasher.update(str(tuple(round(float(v), 1) for v in bbox)).encode("utf-8"))
    pages = len(document)
    document.close()
    return hasher.hexdigest(), pages


def verify_pdf(pdf_path: Path, font_whitelist: list[str], margins_mm: tuple[float, float, float, float]) -> GeoReport:
    """pages / lines / title_bbox / margin / fonts 五项。"""
    document = _fitz_document(pdf_path)
    checks: list[GeoCheck] = []
    pages = len(document)
    lines_per_page: list[int] = []
    all_words: list[tuple[float, float, float, float]] = []
    first_bbox: tuple[float, float, float, float] | None = None
    fonts: set[str] = set()

    for page in document:
        words = page.get_text("words")
        lines: set[tuple[int, int]] = set()
        for word in words:
            x0, y0, x1, y1 = float(word[0]), float(word[1]), float(word[2]), float(word[3])
            all_words.append((x0, y0, x1, y1))
            lines.add((int(word[5]), int(word[6])))
            if first_bbox is None or (y0, x0) < (first_bbox[1], first_bbox[0]):
                first_bbox = (x0, y0, x1, y1)
        lines_per_page.append(len(lines) or len(words))
        for font in page.get_fonts():
            basefont = str(font[3])
            fonts.add(basefont.split("+")[-1])

    page_rect = document[0].rect
    width, height = float(page_rect.width), float(page_rect.height)
    document.close()

    checks.append(GeoCheck(name="pages", passed=pages == 1, measured=f"{pages} 页", expected="1 页"))
    consistent = len(set(lines_per_page)) <= 1
    checks.append(
        GeoCheck(
            name="lines_per_page",
            passed=consistent,
            measured=str(lines_per_page),
            expected="各页行数一致",
        )
    )
    title_ok = bool(
        first_bbox
        and first_bbox[1] <= height * 0.35
        and first_bbox[0] >= 0
        and first_bbox[2] <= width
    )
    checks.append(
        GeoCheck(
            name="title_bbox",
            passed=title_ok,
            measured=str(tuple(round(v, 1) for v in first_bbox)) if first_bbox else "无文本",
            expected="标题位于页面顶部 35% 内",
        )
    )
    if all_words:
        min_x = min(word[0] for word in all_words)
        max_x = max(word[2] for word in all_words)
        min_y = min(word[1] for word in all_words)
        max_y = max(word[3] for word in all_words)
        left_pt = margins_mm[2] * 72 / 25.4
        right_bound = width - margins_mm[3] * 72 / 25.4
        top_bound = margins_mm[0] * 72 / 25.4
        bottom_bound = height - margins_mm[1] * 72 / 25.4
        margin_ok = (
            min_x >= left_pt - 4
            and max_x <= right_bound + 4
            and min_y >= top_bound - 8
            and max_y <= bottom_bound + 8
        )
        measured = f"x:[{min_x:.1f},{max_x:.1f}] y:[{min_y:.1f},{max_y:.1f}]"
    else:
        margin_ok = False
        measured = "无文本"
    checks.append(GeoCheck(name="margin", passed=margin_ok, measured=measured, expected="正文不越界"))
    font_ok = bool(fonts) and all(any(allowed in font for allowed in font_whitelist) for font in fonts)
    checks.append(
        GeoCheck(name="fonts", passed=font_ok, measured=",".join(sorted(fonts)) or "无", expected="字体白名单")
    )

    fingerprint, _ = structural_fingerprint(pdf_path)
    return GeoReport(
        passed=all(check.passed for check in checks),
        pages=pages,
        fingerprint=fingerprint,
        checks=checks,
    )


def ats_extract(pdf_path: Path, keywords: list[str], contacts: tuple[str, str] = ("", "")) -> AtsReport:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    normalized = re.sub(r"\s+", "", text).lower()
    hits = [keyword for keyword in keywords if keyword.lower() in normalized]
    missing = [keyword for keyword in keywords if keyword not in hits]
    hit_rate = len(hits) / len(keywords) if keywords else 1.0
    bad_chars = len(BAD_CHAR_RE.findall(text))
    phone, email = contacts
    contact_detected = bool(PHONE_RE.search(text) or EMAIL_RE.search(text))
    if phone:
        contact_detected = contact_detected or phone.replace(" ", "") in re.sub(r"\s+", "", text)
    if email:
        contact_detected = contact_detected or email.lower() in text.lower()
    return AtsReport(
        readable=bool(text.strip()) and bad_chars == 0,
        keyword_hit_rate=hit_rate,
        missing_keywords=missing,
        bad_chars=bad_chars,
        contact_detected=contact_detected,
        text_length=len(text),
    )
