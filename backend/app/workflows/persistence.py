"""Persistence service for workflow executions and immediate step-by-step records."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow_execution import WorkflowExecution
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
    ) -> WorkflowExecution:
        execution = WorkflowExecution(
            workflow_id=workflow_id,
            owner_id=owner_id,
            status="pending",
            input_json={"message": input_message},
            total_nodes=total_nodes,
            completed_nodes=0,
        )
        self._session.add(execution)
        await self._session.commit()
        await self._session.refresh(execution)
        return execution

    async def mark_running(self, execution: WorkflowExecution) -> None:
        execution.status = "running"
        execution.started_at = datetime.now(UTC)
        await self._session.commit()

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
    ) -> WorkflowStep:
        step = WorkflowStep(
            workflow_execution_id=workflow_execution_id,
            node_key=node_key,
            agent_id=agent_id,
            sequence_number=sequence_number,
            status="running",
            input_json=input_json,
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
    ) -> None:
        step.status = "succeeded"
        step.agent_execution_id = agent_execution_id
        step.output_json = output_json
        step.duration_ms = max(0, duration_ms)
        step.completed_at = datetime.now(UTC)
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
        target.status = status
        target.error_code = error_code[:64]
        target.error_message = error_message.strip()[:_MAX_ERROR_LENGTH]
        target.duration_ms = max(0, duration_ms)
        target.completed_at = datetime.now(UTC)
        await self._session.commit()
