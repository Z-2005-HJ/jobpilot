from __future__ import annotations

import os
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["JOBPILOT_DB_URL"] = f"sqlite:///{tmp}/smoke.db"
os.environ["JOBPILOT_DATA_DIR"] = str(tmp / "data")

from jobpilot.config import reset_settings  # noqa: E402

reset_settings()
from jobpilot.db.base import init_db, reset_engine  # noqa: E402

reset_engine()
init_db()

from jobpilot.ops.seed import seed_demo  # noqa: E402

print("seed", seed_demo())
from jobpilot.ops.dashboard import funnel, reconcile_dashboard  # noqa: E402

print("premium", funnel("premium").model_dump())
print("reconcile", reconcile_dashboard().model_dump())


from jobpilot.domain.types import ResumeSpec  # noqa: E402
from jobpilot.render.renderer import render  # noqa: E402

spec = ResumeSpec.model_validate_json((Path("fixtures/render/spec-001.json")).read_text(encoding="utf-8"))
report = render(spec, "classic-single", pdf_backend="reportlab", data_dir=tmp / "data")
print("render", report.geo.passed, report.fidelity, [(c.name, c.passed, c.measured) for c in report.geo.checks])
print("ats", report.ats.model_dump())

from jobpilot.parse.resume import parse_resume  # noqa: E402

for fmt in ("pdf", "docx"):
    parsed = parse_resume(Path(f"fixtures/resumes/backend.{fmt}"))
    print("parse", fmt, len(parsed.facts), parsed.needs_manual_count, {k: len(v) for k, v in parsed.sections.items()})

from jobpilot.llm.gateway import Gateway  # noqa: E402
from jobpilot.parse.resume import parse_resume as pr  # noqa: E402

parsed_img = pr(Path("fixtures/resumes/backend.png"), gateway=Gateway())
print("vision", len(parsed_img.facts), parsed_img.blocks[0].status, parsed_img.facts[0].extraction if parsed_img.facts else "none")

from jobpilot.collect.pipeline import collect_batch, fixture_fetch  # noqa: E402

pages = [p.read_text(encoding="utf-8") for p in sorted(Path("fixtures/collect").glob("list-*.html"))]
stats = collect_batch(fixture_fetch(pages), "smoke-batch", "Python", "上海", max_pages=10)
print("collect", stats.model_dump())

from jobpilot.db.base import session_scope  # noqa: E402
from jobpilot.db.models import Job, ResumeVersion  # noqa: E402
from jobpilot.send.page import SandboxSendPage  # noqa: E402
from jobpilot.send.sender import send_batch  # noqa: E402

with session_scope() as session:
    jobs = session.query(Job).filter(Job.status == "ready").all()
print("ready", len(jobs))
# mark one collected job ready and add version
if jobs:
    with session_scope() as session:
        jobs[0].status = "approved"
        session.add(ResumeVersion(job_id=jobs[0].id, spec_json=spec.model_dump_json(), template_id="classic-single"))
        session.flush()
        vid = session.query(ResumeVersion).filter(ResumeVersion.job_id == jobs[0].id).first().id
        jid = jobs[0].id
    page = SandboxSendPage({jid: {"company": jobs[0].company, "title": jobs[0].title, "hr_name": jobs[0].hr_name}})
    result = send_batch(page, batch_id=None, resume_version_for=lambda _: vid, greeting_for=lambda _: "您好，我对贵司岗位很感兴趣。")
    print("send", result.model_dump())
print("done")
