"""简历工坊：文档模型、导出映射与 Web 编辑器 API。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from jobpilot.domain.resume_doc import (
    ResumeDocContent,
    ResumeDocPayload,
    default_content,
    default_style,
    module_filled,
    to_resume_spec,
)
from jobpilot.domain.types import ProfileView


def test_default_content_prefills_profile_and_modules() -> None:
    profile = ProfileView(name="王小明", phone="13800000000", target_role="Python 后端")
    content = default_content(profile)
    assert content.basic.name == "王小明"
    assert content.basic.target_role == "Python 后端"
    assert [module.key for module in content.modules][:3] == ["basic", "education", "work"]
    assert len(content.educations) == 1


def test_module_filled_and_spec_mapping() -> None:
    content = ResumeDocContent(
        basic={"name": "王小明", "phone": "13800000000", "city": "上海", "target_role": "后端工程师"},
        educations=[{"school": "某某大学", "major": "计算机", "degree": "本科", "start": "2016.09", "end": "2020.06"}],
        works=[{"company": "某科技", "position": "后端开发", "start": "2020.07", "current": True, "description": "重构订单系统\nP99 降低 80%"}],
        skills="Python：熟悉 FastAPI",
        summary="5 年服务端经验",
        modules=[
            {"key": "basic", "title": "基本信息"},
            {"key": "education", "title": "教育背景"},
            {"key": "work", "title": "工作经历"},
            {"key": "skills", "title": "专业技能"},
            {"key": "summary", "title": "自我评价"},
            {"key": "honors", "title": "荣誉证书", "visible": False},
        ],
    )
    assert module_filled(content, "education")
    assert not module_filled(content, "honors")
    spec = to_resume_spec(content)
    assert spec.name == "王小明"
    assert spec.summary == "5 年服务端经验"
    titles = [section.title for section in spec.sections]
    assert titles == ["教育背景", "工作经历", "专业技能"]
    work_bullets = spec.sections[1].bullets
    assert work_bullets[0].text == "某科技 · 后端开发（2020.07 - 至今）"
    assert any("P99" in bullet.text for bullet in work_bullets)


def test_style_bounds_are_validated() -> None:
    style = default_style("dark-tech")
    assert style.template_id == "dark-tech"
    assert style.theme_color == "#F97316"
    try:
        ResumeDocPayload(style={"font_scale": 2.0})  # type: ignore[arg-type]
    except ValueError:
        pass
    else:  # pragma: no cover - 边界校验必须生效
        raise AssertionError("font_scale 超出范围应当校验失败")


def test_studio_web_flow(db: Path) -> None:
    from jobpilot.web.app import app

    with TestClient(app) as client:
        created = client.post(
            "/studio/new",
            data={"template_id": "dark-tech", "title": "独特标题XYZ"},
            follow_redirects=False,
        )
        assert created.status_code == 303
        location = created.headers["location"]
        doc_id = location.rsplit("/", 1)[-1]

        editor = client.get(location)
        assert editor.status_code == 200
        assert "简历工坊" in editor.text
        assert "独特标题XYZ" in editor.text
        assert "深色科技" in editor.text

        listing = client.get("/studio")
        assert listing.status_code == 200
        assert "独特标题XYZ" in listing.text
        assert "模板库" in listing.text

        payload = {
            "title": "保存后的简历",
            "style": {"template_id": "minimal-gray", "theme_color": "#6B7280", "font_scale": 1.0},
            "content": {"basic": {"name": "王小明", "target_role": "后端工程师"}},
        }
        saved = client.put(f"/api/studio/{doc_id}", json=payload)
        assert saved.status_code == 200
        assert saved.json()["ok"] is True

        reloaded = client.get(location)
        assert "王小明" in reloaded.text
        assert "保存后的简历" in reloaded.text

        invalid = client.put(f"/api/studio/{doc_id}", json={"style": {"template_id": "not-a-template"}})
        assert invalid.status_code == 422

        duplicated = client.post(f"/studio/{doc_id}/duplicate", follow_redirects=False)
        assert duplicated.status_code == 303
        assert client.get("/studio").text.count("保存后的简历") >= 2

        deleted = client.post(f"/studio/{doc_id}/delete", follow_redirects=False)
        assert deleted.status_code == 303
        assert "保存后的简历 副本" in client.get("/studio").text
