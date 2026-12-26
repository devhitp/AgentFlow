"""Owner-scoped service layer for submitting, listing, cancelling, and comparing eval runs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.evaluations.comparison import compare_evaluation_runs
from app.evaluations.queue import EvaluationJobQueue
from app.evaluations.runner import EvaluationRunLimits
from app.evaluations.schemas import EvaluationRunCreate, validate_idempotency_key_value
from app.evaluations.snapshot import (
    build_agent_snapshot_bundle,
    build_data_snapshot,
)
from app.models.agent_knowledge_binding import AgentKnowledgeBinding
from app.models.agent_memory import AgentMemory
from app.models.evaluation_case import EvaluationCase
from app.models.evaluation_case_result import EvaluationCaseResult
from app.models.evaluation_job import EvaluationJob
from app.models.evaluation_run import EvaluationRun
from app.models.knowledge_base import KnowledgeBase
from app.models.knowledge_document import KnowledgeDocument
from app.services.agent import AgentService
from app.services.evaluation_dataset_service import EvaluationDatasetService
from app.services.evaluation_suite_service import EvaluationSuiteService
from app.services.tools import ToolBindingService
from app.tools.registry import ToolRegistry
from app.workflows.queue import RetryPolicyConfig


def _run_not_found() -> AppError:
    return AppError(
        "Evaluation run not found",
        code="evaluation_run_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _job_not_found() -> AppError:
    return AppError(
        "Evaluation job not found",
        code="evaluation_job_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class EvaluationRunService:
    """Coordinates immutable snapshots, atomic enqueue, cancellation, and comparisons."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        tool_binding_service: ToolBindingService,
        tool_registry: ToolRegistry,
        dataset_service: EvaluationDatasetService,
        suite_service: EvaluationSuiteService,
        retry_policy: RetryPolicyConfig | None = None,
        limits: EvaluationRunLimits | None = None,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._tool_binding_service = tool_binding_service
        self._tool_registry = tool_registry
        self._dataset_service = dataset_service
        self._suite_service = suite_service
        self._queue = EvaluationJobQueue(session, policy=retry_policy)
        self._limits = limits or EvaluationRunLimits()

    async def _collect_kb_refs(self, *, owner_id: UUID, agent_id: UUID) -> list[dict[str, Any]]:
        bindings = (
            (
                await self._session.execute(
                    select(AgentKnowledgeBinding.knowledge_base_id).where(
                        AgentKnowledgeBinding.agent_id == agent_id,
                        AgentKnowledgeBinding.enabled.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        if not bindings:
            return []
        refs: list[dict[str, Any]] = []
        kbs = (
            (
                await self._session.execute(
                    select(KnowledgeBase).where(
                        KnowledgeBase.id.in_(bindings),
                        KnowledgeBase.owner_id == owner_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        for kb in kbs:
            docs = (
                await self._session.execute(
                    select(
                        KnowledgeDocument.checksum_sha256,
                        KnowledgeDocument.embedding_model,
                        KnowledgeDocument.embedding_dimensions,
                    ).where(
                        KnowledgeDocument.knowledge_base_id == kb.id,
                        KnowledgeDocument.owner_id == owner_id,
                        KnowledgeDocument.status == "completed",
                    )
                )
            ).all()
            checksums = sorted(str(d[0]) for d in docs)
            emb_model = next((d[1] for d in docs if d[1]), None)
            emb_dims = next((d[2] for d in docs if d[2]), None)
            refs.append(
                {
                    "kb_id": kb.id,
                    "name": kb.name,
                    "document_count": len(checksums),
                    "document_checksums": checksums,
                    "embedding_model": emb_model,
                    "embedding_dimensions": emb_dims,
                }
            )
        return refs

    async def _collect_memory_refs(self, *, owner_id: UUID, agent_id: UUID) -> list[dict[str, Any]]:
        rows = (
            (
                await self._session.execute(
                    select(AgentMemory).where(
                        AgentMemory.owner_id == owner_id,
                        AgentMemory.agent_id == agent_id,
                        AgentMemory.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        return [
            {
                "memory_id": m.id,
                "memory_type": m.memory_type,
                "content": m.content,
                "updated_at": m.updated_at,
            }
            for m in rows
        ]

    async def enqueue_run(
        self,
        *,
        owner_id: UUID,
        data: EvaluationRunCreate,
        idempotency_key: str | None = None,
    ) -> EvaluationRun:
        validated_header_key: str | None = None
        if idempotency_key is not None:
            try:
                validated_header_key = validate_idempotency_key_value(idempotency_key)
            except ValueError as exc:
                raise AppError(
                    str(exc),
                    code="invalid_idempotency_key",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                ) from exc
        if (
            data.idempotency_key is not None
            and validated_header_key is not None
            and data.idempotency_key != validated_header_key
        ):
            raise AppError(
                "Conflicting Idempotency-Key header and request body idempotency_key.",
                code="conflicting_idempotency_key",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        resolved_key = data.idempotency_key or validated_header_key
        if resolved_key:
            existing = (
                await self._session.execute(
                    select(EvaluationRun).where(
                        EvaluationRun.owner_id == owner_id,
                        EvaluationRun.idempotency_key == resolved_key,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return existing

        if data.target_type != "agent":
            raise AppError(
                "Isolated workflow evaluation execution is deferred; select target_type='agent'.",
                code="workflow_eval_unsupported",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        agent = await self._agent_service.get_agent(owner_id=owner_id, agent_id=data.target_id)
        if not agent.is_active:
            raise AppError(
                "Inactive agents cannot be evaluated.",
                code="agent_inactive",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        dataset = await self._dataset_service.get_dataset(
            owner_id=owner_id, dataset_id=data.dataset_id
        )
        suite = await self._suite_service.get_suite(owner_id=owner_id, suite_id=data.suite_id)

        active_cases = list(
            (
                await self._session.execute(
                    select(EvaluationCase)
                    .where(
                        EvaluationCase.dataset_id == dataset.id,
                        EvaluationCase.owner_id == owner_id,
                        EvaluationCase.is_active.is_(True),
                    )
                    .order_by(EvaluationCase.sequence_number.asc(), EvaluationCase.case_key.asc())
                )
            )
            .scalars()
            .all()
        )
        if not active_cases:
            raise AppError(
                "Dataset has no active test cases to evaluate.",
                code="empty_evaluation_dataset",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if len(active_cases) > self._limits.max_cases_per_run:
            raise AppError(
                f"Dataset has {len(active_cases)} active cases, exceeding the server limit "
                f"of {self._limits.max_cases_per_run} cases per run.",
                code="eval_case_limit_exceeded",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        enabled_tool_names = await self._tool_binding_service.get_enabled_tool_names(
            agent_id=agent.id
        )
        enabled_tools = self._tool_registry.get_definitions_for(enabled_tool_names)
        kb_refs = await self._collect_kb_refs(owner_id=owner_id, agent_id=agent.id)
        mem_refs = await self._collect_memory_refs(owner_id=owner_id, agent_id=agent.id)

        data_snapshot = build_data_snapshot(
            dataset_id=str(dataset.id),
            dataset_name=dataset.name,
            dataset_version=dataset.version,
            target_type=dataset.target_type,
            cases=[
                {
                    "case_id": str(c.id),
                    "case_key": c.case_key,
                    "category": c.category,
                    "sequence_number": c.sequence_number,
                    "input_message": c.input_message,
                    "expected_output": c.expected_output,
                    "expected_tools": c.expected_tools_json,
                    "expected_tool_args": c.expected_tool_args_json,
                    "expected_workflow_status": c.expected_workflow_status,
                    "reference_context": c.reference_context,
                    "metadata_json": c.metadata_json,
                }
                for c in active_cases
            ],
        )
        bundle = build_agent_snapshot_bundle(
            agent={
                "agent_id": agent.id,
                "name": agent.name,
                "description": agent.description,
                "system_prompt": agent.system_prompt,
                "provider": agent.provider,
                "model_name": agent.model_name,
                "temperature": agent.temperature,
                "max_tokens": agent.max_tokens,
                "is_active": agent.is_active,
                "updated_at": agent.updated_at,
            },
            tools=enabled_tools,
            suite={
                "suite_id": suite.id,
                "name": suite.name,
                "version": suite.version,
                "evaluators": suite.evaluators_json,
                "thresholds": suite.thresholds_json,
                "judge_provider": suite.judge_provider,
                "judge_model": suite.judge_model,
                "judge_temperature": suite.judge_temperature,
                "judge_max_tokens": suite.judge_max_tokens,
            },
            data_snapshot=data_snapshot,
            execution_limits={
                "max_cases_per_run": self._limits.max_cases_per_run,
                "case_concurrency": self._limits.case_concurrency,
                "case_timeout_seconds": self._limits.case_timeout_seconds,
                "run_timeout_seconds": self._limits.run_timeout_seconds,
                "judge_max_retries": self._limits.judge_max_retries,
                "max_input_bytes": self._limits.max_input_bytes,
                "max_output_bytes": self._limits.max_output_bytes,
            },
            kb_refs=kb_refs,
            memory_refs=mem_refs,
        )
        plain_cfg, plain_data = bundle.to_plain_dicts()
        meta_dict = bundle.snapshot_meta.model_dump(mode="json")

        run = EvaluationRun(
            owner_id=owner_id,
            dataset_id=dataset.id,
            suite_id=suite.id,
            target_type="agent",
            target_id=agent.id,
            label=data.label,
            config_snapshot_json=plain_cfg,
            data_snapshot_json=plain_data,
            snapshot_meta_json=meta_dict,
            config_hash=bundle.snapshot_meta.config_hash,
            data_hash=bundle.snapshot_meta.data_hash,
            status="queued",
            total_cases=len(active_cases),
            idempotency_key=resolved_key,
        )
        try:
            self._session.add(run)
            await self._session.flush()
            await self._queue.enqueue_job(run_id=run.id, owner_id=owner_id, commit=False)
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            if resolved_key:
                existing = (
                    await self._session.execute(
                        select(EvaluationRun).where(
                            EvaluationRun.owner_id == owner_id,
                            EvaluationRun.idempotency_key == resolved_key,
                        )
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    return existing
            raise AppError(
                "Could not enqueue evaluation run due to a uniqueness conflict.",
                code="evaluation_enqueue_conflict",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        await self._session.refresh(run)
        return run

    async def list_runs(
        self,
        *,
        owner_id: UUID,
        target_id: UUID | None = None,
        dataset_id: UUID | None = None,
        run_status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[EvaluationRun], int]:
        conditions = [EvaluationRun.owner_id == owner_id]
        if target_id is not None:
            conditions.append(EvaluationRun.target_id == target_id)
        if dataset_id is not None:
            conditions.append(EvaluationRun.dataset_id == dataset_id)
        if run_status is not None:
            conditions.append(EvaluationRun.status == run_status)

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(EvaluationRun).where(*conditions)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(EvaluationRun)
                    .where(*conditions)
                    .order_by(desc(EvaluationRun.created_at), desc(EvaluationRun.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_run(self, *, owner_id: UUID, run_id: UUID) -> EvaluationRun:
        stmt = select(EvaluationRun).where(
            EvaluationRun.id == run_id,
            EvaluationRun.owner_id == owner_id,
        )
        run = (await self._session.execute(stmt)).scalar_one_or_none()
        if run is None:
            raise _run_not_found()
        return run

    async def list_case_results(
        self,
        *,
        owner_id: UUID,
        run_id: UUID,
        case_status: str | None = None,
        passed: bool | None = None,
        category: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[EvaluationCaseResult], int]:
        await self.get_run(owner_id=owner_id, run_id=run_id)
        conditions = [
            EvaluationCaseResult.run_id == run_id,
            EvaluationCaseResult.owner_id == owner_id,
        ]
        if case_status is not None:
            conditions.append(EvaluationCaseResult.status == case_status)
        if passed is not None:
            conditions.append(EvaluationCaseResult.passed.is_(passed))
        if category is not None:
            conditions.append(EvaluationCaseResult.category == category)

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(EvaluationCaseResult).where(*conditions)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(EvaluationCaseResult)
                    .where(*conditions)
                    .order_by(EvaluationCaseResult.case_key.asc())
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def cancel_run(self, *, owner_id: UUID, run_id: UUID) -> EvaluationRun:
        """Atomically cancel a queued or running owned evaluation run.

        Uses conditional SQL UPDATEs guarded by ``(id, owner_id, status)`` so a
        concurrent worker transitioning the run to a terminal status cannot be
        overwritten or stamped with a stale ``cancel_requested_at``.
        """
        now = datetime.now(UTC)

        queued_res = await self._session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.id == run_id,
                EvaluationRun.owner_id == owner_id,
                EvaluationRun.status == "queued",
            )
            .values(
                status="cancelled",
                cancel_requested_at=now,
                completed_at=now,
                updated_at=now,
            )
        )
        if queued_res.rowcount == 1:
            await self._queue.cancel_jobs_for_run(run_id=run_id, commit=False)
            await self._session.commit()
            return (
                await self._session.execute(
                    select(EvaluationRun)
                    .where(EvaluationRun.id == run_id, EvaluationRun.owner_id == owner_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()

        running_res = await self._session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.id == run_id,
                EvaluationRun.owner_id == owner_id,
                EvaluationRun.status == "running",
            )
            .values(
                cancel_requested_at=func.coalesce(EvaluationRun.cancel_requested_at, now),
                updated_at=now,
            )
        )
        if running_res.rowcount == 1:
            await self._session.commit()
            return (
                await self._session.execute(
                    select(EvaluationRun)
                    .where(EvaluationRun.id == run_id, EvaluationRun.owner_id == owner_id)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()

        await self._session.rollback()
        current = (
            await self._session.execute(
                select(EvaluationRun)
                .where(EvaluationRun.id == run_id, EvaluationRun.owner_id == owner_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if current is None:
            raise _run_not_found()
        if current.status == "cancelled":
            return current
        raise AppError(
            f"Cannot cancel evaluation run in terminal status '{current.status}'.",
            code="invalid_cancellation_state",
            status_code=status.HTTP_409_CONFLICT,
        )

    async def get_run_job(self, *, owner_id: UUID, run_id: UUID) -> EvaluationJob:
        await self.get_run(owner_id=owner_id, run_id=run_id)
        stmt = (
            select(EvaluationJob)
            .where(EvaluationJob.run_id == run_id, EvaluationJob.owner_id == owner_id)
            .order_by(desc(EvaluationJob.created_at))
            .limit(1)
        )
        job = (await self._session.execute(stmt)).scalar_one_or_none()
        if job is None:
            raise _job_not_found()
        return job

    async def compare_runs(
        self,
        *,
        owner_id: UUID,
        baseline_run_id: UUID,
        candidate_run_id: UUID,
        score_delta_threshold: float = 0.05,
    ) -> dict[str, Any]:
        if baseline_run_id == candidate_run_id:
            raise AppError(
                "Select two different evaluation runs to compare.",
                code="self_comparison_not_allowed",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        baseline = await self.get_run(owner_id=owner_id, run_id=baseline_run_id)
        candidate = await self.get_run(owner_id=owner_id, run_id=candidate_run_id)
        base_results = list(
            (
                await self._session.execute(
                    select(EvaluationCaseResult).where(
                        EvaluationCaseResult.run_id == baseline.id,
                        EvaluationCaseResult.owner_id == owner_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        cand_results = list(
            (
                await self._session.execute(
                    select(EvaluationCaseResult).where(
                        EvaluationCaseResult.run_id == candidate.id,
                        EvaluationCaseResult.owner_id == owner_id,
                    )
                )
            )
            .scalars()
            .all()
        )
        return compare_evaluation_runs(
            baseline=baseline,
            baseline_results=base_results,
            candidate=candidate,
            candidate_results=cand_results,
            score_delta_threshold=score_delta_threshold,
        )
