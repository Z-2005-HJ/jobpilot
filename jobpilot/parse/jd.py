"""教育背景 / 题库 / JD 解析与快照。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx

from jobpilot.domain.filtering import detect_injection, extract_requirements
from jobpilot.domain.salary import decode_salary, parse_salary_range
from jobpilot.domain.types import JDParsed

TITLE_RE = r"^\s*(?:岗位|职位)[:：]\s*(.+)$"
COMPANY_RE = r"^\s*(?:公司|企业)[:：]\s*(.+)$"
CITY_RE = r"^\s*(?:地点|城市|工作地点)[:：]\s*(.+)$"
SALARY_RE = r"^\s*(?:薪资|薪水)[:：]\s*(.+)$"


def _match_field(text: str, pattern: str) -> str:
    import re

    match = re.search(pattern, text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _snapshot(text: str, suffix: str, data_dir: str | Path) -> str:
    target_dir = Path(data_dir) / "jd"
    target_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    target = target_dir / f"jd-{digest}.{suffix}"
    target.write_text(text, encoding="utf-8")
    return str(target)


def parse_jd_text(text: str, data_dir: str | Path = "./data", source: str = "text") -> JDParsed:
    decoded = decode_salary(text)
    working = decoded.text if decoded.ok else text
    salary_raw = _match_field(working, SALARY_RE)
    salary_min, salary_max = parse_salary_range(salary_raw or working)
    req = extract_requirements(working)
    if salary_min is not None:
        req.salary_min = salary_min
        req.salary_max = salary_max
    responsibilities = [
        line.strip(" ·-•\t")
        for line in working.splitlines()
        if line.strip() and any(word in line for word in ("负责", "参与", "推动"))
    ]
    return JDParsed(
        title=_match_field(working, TITLE_RE),
        company=_match_field(working, COMPANY_RE),
        city=_match_field(working, CITY_RE),
        salary_raw=salary_raw,
        salary_min=req.salary_min,
        salary_max=req.salary_max,
        requirements=req,
        responsibilities=responsibilities[:10],
        soft_requirements=[line for line in working.splitlines() if "沟通" in line or "团队" in line][:5],
        recruit_type=req.recruit_type,
        skills=req.skills,
        jd_text=text,
        source=source,
        snapshot_path=_snapshot(text, "txt", data_dir),
        injection_detected=detect_injection(text),
    )


def parse_jd_pdf(path: str | Path, data_dir: str | Path = "./data") -> JDParsed:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    return parse_jd_text(text, data_dir=data_dir, source="pdf")


def parse_jd_link(url: str, data_dir: str | Path = "./data", timeout: float = 20.0) -> JDParsed:
    if not url.startswith(("https://", "http://")):
        raise ValueError("only http(s) link allowed")
    response = httpx.get(url, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    text = response.text
    snapshot = _snapshot(text, "html", data_dir)
    parsed = parse_jd_text(text, data_dir=data_dir, source="link")
    parsed.snapshot_path = snapshot
    return parsed


def parse_jd_image(path: str | Path, data_dir: str | Path = "./data") -> JDParsed:
    return parse_jd_text(
        f"[图片 JD 快照] {Path(path).name}", data_dir=data_dir, source="image"
    )
