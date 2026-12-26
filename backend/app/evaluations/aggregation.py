"""Metrics aggregation for evaluation runs (latency, tokens, tools, categories, judge)."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from app.models.evaluation_case_result import EvaluationCaseResult


def _percentile(values: list[int], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    low = math.floor(idx)
    high = math.ceil(idx)
    if low == high:
        return round(float(ordered[low]), 2)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (idx - low), 2)


def compute_run_summary_metrics(results: Sequence[EvaluationCaseResult]) -> dict[str, Any]:
    """Compute bounded, deterministic aggregate metrics over case results."""
    total = len(results)
    if total == 0:
        return {
            "total_cases": 0,
            "completed_cases": 0,
            "passed_cases": 0,
            "failed_cases": 0,
            "error_cases": 0,
            "skipped_cases": 0,
            "cancelled_cases": 0,
            "interrupted_approval_cases": 0,
            "pass_rate": 0.0,
            "error_rate": 0.0,
            "avg_overall_score": 0.0,
            "latency_ms": {"avg": 0.0, "min": 0, "max": 0, "p50": 0.0, "p95": 0.0},
            "tokens": {"total_prompt": 0, "total_completion": 0, "avg_per_case": 0.0},
            "by_evaluator": {},
            "by_category": {},
            "judge": {
                "evaluated_count": 0,
                "error_count": 0,
                "avg_score": None,
                "total_prompt_tokens": 0,
                "total_completion_tokens": 0,
                "total_duration_ms": 0,
            },
        }

    passed = sum(1 for r in results if r.status == "passed")
    failed = sum(1 for r in results if r.status == "failed")
    errored = sum(1 for r in results if r.status == "error")
    interrupted = sum(1 for r in results if r.status == "interrupted_approval")
    cancelled = sum(1 for r in results if r.status == "cancelled")
    completed = passed + failed + errored + interrupted
    scored_values = [r.overall_score for r in results if r.overall_score is not None]
    latencies = [r.duration_ms for r in results if r.duration_ms is not None]
    total_prompt = sum(r.prompt_tokens or 0 for r in results)
    total_completion = sum(r.completion_tokens or 0 for r in results)
    token_cases = sum(
        1 for r in results if r.prompt_tokens is not None or r.completion_tokens is not None
    )

    by_eval_scores: dict[str, list[float]] = defaultdict(list)
    by_eval_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_cat_scores: dict[str, list[float]] = defaultdict(list)
    by_cat_passed: dict[str, int] = defaultdict(int)
    by_cat_total: dict[str, int] = defaultdict(int)

    judge_scores: list[float] = []
    judge_errors = 0
    judge_prompt = 0
    judge_completion = 0
    judge_duration = 0
    judge_evaluated = 0

    for res in results:
        cat = res.category or "uncategorized"
        by_cat_total[cat] += 1
        if res.status == "passed":
            by_cat_passed[cat] += 1
        if res.overall_score is not None:
            by_cat_scores[cat].append(res.overall_score)

        for ev in res.evaluator_results_json or []:
            ev_name = str(ev.get("evaluator_name") or ev.get("evaluator_type") or "unknown")
            ev_status = str(ev.get("status", "unknown"))
            by_eval_counts[ev_name][ev_status] += 1
            ev_score = ev.get("score")
            if isinstance(ev_score, (int, float)):
                by_eval_scores[ev_name].append(float(ev_score))

        jr = res.judge_results_json
        if isinstance(jr, dict):
            j_status = jr.get("status")
            if j_status in ("passed", "failed"):
                judge_evaluated += 1
                if isinstance(jr.get("score"), (int, float)):
                    judge_scores.append(float(jr["score"]))
            elif j_status == "error":
                judge_errors += 1
            judge_prompt += int(jr.get("prompt_tokens") or 0)
            judge_completion += int(jr.get("completion_tokens") or 0)
            judge_duration += int(jr.get("duration_ms") or 0)

    by_evaluator: dict[str, Any] = {}
    for ev_name in sorted(by_eval_counts):
        counts = dict(by_eval_counts[ev_name])
        scores = by_eval_scores[ev_name]
        by_evaluator[ev_name] = {
            "counts": counts,
            "avg_score": round(sum(scores) / len(scores), 4) if scores else None,
        }

    by_category: dict[str, Any] = {}
    for cat in sorted(by_cat_total):
        c_total = by_cat_total[cat]
        c_scores = by_cat_scores[cat]
        by_category[cat] = {
            "total": c_total,
            "passed": by_cat_passed[cat],
            "pass_rate": round(by_cat_passed[cat] / c_total, 4) if c_total > 0 else 0.0,
            "avg_score": round(sum(c_scores) / len(c_scores), 4) if c_scores else None,
        }

    decided = passed + failed
    return {
        "total_cases": total,
        "completed_cases": completed,
        "passed_cases": passed,
        "failed_cases": failed,
        "error_cases": errored,
        "skipped_cases": sum(1 for r in results if r.status == "pending"),
        "cancelled_cases": cancelled,
        "interrupted_approval_cases": interrupted,
        "pass_rate": round(passed / total, 4) if total > 0 else 0.0,
        "decided_pass_rate": round(passed / decided, 4) if decided > 0 else 0.0,
        "error_rate": round(errored / total, 4) if total > 0 else 0.0,
        "avg_overall_score": (
            round(sum(scored_values) / len(scored_values), 4) if scored_values else 0.0
        ),
        "latency_ms": {
            "avg": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "min": min(latencies) if latencies else 0,
            "max": max(latencies) if latencies else 0,
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
        },
        "tokens": {
            "total_prompt": total_prompt,
            "total_completion": total_completion,
            "avg_per_case": (
                round((total_prompt + total_completion) / token_cases, 2)
                if token_cases > 0
                else 0.0
            ),
        },
        "by_evaluator": by_evaluator,
        "by_category": by_category,
        "judge": {
            "evaluated_count": judge_evaluated,
            "error_count": judge_errors,
            "avg_score": (
                round(sum(judge_scores) / len(judge_scores), 4) if judge_scores else None
            ),
            "total_prompt_tokens": judge_prompt,
            "total_completion_tokens": judge_completion,
            "total_duration_ms": judge_duration,
        },
    }


def determine_run_terminal_status(
    *,
    total_cases: int,
    passed_cases: int,
    failed_cases: int,
    error_cases: int,
    interrupted_cases: int,
    cancelled_cases: int,
    cancel_requested: bool,
) -> str:
    """Never report 'succeeded' when cases failed, errored, were interrupted, or incomplete."""
    if cancel_requested or cancelled_cases > 0:
        return "cancelled"
    if total_cases == 0:
        return "failed"
    if error_cases == total_cases:
        return "failed"
    if error_cases > 0 or interrupted_cases > 0:
        return "partial"
    if passed_cases + failed_cases < total_cases:
        return "failed"
    if failed_cases > 0:
        return "failed"
    return "succeeded"
