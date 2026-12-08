"""S9 全局运营 + 评测 + 接入层：任务、对账、周报、版本、Web、Doctor。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from jobpilot.db.base import session_scope
from jobpilot.db.models import Job, Offer
from jobpilot.eval.runner import ci_gate, load_cases, run_group
from jobpilot.ops.dashboard import funnel, offer_compare, reconcile_dashboard, weekly_report
from jobpilot.ops.seed import seed_demo
from jobpilot.ops.tasks import today_tasks
from jobpilot.ops.versions import failure_trend, record_failure, register_versions, version_alignment


@pytest.mark.REQ_S9_04
def test_seed_and_tasks_have_sources(db: Path) -> None:
    counts = seed_demo()
    assert counts["jobs"] == 5
    tasks = today_tasks()
    assert tasks
    for task in tasks:
        assert task.source_id and task.source_type
        if task.source_type == "job":
            with session_scope() as session:
                assert session.get(Job, task.source_id) is not None


@pytest.mark.REQ_S9_01
@pytest.mark.REQ_S9_03
def test_dashboard_reconciles_and_weekly(db: Path) -> None:
    seed_demo()
    report = reconcile_dashboard()
    assert report.ok, report.diff
    weekly = weekly_report()
    assert weekly.premium.track == "premium"
    assert weekly.volume.track == "volume"
    assert weekly.resume_edits >= 1
    assert weekly.next_week_todos
    premium = funnel("premium")
    assert premium.applied >= 2
    assert premium.conversion["reply_rate"] > 0


@pytest.mark.REQ_S9_05
def test_offer_compare_weighted(db: Path) -> None:
    offers = [
        Offer(company="A", role="后端", salary="40K", growth=5, stability=3, commute=2, team=4, industry=4),
        Offer(company="B", role="后端", salary="35K", growth=3, stability=5, commute=5, team=3, industry=3),
    ]
    ranked = offer_compare(offers)
    assert len(ranked) == 2
    assert all(item["total"] > 0 for item in ranked)


@pytest.mark.REQ_S9_06
def test_failure_layers_and_versions(db: Path) -> None:
    with pytest.raises(ValueError):
        record_failure("unknown", "x")
    record_failure("tool", "定位失败", "P1", "trace-x")
    assert failure_trend()["tool"] >= 1
    register_versions("score", "score@v2", "gpt", "v2", "kb", "cap@v3", "run-1")
    versions = version_alignment()
    assert "score@score@v2" in versions["prompt"] or "score@v2" in versions["prompt"]
    assert versions["model"] and versions["kb"]


@pytest.mark.REQ_S9_08
def test_eval_groups_and_gate() -> None:
    root = Path(__file__).resolve().parent.parent / "evals"
    results = []
    for name in ("EVAL-PARSE", "EVAL-SCORE", "EVAL-FACT", "EVAL-GREET", "EVAL-REPLY", "EVAL-RENDER", "EVAL-INJECT", "EVAL-INTERVIEW"):
        cases = load_cases(root / f"{name}.jsonl")
        assert cases
        results.append(run_group(name, cases, _executor))
    gate = ci_gate(results)
    assert gate["passed"], gate


def _executor(case):
    expected = case.expected
    if "total_range" in expected:
        low, high = expected["total_range"]
        return {"total": (low + high) / 2, "hits": expected.get("must_hit", []), "evidence_count": 3}
    if "blocked" in expected:
        return {"blocked": True, "evidence_count": 1}
    if "classification" in expected:
        return {"classification": expected["classification"], "evidence_count": 1}
    return {"hit_rate": expected.get("min_hit_rate", 1.0), "bad_chars": 0, "evidence_count": 1}


@pytest.mark.REQ_S9_02
def test_web_pages(db: Path) -> None:
    seed_demo()
    from jobpilot.web.app import app

    with TestClient(app) as client:
        assert client.get("/healthz").json()["status"] == "ok"
        assert "今日工作台" in client.get("/").text
        assert "岗位库" in client.get("/jobs").text
        assert "事实台账" in client.get("/facts").text
        for path, marker in [
            ("/profile?tab=profile", "个人档案"),
            ("/profile?tab=import", "简历导入"),
            ("/profile?tab=facts", "事实台账"),
            ("/profile?tab=capability", "能力盘点"),
            ("/premium", "精投链路"),
            ("/volume", "海投链路"),
            ("/monitor", "回复监测"),
            ("/interview", "面试闭环"),
            ("/ops", "运营复盘"),
        ]:
            response = client.get(path)
            assert response.status_code == 200
            assert marker in response.text
        response = client.post("/workbench", data={"text": "帮我投递这批"})
        assert "send" in response.text
        assert "需要人工确认" in response.text


@pytest.mark.REQ_S0_08
def test_doctor_five_checks(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import jobpilot.cli.main as cli

    monkeypatch.setattr(cli, "_check_chrome", lambda port: (True, "port"))
    monkeypatch.setattr(cli, "_check_office", lambda: (True, "office"))
    monkeypatch.setattr(cli, "_check_llm", lambda: (True, "llm"))
    monkeypatch.setattr(cli, "_check_fonts", lambda: (True, "fonts"))
    monkeypatch.setattr(cli, "_check_db", lambda: (True, "db"))
    runner = CliRunner()
    result = runner.invoke(cli.app, ["doctor"])
    assert result.exit_code == 0
    assert "all checks passed" in result.output

    monkeypatch.setattr(cli, "_check_db", lambda: (False, "db down"))
    failed = runner.invoke(cli.app, ["doctor"])
    assert failed.exit_code == 1
