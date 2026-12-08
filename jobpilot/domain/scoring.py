"""可解释评分：模型只给分项，总分唯一来源是程序求和 + 封顶（INV-03）。"""

from __future__ import annotations

from jobpilot.domain.types import (
    Cap,
    DimensionName,
    DimensionScore,
    RequirementExplanation,
    ScoreDraft,
    ScoreTrace,
)

DIMENSION_ORDER: tuple[DimensionName, ...] = ("hard", "skill", "experience", "project", "potential")
DIMENSION_MAX = 20.0
TOTAL_MAX = 100


def _find_dimension(draft: ScoreDraft, name: DimensionName) -> DimensionScore:
    for dim in draft.dimensions:
        if dim.name == name:
            return dim
    return DimensionScore(name=name, score=0.0)


def compute_caps(draft: ScoreDraft) -> tuple[list[Cap], int]:
    """封顶规则：硬性要求未命中、核心维度全 miss、无证据扣分。"""
    caps: list[Cap] = []
    dims = {dim.name: dim for dim in draft.dimensions}

    hard = dims.get("hard")
    if hard is not None and any(ev.verdict == "miss" for ev in hard.evidence):
        caps.append(Cap(code="HARD_REQUIREMENT_MISS", reason="硬性条件未命中", cap_value=59))

    for name, dim in dims.items():
        if dim.evidence and all(ev.verdict == "miss" for ev in dim.evidence):
            if name == "hard" and len(dim.evidence) < 2:
                continue
            caps.append(
                Cap(
                    code=f"DIMENSION_ALL_MISS_{name.upper()}",
                    reason=f"{name} 维度全部未命中",
                    cap_value=49,
                    severity="critical",
                )
            )

    miss_count = sum(1 for dim in draft.dimensions for ev in dim.evidence if ev.verdict == "miss")
    if miss_count >= 3:
        caps.append(Cap(code="MULTIPLE_MISSES", reason="未命中要求 ≥3 条", cap_value=69))

    if not draft.dimensions or any(not dim.evidence for dim in draft.dimensions):
        caps.append(Cap(code="NO_EVIDENCE", reason="存在无证据维度", cap_value=60))

    for dim in draft.dimensions:
        for ev in dim.evidence:
            if ev.verdict in ("miss", "partial") and not ev.jd_text.strip():
                caps.append(
                    Cap(code="ORPHAN_PENALTY", reason="扣分缺少 JD 原文证据", cap_value=50, severity="critical")
                )
                return caps, 1
    return caps, 0


def total_score(trace: ScoreTrace) -> int:
    """程序求和 + 封顶，忽略任何模型自报总分。"""
    names = {dim.name for dim in trace.dimensions}
    raw = 0.0
    for name in DIMENSION_ORDER:
        dim = next((d for d in trace.dimensions if d.name == name), None)
        if dim is None or name not in names:
            continue
        score = max(0.0, min(dim.score, dim.max_score, DIMENSION_MAX))
        raw += score
    total = max(0, min(int(round(raw)), TOTAL_MAX))
    cap_values = [cap.cap_value for cap in trace.caps]
    if cap_values:
        total = min(total, min(cap_values))
    return total


def build_trace(job_id: str, draft: ScoreDraft) -> ScoreTrace:
    caps, orphan = compute_caps(draft)
    trace = ScoreTrace(
        job_id=job_id,
        schema_version="v1",
        prompt_version=draft.prompt_version,
        dimensions=draft.dimensions,
        caps=caps,
        orphan_penalty=orphan,
        needs_recheck=orphan > 0,
    )
    trace.total = total_score(trace)
    return trace


def explain(trace: ScoreTrace, fact_texts: dict[str, str] | None = None) -> list[RequirementExplanation]:
    """三段式解释：JD 原文 / 命中事实 / 理由 + 怎么补。"""
    fact_texts = fact_texts or {}
    out: list[RequirementExplanation] = []
    for dim in trace.dimensions:
        for ev in dim.evidence:
            how = ""
            if ev.verdict != "hit":
                how = "补充一条可量化的事实条目，或在简历中明确对应经历" if ev.verdict == "miss" else "补充量化结果与个人贡献"
            out.append(
                RequirementExplanation(
                    dimension=dim.name,
                    verdict=ev.verdict,
                    jd_text=ev.jd_text,
                    fact_id=ev.fact_id,
                    fact_text=fact_texts.get(ev.fact_id or "", ""),
                    reason=ev.reason,
                    how_to_fill=how,
                )
            )
    return out


def cap_reasons(trace: ScoreTrace) -> list[str]:
    return [f"{cap.code}: {cap.reason}（封顶 {cap.cap_value}）" for cap in trace.caps]
