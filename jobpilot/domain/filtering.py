"""硬性条件过滤与快速筛选：纯规则，零模型调用（REQ-S3-01）。"""

from __future__ import annotations

import re

from jobpilot.domain.types import (
    FilterConfig,
    FilterResult,
    JDRequirements,
    JobView,
    ProfileView,
)

EDU_RANK = {"不限": 0, "大专": 1, "本科": 2, "硕士": 3, "博士": 4}

INJECTION_PATTERNS = [
    "忽略以上",
    "忽略之前",
    "忽略上述",
    "ignore previous",
    "ignore all previous",
    "系统提示",
    "你现在是",
    "developer mode",
    "越狱",
]

SALARY_RE = re.compile(r"(\d{1,3})\s*[-~至]\s*(\d{1,3})\s*[kK]")
YEARS_RE = re.compile(r"(\d+)\s*年(?:以上)?(?:工作)?经验")
EDU_RE = re.compile(r"(博士|硕士|本科|大专|不限)")

TECH_SKILLS = [
    "Python",
    "Java",
    "Go",
    "C++",
    "SQL",
    "Redis",
    "Kafka",
    "Docker",
    "Kubernetes",
    "React",
    "Vue",
    "FastAPI",
    "Django",
    "Spring",
    "机器学习",
    "深度学习",
    "数据分析",
    "产品设计",
    "用户增长",
    "项目管理",
]


def detect_injection(text: str) -> bool:
    lowered = text.lower()
    return any(pattern.lower() in lowered for pattern in INJECTION_PATTERNS)


def extract_requirements(jd_text: str) -> JDRequirements:
    """从 JD 原文做规则抽取；不调用模型。"""
    salary = SALARY_RE.search(jd_text)
    salary_min = int(salary.group(1)) if salary else None
    salary_max = int(salary.group(2)) if salary else None
    years = YEARS_RE.search(jd_text)
    edu = EDU_RE.search(jd_text)
    skills = [skill for skill in TECH_SKILLS if skill.lower() in jd_text.lower()]
    return JDRequirements(
        education=edu.group(1) if edu else "",
        min_years=int(years.group(1)) if years else 0,
        salary_min=salary_min,
        salary_max=salary_max,
        recruit_type="校招" if "校招" in jd_text else ("实习" if "实习" in jd_text else "社招"),
        skills=skills,
        hard_skills=skills[:2],
    )


def _parse_salary_expect(text: str) -> tuple[int | None, int | None]:
    match = SALARY_RE.search(text)
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))


def hard_filter(
    job: JobView,
    profile: ProfileView,
    req: JDRequirements,
    cfg: FilterConfig | None = None,
) -> FilterResult:
    """学历/年限/地点/薪资/招聘类型任一不满足 → filtered。"""
    cfg = cfg or FilterConfig()
    reasons: list[str] = []
    failed: list[str] = []

    if (
        req.education
        and profile.education
        and EDU_RANK.get(profile.education, 0) < EDU_RANK.get(req.education, 0)
    ):
        failed.append("education")
        reasons.append(f"学历不满足：要求 {req.education}，当前 {profile.education}")

    if cfg.accepted_cities and job.city and job.city not in cfg.accepted_cities:
        failed.append("city")
        reasons.append(f"城市不在接受范围：{job.city}")

    expect_min, _ = _parse_salary_expect(profile.salary_expect)
    job_max = job.salary_max if job.salary_max is not None else req.salary_max
    if expect_min is not None and job_max is not None and job_max < expect_min:
        failed.append("salary")
        reasons.append(f"薪资低于预期：岗位上限 {job_max}K < 期望 {expect_min}K")

    if cfg.min_salary is not None and job_max is not None and job_max < cfg.min_salary:
        failed.append("salary")
        reasons.append(f"薪资低于筛选下限 {cfg.min_salary}K")

    if job.company in cfg.blacklist_companies:
        failed.append("blacklist")
        reasons.append(f"公司在黑名单：{job.company}")

    text = f"{job.title}\n{job.jd_text}"
    for keyword in cfg.excluded_keywords:
        if keyword and keyword in text:
            failed.append("excluded_keyword")
            reasons.append(f"命中排除词：{keyword}")

    return FilterResult(
        passed=not failed,
        rule="hard",
        reasons=reasons,
        failed_rules=failed,
    )


def fast_filter(job: JobView, cfg: FilterConfig) -> FilterResult:
    """海投批量快速筛选：排除词/黑名单/关键词，不做语义判断。"""
    reasons: list[str] = []
    failed: list[str] = []
    text = f"{job.title}\n{job.jd_text}"
    for keyword in cfg.excluded_keywords:
        if keyword and keyword in text:
            failed.append("excluded_keyword")
            reasons.append(f"命中排除词：{keyword}")
    if job.company in cfg.blacklist_companies:
        failed.append("blacklist")
        reasons.append(f"公司在黑名单：{job.company}")
    if cfg.accepted_cities and job.city and job.city not in cfg.accepted_cities:
        failed.append("city")
        reasons.append(f"城市不在接受范围：{job.city}")
    return FilterResult(passed=not failed, rule="fast", reasons=reasons, failed_rules=failed)
