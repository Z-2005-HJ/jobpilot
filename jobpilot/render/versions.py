"""简历版本管理：不可覆盖、区块级 diff、手改优先、可回滚（INV-09）。"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from jobpilot.db.base import session_scope
from jobpilot.db.models import ResumeVersion
from jobpilot.domain.types import JobView, ProfileView, ResumeBullet, ResumeSection, ResumeSpec
from jobpilot.llm.tasks import tailor_resume

SECTION_NAMES = ("个人简介", "工作经历", "项目经历", "教育背景", "专业技能", "证书荣誉")


class VersionDiff(BaseModel):
    base_version_id: str = ""
    target_version_id: str = ""
    added_sections: list[str] = Field(default_factory=list)
    removed_sections: list[str] = Field(default_factory=list)
    added_bullets: list[str] = Field(default_factory=list)
    removed_bullets: list[str] = Field(default_factory=list)
    changed_bullets: list[str] = Field(default_factory=list)


def _bullets(spec: ResumeSpec) -> dict[str, list[str]]:
    return {section.title: [bullet.text for bullet in section.bullets] for section in spec.sections}


def diff_versions(base_version_id: str, target_version_id: str) -> VersionDiff:
    base = load_spec(base_version_id)
    target = load_spec(target_version_id)
    base_map = _bullets(base)
    target_map = _bullets(target)
    added_sections = [name for name in target_map if name not in base_map]
    removed_sections = [name for name in base_map if name not in target_map]
    added_bullets: list[str] = []
    removed_bullets: list[str] = []
    changed_bullets: list[str] = []
    for name in target_map:
        old = base_map.get(name, [])
        new = target_map[name]
        added_bullets.extend([text for text in new if text not in old])
        removed_bullets.extend([text for text in old if text not in new])
        if old and new and old != new and not added_bullets and not removed_bullets:
            changed_bullets.append(name)
    return VersionDiff(
        base_version_id=base_version_id,
        target_version_id=target_version_id,
        added_sections=added_sections,
        removed_sections=removed_sections,
        added_bullets=added_bullets,
        removed_bullets=removed_bullets,
        changed_bullets=changed_bullets,
    )


def load_version(version_id: str) -> ResumeVersion:
    with session_scope() as session:
        row = session.get(ResumeVersion, version_id)
        if row is None:
            raise ValueError(f"version not found: {version_id}")
        return row


def load_spec(version_id: str) -> ResumeSpec:
    row = load_version(version_id)
    return ResumeSpec.model_validate(json.loads(row.spec_json or "{}"))


def create_version(
    job_id: str | None,
    spec: ResumeSpec,
    template_id: str = "classic-single",
    *,
    base_version_id: str | None = None,
    source_of_edit: str = "ai",
) -> str:
    with session_scope() as session:
        row = ResumeVersion(
            job_id=job_id,
            template_id=template_id,
            style_json="{}",
            spec_json=spec.model_dump_json(),
            base_version_id=base_version_id,
            source_of_edit=source_of_edit,
        )
        session.add(row)
        session.flush()
        return row.id


def save_human_edit(version_id: str, section_title: str, bullets: list[ResumeBullet]) -> str:
    """用户手写内容：以当前稿为基准，只替换指定区块。"""
    if section_title not in SECTION_NAMES:
        raise ValueError(f"unknown section: {section_title}")
    base = load_spec(version_id)
    sections: list[ResumeSection] = []
    replaced = False
    for section in base.sections:
        if section.title == section_title:
            sections.append(ResumeSection(title=section_title, bullets=bullets))
            replaced = True
        else:
            sections.append(section)
    if not replaced:
        sections.append(ResumeSection(title=section_title, bullets=bullets))
    updated = base.model_copy(update={"sections": sections})
    return create_version(
        base.job_id,
        updated,
        base.template_id,
        base_version_id=version_id,
        source_of_edit="human",
    )


def revise(version_id: str, instruction: str, gateway: Any = None, trace_id: str = "") -> str:
    """区块级改稿：只重写被点名区块，其余（含手改）原样保留。"""
    current = load_spec(version_id)
    target = next((name for name in SECTION_NAMES if name in instruction), "")
    if not target:
        raise ValueError("请指明要修改的区块（工作经历/项目经历/教育背景等）")
    profile = ProfileView(name=current.name, phone=current.phone, email=current.email, city=current.city)
    job = JobView(id=current.job_id or "", title=current.target_role, company="", jd_text="")
    revised = tailor_resume(job, profile, [], base_spec=current, gateway=gateway, trace_id=trace_id or f"revise:{version_id}")
    revised_section = next((section for section in revised.sections if section.title == target), None)
    if revised_section is None:
        raise ValueError(f"改稿结果缺少区块：{target}")
    merged: list[ResumeSection] = []
    for section in current.sections:
        merged.append(revised_section if section.title == target else section)
    if not any(section.title == target for section in current.sections):
        merged.append(revised_section)
    updated = current.model_copy(update={"sections": merged})
    return create_version(
        current.job_id,
        updated,
        current.template_id,
        base_version_id=version_id,
        source_of_edit="ai",
    )


def rollback(version_id: str) -> ResumeSpec:
    """回滚 = 以历史版本生成新版本指针，不修改任何历史记录。"""
    spec = load_spec(version_id)
    create_version(spec.job_id, spec, spec.template_id, base_version_id=version_id, source_of_edit="human")
    return spec
