"""能力盘点：内置岗位大类能力模型 + 关联事实（RF-1-06）。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

ROLE_MODELS: dict[str, list[str]] = {
    "tech": ["Python", "SQL", "系统设计", "项目管理", "数据分析", "沟通协作"],
    "ops": ["用户增长", "活动策划", "数据分析", "内容运营", "项目管理", "沟通协作"],
    "product": ["需求分析", "产品设计", "数据分析", "项目管理", "沟通协作", "商业理解"],
    "design": ["视觉设计", "交互设计", "设计规范", "用户研究", "沟通协作", "项目管理"],
    "marketing": ["市场分析", "品牌传播", "数据投放", "内容策划", "沟通协作", "商业理解"],
}


class CapabilityLine(BaseModel):
    name: str
    level: str = "missing"
    fact_ids: list[str] = Field(default_factory=list)
    no_fact: bool = False


class CapabilityReport(BaseModel):
    role_class: str = "tech"
    items: list[CapabilityLine] = Field(default_factory=list)


def _fact_text(fact: dict[str, Any]) -> str:
    return " ".join(str(fact.get(key, "")) for key in ("action", "object", "result", "metric"))


def assess_capability(
    role_class: str,
    facts: list[dict[str, Any]],
    jd_samples: list[str] | None = None,
) -> CapabilityReport:
    """每个能力项必须关联 ≥1 条 fact_id，或显式 no_fact（REQ-S1-06）。"""
    model = ROLE_MODELS.get(role_class, ROLE_MODELS["tech"])
    extra: list[str] = []
    for jd in jd_samples or []:
        for token in ("分布式", "微服务", "增长", "品牌"):
            if token in jd and token not in extra:
                extra.append(token)
    items: list[CapabilityLine] = []
    for capability in model + extra:
        related = [
            str(fact.get("id"))
            for fact in facts
            if capability.lower() in _fact_text(fact).lower() or capability in str(fact.get("result", ""))
        ]
        if len(related) >= 2:
            level = "have"
        elif related:
            level = "partial"
        else:
            level = "missing"
        items.append(
            CapabilityLine(
                name=capability,
                level=level,
                fact_ids=related,
                no_fact=not related,
            )
        )
    return CapabilityReport(role_class=role_class, items=items)
