"""S4 定制简历：禁增事实、逐句校验、手改优先、版本、质量、成本归因。"""

from __future__ import annotations

from pathlib import Path

import pytest

from jobpilot.db.base import session_scope
from jobpilot.db.models import LlmCall
from jobpilot.domain.errors import UnconfirmedFactError
from jobpilot.domain.factcheck import assert_no_new_facts, verify_facts
from jobpilot.domain.quality import check_quality, compress_suggestions
from jobpilot.domain.types import JobView, ProfileView, ResumeBullet, ResumeSection, ResumeSpec
from jobpilot.llm.gateway import Gateway
from jobpilot.llm.tasks import tailor_resume
from jobpilot.render.versions import (
    create_version,
    diff_versions,
    load_spec,
    revise,
    save_human_edit,
)
from tests.helpers import add_fact


def _base_spec(fact_id: str) -> ResumeSpec:
    return ResumeSpec(
        name="林晓",
        phone="13800001111",
        email="linxiao@example.com",
        city="上海",
        target_role="Python 后端工程师",
        sections=[
            ResumeSection(
                title="项目经历",
                bullets=[ResumeBullet(text="主导支付结算系统重构，日均处理 200 万订单，支付成功率提升 18%", fact_ids=[fact_id])],
            ),
            ResumeSection(
                title="工作经历",
                bullets=[ResumeBullet(text="主导支付结算系统重构，支付成功率提升 18%", fact_ids=[fact_id])],
            ),
        ],
    )


@pytest.mark.REQ_S4_01
def test_tailor_only_reorders_allowed_facts(db: Path) -> None:
    fact_id = add_fact()
    spec = tailor_resume(
        JobView(id="j1", title="Python", company="A", jd_text="要求 Python"),
        ProfileView(name="林"),
        [{"id": fact_id, "action": "主导", "object": "支付系统", "result": "成功率提升 18%", "confirmed": True}],
        gateway=Gateway(),
    )
    assert spec.sections
    assert_no_new_facts(spec, {fact_id})
    with pytest.raises(UnconfirmedFactError):
        assert_no_new_facts(spec, set())


@pytest.mark.REQ_S4_02
def test_fact_check_blocks_ungrounded_and_fabricated(db: Path) -> None:
    fact_id = add_fact()
    spec = _base_spec(fact_id)
    report = verify_facts(spec, [{"id": fact_id, "confirmed": True, "action": "主导", "object": "支付结算系统重构", "scale": "日均处理 200 万订单", "result": "支付成功率提升 18%", "metric": "18%"}])
    assert report.passed
    spec.sections[0].bullets[0].fact_ids = []
    assert not verify_facts(spec, [{"id": fact_id, "confirmed": True}]).passed
    spec.sections[0].bullets[0] = ResumeBullet(text="主导支付系统重构，营收提升 300%", fact_ids=[fact_id])
    blocked = verify_facts(spec, [{"id": fact_id, "confirmed": True, "action": "主导", "object": "支付系统", "result": "成功率提升 18%", "metric": "18%"}])
    assert not blocked.passed


@pytest.mark.REQ_S4_03
@pytest.mark.REQ_S4_04
@pytest.mark.REQ_S4_05
def test_human_edits_survive_ten_revisions(db: Path) -> None:
    fact_id = add_fact()
    version = create_version("j1", _base_spec(fact_id))
    human = save_human_edit(
        version,
        "工作经历",
        [ResumeBullet(text="我手写的内容：把推荐服务迁移到新架构，成本下降 20%", fact_ids=[fact_id])],
    )
    current = human
    for _ in range(10):
        current = revise(current, "压缩项目经历", gateway=Gateway())
    spec = load_spec(current)
    work = next(section for section in spec.sections if section.title == "工作经历")
    assert any("我手写的内容" in bullet.text for bullet in work.bullets)
    assert current != human
    diff = diff_versions(human, current)
    assert diff.target_version_id == current


@pytest.mark.REQ_S4_06
def test_quality_and_compression() -> None:
    spec = _base_spec("f1")
    spec.sections[0].bullets[0].text = "负责一些相关工作"
    issues = check_quality(spec)
    assert issues
    assert compress_suggestions(spec)


@pytest.mark.REQ_S4_08
def test_tailor_cost_attributable_to_job(db: Path) -> None:
    fact_id = add_fact()
    tailor_resume(
        JobView(id="job-tailor", title="Python", company="A", jd_text="要求 Python"),
        ProfileView(name="林"),
        [{"id": fact_id, "action": "开发", "object": "服务", "result": "上线", "confirmed": True}],
        gateway=Gateway(),
    )
    with session_scope() as session:
        rows = session.query(LlmCall).filter(LlmCall.job_id == "job-tailor").all()
        assert rows
        assert rows[0].stage == "S4"
