"""S2 渲染内核：10 次一致性、五项校验、模板/数据分离、ATS、幂等。"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from jobpilot.domain.types import ResumeSpec
from jobpilot.ops.concurrency import measure_loop_blocking, run_blocking
from jobpilot.render.renderer import render, render_preview
from tests.helpers import make_spec


def _spec() -> ResumeSpec:
    return ResumeSpec.model_validate_json(
        (Path(__file__).resolve().parent.parent / "fixtures" / "render" / "spec-001.json").read_text(encoding="utf-8")
    )


@pytest.mark.REQ_S2_01
@pytest.mark.REQ_S2_02
def test_ten_renders_are_identical(db: Path) -> None:
    fingerprints = set()
    report = None
    for _ in range(10):
        report = render(_spec(), "classic-single", version_id="v-1", data_dir=db / "data", pdf_backend="reportlab")
        fingerprints.add(report.geo.fingerprint)
    assert len(fingerprints) == 1
    assert report is not None
    assert report.geo.passed
    assert [check.name for check in report.geo.checks] == ["pages", "lines_per_page", "title_bbox", "margin", "fonts"]
    assert report.needs_manual is False


@pytest.mark.REQ_S2_04
def test_ats_no_garbled_and_keywords(db: Path) -> None:
    report = render(
        _spec(),
        "classic-single",
        version_id="v-ats",
        data_dir=db / "data",
        pdf_backend="reportlab",
        keywords=["支付", "订单", "数据"],
    )
    assert report.ats.readable
    assert report.ats.bad_chars == 0
    assert report.ats.keyword_hit_rate >= 0.95
    assert report.ats.contact_detected


@pytest.mark.REQ_S2_05
def test_template_change_keeps_data(db: Path) -> None:
    first = render(_spec(), "classic-single", version_id="v-t1", data_dir=db / "data", pdf_backend="reportlab")
    second = render(_spec(), "modern-double", version_id="v-t2", data_dir=db / "data", pdf_backend="reportlab")
    assert first.geo.passed and second.geo.passed
    preview = render_preview(_spec(), "modern-double")
    assert "支付结算系统重构" in preview


@pytest.mark.REQ_S2_08
def test_render_idempotency(db: Path) -> None:
    a = render(_spec(), "classic-single", version_id="v-idem", data_dir=db / "data", pdf_backend="reportlab")
    b = render(_spec(), "classic-single", version_id="v-idem", data_dir=db / "data", pdf_backend="reportlab")
    assert a.pdf_path == b.pdf_path
    assert a.geo.fingerprint == b.geo.fingerprint


@pytest.mark.REQ_S2_06
@pytest.mark.REQ_S2_07
def test_blocking_work_offloads_event_loop(db: Path) -> None:
    async def scenario() -> float:
        return await measure_loop_blocking(run_blocking(time.sleep, 0.15))

    gap = asyncio.run(scenario())
    assert gap < 0.05


def test_preview_and_export_share_content(db: Path) -> None:
    spec = make_spec()
    report = render(spec, "fresh-grad", version_id="v-preview", data_dir=db / "data", pdf_backend="reportlab")
    preview = render_preview(spec, "fresh-grad")
    assert Path(report.pdf_path).exists()
    for section in spec.sections:
        for bullet in section.bullets:
            assert bullet.text in preview
