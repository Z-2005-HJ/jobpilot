"""子图：并行评分子图（Send/reducer）与模拟面试 loop（interrupt）。"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from jobpilot.domain.scoring import build_trace
from jobpilot.domain.types import DimensionName, DimensionScore, Evidence, ScoreDraft
from jobpilot.graph.state import InterviewState, JobPilotState

DIMENSIONS: tuple[DimensionName, ...] = ("hard", "skill", "experience", "project", "potential")


def _dimension_node(name: DimensionName, state: JobPilotState) -> dict[str, Any]:
    facts = state.get("facts", [])
    evidence: list[Evidence] = []
    jd_items = [line for line in str(state.get("job", {}).get("jd_text", "")).splitlines() if line.strip()][:2]
    for idx, item in enumerate(jd_items or ["岗位要求"]):
        fact = facts[idx % len(facts)] if facts else None
        evidence.append(
            Evidence(
                jd_text=item,
                fact_id=str(fact.get("id")) if fact else None,
                verdict="hit" if fact else "miss",
                reason="事实覆盖" if fact else "缺少证据",
            )
        )
    dim = DimensionScore(name=name, score=12.0 + min(len(facts), 4) * 2, evidence=evidence)
    return {"score_dimensions": {name: dim.model_dump()}}


def _finalize_score(state: JobPilotState) -> dict[str, Any]:
    raw = state.get("score_dimensions", {})
    dims = [DimensionScore.model_validate(raw[name]) for name in DIMENSIONS if name in raw]
    draft = ScoreDraft(dimensions=dims)
    trace = build_trace(str(state.get("job_id", "")), draft)
    return {"score": trace.model_dump(), "audit": ["score_finalized"]}


def build_scoring_subgraph() -> Any:
    graph = StateGraph(JobPilotState)
    for name in DIMENSIONS:
        graph.add_node(name, lambda state, n=name: _dimension_node(n, state))
    graph.add_node("finalize", _finalize_score)
    for name in DIMENSIONS:
        graph.add_edge(START, name)
        graph.add_edge(name, "finalize")
    graph.add_edge("finalize", END)
    return graph.compile()


# ---------------- 模拟面试 loop ----------------

INTERVIEW_QUESTIONS = [
    "请用 2 分钟介绍一个你最引以为傲的项目",
    "这个项目里你遇到的最大困难是什么？怎么解决的？",
    "如果让你重做一次，你会怎么改进？",
    "你如何衡量这个项目的成功？",
    "团队协作中你通常扮演什么角色？",
]


def _ask_node(state: InterviewState) -> dict[str, Any]:
    turns = state.get("turns", [])
    idx = len(turns)
    round_offset = (max(1, int(state.get("round", 1))) - 1) % len(INTERVIEW_QUESTIONS)
    if idx < len(INTERVIEW_QUESTIONS):
        question = INTERVIEW_QUESTIONS[(idx + round_offset) % len(INTERVIEW_QUESTIONS)]
    else:
        last_answer = str(turns[-1].get("answer", ""))[:20] if turns else ""
        question = f"你提到「{last_answer}」，能补充具体的量化结果吗？"
    return {"question": question}


def _collect_node(state: InterviewState) -> dict[str, Any]:
    payload = interrupt({"type": "interview_question", "question": state.get("question", "")})
    answer = str(payload.get("answer", "")) if isinstance(payload, dict) else str(payload)
    return {"answer": answer}


def _analyze_node(state: InterviewState) -> dict[str, Any]:
    from jobpilot.interview.mock import analyze_answer

    answer = state.get("answer", "")
    analysis = analyze_answer(answer)
    turn = {
        "idx": len(state.get("turns", [])),
        "question": state.get("question", ""),
        "answer": answer,
        "star_missing": analysis.star_missing,
        "has_metrics": analysis.has_metrics,
    }
    return {"turns": [turn], "finished": not answer.strip()}


def _route_next(state: InterviewState) -> str:
    if state.get("finished") or len(state.get("turns", [])) >= int(state.get("max_turns", 5)):
        return "finalize"
    return "ask"


def _finalize_node(state: InterviewState) -> dict[str, Any]:
    from jobpilot.interview.mock import rule_report

    report = rule_report(state.get("turns", []), state.get("session_id", ""))
    return {"report": report.model_dump()}


def build_interview_loop(checkpointer: Any = None) -> Any:
    graph = StateGraph(InterviewState)
    graph.add_node("ask", _ask_node)
    graph.add_node("collect", _collect_node)
    graph.add_node("analyze", _analyze_node)
    graph.add_node("finalize", _finalize_node)
    graph.add_edge(START, "ask")
    graph.add_edge("ask", "collect")
    graph.add_edge("collect", "analyze")
    graph.add_conditional_edges(
        "analyze", _route_next, {"ask": "ask", "finalize": "finalize"}
    )
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)
