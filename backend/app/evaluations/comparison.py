"""Baseline vs candidate evaluation run regression & benchmark comparison."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.models.evaluation_case_result import EvaluationCaseResult
from app.models.evaluation_run import EvaluationRun

MIN_SAMPLE_FOR_SIGNIFICANCE_NOTE = 20


def compare_evaluation_runs(
    *,
    baseline: EvaluationRun,
    baseline_results: Sequence[EvaluationCaseResult],
    candidate: EvaluationRun,
    candidate_results: Sequence[EvaluationCaseResult],
    score_delta_threshold: float = 0.05,
) -> dict[str, Any]:
    """Compare two owned evaluation runs while surfacing snapshot incompatibilities."""
    warnings: list[str] = []
    same_dataset = baseline.data_hash == candidate.data_hash
    same_target_type = baseline.target_type == candidate.target_type

    base_suite = (baseline.config_snapshot_json or {}).get("suite", {})
    cand_suite = (candidate.config_snapshot_json or {}).get("suite", {})
    same_suite = base_suite == cand_suite

    if not same_target_type:
        warnings.append(
            f"Incompatible target types: baseline='{baseline.target_type}', "
            f"candidate='{candidate.target_type}'."
        )
    if not same_dataset:
        warnings.append(
            "Dataset snapshots differ (data_hash mismatch). Comparisons only cover shared "
            "case keys and may not reflect an apples-to-apples benchmark."
        )
    if not same_suite:
        warnings.append(
            "Evaluator suite configurations differ between baseline and candidate runs."
        )
    non_terminal = []
    if baseline.status in ("queued", "running"):
        non_terminal.append(f"baseline ({baseline.status})")
    if candidate.status in ("queued", "running"):
        non_terminal.append(f"candidate ({candidate.status})")
    if non_terminal:
        warnings.append(
            f"Comparing non-terminal run(s): {', '.join(non_terminal)}. Results may change."
        )

    base_by_key = {r.case_key: r for r in baseline_results}
    cand_by_key = {r.case_key: r for r in candidate_results}
    shared_keys = sorted(set(base_by_key) & set(cand_by_key))
    baseline_only = sorted(set(base_by_key) - set(cand_by_key))
    candidate_only = sorted(set(cand_by_key) - set(base_by_key))

    if len(shared_keys) < MIN_SAMPLE_FOR_SIGNIFICANCE_NOTE:
        warnings.append(
            f"Sample size ({len(shared_keys)} shared case(s)) is too small to claim "
            "statistical significance."
        )

    case_diffs: list[dict[str, Any]] = []
    regressed_count = 0
    improved_count = 0
    unchanged_count = 0
    error_changed_count = 0
    error_unchanged_count = 0
    passed_to_error_count = 0

    for key in shared_keys:
        br = base_by_key[key]
        cr = cand_by_key[key]
        score_delta: float | None = None
        if br.overall_score is not None and cr.overall_score is not None:
            score_delta = round(cr.overall_score - br.overall_score, 4)

        if br.status == "error" and cr.status == "error":
            change = "error_unchanged"
            error_unchanged_count += 1
        elif (br.status == "error") != (cr.status == "error"):
            change = "error_changed"
            error_changed_count += 1
            if br.status == "passed" and cr.status == "error":
                passed_to_error_count += 1
        elif br.status == "passed" and cr.status == "failed":
            change = "regressed"
            regressed_count += 1
        elif br.status == "failed" and cr.status == "passed":
            change = "improved"
            improved_count += 1
        elif score_delta is not None and score_delta <= -score_delta_threshold:
            change = "regressed"
            regressed_count += 1
        elif score_delta is not None and score_delta >= score_delta_threshold:
            change = "improved"
            improved_count += 1
        else:
            change = "unchanged"
            unchanged_count += 1

        b_tokens = (
            (br.prompt_tokens or 0) + (br.completion_tokens or 0)
            if (br.prompt_tokens is not None or br.completion_tokens is not None)
            else None
        )
        c_tokens = (
            (cr.prompt_tokens or 0) + (cr.completion_tokens or 0)
            if (cr.prompt_tokens is not None or cr.completion_tokens is not None)
            else None
        )

        # Evaluator-level score deltas (including llm_judge) for this case.
        b_evals = {
            str(e.get("evaluator_name") or e.get("evaluator_type")): e.get("score")
            for e in (br.evaluator_results_json or [])
        }
        c_evals = {
            str(e.get("evaluator_name") or e.get("evaluator_type")): e.get("score")
            for e in (cr.evaluator_results_json or [])
        }
        if isinstance(br.judge_results_json, dict):
            b_evals["llm_judge"] = br.judge_results_json.get("score")
        if isinstance(cr.judge_results_json, dict):
            c_evals["llm_judge"] = cr.judge_results_json.get("score")
        eval_deltas: dict[str, float | None] = {}
        for ev_key in sorted(set(b_evals) | set(c_evals)):
            bv = b_evals.get(ev_key)
            cv = c_evals.get(ev_key)
            if isinstance(bv, (int, float)) and isinstance(cv, (int, float)):
                eval_deltas[ev_key] = round(float(cv) - float(bv), 4)
            else:
                eval_deltas[ev_key] = None

        case_diffs.append(
            {
                "case_key": key,
                "category": cr.category or br.category,
                "change": change,
                "baseline_status": br.status,
                "candidate_status": cr.status,
                "baseline_score": br.overall_score,
                "candidate_score": cr.overall_score,
                "score_delta": score_delta,
                "latency_delta_ms": (
                    (cr.duration_ms - br.duration_ms)
                    if br.duration_ms is not None and cr.duration_ms is not None
                    else None
                ),
                "token_delta": (
                    (c_tokens - b_tokens) if b_tokens is not None and c_tokens is not None else None
                ),
                "evaluator_deltas": eval_deltas,
            }
        )

    b_metrics = baseline.summary_metrics_json or {}
    c_metrics = candidate.summary_metrics_json or {}
    pass_rate_delta = round(
        float(c_metrics.get("pass_rate", 0.0)) - float(b_metrics.get("pass_rate", 0.0)), 4
    )
    avg_score_delta = round(
        float(c_metrics.get("avg_overall_score", 0.0))
        - float(b_metrics.get("avg_overall_score", 0.0)),
        4,
    )
    b_lat = b_metrics.get("latency_ms", {}) if isinstance(b_metrics.get("latency_ms"), dict) else {}
    c_lat = c_metrics.get("latency_ms", {}) if isinstance(c_metrics.get("latency_ms"), dict) else {}
    b_tok = b_metrics.get("tokens", {}) if isinstance(b_metrics.get("tokens"), dict) else {}
    c_tok = c_metrics.get("tokens", {}) if isinstance(c_metrics.get("tokens"), dict) else {}

    if not same_target_type or not same_dataset or not same_suite:
        verdict = "incompatible"
    elif (
        regressed_count > 0 or passed_to_error_count > 0 or pass_rate_delta < -score_delta_threshold
    ):
        verdict = "regressed"
    elif improved_count > 0 or pass_rate_delta > score_delta_threshold:
        verdict = "improved"
    else:
        verdict = "neutral"

    if error_unchanged_count > 0:
        warnings.append(
            f"{error_unchanged_count} shared case(s) errored in both baseline and candidate runs."
        )
    if passed_to_error_count > 0:
        warnings.append(
            f"{passed_to_error_count} previously passing case(s) errored in the candidate run."
        )

    return {
        "verdict": verdict,
        "compatible": same_target_type and same_dataset and same_suite,
        "compatibility": {
            "same_target_type": same_target_type,
            "same_dataset_snapshot": same_dataset,
            "same_suite_config": same_suite,
        },
        "warnings": warnings,
        "baseline_run_id": str(baseline.id),
        "candidate_run_id": str(candidate.id),
        "baseline_config_hash": baseline.config_hash,
        "candidate_config_hash": candidate.config_hash,
        "shared_cases": len(shared_keys),
        "baseline_only_cases": baseline_only,
        "candidate_only_cases": candidate_only,
        "counts": {
            "regressed": regressed_count,
            "improved": improved_count,
            "unchanged": unchanged_count,
            "error_changed": error_changed_count,
            "error_unchanged": error_unchanged_count,
        },
        "deltas": {
            "pass_rate": pass_rate_delta,
            "avg_overall_score": avg_score_delta,
            "p50_latency_ms": round(float(c_lat.get("p50", 0.0)) - float(b_lat.get("p50", 0.0)), 2),
            "p95_latency_ms": round(float(c_lat.get("p95", 0.0)) - float(b_lat.get("p95", 0.0)), 2),
            "avg_tokens_per_case": round(
                float(c_tok.get("avg_per_case", 0.0)) - float(b_tok.get("avg_per_case", 0.0)), 2
            ),
        },
        "cases": case_diffs,
    }
