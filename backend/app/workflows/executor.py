"""Workflow node executor supporting agent nodes, approval interrupts, and cancellation."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from langgraph.types import interrupt

from app.core.errors import AppError
from app.models.workflow_execution import WorkflowExecution
from app.services.execution import AgentExecutionService
from app.workflows.events import ExecutionEventRecorder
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
    """Executes agent nodes (via AgentExecutionService) and HITL approval interrupts."""

    def __init__(
        self,
        *,
        owner_id: UUID,
        execution: WorkflowExecution,
        agent_execution_service: AgentExecutionService,
        persistence: WorkflowPersistenceService,
        max_agent_steps: int,
        max_state_bytes: int,
        event_recorder: ExecutionEventRecorder | None = None,
    ) -> None:
        self._owner_id = owner_id
        self._execution = execution
        self._agent_execution_service = agent_execution_service
        self._persistence = persistence
        self._events = event_recorder
        self._max_agent_steps = max_agent_steps
        self._max_state_bytes = max_state_bytes

    async def _check_cancelled(self) -> None:
        if await self._persistence.is_cancel_requested(self._execution.id):
            raise asyncio.CancelledError("Workflow cancellation requested")

    async def run_node(self, node: WorkflowNodeCreate, state: WorkflowState) -> dict[str, Any]:
        """Execute one agent node, persist its step record immediately, and return state patch."""
        await self._check_cancelled()

        if node.agent_id is None:
            raise AppError(
                f"Agent node '{node.key}' is missing agent_id",
                code="invalid_workflow_node",
                status_code=400,
            )

        agent_steps_done = sum(
            1 for res in state["step_results"] if res.get("node_type", "agent") == "agent"
        )
        if agent_steps_done + 1 > self._max_agent_steps:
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

        seq = await self._persistence.next_sequence_number(self._execution.id)
        started = time.perf_counter()
        step = await self._persistence.create_step(
            workflow_execution_id=self._execution.id,
            node_key=node.key,
            agent_id=node.agent_id,
            sequence_number=seq,
            input_json={"prompt": resolved_prompt},
        )
        if self._events is not None:
            await self._events.record(
                execution_id=self._execution.id,
                workflow_id=self._execution.workflow_id,
                owner_id=self._owner_id,
                event_type="node_started",
                metadata={"node_key": node.key, "sequence_number": seq},
                commit=True,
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
            if self._events is not None:
                await self._events.record(
                    execution_id=self._execution.id,
                    workflow_id=self._execution.workflow_id,
                    owner_id=self._owner_id,
                    event_type="node_failed",
                    metadata={
                        "node_key": node.key,
                        "error_code": exc.code,
                        "duration_ms": duration_ms,
                    },
                    commit=True,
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
        if self._events is not None:
            await self._events.record(
                execution_id=self._execution.id,
                workflow_id=self._execution.workflow_id,
                owner_id=self._owner_id,
                event_type="node_completed",
                metadata={
                    "node_key": node.key,
                    "duration_ms": duration_ms,
                    "model_name": agent_exec.model_name,
                },
                commit=True,
            )

        completed_nodes = [*state["completed_nodes"], node.key]
        step_results = [
            *state["step_results"],
            {
                "node_key": node.key,
                "node_type": "agent",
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

    async def run_approval_node(
        self,
        node: WorkflowNodeCreate,
        state: WorkflowState,
    ) -> dict[str, Any]:
        """Pause graph execution via real LangGraph interrupt() until human decision."""
        await self._check_cancelled()

        cfg = node.config
        display_name = (cfg.display_name if cfg and cfg.display_name else None) or node.key
        instructions = (cfg.instructions if cfg and cfg.instructions else None) or (
            "Review the previous workflow output and approve or reject continuation."
        )
        context_template = cfg.context_template if cfg else None
        if context_template:
            try:
                context_text = resolve_prompt_template(
                    context_template,
                    state,
                    max_bytes=self._max_state_bytes,
                )
            except TemplateValidationError as exc:
                raise AppError(str(exc), code="invalid_prompt_template", status_code=400) from exc
        else:
            context_text = state["last_output"] or state["original_input"]

        expires_at: datetime | None = None
        if cfg and cfg.timeout_seconds:
            expires_at = datetime.now(UTC) + timedelta(seconds=cfg.timeout_seconds)

        approval = await self._persistence.get_or_create_approval(
            execution=self._execution,
            node_key=node.key,
            display_name=display_name,
            instructions=instructions,
            context_json={
                "context": context_text,
                "previous_output": state["last_output"],
                "original_input": state["original_input"],
            },
            expires_at=expires_at,
        )
        step = await self._persistence.create_awaiting_approval_step(
            workflow_execution_id=self._execution.id,
            node_key=node.key,
            approval_id=approval.id,
            display_name=display_name,
            instructions=instructions,
        )
        await self._persistence.set_current_node(self._execution, node.key)

        # Real LangGraph interrupt: persists checkpoint and halts ainvoke() until Command(resume=).
        resume_value = interrupt(
            {
                "approval_id": str(approval.id),
                "node_key": node.key,
                "display_name": display_name,
                "instructions": instructions,
                "context": context_text,
            }
        )

        # Execution only reaches below after resume with Command(resume=...).
        await self._check_cancelled()

        decision = (
            resume_value.get("decision") if isinstance(resume_value, dict) else str(resume_value)
        )
        comment = resume_value.get("comment") if isinstance(resume_value, dict) else None

        if decision != "approved":
            await self._persistence.fail_step(
                step=step,
                error_code="approval_rejected",
                error_message=comment or "Human reviewer rejected the approval request.",
                duration_ms=0,
            )
            raise AppError(
                comment or "Human reviewer rejected the approval request.",
                code="approval_rejected",
                status_code=409,
            )

        duration_ms = 0
        if step.started_at is not None:
            started_at = step.started_at
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=UTC)
            duration_ms = max(0, int((datetime.now(UTC) - started_at).total_seconds() * 1000))

        approval_output = (
            comment.strip() if isinstance(comment, str) and comment.strip() else "approved"
        )
        await self._persistence.complete_step(
            step=step,
            execution=self._execution,
            agent_execution_id=None,
            output_json={
                "response": approval_output,
                "decision": "approved",
                "approval_id": str(approval.id),
                "comment": comment,
            },
            duration_ms=duration_ms,
        )

        new_outputs = dict(state["node_outputs"])
        new_outputs[node.key] = approval_output
        completed_nodes = [*state["completed_nodes"], node.key]
        step_results = [
            *state["step_results"],
            {
                "node_key": node.key,
                "node_type": "approval",
                "approval_id": str(approval.id),
                "decision": "approved",
                "output": approval_output,
                "duration_ms": duration_ms,
            },
        ]
        # Preserve prior agent output as last_output for downstream agents/conditions.
        return {
            "node_outputs": new_outputs,
            "completed_nodes": completed_nodes,
            "current_node_key": node.key,
            "last_output": state["last_output"],
            "step_results": step_results,
        }
