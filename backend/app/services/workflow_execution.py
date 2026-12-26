"""Durable workflow execution service: async enqueue, checkpointed worker runs, cancellation."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import status
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.models.agent import Agent
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_execution_approval import WorkflowExecutionApproval
from app.models.workflow_execution_job import WorkflowExecutionJob
from app.models.workflow_step import WorkflowStep
from app.services.execution import AgentExecutionService
from app.services.workflow_definition import (
    WorkflowDefinitionService,
    edge_model_to_schema,
    node_model_to_schema,
)
from app.workflows.compiler import LangGraphWorkflowCompiler
from app.workflows.events import ExecutionEventRecorder
from app.workflows.executor import WorkflowNodeExecutor
from app.workflows.persistence import WorkflowPersistenceService
from app.workflows.queue import RetryPolicyConfig, WorkflowJobQueue
from app.workflows.routing import WorkflowRoutingError
from app.workflows.state import WorkflowState
from app.workflows.validation import WorkflowValidationService


@dataclass(frozen=True, slots=True)
class WorkflowRunLimits:
    """Server-enforced execution limits for a workflow run."""

    max_agent_steps: int = 20
    max_duration_seconds: float = 300.0
    max_input_bytes: int = 16384
    max_state_bytes: int = 65536
    recursion_limit: int = 40
    max_attempts: int = 3


def _execution_not_found_error() -> AppError:
    return AppError(
        "Workflow execution not found",
        code="workflow_execution_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class WorkflowExecutionService:
    """Enqueues durable workflow executions, runs LangGraph checkpoints, and cancels safely."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        definition_service: WorkflowDefinitionService,
        validator: WorkflowValidationService,
        agent_execution_service: AgentExecutionService,
        compiler: LangGraphWorkflowCompiler | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
        retry_policy: RetryPolicyConfig | None = None,
        limits: WorkflowRunLimits | None = None,
    ) -> None:
        self._session = session
        self._definition_service = definition_service
        self._validator = validator
        self._agent_execution_service = agent_execution_service
        self._compiler = compiler or LangGraphWorkflowCompiler()
        self._checkpointer = checkpointer
        self._persistence = WorkflowPersistenceService(session)
        self._events = ExecutionEventRecorder(session)
        self._limits = limits or WorkflowRunLimits()
        self._retry_policy = retry_policy or RetryPolicyConfig(
            max_attempts=self._limits.max_attempts
        )
        self._queue = WorkflowJobQueue(session, policy=self._retry_policy)

    async def enqueue_workflow(
        self,
        *,
        owner_id: UUID,
        workflow_id: UUID,
        message: str,
        idempotency_key: str | None = None,
    ) -> tuple[WorkflowExecution, dict[UUID, str]]:
        """Validate and atomically persist a queued execution + durable queue job."""
        if len(message.encode("utf-8")) > self._limits.max_input_bytes:
            raise AppError(
                "Workflow input message exceeds maximum allowed size.",
                code="workflow_input_limit_exceeded",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        workflow = await self._definition_service.get_workflow(
            owner_id=owner_id,
            workflow_id=workflow_id,
        )
        if not workflow.is_active:
            raise AppError(
                "Inactive workflows cannot be executed",
                code="workflow_inactive",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if idempotency_key:
            existing_stmt = select(WorkflowExecution).where(
                WorkflowExecution.owner_id == owner_id,
                WorkflowExecution.workflow_id == workflow.id,
                WorkflowExecution.idempotency_key == idempotency_key,
            )
            existing = (await self._session.execute(existing_stmt)).scalar_one_or_none()
            if existing is not None:
                return await self.get_execution(owner_id=owner_id, execution_id=existing.id)

        node_schemas = [node_model_to_schema(n) for n in workflow.nodes]
        edge_schemas = [edge_model_to_schema(e) for e in workflow.edges]

        # Re-validate DAG invariants and agent ownership/active status before enqueueing.
        self._validator.validate_graph(nodes=node_schemas, edges=edge_schemas)
        await self._validator.validate_agent_ownership(
            session=self._session,
            owner_id=owner_id,
            nodes=node_schemas,
        )
        executable_node_count = sum(
            1 for n in node_schemas if n.type in ("agent", "approval", "supervisor")
        )

        try:
            execution = await self._persistence.create_execution(
                workflow_id=workflow.id,
                owner_id=owner_id,
                input_message=message,
                total_nodes=executable_node_count,
                status="queued",
                idempotency_key=idempotency_key,
                max_attempts=self._retry_policy.max_attempts,
                commit=False,
            )
            job = await self._queue.enqueue_job(
                workflow_execution_id=execution.id,
                owner_id=owner_id,
                job_type="start",
                max_attempts=self._retry_policy.max_attempts,
                commit=False,
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=workflow.id,
                owner_id=owner_id,
                job_id=job.id,
                event_type="execution_queued",
                metadata={"total_nodes": executable_node_count},
                commit=False,
            )
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            if idempotency_key:
                retry_stmt = select(WorkflowExecution).where(
                    WorkflowExecution.owner_id == owner_id,
                    WorkflowExecution.workflow_id == workflow.id,
                    WorkflowExecution.idempotency_key == idempotency_key,
                )
                existing = (await self._session.execute(retry_stmt)).scalar_one_or_none()
                if existing is not None:
                    return await self.get_execution(owner_id=owner_id, execution_id=existing.id)
            raise AppError(
                "Could not enqueue workflow execution.",
                code="workflow_enqueue_conflict",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        return await self.get_execution(owner_id=owner_id, execution_id=execution.id)

    async def execute_job(
        self,
        *,
        job: WorkflowExecutionJob,
        worker_id: str,
    ) -> WorkflowExecution | None:
        """Execute a claimed durable queue job inside a background worker runtime."""
        job_id = job.id
        job_owner_id = job.owner_id
        job_exec_id = job.workflow_execution_id
        job_attempt = job.attempt_count
        job_type = job.job_type
        job_resume_payload = job.resume_payload_json

        execution = await self._session.get(WorkflowExecution, job_exec_id)
        if execution is None:
            await self._queue.cancel_job(
                job_id=job_id,
                worker_id=worker_id,
                reason="Workflow execution record no longer exists",
            )
            return None

        # Verify owner relationship matches job.
        if execution.owner_id != job_owner_id:
            await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code="invalid_workflow_owner",
                error_message="Execution ownership mismatch detected.",
            )
            return execution

        # Handle terminal or cancelled executions before doing work.
        if execution.status in ("succeeded", "failed", "cancelled"):
            await self._queue.complete_job(job_id=job_id, worker_id=worker_id)
            return execution

        if execution.status == "cancel_requested":
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="cancelled",
                error_code="workflow_cancelled",
                error_message="Workflow execution was cancelled before running.",
                duration_ms=0,
            )
            await self._queue.cancel_job(job_id=job_id, worker_id=worker_id)
            return execution

        marked = await self._queue.mark_job_running(job_id=job_id, worker_id=worker_id)
        if not marked:
            return None

        await self._persistence.mark_running(execution, attempt_count=job_attempt)
        await self._events.record(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            owner_id=execution.owner_id,
            job_id=job_id,
            event_type="execution_resumed" if job_type == "resume" else "execution_started",
            metadata={"worker_id": worker_id, "attempt": job_attempt},
            commit=True,
        )

        try:
            workflow = await self._definition_service.get_workflow(
                owner_id=execution.owner_id,
                workflow_id=execution.workflow_id,
            )
            if not workflow.is_active:
                raise AppError(
                    "Inactive workflows cannot be executed",
                    code="workflow_inactive",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )

            node_schemas = [node_model_to_schema(n) for n in workflow.nodes]
            edge_schemas = [edge_model_to_schema(e) for e in workflow.edges]
            self._validator.validate_graph(nodes=node_schemas, edges=edge_schemas)
            found_agents = await self._validator.validate_agent_ownership(
                session=self._session,
                owner_id=execution.owner_id,
                nodes=node_schemas,
            )
            agent_name_map = {aid: ag.name for aid, ag in found_agents.items()}
        except AppError as exc:
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
                duration_ms=0,
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=execution.workflow_id,
                owner_id=execution.owner_id,
                job_id=job_id,
                event_type="execution_failed",
                metadata={"error_code": exc.code, "stage": "validation"},
                commit=True,
            )
            await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code=exc.code,
                error_message=exc.message,
            )
            return execution

        thread_id = execution.checkpoint_thread_id or str(execution.id)
        if execution.checkpoint_thread_id is None:
            execution.checkpoint_thread_id = thread_id
            await self._session.commit()

        node_executor = WorkflowNodeExecutor(
            owner_id=execution.owner_id,
            execution=execution,
            agent_execution_service=self._agent_execution_service,
            persistence=self._persistence,
            max_agent_steps=self._limits.max_agent_steps,
            max_state_bytes=self._limits.max_state_bytes,
            event_recorder=self._events,
            agent_names=agent_name_map,
        )
        compiled_graph = self._compiler.compile(
            nodes=node_schemas,
            edges=edge_schemas,
            node_executor=node_executor,
            checkpointer=self._checkpointer,
        )
        config = {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self._limits.recursion_limit,
        }

        # Determine invoke input: resume from approval, recover from checkpoint, or start fresh.
        graph_input: Any
        if job_type == "resume":
            graph_input = Command(resume=job_resume_payload or {"decision": "approved"})
        else:
            existing_checkpoint = (
                await self._checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
                if self._checkpointer is not None
                else None
            )
            if existing_checkpoint is not None:
                # Crash recovery: resume from the latest saved LangGraph checkpoint.
                graph_input = None
            else:
                initial_state: WorkflowState = {
                    "workflow_execution_id": str(execution.id),
                    "original_input": str(execution.input_json.get("message", "")),
                    "node_outputs": {},
                    "completed_nodes": [],
                    "current_node_key": None,
                    "last_output": "",
                    "step_results": [],
                    "route_decisions": [],
                    "error_code": None,
                    "error_message": None,
                }
                graph_input = initial_state

        execution_id = execution.id
        started = time.perf_counter()
        try:
            final_state: dict[str, Any] = await asyncio.wait_for(
                compiled_graph.ainvoke(graph_input, config=config),
                timeout=self._limits.max_duration_seconds,
            )
        except asyncio.CancelledError:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            await asyncio.shield(
                self._persistence.mark_terminal_failure(
                    execution=execution,
                    status="cancelled",
                    error_code="workflow_cancelled",
                    error_message="Workflow execution was cancelled before completion",
                    duration_ms=duration_ms,
                )
            )
            await asyncio.shield(self._queue.cancel_job(job_id=job_id, worker_id=worker_id))
            return execution
        except TimeoutError:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            msg = f"Workflow exceeded maximum duration ({self._limits.max_duration_seconds:.0f}s)"
            requeued, _, _ = await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code="workflow_timeout",
                error_message=msg,
            )
            if requeued:
                await self._mark_requeued(execution_id, "workflow_timeout", msg, job_id=job_id)
            else:
                await self._persistence.mark_terminal_failure(
                    execution=execution,
                    status="failed",
                    error_code="workflow_timeout",
                    error_message=msg,
                    duration_ms=duration_ms,
                )
                await self._events.record(
                    execution_id=execution.id,
                    workflow_id=execution.workflow_id,
                    owner_id=execution.owner_id,
                    job_id=job_id,
                    event_type="execution_failed",
                    metadata={"error_code": "workflow_timeout", "duration_ms": duration_ms},
                    commit=True,
                )
            return execution
        except GraphRecursionError:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            msg = "Workflow exceeded LangGraph recursion limit"
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code="workflow_recursion_limit_exceeded",
                error_message=msg,
                duration_ms=duration_ms,
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=execution.workflow_id,
                owner_id=execution.owner_id,
                job_id=job_id,
                event_type="execution_failed",
                metadata={
                    "error_code": "workflow_recursion_limit_exceeded",
                    "duration_ms": duration_ms,
                },
                commit=True,
            )
            await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code="workflow_recursion_limit_exceeded",
                error_message=msg,
            )
            return execution
        except WorkflowRoutingError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
                duration_ms=duration_ms,
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=execution.workflow_id,
                owner_id=execution.owner_id,
                job_id=job_id,
                event_type="execution_failed",
                metadata={"error_code": exc.code, "duration_ms": duration_ms},
                commit=True,
            )
            await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code=exc.code,
                error_message=exc.message,
            )
            return execution
        except AppError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            requeued, _, _ = await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code=exc.code,
                error_message=exc.message,
            )
            if requeued:
                await self._mark_requeued(execution_id, exc.code, exc.message, job_id=job_id)
            else:
                await self._persistence.mark_terminal_failure(
                    execution=execution,
                    status="failed",
                    error_code=exc.code,
                    error_message=exc.message,
                    duration_ms=duration_ms,
                )
                await self._events.record(
                    execution_id=execution.id,
                    workflow_id=execution.workflow_id,
                    owner_id=execution.owner_id,
                    job_id=job_id,
                    event_type="execution_failed",
                    metadata={"error_code": exc.code, "duration_ms": duration_ms},
                    commit=True,
                )
            return execution
        except Exception:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            msg = "An unexpected error occurred during workflow execution"
            requeued, _, _ = await self._queue.fail_or_retry_job(
                job_id=job_id,
                worker_id=worker_id,
                error_code="workflow_execution_error",
                error_message=msg,
            )
            if requeued:
                await self._mark_requeued(
                    execution_id, "workflow_execution_error", msg, job_id=job_id
                )
            else:
                await self._persistence.mark_terminal_failure(
                    execution=execution,
                    status="failed",
                    error_code="workflow_execution_error",
                    error_message=msg,
                    duration_ms=duration_ms,
                )
                await self._events.record(
                    execution_id=execution.id,
                    workflow_id=execution.workflow_id,
                    owner_id=execution.owner_id,
                    job_id=job_id,
                    event_type="execution_failed",
                    metadata={
                        "error_code": "workflow_execution_error",
                        "duration_ms": duration_ms,
                    },
                    commit=True,
                )
            return execution

        # Check for real LangGraph interrupt() (human approval node).
        interrupts = final_state.get("__interrupt__")
        if interrupts:
            first_interrupt = interrupts[0]
            payload = getattr(first_interrupt, "value", first_interrupt)
            node_key = (
                payload.get("node_key") if isinstance(payload, dict) else execution.current_node_key
            )
            await self._persistence.mark_awaiting_approval(
                execution,
                node_key=str(node_key or execution.current_node_key or ""),
            )
            await self._events.record(
                execution_id=execution.id,
                workflow_id=execution.workflow_id,
                owner_id=execution.owner_id,
                job_id=job_id,
                event_type="approval_requested",
                metadata={"node_key": str(node_key or "")},
                commit=True,
            )
            await self._queue.complete_job(job_id=job_id, worker_id=worker_id)
            return execution

        # Check cooperative cancellation one final time before marking succeeded.
        if await self._persistence.is_cancel_requested(execution.id):
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="cancelled",
                error_code="workflow_cancelled",
                error_message="Workflow execution was cancelled before finalization",
                duration_ms=duration_ms,
            )
            await self._queue.cancel_job(job_id=job_id, worker_id=worker_id)
            return execution

        duration_ms = int((time.perf_counter() - started) * 1000)
        await self._persistence.mark_succeeded(
            execution=execution,
            output_json={
                "final_output": final_state.get("last_output", ""),
                "completed_nodes": final_state.get("completed_nodes", []),
                "node_outputs": final_state.get("node_outputs", {}),
            },
            duration_ms=duration_ms,
        )
        await self._events.record(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            owner_id=execution.owner_id,
            job_id=job_id,
            event_type="execution_succeeded",
            metadata={"duration_ms": duration_ms},
            commit=True,
        )
        await self._queue.complete_job(job_id=job_id, worker_id=worker_id)
        return execution

    async def _mark_requeued(
        self,
        execution_id: UUID,
        error_code: str,
        error_message: str,
        *,
        job_id: UUID | None = None,
    ) -> None:
        refreshed = await self._session.get(WorkflowExecution, execution_id)
        if refreshed is None or refreshed.status in ("succeeded", "failed", "cancelled"):
            return
        refreshed.status = "queued"
        refreshed.error_code = error_code[:64]
        refreshed.error_message = error_message.strip()[:500]
        refreshed.updated_at = datetime.now(UTC)
        await self._events.record(
            execution_id=refreshed.id,
            workflow_id=refreshed.workflow_id,
            owner_id=refreshed.owner_id,
            job_id=job_id,
            event_type="retry_scheduled",
            metadata={"error_code": error_code[:64]},
            commit=False,
        )
        await self._session.commit()

    async def cancel_execution(
        self,
        *,
        owner_id: UUID,
        execution_id: UUID,
    ) -> tuple[WorkflowExecution, dict[UUID, str]]:
        """Request cooperative cancellation of an owned workflow execution."""
        execution, _ = await self.get_execution(owner_id=owner_id, execution_id=execution_id)

        if execution.status == "cancelled":
            return await self.get_execution(owner_id=owner_id, execution_id=execution_id)

        if execution.status in ("succeeded", "failed"):
            raise AppError(
                f"Cannot cancel execution in terminal status '{execution.status}'.",
                code="invalid_cancellation_state",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = datetime.now(UTC)
        previous_status = execution.status
        execution.cancel_requested_at = now
        execution.updated_at = now

        if execution.status in ("pending", "queued", "awaiting_approval"):
            execution.status = "cancelled"
            execution.current_node_key = None
            execution.error_code = "workflow_cancelled"
            execution.error_message = "Workflow execution was cancelled by the user."
            execution.completed_at = now

            await self._queue.cancel_jobs_for_execution(
                workflow_execution_id=execution.id,
                reason="Workflow execution was cancelled by the user.",
                commit=False,
            )
            # Mark any pending approval requests as cancelled.
            approvals = list(
                (
                    await self._session.execute(
                        select(WorkflowExecutionApproval).where(
                            WorkflowExecutionApproval.workflow_execution_id == execution.id,
                            WorkflowExecutionApproval.status == "pending",
                        )
                    )
                )
                .scalars()
                .all()
            )
            for approval in approvals:
                approval.status = "cancelled"
                approval.decided_at = now
                approval.updated_at = now
            # Mark awaiting steps as cancelled.
            steps = list(
                (
                    await self._session.execute(
                        select(WorkflowStep).where(
                            WorkflowStep.workflow_execution_id == execution.id,
                            WorkflowStep.status == "awaiting_approval",
                        )
                    )
                )
                .scalars()
                .all()
            )
            for step in steps:
                step.status = "cancelled"
                step.completed_at = now
        else:
            # Currently running: worker will transition cleanly at the next safe boundary.
            execution.status = "cancel_requested"

        await self._events.record(
            execution_id=execution.id,
            workflow_id=execution.workflow_id,
            owner_id=owner_id,
            event_type=(
                "execution_cancelled"
                if execution.status == "cancelled"
                else "cancellation_requested"
            ),
            metadata={"previous_status": previous_status},
            commit=False,
        )
        await self._session.commit()
        return await self.get_execution(owner_id=owner_id, execution_id=execution_id)

    async def _get_agent_names(self, owner_id: UUID, agent_ids: set[UUID]) -> dict[UUID, str]:
        if not agent_ids:
            return {}
        stmt = select(Agent.id, Agent.name).where(
            Agent.id.in_(agent_ids),
            Agent.owner_id == owner_id,
        )
        return {aid: name for aid, name in (await self._session.execute(stmt)).all()}

    async def list_executions(
        self,
        *,
        owner_id: UUID,
        workflow_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[WorkflowExecution], int, dict[UUID, str]]:
        await self._definition_service.get_workflow(owner_id=owner_id, workflow_id=workflow_id)

        count_stmt = (
            select(func.count())
            .select_from(WorkflowExecution)
            .where(
                WorkflowExecution.owner_id == owner_id,
                WorkflowExecution.workflow_id == workflow_id,
            )
        )
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(WorkflowExecution)
            .where(
                WorkflowExecution.owner_id == owner_id,
                WorkflowExecution.workflow_id == workflow_id,
            )
            .options(
                selectinload(WorkflowExecution.steps),
                selectinload(WorkflowExecution.approvals),
            )
            .order_by(desc(WorkflowExecution.created_at), desc(WorkflowExecution.id))
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(stmt)).scalars().all())
        agent_ids = {step.agent_id for item in items for step in item.steps if step.agent_id}
        agent_names = await self._get_agent_names(owner_id, agent_ids)
        return items, total, agent_names

    async def get_execution(
        self,
        *,
        owner_id: UUID,
        execution_id: UUID,
    ) -> tuple[WorkflowExecution, dict[UUID, str]]:
        stmt = (
            select(WorkflowExecution)
            .where(
                WorkflowExecution.id == execution_id,
                WorkflowExecution.owner_id == owner_id,
            )
            .options(
                selectinload(WorkflowExecution.steps),
                selectinload(WorkflowExecution.approvals),
            )
        )
        execution = (await self._session.execute(stmt)).scalar_one_or_none()
        if execution is None:
            raise _execution_not_found_error()
        agent_ids = {step.agent_id for step in execution.steps if step.agent_id}
        agent_names = await self._get_agent_names(owner_id, agent_ids)
        return execution, agent_names

    async def list_execution_steps(
        self,
        *,
        owner_id: UUID,
        execution_id: UUID,
    ) -> tuple[list[WorkflowStep], dict[UUID, str]]:
        execution, agent_names = await self.get_execution(
            owner_id=owner_id,
            execution_id=execution_id,
        )
        return execution.steps, agent_names
