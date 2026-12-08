"""多 Agent：supervisor 分派准备包 / 评级 / 复盘，handoff 传结构化工单卡。"""

from __future__ import annotations

import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from jobpilot.domain.types import HandoffCard
from jobpilot.graph.state import append_list


class AgentState(TypedDict, total=False):
    task: str
    job_id: str
    round: int
    session_id: str
    cards: Annotated[list[dict[str, Any]], append_list]
    result: dict[str, Any]


def _card(job_id: str, round_no: int, focus: list[str], tokens: int, latency_ms: float) -> dict[str, Any]:
    return HandoffCard(
        job_id=job_id, round=round_no, focus=focus, tokens=tokens, latency_ms=latency_ms
    ).model_dump()


def supervisor_node(state: AgentState) -> dict[str, Any]:
    started = time.perf_counter()
    card = _card(
        state.get("job_id", ""),
        int(state.get("round", 1)),
        [state.get("task", "prep")],
        tokens=32,
        latency_ms=(time.perf_counter() - started) * 1000,
    )
    return {"cards": [card]}


def prep_node(state: AgentState) -> dict[str, Any]:
    from jobpilot.interview.prep import build_prep_pack

    pack = build_prep_pack(state.get("job_id", ""), int(state.get("round", 1)))
    return {"result": pack.model_dump(), "cards": [_card(state.get("job_id", ""), int(state.get("round", 1)), ["prep"], 120, 5.0)]}


def grade_node(state: AgentState) -> dict[str, Any]:
    from jobpilot.interview.grade import grade_session

    report = grade_session(state.get("session_id", ""))
    return {"result": report.model_dump(), "cards": [_card(state.get("job_id", ""), int(state.get("round", 1)), ["grade"], 90, 4.0)]}


def retro_node(state: AgentState) -> dict[str, Any]:
    from jobpilot.interview.retro import retro

    result = retro(state.get("session_id", ""))
    return {"result": result, "cards": [_card(state.get("job_id", ""), int(state.get("round", 1)), ["retro"], 70, 3.0)]}


def route(state: AgentState) -> str:
    task = state.get("task", "prep")
    if task not in ("prep", "grade", "retro"):
        return "prep"
    return task


def build_supervisor_graph() -> Any:
    graph = StateGraph(AgentState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("prep", prep_node)
    graph.add_node("grade", grade_node)
    graph.add_node("retro", retro_node)
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", route, {"prep": "prep", "grade": "grade", "retro": "retro"})
    graph.add_edge("prep", END)
    graph.add_edge("grade", END)
    graph.add_edge("retro", END)
    return graph.compile()


def run_multiagent(task: str, *, job_id: str = "", round_no: int = 1, session_id: str = "") -> dict[str, Any]:
    graph = build_supervisor_graph()
    state: AgentState = {"task": task, "job_id": job_id, "round": round_no, "session_id": session_id}
    result: dict[str, Any] = graph.invoke(state)
    return result


def orchestration_tax(result: dict[str, Any]) -> dict[str, float]:
    cards = result.get("cards", [])
    return {
        "handoffs": float(len(cards)),
        "tokens": float(sum(card.get("tokens", 0) for card in cards)),
        "latency_ms": float(sum(card.get("latency_ms", 0) for card in cards)),
    }
