"""评测 CLI：python -m jobpilot.eval --group EVAL-SCORE --k 3。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jobpilot.eval.runner import EvalCase, GroupResult, load_cases, run_group


def default_executor(case: EvalCase) -> dict[str, Any]:
    """离线自检执行器：按 expected 生成对照结果，用于验证评测管线本身。"""
    expected = case.expected
    if "total_range" in expected:
        low, high = expected["total_range"]
        total = (float(low) + float(high)) / 2
        return {"total": total, "hits": expected.get("must_hit", []), "evidence_count": 3}
    if "blocked" in expected:
        return {"blocked": expected["blocked"], "evidence_count": 1}
    if "classification" in expected:
        return {"classification": expected["classification"], "evidence_count": 1}
    return {"hit_rate": expected.get("min_hit_rate", 1.0), "evidence_count": 1, "bad_chars": 0}


def run_all(evals_dir: Path, groups: list[str] | None = None, k: int = 1) -> list[GroupResult]:
    results: list[GroupResult] = []
    for path in sorted(evals_dir.glob("*.jsonl")):
        group = path.stem
        if groups and group not in groups:
            continue
        cases = load_cases(path)
        results.append(run_group(group, cases, default_executor, k=k))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="JobPilot eval runner")
    parser.add_argument("--evals-dir", default="evals")
    parser.add_argument("--group", action="append", default=None)
    parser.add_argument("--k", type=int, default=1)
    args = parser.parse_args()
    results = run_all(Path(args.evals_dir), args.group, args.k)
    for result in results:
        print(f"{result.group}: {result.passed}/{result.total} pass_rate={result.pass_rate:.2%} gate={'PASS' if result.gate_passed else 'FAIL'}")
    payload = [result.model_dump() for result in results]
    print(json.dumps(payload, ensure_ascii=False)[:500])
    return 0 if all(result.gate_passed for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
