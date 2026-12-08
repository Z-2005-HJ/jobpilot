"""S8 面试闭环：准备包、追问、评分、复盘、题库、多 Agent。"""

from __future__ import annotations

from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from jobpilot.db.base import session_scope
from jobpilot.db.models import InterviewSession
from jobpilot.graph.subgraphs import build_interview_loop
from jobpilot.interview.grade import grade_session, latest_report
from jobpilot.interview.mock import analyze_answer, next_question
from jobpilot.interview.multiagent import orchestration_tax, run_multiagent
from jobpilot.interview.prep import build_prep_pack, latest_prep_pack
from jobpilot.interview.questions import add_question, search_questions
from jobpilot.interview.retro import list_tasks, retro, toggle_task
from tests.helpers import add_fact, create_job


@pytest.mark.REQ_S8_01
def test_prep_pack_questions_are_grounded(db: Path) -> None:
    job_id = create_job(jd_text="要求：Python、SQL、Redis。\n负责支付系统优化。")
    add_fact()
    pack = build_prep_pack(job_id, 1)
    assert 10 <= len(pack.questions) <= 15
    for question in pack.questions:
        assert question.fact_ids or question.jd_ref
    assert latest_prep_pack(job_id) is not None


@pytest.mark.REQ_S8_02
@pytest.mark.REQ_S8_03
def test_followup_references_answer_and_star() -> None:
    answer = "我负责支付系统重构"
    question = next_question("介绍项目", answer, 0)
    assert answer[:10] in question
    analysis = analyze_answer(answer)
    assert "metric" in analysis.star_missing
    assert "result" in analysis.star_missing
    complete = analyze_answer("当时支付系统耦合严重，我主导灰度迁移，最终支付成功率提升 18%。")
    assert complete.has_metrics
    assert not complete.star_missing


@pytest.mark.REQ_S8_04
def test_grade_and_retro_create_tasks(db: Path) -> None:
    job_id = create_job()
    add_fact()
    add_fact(action="优化", object="推荐服务", result="延迟下降 35%", metric="35%")
    with session_scope() as session:
        interview = InterviewSession(job_id=job_id, round=1, status="active")
        session.add(interview)
        session.flush()
        session_id = interview.id
    from jobpilot.db.models import InterviewTurn

    with session_scope() as session:
        for idx, answer in enumerate(["我负责支付系统", "我主导了推荐服务优化，延迟下降 35%"]):
            session.add(
                InterviewTurn(
                    session_id=session_id,
                    idx=idx,
                    question="介绍项目",
                    answer=answer,
                    analysis_json='{"star_missing": ["metric"]}',
                )
            )
    report = grade_session(session_id)
    assert len(report.dimensions) == 5
    assert report.total == int(round(sum(dim.score for dim in report.dimensions)))
    assert latest_report(session_id) is not None
    result = retro(session_id)
    assert result["weaknesses"]
    assert len(result["tasks"]) == 2
    assert toggle_task(result["tasks"][0]["id"], True)
    assert list_tasks()


@pytest.mark.REQ_S8_06
def test_question_bank_search(db: Path) -> None:
    add_question("如何设计高并发系统", company="星海科技", role="后端", round_no=2, tags=["system"])
    add_question("为什么选择我们", company="星海科技", role="后端", round_no=1, tags=["hr"])
    assert len(search_questions(company="星海科技", tags=["system"])) == 1
    assert len(search_questions(round_no=1)) == 1


@pytest.mark.REQ_S8_07
def test_multiagent_handoff_cards(db: Path) -> None:
    job_id = create_job()
    add_fact()
    result = run_multiagent("prep", job_id=job_id, round_no=1)
    tax = orchestration_tax(result)
    assert tax["handoffs"] >= 2
    assert tax["tokens"] > 0
    assert result["result"]["job_id"] == job_id


@pytest.mark.REQ_S8_02
def test_interview_loop_interrupts_and_reports(db: Path) -> None:
    checkpointer = InMemorySaver()
    graph = build_interview_loop(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": "interview-loop"}}
    state = graph.invoke({"session_id": "s1", "job_id": "j1", "max_turns": 2, "round": 1}, config=config)
    assert "__interrupt__" in state
    state = graph.invoke(Command(resume={"answer": "我负责支付系统，成功率提升 18%"}), config=config)
    state = graph.invoke(Command(resume={"answer": "最终延迟下降 35%"}), config=config)
    assert state["report"]["session_id"] == "s1"
    assert len(state["turns"]) == 2
