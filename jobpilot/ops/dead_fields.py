"""死字段检测：State 中每个字段必须至少被一处 graph 节点写入（REQ-S0-07）。"""

from __future__ import annotations

from pathlib import Path

from jobpilot.graph.state import InterviewState, JobPilotState

GRAPH_DIR = Path(__file__).resolve().parent.parent / "graph"


def state_fields(state_cls: type) -> list[str]:
    return list(getattr(state_cls, "__annotations__", {}).keys())


def dead_fields() -> list[str]:
    source = "\n".join(path.read_text(encoding="utf-8") for path in GRAPH_DIR.glob("*.py"))
    dead: list[str] = []
    for state_cls in (JobPilotState, InterviewState):
        for field in state_fields(state_cls):
            if f'"{field}"' not in source:
                dead.append(f"{state_cls.__name__}.{field}")
    return dead


if __name__ == "__main__":
    missing = dead_fields()
    print("dead fields:", missing)
    raise SystemExit(1 if missing else 0)
