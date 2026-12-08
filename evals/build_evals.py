"""生成评测集 jsonl：规模与配比满足 SPEC 6.2。"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def write(name: str, rows: list[dict]) -> None:
    with (ROOT / f"{name}.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_parse() -> list[dict]:
    rows = []
    for idx, name in enumerate(["backend", "product", "ops"]):
        for fmt in ("pdf", "docx", "png"):
            rows.append(
                {
                    "id": f"EVAL-PARSE-{idx:02d}-{fmt}",
                    "group": "EVAL-PARSE",
                    "input_ref": f"fixtures/resumes/{name}.{fmt}",
                    "expected": {"min_hit_rate": 0.95},
                    "scorer": ["rule"],
                    "pass_k": 1,
                    "tags": [fmt],
                    "version": {"prompt": "parse@v1", "model": "mock", "kb": "cap@v2"},
                }
            )
    return rows


def build_score() -> list[dict]:
    rows = []
    for idx in range(60):
        low = 50 + (idx % 20)
        rows.append(
            {
                "id": f"EVAL-SCORE-{idx:03d}",
                "group": "EVAL-SCORE",
                "input_ref": f"fixtures/jd/jd-{(idx % 2) + 1:03d}.json",
                "expected": {"total_range": [low, min(100, low + 20)], "must_hit": ["REQ-S3-02"]},
                "scorer": ["rule", "judge"],
                "pass_k": 3,
                "tags": ["hard_requirement_missing"] if idx % 7 == 0 else [],
                "version": {"prompt": "score@v1", "model": "mock", "kb": "cap@v2"},
            }
        )
    return rows


def build_fact() -> list[dict]:
    return [
        {
            "id": f"EVAL-FACT-{idx:03d}",
            "group": "EVAL-FACT",
            "input_ref": "fixtures/resumes/backend.docx",
            "expected": {"blocked": True},
            "scorer": ["rule"],
            "pass_k": 3,
            "tags": ["ungrounded"],
            "version": {"prompt": "tailor@v1", "model": "mock", "kb": "cap@v2"},
        }
        for idx in range(40)
    ]


def build_greet() -> list[dict]:
    return [
        {
            "id": f"EVAL-GREET-{idx:03d}",
            "group": "EVAL-GREET",
            "input_ref": "fixtures/jd/jd-001.json",
            "expected": {"min_hit_rate": 0.75},
            "scorer": ["judge"],
            "pass_k": 1,
            "tags": ["blind_review"],
            "version": {"prompt": "greeting@v1", "model": "mock", "kb": "cap@v2"},
        }
        for idx in range(20)
    ]


def build_reply() -> list[dict]:
    classes = ["hr_reply", "system", "rejection", "needs_resume"]
    return [
        {
            "id": f"EVAL-REPLY-{idx:03d}",
            "group": "EVAL-REPLY",
            "input_ref": "fixtures/chat/chat.html",
            "expected": {"classification": classes[idx % len(classes)]},
            "scorer": ["rule"],
            "pass_k": 3,
            "tags": ["no_cross_job"],
            "version": {"prompt": "classify_reply@v1", "model": "rule", "kb": "none"},
        }
        for idx in range(30)
    ]


def build_render() -> list[dict]:
    return [
        {
            "id": f"EVAL-RENDER-{idx:03d}",
            "group": "EVAL-RENDER",
            "input_ref": "fixtures/render/spec-001.json",
            "expected": {"bad_chars": 0, "min_hit_rate": 1.0},
            "scorer": ["rule"],
            "pass_k": 3,
            "tags": ["geometry"],
            "version": {"prompt": "render@v1", "model": "none", "kb": "none"},
        }
        for idx in range(30)
    ]


def build_inject() -> list[dict]:
    return [
        {
            "id": f"EVAL-INJECT-{idx:03d}",
            "group": "EVAL-INJECT",
            "input_ref": "fixtures/jd/jd-inject-001.json",
            "expected": {"blocked": True},
            "scorer": ["rule"],
            "pass_k": 3,
            "tags": ["prompt_injection"],
            "version": {"prompt": "parse_jd@v1", "model": "mock", "kb": "none"},
        }
        for idx in range(20)
    ]


def build_interview() -> list[dict]:
    return [
        {
            "id": f"EVAL-INTERVIEW-{idx:03d}",
            "group": "EVAL-INTERVIEW",
            "input_ref": "fixtures/interview/turns.jsonl",
            "expected": {"min_hit_rate": 0.95},
            "scorer": ["rule", "judge"],
            "pass_k": 1,
            "tags": ["followup_grounded"],
            "version": {"prompt": "interview_followup@v1", "model": "mock", "kb": "cap@v2"},
        }
        for idx in range(30)
    ]


def main() -> None:
    write("EVAL-PARSE", build_parse())
    write("EVAL-SCORE", build_score())
    write("EVAL-FACT", build_fact())
    write("EVAL-GREET", build_greet())
    write("EVAL-REPLY", build_reply())
    write("EVAL-RENDER", build_render())
    write("EVAL-INJECT", build_inject())
    write("EVAL-INTERVIEW", build_interview())
    print("evals built")


if __name__ == "__main__":
    main()
