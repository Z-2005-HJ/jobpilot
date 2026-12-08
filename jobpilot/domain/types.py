"""跨层共享的 Pydantic 契约（边界模型一律不裸 dict）。"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["hit", "partial", "miss"]
DimensionName = Literal["hard", "skill", "experience", "project", "potential"]


class SourceRef(BaseModel):
    file: str = ""
    page: int = 1
    char_start: int = 0
    char_end: int = 0
    snippet: str = ""


class ParsedBlock(BaseModel):
    page: int = 1
    char_span: tuple[int, int] = (0, 0)
    source_text: str = ""
    status: Literal["text", "vision", "needs_manual"] = "text"
    section: str = ""


class FactDraft(BaseModel):
    module: str = "work"
    action: str = ""
    object: str = ""
    scale: str = ""
    period: str = ""
    result: str = ""
    metric: str = ""
    source_ref: SourceRef = Field(default_factory=SourceRef)
    extraction: Literal["text", "vision", "manual"] = "text"


class ParsedResume(BaseModel):
    file: str = ""
    blocks: list[ParsedBlock] = Field(default_factory=list)
    sections: dict[str, list[str]] = Field(default_factory=dict)
    facts: list[FactDraft] = Field(default_factory=list)
    needs_manual_count: int = 0
    success_rate: float = 0.0


class JDRequirements(BaseModel):
    education: str = ""
    min_years: int = 0
    cities: list[str] = Field(default_factory=list)
    salary_min: int | None = None
    salary_max: int | None = None
    recruit_type: str = ""
    skills: list[str] = Field(default_factory=list)
    hard_skills: list[str] = Field(default_factory=list)


class JDParsed(BaseModel):
    title: str = ""
    company: str = ""
    city: str = ""
    salary_raw: str = ""
    salary_min: int | None = None
    salary_max: int | None = None
    requirements: JDRequirements = Field(default_factory=JDRequirements)
    responsibilities: list[str] = Field(default_factory=list)
    soft_requirements: list[str] = Field(default_factory=list)
    recruit_type: str = ""
    skills: list[str] = Field(default_factory=list)
    jd_text: str = ""
    source: str = "text"
    snapshot_path: str = ""
    injection_detected: bool = False


class ProfileView(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""
    city: str = ""
    target_role: str = ""
    salary_expect: str = ""
    availability: str = ""
    education: str = ""


class JobView(BaseModel):
    id: str = ""
    title: str = ""
    company: str = ""
    city: str = ""
    salary_raw: str = ""
    salary_min: int | None = None
    salary_max: int | None = None
    jd_text: str = ""
    track: str = "premium"


class FilterConfig(BaseModel):
    excluded_keywords: list[str] = Field(default_factory=lambda: ["外包", "驻场", "单休"])
    blacklist_companies: list[str] = Field(default_factory=list)
    accepted_cities: list[str] = Field(default_factory=list)
    min_salary: int | None = None


class FilterResult(BaseModel):
    passed: bool = True
    rule: str = "hard"
    reasons: list[str] = Field(default_factory=list)
    failed_rules: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    jd_text: str = ""
    fact_id: str | None = None
    verdict: Verdict = "miss"
    reason: str = ""


class DimensionScore(BaseModel):
    name: DimensionName
    score: float = 0.0
    max_score: float = 20.0
    evidence: list[Evidence] = Field(default_factory=list)


class ScoreDraft(BaseModel):
    """模型只允许返回分项与证据；total 由程序计算。"""

    dimensions: list[DimensionScore] = Field(default_factory=list)
    model_reported_total: int | None = None
    prompt_version: str = "score@v1"


class Cap(BaseModel):
    code: str
    reason: str
    cap_value: int
    severity: str = "major"


class ScoreTrace(BaseModel):
    job_id: str = ""
    schema_version: str = "v1"
    prompt_version: str = "score@v1"
    dimensions: list[DimensionScore] = Field(default_factory=list)
    caps: list[Cap] = Field(default_factory=list)
    total: int = 0
    orphan_penalty: int = 0
    needs_recheck: bool = False


class RequirementExplanation(BaseModel):
    dimension: str
    verdict: Verdict
    jd_text: str
    fact_id: str | None = None
    fact_text: str = ""
    reason: str = ""
    how_to_fill: str = ""


class ResumeBullet(BaseModel):
    text: str = ""
    fact_ids: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)


class ResumeSection(BaseModel):
    title: str = ""
    bullets: list[ResumeBullet] = Field(default_factory=list)


class ResumeSpec(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""
    city: str = ""
    target_role: str = ""
    summary: str = ""
    sections: list[ResumeSection] = Field(default_factory=list)
    job_id: str | None = None
    template_id: str = "classic-single"


class FactCheckIssue(BaseModel):
    sentence: str = ""
    reason: str = ""
    severity: str = "block"


class FactCheckReport(BaseModel):
    passed: bool = True
    total_sentences: int = 0
    unverified: list[FactCheckIssue] = Field(default_factory=list)
    pass_rate: float = 1.0


class QualityIssue(BaseModel):
    code: str
    message: str
    severity: str = "warn"
    location: str = ""


class GateDecision(BaseModel):
    allowed: bool = True
    gate: str = ""
    reason: str = ""
    checked: list[str] = Field(default_factory=list)
    risk_locked: bool = False


class SlotQuestion(BaseModel):
    slot: str
    question: str
    options: list[str] = Field(default_factory=lambda: ["没有/不记得"])


class InboundClass(str, Enum):
    HR_REPLY = "hr_reply"
    SYSTEM = "system"
    REJECTION = "rejection"
    NEEDS_RESUME = "needs_resume"


class InboundMessageView(BaseModel):
    conversation_id: str = ""
    company: str = ""
    hr_name: str = ""
    text: str = ""
    direction: Literal["in", "out"] = "in"
    received_at: str = ""


class MatchResult(BaseModel):
    matched: bool = False
    job_id: str | None = None
    reason: str = ""


class TransitionProposalView(BaseModel):
    id: str = ""
    job_id: str = ""
    from_status: str = ""
    to_status: str = ""
    reason: str = ""
    status: str = "proposed"


class Question(BaseModel):
    text: str = ""
    tags: list[str] = Field(default_factory=list)
    fact_ids: list[str] = Field(default_factory=list)
    jd_ref: str = ""
    round: int = 1


class PrepPackView(BaseModel):
    job_id: str = ""
    round: int = 1
    company_background: str = ""
    requirement_repeat: list[str] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    match_points: list[str] = Field(default_factory=list)
    questions_to_ask: list[str] = Field(default_factory=list)


class TurnAnalysis(BaseModel):
    star_missing: list[str] = Field(default_factory=list)
    has_metrics: bool = False
    logic_gap: bool = False
    followup_needed: bool = True


class NamedScore(BaseModel):
    name: str
    score: float = 0.0
    max_score: float = 20.0
    evidence: list[Evidence] = Field(default_factory=list)


class InterviewReportView(BaseModel):
    session_id: str = ""
    dimensions: list[NamedScore] = Field(default_factory=list)
    total: int = 0
    per_question: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class HandoffCard(BaseModel):
    job_id: str = ""
    round: int = 1
    focus: list[str] = Field(default_factory=list)
    asked: list[str] = Field(default_factory=list)
    tokens: int = 0
    latency_ms: float = 0.0


class TaskItem(BaseModel):
    kind: str
    title: str
    source_id: str
    source_type: str
    priority: int = 1


class FunnelReport(BaseModel):
    track: str = "premium"
    applied: int = 0
    replied: int = 0
    interview: int = 0
    offer: int = 0
    conversion: dict[str, float] = Field(default_factory=dict)


class WeeklyReport(BaseModel):
    week: str = ""
    premium: FunnelReport = Field(default_factory=FunnelReport)
    volume: FunnelReport = Field(default_factory=FunnelReport)
    resume_edits: int = 0
    next_week_todos: list[str] = Field(default_factory=list)


class ReconcileReport(BaseModel):
    ok: bool = True
    expected: dict[str, int] = Field(default_factory=dict)
    actual: dict[str, int] = Field(default_factory=dict)
    diff: dict[str, int] = Field(default_factory=dict)
