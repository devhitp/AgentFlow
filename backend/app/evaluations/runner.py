"""Isolated batch evaluation runner (reuses AgentExecutionService without pollution)."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.core.logging import log_context
from app.core.metrics import MetricsRegistry
from app.evaluations.aggregation import (
    compute_run_summary_metrics,
    determine_run_terminal_status,
)
from app.evaluations.evaluators.base import EvaluatorInput, bound_text
from app.evaluations.evaluators.llm_judge import LLMJudgeEvaluator
from app.evaluations.evaluators.registry import (
    EvaluatorRegistry,
    create_default_evaluator_registry,
)
from app.models.evaluation_case_result import EvaluationCaseResult
from app.models.evaluation_run import EvaluationRun
from app.providers.base import ModelProvider
from app.services.execution import AgentExecutionService

logger = logging.getLogger(__name__)

_RETRYABLE_CASE_STATUSES: tuple[str, ...] = ("error", "cancelled")
_FINALIZED_CASE_STATUSES: tuple[str, ...] = ("passed", "failed", "interrupted_approval")


@dataclass(frozen=True, slots=True)
class EvaluationRunLimits:
    """Server-enforced bounds for a batch evaluation run."""

    max_cases_per_run: int = 100
    case_concurrency: int = 1
    case_timeout_seconds: float = 120.0
    run_timeout_seconds: float = 1800.0
    judge_max_retries: int = 1
    max_input_bytes: int = 16384
    max_output_bytes: int = 32768


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _uuid_or_none(raw: Any) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None


def _compute_weighted_score(
    eval_entries: list[dict[str, Any]],
    *,
    judge_outcome: dict[str, Any] | None,
    judge_weight: float,
    judge_required: bool = False,
    min_case_score: float,
) -> tuple[float | None, bool, bool]:
    """Return `(overall_score, passed, had_required_error)`."""
    weighted_sum = 0.0
    total_weight = 0.0
    required_failed = False
    had_error = False

    for entry in eval_entries:
        st = entry.get("status")
        weight = float(entry.get("weight", 1.0))
        required = bool(entry.get("required", False))
        if st == "error":
            had_error = True
            if required:
                required_failed = True
            continue
        if st == "skipped":
            continue
        if required and entry.get("passed") is False:
            required_failed = True
        score = entry.get("score")
        if isinstance(score, (int, float)):
            weighted_sum += float(score) * weight
            total_weight += weight

    if isinstance(judge_outcome, dict):
        j_status = judge_outcome.get("status")
        if j_status == "error":
            had_error = True
            if judge_required:
                required_failed = True
        elif j_status in ("passed", "failed") and isinstance(
            judge_outcome.get("score"), (int, float)
        ):
            if judge_required and judge_outcome.get("passed") is False:
                required_failed = True
            weighted_sum += float(judge_outcome["score"]) * judge_weight
            total_weight += judge_weight

    if total_weight == 0.0:
        return None, False, had_error
    overall = round(weighted_sum / total_weight, 4)
    passed = (not required_failed) and (overall >= min_case_score)
    return overall, passed, had_error


class EvaluationRunner:
    """Executes an evaluation run's frozen cases in complete isolation from normal tables."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        agent_exec_service_factory: Callable[[AsyncSession], AgentExecutionService],
        providers: dict[str, ModelProvider],
        evaluator_registry: EvaluatorRegistry | None = None,
        limits: EvaluationRunLimits | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._agent_exec_service_factory = agent_exec_service_factory
        self._providers = providers
        self._registry = evaluator_registry or create_default_evaluator_registry()
        self._limits = limits or EvaluationRunLimits()
        self._metrics = metrics

    async def _is_cancel_requested(self, run_id: UUID) -> bool:
        async with self._session_factory() as s:
            run = await s.get(EvaluationRun, run_id)
            return run is None or run.cancel_requested_at is not None or run.status == "cancelled"

    async def _persist_case_result(self, *, result: EvaluationCaseResult) -> bool:
        """Persist a case result, replacing only prior retryable ('error'/'cancelled') rows.

        Finalized rows ('passed', 'failed', 'interrupted_approval') are preserved and
        never overwritten. Returns ``True`` when the row was written, ``False`` if skipped.
        """
        async with self._session_factory() as s:
            existing_status = (
                await s.execute(
                    select(EvaluationCaseResult.status).where(
                        EvaluationCaseResult.run_id == result.run_id,
                        EvaluationCaseResult.case_key == result.case_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_status is not None:
                if existing_status not in _RETRYABLE_CASE_STATUSES:
                    return False
                await s.execute(
                    delete(EvaluationCaseResult).where(
                        EvaluationCaseResult.run_id == result.run_id,
                        EvaluationCaseResult.case_key == result.case_key,
                        EvaluationCaseResult.status.in_(_RETRYABLE_CASE_STATUSES),
                    )
                )
            s.add(result)
            await s.commit()
            return True

    async def _execute_single_case(
        self,
        *,
        run_id: UUID,
        owner_id: UUID,
        target_type: str,
        target_id: UUID,
        case: dict[str, Any],
        suite_cfg: dict[str, Any],
        target_model_name: str | None,
    ) -> None:
        case_key = str(case["case_key"])
        case_id = _uuid_or_none(case.get("case_id"))
        input_message = bound_text(
            str(case["input_message"]), max_bytes=self._limits.max_input_bytes
        )
        expected_snapshot = {
            "expected_output": case.get("expected_output"),
            "expected_tools": case.get("expected_tools"),
            "expected_tool_args": case.get("expected_tool_args"),
            "expected_workflow_status": case.get("expected_workflow_status"),
            "reference_context": case.get("reference_context"),
        }

        if await self._is_cancel_requested(run_id):
            await self._persist_case_result(
                result=EvaluationCaseResult(
                    run_id=run_id,
                    case_id=case_id,
                    owner_id=owner_id,
                    case_key=case_key,
                    category=case.get("category"),
                    status="cancelled",
                    input_message=input_message,
                    expected_snapshot_json=expected_snapshot,
                    error_code="run_cancelled",
                    error_message="Evaluation run was cancelled before this case executed.",
                )
            )
            return

        if target_type != "agent":
            # Workflow evaluation isolation is deferred safely to prevent creating normal
            # workflow_executions / langgraph_checkpoints rows or auto-approving interrupts.
            await self._persist_case_result(
                result=EvaluationCaseResult(
                    run_id=run_id,
                    case_id=case_id,
                    owner_id=owner_id,
                    case_key=case_key,
                    category=case.get("category"),
                    status="error",
                    input_message=input_message,
                    expected_snapshot_json=expected_snapshot,
                    error_code="workflow_eval_unsupported",
                    error_message=(
                        "Isolated workflow evaluation execution is not enabled yet; "
                        "evaluate individual agents instead."
                    ),
                )
            )
            return

        started = time.perf_counter()
        actual_output: str | None = None
        actual_model: str | None = None
        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        duration_ms: int | None = None
        tool_calls_list: list[dict[str, Any]] = []
        retrieval_meta: dict[str, Any] | None = None
        exec_error_code: str | None = None
        exec_error_msg: str | None = None

        # Each concurrent case MUST own its own AsyncSession.
        try:
            async with self._session_factory() as case_session:
                exec_service = self._agent_exec_service_factory(case_session)
                outcome = await asyncio.wait_for(
                    exec_service.run_agent_isolated(
                        owner_id=owner_id,
                        agent_id=target_id,
                        message=input_message,
                    ),
                    timeout=self._limits.case_timeout_seconds,
                )
            duration_ms = (
                outcome.total_duration_ms
                if outcome.total_duration_ms is not None
                else max(0, int((time.perf_counter() - started) * 1000))
            )
            actual_model = outcome.model_name
            prompt_tokens = outcome.prompt_tokens
            completion_tokens = outcome.completion_tokens
            tool_calls_list = [tc.to_dict() for tc in outcome.tool_calls]
            retrieval_meta = outcome.retrieval_metadata
            if outcome.status == "succeeded":
                actual_output = bound_text(
                    outcome.output_message, max_bytes=self._limits.max_output_bytes
                )
            else:
                exec_error_code = outcome.error_code
                exec_error_msg = outcome.error_message
        except TimeoutError:
            duration_ms = max(0, int((time.perf_counter() - started) * 1000))
            exec_error_code = "eval_case_timeout"
            exec_error_msg = (
                f"Evaluation case exceeded timeout ({self._limits.case_timeout_seconds:.0f}s)."
            )
        except AppError as exc:
            duration_ms = max(0, int((time.perf_counter() - started) * 1000))
            exec_error_code = exc.code
            exec_error_msg = exc.message[:500]
        except Exception:
            duration_ms = max(0, int((time.perf_counter() - started) * 1000))
            logger.exception("Unexpected error in isolated evaluation case=%s", case_key)
            exec_error_code = "eval_case_error"
            exec_error_msg = "An unexpected error occurred while executing this evaluation case."

        evaluator_results: list[dict[str, Any]] = []
        judge_result_dict: dict[str, Any] | None = None
        thresholds = suite_cfg.get("thresholds") or {}
        min_case_score = float(thresholds.get("min_case_score", 0.5))
        on_judge_error = str(thresholds.get("on_judge_error", "error"))
        judge_weight = 1.0
        judge_required = False
        cancelled_mid_case = await self._is_cancel_requested(run_id)
        saw_enabled_judge = False

        if cancelled_mid_case:
            case_status = "cancelled"
            overall_score: float | None = None
            passed: bool | None = None
            exec_error_code = "run_cancelled"
            exec_error_msg = "Evaluation run was cancelled while this case was executing."
        elif exec_error_code is not None:
            case_status = "error"
            overall_score = None
            passed = None
        else:
            ev_input = EvaluatorInput(
                case_key=case_key,
                input_message=input_message,
                actual_output=actual_output,
                expected_output=case.get("expected_output"),
                expected_tools=tuple(case.get("expected_tools") or ()),
                expected_tool_args=case.get("expected_tool_args"),
                expected_workflow_status=case.get("expected_workflow_status"),
                reference_context=case.get("reference_context"),
                tool_calls=tuple(tool_calls_list),
                retrieval_metadata=retrieval_meta,
                duration_ms=duration_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                metadata=case.get("metadata_json") or {},
            )

            for ev_spec in suite_cfg.get("evaluators") or []:
                if not ev_spec.get("enabled", True):
                    continue
                ev_type = str(ev_spec["evaluator_type"])
                ev_name = ev_spec.get("name") or ev_type
                ev_weight = float(ev_spec.get("weight", 1.0))
                ev_required = bool(ev_spec.get("required", False))
                ev_cfg = ev_spec.get("config") or {}

                if ev_type == "llm_judge":
                    if saw_enabled_judge:
                        judge_result_dict = {
                            "status": "error",
                            "score": None,
                            "passed": None,
                            "reasoning": None,
                            "evidence": [],
                            "provider": None,
                            "model_name": None,
                            "attempts": 0,
                            "error_code": "multiple_judges_not_supported",
                            "error_message": (
                                "Suite defines multiple enabled llm_judge evaluators; "
                                "only one is supported per suite."
                            ),
                        }
                        if self._metrics is not None:
                            self._metrics.inc_eval_judge_error()
                        continue
                    saw_enabled_judge = True
                    judge_weight = ev_weight
                    judge_required = ev_required
                    judge_info = suite_cfg.get("judge") or {}
                    j_provider_id = judge_info.get("provider")
                    j_model = judge_info.get("model")
                    provider_obj = (
                        self._providers.get(str(j_provider_id)) if j_provider_id else None
                    )
                    if provider_obj is None or not j_model:
                        judge_result_dict = {
                            "status": "error",
                            "score": None,
                            "passed": None,
                            "reasoning": None,
                            "evidence": [],
                            "provider": j_provider_id,
                            "model_name": j_model,
                            "attempts": 0,
                            "error_code": "judge_unavailable",
                            "error_message": "Configured judge provider is unavailable.",
                        }
                    else:
                        judge = LLMJudgeEvaluator(
                            provider=provider_obj,
                            provider_id=str(j_provider_id),
                            model_name=str(j_model),
                            temperature=judge_info.get("temperature", 0.0),
                            max_tokens=judge_info.get("max_tokens", 512),
                            max_retries=self._limits.judge_max_retries,
                            target_model_name=target_model_name,
                        )
                        judge_started = time.perf_counter()
                        try:
                            j_outcome = await asyncio.wait_for(
                                judge.evaluate(
                                    ev_input,
                                    rubric=ev_cfg.get("rubric"),
                                    pass_threshold=float(
                                        ev_cfg.get("pass_threshold", min_case_score)
                                    ),
                                ),
                                timeout=self._limits.case_timeout_seconds,
                            )
                            judge_result_dict = j_outcome.to_dict()
                            if j_outcome.status == "error" and self._metrics is not None:
                                self._metrics.inc_eval_judge_error()
                        except TimeoutError:
                            j_dur = max(0, int((time.perf_counter() - judge_started) * 1000))
                            judge_result_dict = {
                                "status": "error",
                                "score": None,
                                "passed": None,
                                "reasoning": None,
                                "evidence": [],
                                "provider": str(j_provider_id),
                                "model_name": str(j_model),
                                "attempts": 1,
                                "duration_ms": j_dur,
                                "error_code": "judge_timeout",
                                "error_message": (
                                    f"LLM judge exceeded timeout "
                                    f"({self._limits.case_timeout_seconds:.0f}s)."
                                ),
                                "self_judged": bool(
                                    target_model_name
                                    and target_model_name.strip().lower()
                                    == str(j_model).strip().lower()
                                ),
                            }
                            if self._metrics is not None:
                                self._metrics.inc_eval_judge_error()
                    continue

                if not self._registry.has(ev_type):
                    entry = {
                        "evaluator_type": ev_type,
                        "evaluator_name": ev_name,
                        "evaluator_version": "unknown",
                        "status": "error",
                        "score": None,
                        "passed": None,
                        "reason": f"Evaluator '{ev_type}' is not registered.",
                        "evidence": {},
                        "error_code": "unknown_evaluator",
                        "error_message": f"Evaluator '{ev_type}' is not registered.",
                        "duration_ms": 0,
                        "weight": ev_weight,
                        "required": ev_required,
                    }
                    evaluator_results.append(entry)
                    continue

                evaluator = self._registry.get(ev_type)
                try:
                    res_dict = evaluator.evaluate(ev_input, ev_cfg, name=ev_name).to_dict()
                except Exception:
                    logger.exception(
                        "Evaluator '%s' raised an unexpected error for case=%s",
                        ev_name,
                        case_key,
                    )
                    res_dict = {
                        "evaluator_type": ev_type,
                        "evaluator_name": ev_name,
                        "evaluator_version": getattr(evaluator, "version", "unknown"),
                        "status": "error",
                        "score": None,
                        "passed": None,
                        "reason": f"Evaluator '{ev_name}' failed unexpectedly.",
                        "evidence": {},
                        "error_code": "evaluator_runtime_error",
                        "error_message": f"Evaluator '{ev_name}' raised an unexpected error.",
                        "duration_ms": 0,
                    }
                res_dict["weight"] = ev_weight
                res_dict["required"] = ev_required
                evaluator_results.append(res_dict)

            # Respect on_judge_error="skip" only when judge is not explicitly required.
            judge_for_score = judge_result_dict
            if (
                judge_result_dict is not None
                and judge_result_dict.get("status") == "error"
                and on_judge_error == "skip"
                and not judge_required
            ):
                judge_for_score = None

            overall_score, passed_flag, had_error = _compute_weighted_score(
                evaluator_results,
                judge_outcome=judge_for_score,
                judge_weight=judge_weight,
                judge_required=judge_required,
                min_case_score=min_case_score,
            )
            if (
                judge_result_dict is not None
                and judge_result_dict.get("status") == "error"
                and (on_judge_error == "error" or judge_required)
            ):
                case_status = "error"
                passed = None
                exec_error_code = judge_result_dict.get("error_code")
                exec_error_msg = judge_result_dict.get("error_message")
            elif had_error and overall_score is None:
                case_status = "error"
                passed = None
            elif overall_score is None:
                # No evaluator produced a score (all skipped).
                case_status = "error"
                passed = None
                exec_error_code = "no_applicable_evaluators"
                exec_error_msg = "All configured evaluators were skipped for this case."
            else:
                case_status = "passed" if passed_flag else "failed"
                passed = passed_flag

        written = await self._persist_case_result(
            result=EvaluationCaseResult(
                run_id=run_id,
                case_id=case_id,
                owner_id=owner_id,
                case_key=case_key,
                category=case.get("category"),
                status=case_status,
                input_message=input_message,
                expected_snapshot_json=expected_snapshot,
                actual_output=actual_output,
                actual_model_name=actual_model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                duration_ms=duration_ms,
                tool_calls_json=tool_calls_list or None,
                retrieval_metadata_json=retrieval_meta,
                evaluator_results_json=evaluator_results or None,
                judge_results_json=judge_result_dict,
                overall_score=overall_score,
                passed=passed,
                error_code=exec_error_code,
                error_message=exec_error_msg[:500] if exec_error_msg else None,
            )
        )

        if written and self._metrics is not None:
            self._metrics.observe_eval_case(status=case_status)

    async def execute_run(self, *, run_id: UUID) -> EvaluationRun:
        """Execute all frozen cases for an evaluation run and persist aggregate metrics."""
        async with self._session_factory() as s:
            run = await s.get(EvaluationRun, run_id)
            if run is None:
                raise ValueError(f"EvaluationRun '{run_id}' not found")
            if run.status == "cancelled" or run.cancel_requested_at is not None:
                run.status = "cancelled"
                run.completed_at = run.completed_at or _utc_now()
                await s.commit()
                return run
            owner_id = run.owner_id
            target_type = run.target_type
            target_id = run.target_id
            cases = list((run.data_snapshot_json or {}).get("cases", []))[
                : self._limits.max_cases_per_run
            ]
            suite_cfg = dict((run.config_snapshot_json or {}).get("suite", {}))
            target_cfg = (run.config_snapshot_json or {}).get("target", {})
            target_model_name = (
                str(target_cfg.get("model_name")) if target_cfg.get("model_name") else None
            )
            run.status = "running"
            run.total_cases = len(cases)
            run.started_at = run.started_at or _utc_now()
            run.updated_at = _utc_now()
            await s.commit()

        # Idempotent retry support: skip finalized non-retryable case results;
        # cases previously left in 'error' or 'cancelled' are retried cleanly.
        async with self._session_factory() as s:
            finalized_keys = set(
                (
                    await s.execute(
                        select(EvaluationCaseResult.case_key).where(
                            EvaluationCaseResult.run_id == run_id,
                            EvaluationCaseResult.status.in_(_FINALIZED_CASE_STATUSES),
                        )
                    )
                )
                .scalars()
                .all()
            )
        pending_cases = [c for c in cases if str(c["case_key"]) not in finalized_keys]

        run_started = time.perf_counter()
        timed_out = False
        semaphore = asyncio.Semaphore(max(1, min(self._limits.case_concurrency, 8)))

        async def _bounded_case(case_data: dict[str, Any]) -> None:
            async with semaphore:
                await self._execute_single_case(
                    run_id=run_id,
                    owner_id=owner_id,
                    target_type=target_type,
                    target_id=target_id,
                    case=case_data,
                    suite_cfg=suite_cfg,
                    target_model_name=target_model_name,
                )

        with log_context(execution_id=run_id, user_id=owner_id):
            try:
                await asyncio.wait_for(
                    asyncio.gather(*(_bounded_case(c) for c in pending_cases)),
                    timeout=self._limits.run_timeout_seconds,
                )
            except TimeoutError:
                timed_out = True

        # Aggregate final status & metrics from persisted case results.
        async with self._session_factory() as s:
            run = await s.get(EvaluationRun, run_id)
            assert run is not None
            results = list(
                (
                    await s.execute(
                        select(EvaluationCaseResult)
                        .where(EvaluationCaseResult.run_id == run_id)
                        .order_by(EvaluationCaseResult.case_key)
                    )
                )
                .scalars()
                .all()
            )
            summary = compute_run_summary_metrics(results)
            run.completed_cases = summary["completed_cases"]
            run.passed_cases = summary["passed_cases"]
            run.failed_cases = summary["failed_cases"]
            run.error_cases = summary["error_cases"]
            run.summary_metrics_json = summary

            cancel_req = run.cancel_requested_at is not None or run.status == "cancelled"
            if timed_out and not cancel_req:
                run.status = "partial" if results else "failed"
                run.error_code = "eval_run_timeout"
                run.error_message = (
                    f"Evaluation run exceeded timeout ({self._limits.run_timeout_seconds:.0f}s)."
                )
            else:
                run.status = determine_run_terminal_status(
                    total_cases=len(cases),
                    passed_cases=summary["passed_cases"],
                    failed_cases=summary["failed_cases"],
                    error_cases=summary["error_cases"],
                    interrupted_cases=summary["interrupted_approval_cases"],
                    cancelled_cases=summary["cancelled_cases"],
                    cancel_requested=cancel_req,
                )
            run.completed_at = _utc_now()
            run.updated_at = _utc_now()
            await s.commit()
            await s.refresh(run)

        if self._metrics is not None:
            elapsed_ms = (time.perf_counter() - run_started) * 1000.0
            self._metrics.observe_eval_run(status=run.status, duration_ms=elapsed_ms)
        return run
