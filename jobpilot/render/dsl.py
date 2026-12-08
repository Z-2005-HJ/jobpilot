"""模板 DSL：页面 / 边距 / 栅格 / 字号阶梯 / 配色 / 区块顺序。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class StylePreset(BaseModel):
    font_family: str = "SimSun"
    base_font_size: float = 10.5
    line_spacing_pt: float = 14.0
    accent_color: str = "#1F3A5F"
    heading_scale: float = 1.25


class TemplateDSL(BaseModel):
    template_id: str
    name: str
    columns: int = 1
    page_width_mm: float = 210.0
    page_height_mm: float = 297.0
    margin_top_mm: float = 18.0
    margin_bottom_mm: float = 18.0
    margin_left_mm: float = 20.0
    margin_right_mm: float = 20.0
    section_order: list[str] = Field(
        default_factory=lambda: ["summary", "work", "project", "education", "skill", "certificate"]
    )
    body_font_size: float = 10.5
    line_spacing_pt: float = 14.0


TEMPLATES: dict[str, TemplateDSL] = {
    "classic-single": TemplateDSL(
        template_id="classic-single",
        name="经典单栏",
        columns=1,
    ),
    "modern-double": TemplateDSL(
        template_id="modern-double",
        name="现代双栏",
        columns=2,
        margin_left_mm=16,
        margin_right_mm=16,
        body_font_size=10.0,
        line_spacing_pt=13.5,
    ),
    "fresh-grad": TemplateDSL(
        template_id="fresh-grad",
        name="应届单页",
        columns=1,
        margin_top_mm=14,
        margin_bottom_mm=14,
        margin_left_mm=16,
        margin_right_mm=16,
        section_order=["education", "skill", "certificate", "project", "work", "summary"],
        body_font_size=10.0,
        line_spacing_pt=13.0,
    ),
}

STYLE_PRESETS: dict[str, StylePreset] = {
    "navy": StylePreset(font_family="SimSun", accent_color="#1F3A5F"),
    "slate": StylePreset(font_family="Microsoft YaHei", accent_color="#334155"),
    "ink": StylePreset(font_family="Arial", accent_color="#111827"),
    "warm": StylePreset(font_family="SimSun", accent_color="#7C2D12"),
}

FONT_WHITELIST = [
    "SimSun",
    "Microsoft YaHei",
    "Arial",
    "Times New Roman",
    "Calibri",
    "STSong-Light",
    "Helvetica",
]


def get_template(template_id: str) -> TemplateDSL:
    if template_id not in TEMPLATES:
        raise ValueError(f"unknown template: {template_id}")
    return TEMPLATES[template_id]


def get_style(style_id: str = "navy") -> StylePreset:
    if style_id not in STYLE_PRESETS:
        raise ValueError(f"unknown style: {style_id}")
    return STYLE_PRESETS[style_id]
