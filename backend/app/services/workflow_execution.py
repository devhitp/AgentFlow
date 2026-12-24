"""Service layer executing multi-agent workflows via LangGraph StateGraph."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from uuid import UUID

from fastapi import status
from langgraph.errors import GraphRecursionError
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.models.agent import Agent
from app.models.workflow_execution import WorkflowExecution
from app.models.workflow_step import WorkflowStep
from app.services.execution import AgentExecutionService
from app.services.workflow_definition import (
    WorkflowDefinitionService,
    edge_model_to_schema,
    node_model_to_schema,
)
from app.workflows.compiler import LangGraphWorkflowCompiler
from app.workflows.executor import WorkflowNodeExecutor
from app.workflows.persistence import WorkflowPersistenceService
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


def _execution_not_found_error() -> AppError:
    return AppError(
        "Workflow execution not found",
        code="workflow_execution_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class WorkflowExecutionService:
    """Validates, compiles, executes via LangGraph, and persists multi-agent workflows."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        definition_service: WorkflowDefinitionService,
        validator: WorkflowValidationService,
        agent_execution_service: AgentExecutionService,
        compiler: LangGraphWorkflowCompiler | None = None,
        limits: WorkflowRunLimits | None = None,
    ) -> None:
        self._session = session
        self._definition_service = definition_service
        self._validator = validator
        self._agent_execution_service = agent_execution_service
        self._compiler = compiler or LangGraphWorkflowCompiler()
        self._persistence = WorkflowPersistenceService(session)
        self._limits = limits or WorkflowRunLimits()

    async def run_workflow(
        self,
        *,
        owner_id: UUID,
        workflow_id: UUID,
        message: str,
    ) -> tuple[WorkflowExecution, dict[UUID, str]]:
        """Execute an owned active workflow via a fresh compiled LangGraph StateGraph."""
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

        node_schemas = [node_model_to_schema(n) for n in workflow.nodes]
        edge_schemas = [edge_model_to_schema(e) for e in workflow.edges]

        # Re-validate DAG invariants and agent ownership/active status before execution.
        self._validator.validate_graph(nodes=node_schemas, edges=edge_schemas)
        owned_agents = await self._validator.validate_agent_ownership(
            session=self._session,
            owner_id=owner_id,
            nodes=node_schemas,
        )
        agent_names = {agent_id: agent.name for agent_id, agent in owned_agents.items()}
        agent_node_count = sum(1 for n in node_schemas if n.type == "agent")

        execution = await self._persistence.create_execution(
            workflow_id=workflow.id,
            owner_id=owner_id,
            input_message=message,
            total_nodes=agent_node_count,
        )
        await self._persistence.mark_running(execution)

        node_executor = WorkflowNodeExecutor(
            owner_id=owner_id,
            execution=execution,
            agent_execution_service=self._agent_execution_service,
            persistence=self._persistence,
            max_agent_steps=self._limits.max_agent_steps,
            max_state_bytes=self._limits.max_state_bytes,
        )
        compiled_graph = self._compiler.compile(
            nodes=node_schemas,
            edges=edge_schemas,
            node_executor=node_executor,
        )

        initial_state: WorkflowState = {
            "workflow_execution_id": str(execution.id),
            "original_input": message,
            "node_outputs": {},
            "completed_nodes": [],
            "current_node_key": None,
            "last_output": "",
            "step_results": [],
            "route_decisions": [],
            "error_code": None,
            "error_message": None,
        }

        started = time.perf_counter()
        try:
            final_state: WorkflowState = await asyncio.wait_for(
                compiled_graph.ainvoke(
                    initial_state,
                    config={"recursion_limit": self._limits.recursion_limit},
                ),
                timeout=self._limits.max_duration_seconds,
            )
        except TimeoutError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code="workflow_timeout",
                error_message=(
                    f"Workflow exceeded maximum duration ({self._limits.max_duration_seconds:.0f}s)"
                ),
                duration_ms=duration_ms,
            )
            raise AppError(
                "Workflow execution timed out",
                code="workflow_timeout",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            ) from exc
        except GraphRecursionError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code="workflow_recursion_limit_exceeded",
                error_message="Workflow exceeded LangGraph recursion limit",
                duration_ms=duration_ms,
            )
            raise AppError(
                "Workflow exceeded execution recursion limit",
                code="workflow_recursion_limit_exceeded",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
        except WorkflowRoutingError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
                duration_ms=duration_ms,
            )
            raise AppError(
                exc.message,
                code=exc.code,
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc
        except AppError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
                duration_ms=duration_ms,
            )
            raise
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
            raise
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._session.rollback()
            await self._persistence.mark_terminal_failure(
                execution=execution,
                status="failed",
                error_code="workflow_execution_error",
                error_message="An unexpected error occurred during workflow execution",
                duration_ms=duration_ms,
            )
            raise AppError(
                "An unexpected error occurred during workflow execution",
                code="workflow_execution_error",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        duration_ms = int((time.perf_counter() - started) * 1000)
        await self._persistence.mark_succeeded(
            execution=execution,
            output_json={
                "final_output": final_state["last_output"],
                "completed_nodes": final_state["completed_nodes"],
                "node_outputs": final_state["node_outputs"],
            },
            duration_ms=duration_ms,
        )

        loaded = await self.get_execution(owner_id=owner_id, execution_id=execution.id)
        return loaded[0], agent_names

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
            .options(selectinload(WorkflowExecution.steps))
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
            .options(selectinload(WorkflowExecution.steps))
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
