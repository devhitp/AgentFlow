"""Persistence service for workflow executions and immediate step-by-step records."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_execution_approval import WorkflowExecutionApproval
from app.models.workflow_step import WorkflowStep

_MAX_ERROR_LENGTH = 500


class WorkflowPersistenceService:
    """Commits workflow execution and step records at explicit safe boundaries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_execution(
        self,
        *,
        workflow_id: UUID,
        owner_id: UUID,
        input_message: str,
        total_nodes: int,
        status: str = "queued",
        idempotency_key: str | None = None,
        max_attempts: int = 3,
        commit: bool = True,
    ) -> WorkflowExecution:
        import uuid as _uuid

        exec_id = _uuid.uuid4()
        execution = WorkflowExecution(
            id=exec_id,
            workflow_id=workflow_id,
            owner_id=owner_id,
            status=status,
            checkpoint_thread_id=str(exec_id),
            idempotency_key=idempotency_key,
            attempt_count=0,
            max_attempts=max_attempts,
            input_json={"message": input_message},
            total_nodes=total_nodes,
            completed_nodes=0,
        )
        self._session.add(execution)
        if commit:
            await self._session.commit()
            await self._session.refresh(execution)
        else:
            await self._session.flush()
        return execution

    async def mark_running(self, execution: WorkflowExecution, *, attempt_count: int = 1) -> None:
        now = datetime.now(UTC)
        execution.status = "running"
        execution.paused_at = None
        execution.attempt_count = max(execution.attempt_count, attempt_count)
        if execution.started_at is None:
            execution.started_at = now
        execution.updated_at = now
        await self._session.commit()

    async def mark_awaiting_approval(
        self,
        execution: WorkflowExecution,
        *,
        node_key: str,
    ) -> None:
        now = datetime.now(UTC)
        execution.status = "awaiting_approval"
        execution.current_node_key = node_key
        execution.paused_at = now
        execution.updated_at = now
        await self._session.commit()

    async def is_cancel_requested(self, execution_id: UUID) -> bool:
        stmt = select(WorkflowExecution.status).where(WorkflowExecution.id == execution_id)
        current_status = (await self._session.execute(stmt)).scalar_one_or_none()
        return current_status in ("cancel_requested", "cancelled")

    async def next_sequence_number(self, execution_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(WorkflowStep.sequence_number), 0)).where(
            WorkflowStep.workflow_execution_id == execution_id
        )
        current_max = int((await self._session.execute(stmt)).scalar_one())
        return current_max + 1

    async def get_step_for_node(
        self,
        *,
        workflow_execution_id: UUID,
        node_key: str,
    ) -> WorkflowStep | None:
        stmt = (
            select(WorkflowStep)
            .where(
                WorkflowStep.workflow_execution_id == workflow_execution_id,
                WorkflowStep.node_key == node_key,
            )
            .order_by(WorkflowStep.sequence_number.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_or_create_approval(
        self,
        *,
        execution: WorkflowExecution,
        node_key: str,
        display_name: str,
        instructions: str,
        context_json: dict[str, Any] | None,
        expires_at: datetime | None,
    ) -> WorkflowExecutionApproval:
        stmt = select(WorkflowExecutionApproval).where(
            WorkflowExecutionApproval.workflow_execution_id == execution.id,
            WorkflowExecutionApproval.node_key == node_key,
        )
        existing = (await self._session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            return existing

        approval = WorkflowExecutionApproval(
            workflow_execution_id=execution.id,
            workflow_id=execution.workflow_id,
            owner_id=execution.owner_id,
            node_key=node_key,
            display_name=display_name[:120],
            instructions=instructions,
            context_json=context_json,
            status="pending",
            expires_at=expires_at,
        )
        self._session.add(approval)
        await self._session.commit()
        await self._session.refresh(approval)
        return approval

    async def create_awaiting_approval_step(
        self,
        *,
        workflow_execution_id: UUID,
        node_key: str,
        approval_id: UUID,
        display_name: str,
        instructions: str,
    ) -> WorkflowStep:
        existing = await self.get_step_for_node(
            workflow_execution_id=workflow_execution_id,
            node_key=node_key,
        )
        if existing is not None:
            return existing

        seq = await self.next_sequence_number(workflow_execution_id)
        # Resolve owner from the parent execution so ownership is always populated.
        exec_row = (
            await self._session.execute(
                select(WorkflowExecution).where(WorkflowExecution.id == workflow_execution_id)
            )
        ).scalar_one()
        owner_id = exec_row.owner_id
        step = WorkflowStep(
            workflow_execution_id=workflow_execution_id,
            owner_id=owner_id,
            node_key=node_key,
            agent_id=None,
            sequence_number=seq,
            status="awaiting_approval",
            input_json={
                "approval_id": str(approval_id),
                "display_name": display_name,
                "instructions": instructions,
            },
            started_at=datetime.now(UTC),
        )
        self._session.add(step)
        await self._session.commit()
        await self._session.refresh(step)
        return step

    async def set_current_node(self, execution: WorkflowExecution, node_key: str) -> None:
        execution.current_node_key = node_key
        await self._session.commit()

    async def create_step(
        self,
        *,
        workflow_execution_id: UUID,
        node_key: str,
        agent_id: UUID | None,
        sequence_number: int,
        input_json: dict[str, Any],
        parent_step_id: UUID | None = None,
        task_metadata_json: dict[str, Any] | None = None,
    ) -> WorkflowStep:
        exec_row = (
            await self._session.execute(
                select(WorkflowExecution).where(WorkflowExecution.id == workflow_execution_id)
            )
        ).scalar_one()
        owner_id = exec_row.owner_id
        step = WorkflowStep(
            workflow_execution_id=workflow_execution_id,
            owner_id=owner_id,
            node_key=node_key,
            agent_id=agent_id,
            parent_step_id=parent_step_id,
            sequence_number=sequence_number,
            status="running",
            input_json=input_json,
            task_metadata_json=task_metadata_json,
            started_at=datetime.now(UTC),
        )
        self._session.add(step)
        await self._session.commit()
        await self._session.refresh(step)
        return step

    async def complete_step(
        self,
        *,
        step: WorkflowStep,
        execution: WorkflowExecution,
        agent_execution_id: UUID | None,
        output_json: dict[str, Any],
        duration_ms: int,
        advance_completed: bool = True,
    ) -> None:
        step.status = "succeeded"
        step.agent_execution_id = agent_execution_id
        step.output_json = output_json
        step.duration_ms = max(0, duration_ms)
        step.completed_at = datetime.now(UTC)
        if advance_completed:
            execution.completed_nodes += 1
        await self._session.commit()

    async def fail_step(
        self,
        *,
        step: WorkflowStep,
        error_code: str,
        error_message: str,
        duration_ms: int,
        agent_execution_id: UUID | None = None,
    ) -> None:
        step.status = "failed"
        step.agent_execution_id = agent_execution_id
        step.error_code = error_code[:64]
        step.error_message = error_message.strip()[:_MAX_ERROR_LENGTH]
        step.duration_ms = max(0, duration_ms)
        step.completed_at = datetime.now(UTC)
        await self._session.commit()

    async def mark_succeeded(
        self,
        *,
        execution: WorkflowExecution,
        output_json: dict[str, Any],
        duration_ms: int,
    ) -> None:
        execution.status = "succeeded"
        execution.output_json = output_json
        execution.current_node_key = None
        execution.duration_ms = max(0, duration_ms)
        execution.completed_at = datetime.now(UTC)
        await self._session.commit()

    async def mark_terminal_failure(
        self,
        *,
        execution: WorkflowExecution,
        status: str,
        error_code: str,
        error_message: str,
        duration_ms: int,
    ) -> None:
        # Read primary key from ORM identity map without triggering lazy DB refresh
        # in case an asyncio timeout cancelled an in-flight flush/commit.
        identity = inspect(execution).identity
        execution_id = identity[0] if identity else execution.__dict__.get("id")
        await self._session.rollback()
        refreshed = (
            await self._session.get(WorkflowExecution, execution_id)
            if execution_id is not None
            else None
        )
        target = refreshed if refreshed is not None else execution
        if target.status in ("succeeded", "failed", "cancelled"):
            return
        target.status = status
        target.current_node_key = None
        target.error_code = error_code[:64]
        target.error_message = error_message.strip()[:_MAX_ERROR_LENGTH]
        target.duration_ms = max(0, duration_ms)
        target.completed_at = datetime.now(UTC)
        await self._session.commit()
