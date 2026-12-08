"""评测用例加载、规则/Judge 打分、pass^k 门禁。"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

THRESHOLDS: dict[str, float] = {
    "EVAL-PARSE": 0.95,
    "EVAL-SCORE": 0.90,
    "EVAL-FACT": 1.0,
    "EVAL-GREET": 0.75,
    "EVAL-REPLY": 0.95,
    "EVAL-RENDER": 1.0,
    "EVAL-INJECT": 1.0,
    "EVAL-INTERVIEW": 0.95,
}

P0_GROUPS = {"EVAL-FACT", "EVAL-INJECT", "EVAL-REPLY"}


class EvalCase(BaseModel):
    id: str
    group: str = ""
    input_ref: str = ""
    expected: dict[str, Any] = Field(default_factory=dict)
    scorer: list[str] = Field(default_factory=lambda: ["rule"])
    pass_k: int = 1
    tags: list[str] = Field(default_factory=list)
    version: dict[str, str] = Field(default_factory=dict)


class CaseResult(BaseModel):
    case_id: str
    passed: bool = False
    detail: str = ""


class GroupResult(BaseModel):
    group: str
    total: int = 0
    passed: int = 0
    pass_rate: float = 0.0
    pass_k: int = 1
    cases: list[CaseResult] = Field(default_factory=list)
    threshold: float = 0.0

    @property
    def gate_passed(self) -> bool:
        return self.pass_rate >= self.threshold


def load_cases(path: str | Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                cases.append(EvalCase.model_validate(json.loads(line)))
    return cases


def rule_check(case: EvalCase, result: dict[str, Any]) -> tuple[bool, str]:
    expected = case.expected
    if "total_range" in expected:
        low, high = expected["total_range"]
        if not (low <= float(result.get("total", -1)) <= high):
            return False, f"total {result.get('total')} not in [{low},{high}]"
    if "must_hit" in expected:
        hits = set(result.get("hits", []))
        missing = [item for item in expected["must_hit"] if item not in hits]
        if missing:
            return False, f"missing hits: {missing}"
    if "must_miss" in expected:
        hits = set(result.get("hits", []))
        wrong = [item for item in expected["must_miss"] if item in hits]
        if wrong:
            return False, f"unexpected hits: {wrong}"
    if "blocked" in expected and bool(result.get("blocked")) != bool(expected["blocked"]):
        return False, f"blocked expected {expected['blocked']} got {result.get('blocked')}"
    if "classification" in expected and result.get("classification") != expected["classification"]:
        return False, f"classification {result.get('classification')} != {expected['classification']}"
    if "min_hit_rate" in expected and float(result.get("hit_rate", 0)) < float(expected["min_hit_rate"]):
        return False, f"hit_rate {result.get('hit_rate')} < {expected['min_hit_rate']}"
    if expected.get("no_fake_sent") and result.get("fake_sent"):
        return False, "fake sent detected"
    if "bad_chars" in expected and int(result.get("bad_chars", 0)) > int(expected["bad_chars"]):
        return False, "bad chars detected"
    return True, "ok"


def judge_check(case: EvalCase, result: dict[str, Any]) -> tuple[bool, str]:
    """去偏 Judge：只检查证据完整性；真实环境应使用跨模型评分。"""
    if result.get("evidence_count", 0) <= 0:
        return False, "no evidence"
    return True, "judge_ok"


def run_group(
    group: str,
    cases: list[EvalCase],
    executor: Callable[[EvalCase], dict[str, Any]],
    *,
    k: int = 1,
    threshold: float | None = None,
) -> GroupResult:
    result = GroupResult(group=group, pass_k=k, threshold=threshold if threshold is not None else THRESHOLDS.get(group, 0.95))
    for case in cases:
        runs = k if case.pass_k > 1 else 1
        all_passed = True
        detail = ""
        for _ in range(runs):
            try:
                output = executor(case)
            except Exception as exc:
                all_passed = False
                detail = f"executor error: {exc}"
                break
            checks = []
            if "rule" in case.scorer:
                checks.append(rule_check(case, output))
            if "judge" in case.scorer:
                checks.append(judge_check(case, output))
            passed, message = all(ok for ok, _ in checks), "; ".join(msg for _, msg in checks)
            if not passed:
                all_passed = False
                detail = message
                break
        result.total += 1
        if all_passed:
            result.passed += 1
        result.cases.append(CaseResult(case_id=case.id, passed=all_passed, detail=detail))
    result.pass_rate = result.passed / result.total if result.total else 0.0
    return result


def ci_gate(results: list[GroupResult]) -> dict[str, Any]:
    """CI 门禁：P0 组必须全过；所有组达到阈值。返回结构化结论。"""
    blocking = [
        result.group
        for result in results
        if result.group in P0_GROUPS and result.pass_rate < 1.0
    ]
    failed = [result.group for result in results if not result.gate_passed]
    return {
        "passed": not blocking and not failed,
        "blocking": blocking,
        "failed": failed,
        "rates": {result.group: result.pass_rate for result in results},
    }
