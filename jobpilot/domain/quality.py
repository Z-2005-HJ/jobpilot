"""简历质量检查：量化、动词、空话、段长、页数（REQ-S4-06 / F-17）。"""

from __future__ import annotations

import math
import re

from jobpilot.domain.types import QualityIssue, ResumeSpec

WEAK_VERBS = ("负责", "参与", "协助", "帮助", "跟进")
FILLER_WORDS = ("等等", "一些", "相关", "各类", "各种", "有效地", "成功地")
DIGIT_RE = re.compile(r"\d")


def check_quality(spec: ResumeSpec) -> list[QualityIssue]:
    issues: list[QualityIssue] = []
    total_lines = 6 + len(spec.summary) // 40
    for section in spec.sections:
        total_lines += 1
        for bullet in section.bullets:
            text = bullet.text
            total_lines += max(1, math.ceil(len(text) / 40))
            if not DIGIT_RE.search(text):
                issues.append(QualityIssue(code="no_metric", message="缺少量化数据", location=text[:40]))
            if text.startswith(WEAK_VERBS):
                issues.append(QualityIssue(code="weak_verb", message="动词偏弱，建议改为动作+结果", location=text[:40]))
            for word in FILLER_WORDS:
                if word in text:
                    issues.append(QualityIssue(code="filler", message=f"空话词：{word}", location=text[:40]))
                    break
            if len(text) > 120:
                issues.append(QualityIssue(code="long_paragraph", message="段落过长，建议拆分", location=text[:40]))
    if total_lines > 52:
        issues.append(
            QualityIssue(
                code="page_overflow",
                message=f"估算 {total_lines} 行，超过一页；建议删减低相关项目",
                severity="block",
                location="document",
            )
        )
    return issues


def compress_suggestions(spec: ResumeSpec, max_keep: int = 4) -> list[str]:
    """超页压缩建议：给出删减候选 + 理由。"""
    candidates: list[str] = []
    for section in spec.sections:
        for bullet in section.bullets:
            if not DIGIT_RE.search(bullet.text):
                candidates.append(f"删除/合并：{bullet.text[:30]}（缺少量化结果，信息密度低）")
    for section in spec.sections:
        ordered = sorted(section.bullets, key=lambda b: len(b.text), reverse=True)
        for bullet in ordered[1:]:
            candidates.append(f"压缩：{bullet.text[:30]}（与同区块内容重叠，可缩为一句）")
    seen: list[str] = []
    for item in candidates:
        if item not in seen:
            seen.append(item)
    return seen[:max_keep]
