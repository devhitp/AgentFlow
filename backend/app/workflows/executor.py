"""Workflow node executor delegating strictly to AgentExecutionService."""

from __future__ import annotations

import time
from typing import Any
from uuid import UUID

from app.core.errors import AppError
from app.models.workflow_execution import WorkflowExecution
from app.services.execution import AgentExecutionService
from app.workflows.persistence import WorkflowPersistenceService
from app.workflows.routing import TemplateValidationError, resolve_prompt_template
from app.workflows.schemas import WorkflowNodeCreate
from app.workflows.state import WorkflowState


def _estimate_state_bytes(state: dict[str, Any]) -> int:
    total = len(state.get("original_input", "").encode("utf-8"))
    for value in state.get("node_outputs", {}).values():
        total += len(str(value).encode("utf-8"))
    return total


class WorkflowNodeExecutor:
    """Executes a single workflow agent node via the existing AgentExecutionService."""

    def __init__(
        self,
        *,
        owner_id: UUID,
        execution: WorkflowExecution,
        agent_execution_service: AgentExecutionService,
        persistence: WorkflowPersistenceService,
        max_agent_steps: int,
        max_state_bytes: int,
    ) -> None:
        self._owner_id = owner_id
        self._execution = execution
        self._agent_execution_service = agent_execution_service
        self._persistence = persistence
        self._max_agent_steps = max_agent_steps
        self._max_state_bytes = max_state_bytes
        self._sequence = 0

    async def run_node(self, node: WorkflowNodeCreate, state: WorkflowState) -> dict[str, Any]:
        """Execute one agent node, persist its step record immediately, and return state patch."""
        if node.agent_id is None:
            raise AppError(
                f"Agent node '{node.key}' is missing agent_id",
                code="invalid_workflow_node",
                status_code=400,
            )

        self._sequence += 1
        if self._sequence > self._max_agent_steps:
            raise AppError(
                f"Workflow exceeded maximum executed agent steps ({self._max_agent_steps}).",
                code="workflow_step_limit_exceeded",
                status_code=400,
            )

        await self._persistence.set_current_node(self._execution, node.key)

        prompt_template = node.config.prompt_template if node.config else None
        try:
            resolved_prompt = resolve_prompt_template(
                prompt_template,
                state,
                max_bytes=self._max_state_bytes,
            )
        except TemplateValidationError as exc:
            raise AppError(str(exc), code="invalid_prompt_template", status_code=400) from exc

        started = time.perf_counter()
        step = await self._persistence.create_step(
            workflow_execution_id=self._execution.id,
            node_key=node.key,
            agent_id=node.agent_id,
            sequence_number=self._sequence,
            input_json={"prompt": resolved_prompt},
        )

        try:
            agent_exec = await self._agent_execution_service.run_agent(
                owner_id=self._owner_id,
                agent_id=node.agent_id,
                message=resolved_prompt,
            )
        except AppError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.fail_step(
                step=step,
                error_code=exc.code,
                error_message=exc.message,
                duration_ms=duration_ms,
            )
            raise
        except Exception:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._persistence.fail_step(
                step=step,
                error_code="workflow_step_error",
                error_message="Unexpected failure while executing workflow step",
                duration_ms=duration_ms,
            )
            raise

        output_text = agent_exec.output_message or ""
        duration_ms = int((time.perf_counter() - started) * 1000)

        new_outputs = dict(state["node_outputs"])
        new_outputs[node.key] = output_text

        candidate_state = {
            "original_input": state["original_input"],
            "node_outputs": new_outputs,
        }
        if _estimate_state_bytes(candidate_state) > self._max_state_bytes:
            await self._persistence.fail_step(
                step=step,
                agent_execution_id=agent_exec.id,
                error_code="workflow_state_limit_exceeded",
                error_message="Accumulated workflow state exceeded maximum allowed size",
                duration_ms=duration_ms,
            )
            raise AppError(
                "Accumulated workflow state exceeded maximum allowed size.",
                code="workflow_state_limit_exceeded",
                status_code=400,
            )

        await self._persistence.complete_step(
            step=step,
            execution=self._execution,
            agent_execution_id=agent_exec.id,
            output_json={
                "response": output_text,
                "model_name": agent_exec.model_name,
                "provider": agent_exec.provider,
                "tool_call_count": len(getattr(agent_exec, "tool_calls", [])),
            },
            duration_ms=duration_ms,
        )

        completed_nodes = [*state["completed_nodes"], node.key]
        step_results = [
            *state["step_results"],
            {
                "node_key": node.key,
                "agent_id": str(node.agent_id),
                "agent_execution_id": str(agent_exec.id),
                "output": output_text,
                "duration_ms": duration_ms,
            },
        ]

        return {
            "node_outputs": new_outputs,
            "completed_nodes": completed_nodes,
            "current_node_key": node.key,
            "last_output": output_text,
            "step_results": step_results,
        }
