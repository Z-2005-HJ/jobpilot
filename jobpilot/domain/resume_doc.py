"""简历工坊：结构化简历文档、模板/样式配置与导出映射。

对齐参考产品（小林简历）的数据模型：内容 JSON + 样式 JSON + 模板 ID，
用户只做三件事——选模板、填表单（实时预览）、导出 PDF。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from jobpilot.domain.types import ProfileView, ResumeBullet, ResumeSection, ResumeSpec

TemplateId = Literal[
    "classic",
    "dark-tech",
    "minimal-gray",
    "tag-black",
    "orange-clean",
    "super-blue",
]
FontFamily = Literal["system", "serif", "hei"]
Layout = Literal["left", "center"]


class TemplatePreset(BaseModel):
    id: TemplateId
    name: str
    desc: str
    accent: str
    layout: Layout = "left"
    dark: bool = False


TEMPLATE_PRESETS: dict[str, TemplatePreset] = {
    "classic": TemplatePreset(
        id="classic", name="经典蓝", desc="简洁专业，蓝色主调，适合大多数技术岗位", accent="#3B82F6"
    ),
    "dark-tech": TemplatePreset(
        id="dark-tech",
        name="深色科技",
        desc="橙色强调、标题下方横线，适合后端 / 架构师",
        accent="#F97316",
        dark=True,
    ),
    "minimal-gray": TemplatePreset(
        id="minimal-gray", name="极简灰", desc="纯黑白灰，信息密度高，适合资深工程师", accent="#6B7280"
    ),
    "tag-black": TemplatePreset(
        id="tag-black", name="标签黑", desc="深色标签章节标题，简洁大气，适合校招 / 社招", accent="#1F2328"
    ),
    "orange-clean": TemplatePreset(
        id="orange-clean", name="橙色简洁", desc="页顶橙色条 + 分节横线，贴近校招中文版式", accent="#F97316"
    ),
    "super-blue": TemplatePreset(
        id="super-blue", name="超级蓝", desc="大面积蓝色标题，突出姓名与求职意向", accent="#2563EB"
    ),
}

THEME_COLORS: list[str] = [
    "#3B82F6",
    "#F97316",
    "#059669",
    "#8B5CF6",
    "#EF4444",
    "#0EA5E9",
    "#6B7280",
    "#1F2328",
]

FONT_LABELS: dict[str, str] = {
    "system": "默认黑体",
    "serif": "宋体 / 衬线",
    "hei": "微软雅黑",
}


class ExtraField(BaseModel):
    label: str = ""
    value: str = ""


class BasicInfo(BaseModel):
    name: str = ""
    gender: str = ""
    birthday: str = ""
    age_show: bool = False
    work_years: str = ""
    education: str = ""
    target_role: str = ""
    phone: str = ""
    email: str = ""
    city: str = ""
    salary_expect: str = ""
    availability: str = ""
    political: str = ""
    extras: list[ExtraField] = Field(default_factory=list)


class EducationItem(BaseModel):
    school: str = ""
    major: str = ""
    degree: str = ""
    start: str = ""
    end: str = ""
    current: bool = False


class WorkItem(BaseModel):
    company: str = ""
    position: str = ""
    start: str = ""
    end: str = ""
    current: bool = False
    description: str = ""


class ProjectItem(BaseModel):
    name: str = ""
    role: str = ""
    start: str = ""
    end: str = ""
    current: bool = False
    description: str = ""


class CustomModule(BaseModel):
    id: str
    title: str = "自定义模块"
    content: str = ""


class ModuleState(BaseModel):
    key: str
    title: str = ""
    visible: bool = True


class ResumeDocStyle(BaseModel):
    template_id: TemplateId = "classic"
    theme_color: str = "#3B82F6"
    font_family: FontFamily = "system"
    font_scale: float = Field(default=0.95, ge=0.9, le=1.2)
    layout: Layout = "left"
    module_gap: int = Field(default=16, ge=0, le=40)
    line_height: float = Field(default=1.5, ge=1.0, le=2.5)
    padding_x: int = Field(default=24, ge=20, le=60)
    padding_y: int = Field(default=24, ge=10, le=60)


class ResumeDocContent(BaseModel):
    basic: BasicInfo = Field(default_factory=BasicInfo)
    educations: list[EducationItem] = Field(default_factory=list)
    works: list[WorkItem] = Field(default_factory=list)
    projects: list[ProjectItem] = Field(default_factory=list)
    skills: str = ""
    honors: str = ""
    summary: str = ""
    customs: list[CustomModule] = Field(default_factory=list)
    modules: list[ModuleState] = Field(default_factory=list)


class ResumeDocPayload(BaseModel):
    """保存请求体：前端整份文档 PUT 回来，边界处做 schema 校验。"""

    title: str = Field("我的简历", max_length=64)
    style: ResumeDocStyle = Field(default_factory=ResumeDocStyle)
    content: ResumeDocContent = Field(default_factory=ResumeDocContent)


DEFAULT_MODULES: list[tuple[str, str]] = [
    ("basic", "基本信息"),
    ("education", "教育背景"),
    ("work", "工作经历"),
    ("project", "项目经历"),
    ("skills", "专业技能"),
    ("honors", "荣誉证书"),
    ("summary", "自我评价"),
]


def default_modules() -> list[ModuleState]:
    return [ModuleState(key=key, title=title) for key, title in DEFAULT_MODULES]


def default_content(profile: ProfileView | None = None) -> ResumeDocContent:
    basic = BasicInfo()
    if profile is not None:
        basic = BasicInfo(
            name=profile.name,
            phone=profile.phone,
            email=profile.email,
            city=profile.city,
            target_role=profile.target_role,
            salary_expect=profile.salary_expect,
            availability=profile.availability,
            education=profile.education,
        )
    return ResumeDocContent(
        basic=basic,
        educations=[EducationItem()],
        works=[WorkItem()],
        projects=[ProjectItem()],
        modules=default_modules(),
    )


def default_style(template_id: str = "classic") -> ResumeDocStyle:
    preset = TEMPLATE_PRESETS.get(template_id, TEMPLATE_PRESETS["classic"])
    return ResumeDocStyle(template_id=preset.id, theme_color=preset.accent, layout=preset.layout)


def module_title(content: ResumeDocContent, key: str) -> str:
    for module in content.modules:
        if module.key == key:
            return module.title
    if key.startswith("custom:"):
        custom = _find_custom(content, key)
        return custom.title if custom is not None else "自定义模块"
    for default_key, title in DEFAULT_MODULES:
        if default_key == key:
            return title
    return key


def _find_custom(content: ResumeDocContent, key: str) -> CustomModule | None:
    custom_id = key.split(":", 1)[1] if ":" in key else ""
    for custom in content.customs:
        if custom.id == custom_id:
            return custom
    return None


def module_filled(content: ResumeDocContent, key: str) -> bool:
    """底部模块条的状态点：蓝点 = 已填写，灰点 = 未填写。"""
    if key == "basic":
        basic = content.basic
        return bool(basic.name or basic.phone or basic.email or basic.target_role)
    if key == "education":
        return any(item.school.strip() for item in content.educations)
    if key == "work":
        return any(item.company.strip() or item.description.strip() for item in content.works)
    if key == "project":
        return any(item.name.strip() or item.description.strip() for item in content.projects)
    if key == "skills":
        return bool(content.skills.strip())
    if key == "honors":
        return bool(content.honors.strip())
    if key == "summary":
        return bool(content.summary.strip())
    if key.startswith("custom:"):
        custom = _find_custom(content, key)
        return bool(custom and custom.content.strip())
    return False


def visible_modules(content: ResumeDocContent) -> list[ModuleState]:
    modules = content.modules or default_modules()
    for key, title in DEFAULT_MODULES:
        if not any(module.key == key for module in modules):
            modules.append(ModuleState(key=key, title=title))
    return [module for module in modules if module.visible]


def _lines(text: str) -> list[ResumeBullet]:
    return [ResumeBullet(text=line.strip()) for line in text.splitlines() if line.strip()]


def _period(start: str, end: str, current: bool) -> str:
    tail = "至今" if current else end
    if start and tail:
        return f"{start} - {tail}"
    return start or tail


def to_resume_spec(content: ResumeDocContent) -> ResumeSpec:
    """把工坊文档映射成渲染内核的 ResumeSpec（供 DOCX / PDF 导出与投递复用）。"""
    basic = content.basic
    sections: list[ResumeSection] = []
    summary = content.summary.strip()
    for module in visible_modules(content):
        key = module.key
        title = module.title or module_title(content, key)
        bullets: list[ResumeBullet] = []
        if key == "education":
            for edu in content.educations:
                if not (edu.school.strip() or edu.major.strip()):
                    continue
                head = " · ".join(part for part in (edu.school, edu.major, edu.degree) if part)
                period = _period(edu.start, edu.end, edu.current)
                bullets.append(ResumeBullet(text=f"{head}（{period}）" if period else head))
        elif key == "work":
            for job in content.works:
                if not (job.company.strip() or job.description.strip()):
                    continue
                head = " · ".join(part for part in (job.company, job.position) if part)
                period = _period(job.start, job.end, job.current)
                bullets.append(ResumeBullet(text=f"{head}（{period}）" if period else head))
                bullets.extend(_lines(job.description))
        elif key == "project":
            for proj in content.projects:
                if not (proj.name.strip() or proj.description.strip()):
                    continue
                head = " · ".join(part for part in (proj.name, proj.role) if part)
                period = _period(proj.start, proj.end, proj.current)
                bullets.append(ResumeBullet(text=f"{head}（{period}）" if period else head))
                bullets.extend(_lines(proj.description))
        elif key == "skills":
            bullets = _lines(content.skills)
        elif key == "honors":
            bullets = _lines(content.honors)
        elif key == "summary":
            summary = content.summary.strip()
            continue
        elif key.startswith("custom:"):
            custom = _find_custom(content, key)
            bullets = _lines(custom.content) if custom is not None else []
        if bullets:
            sections.append(ResumeSection(title=title, bullets=bullets))
    return ResumeSpec(
        name=basic.name,
        phone=basic.phone,
        email=basic.email,
        city=basic.city,
        target_role=basic.target_role,
        summary=summary,
        sections=sections,
    )
