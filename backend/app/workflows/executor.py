"""Workflow node executor: agent nodes, parallel safety, retries, supervisors, and approvals."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from langgraph.types import interrupt

from app.core.errors import AppError
from app.models.workflow_execution import WorkflowExecution
from app.services.execution import AgentExecutionService
from app.workflows.events import ExecutionEventRecorder
from app.workflows.persistence import WorkflowPersistenceService
from app.workflows.routing import TemplateValidationError, resolve_prompt_template
from app.workflows.schemas import WorkflowNodeCreate
from app.workflows.state import WorkflowState

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_NON_RETRYABLE_CODES = frozenset(
    {
        "agent_inactive",
        "agent_not_found",
        "unsupported_provider",
        "model_not_available",
        "invalid_prompt_template",
        "invalid_workflow_node",
        "workflow_step_limit_exceeded",
        "workflow_state_limit_exceeded",
        "approval_rejected",
        "unauthorized_delegate",
    }
)


def _estimate_state_bytes(state: dict[str, Any]) -> int:
    total = len(state.get("original_input", "").encode("utf-8"))
    for value in state.get("node_outputs", {}).values():
        total += len(str(value).encode("utf-8"))
    return total


def _parse_supervisor_decision(raw: str) -> dict[str, Any] | None:
    """Strictly parse a supervisor delegation decision JSON object."""
    cleaned = _JSON_FENCE_RE.sub("", raw.strip()).strip()
    if not cleaned:
        return None
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    action = data.get("action")
    if action == "finish":
        final_answer = data.get("final_answer")
        if isinstance(final_answer, str) and final_answer.strip():
            return {"action": "finish", "final_answer": final_answer.strip()}
        return None
    if action == "delegate":
        worker_id = data.get("worker_agent_id")
        task = data.get("task")
        if isinstance(worker_id, str) and isinstance(task, str) and task.strip():
            return {
                "action": "delegate",
                "worker_agent_id": worker_id.strip(),
                "task": task.strip()[:4000],
            }
        return None
    return None


class WorkflowNodeExecutor:
    """Executes agent nodes, supervisor-worker delegation nodes, and HITL approval interrupts."""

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
        agent_names: dict[UUID, str] | None = None,
    ) -> None:
        self._owner_id = owner_id
        self._execution = execution
        self._agent_execution_service = agent_execution_service
        self._persistence = persistence
        self._events = event_recorder
        self._max_agent_steps = max_agent_steps
        self._max_state_bytes = max_state_bytes
        self._agent_names = dict(agent_names or {})
        # Serializes DB operations sharing a single AsyncSession during parallel LangGraph steps.
        self._io_lock = asyncio.Lock()

    async def _check_cancelled(self) -> None:
        async with self._io_lock:
            cancelled = await self._persistence.is_cancel_requested(self._execution.id)
        if cancelled:
            raise asyncio.CancelledError("Workflow cancellation requested")

    async def _run_agent_with_controls(
        self,
        *,
        agent_id: UUID,
        message: str,
        timeout_seconds: int | None,
        max_retries: int,
        allowed_tools_override: set[str] | None,
    ) -> tuple[Any, int]:
        """Run an owned agent with optional timeout, bounded retries, and tool narrowing."""
        attempts = 0
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            attempts = attempt + 1
            await self._check_cancelled()
            try:
                async with self._io_lock:
                    coro = self._agent_execution_service.run_agent(
                        owner_id=self._owner_id,
                        agent_id=agent_id,
                        message=message,
                        allowed_tools_override=allowed_tools_override,
                    )
                    if timeout_seconds is not None:
                        exec_row = await asyncio.wait_for(coro, timeout=float(timeout_seconds))
                    else:
                        exec_row = await coro
                return exec_row, attempts
            except TimeoutError as exc:
                last_exc = AppError(
                    f"Agent node timed out after {timeout_seconds}s.",
                    code="workflow_node_timeout",
                    status_code=504,
                )
                last_exc.__cause__ = exc
            except AppError as exc:
                if exc.code in _NON_RETRYABLE_CODES or attempt >= max_retries:
                    raise
                last_exc = exc
            except Exception as exc:
                if attempt >= max_retries:
                    raise
                last_exc = exc
        assert last_exc is not None
        raise last_exc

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
            1
            for res in state["step_results"]
            if res.get("node_type", "agent") in ("agent", "supervisor")
        )
        if agent_steps_done + 1 > self._max_agent_steps:
            raise AppError(
                f"Workflow exceeded maximum executed agent steps ({self._max_agent_steps}).",
                code="workflow_step_limit_exceeded",
                status_code=400,
            )

        cfg = node.config
        prompt_template = cfg.prompt_template if cfg else None
        timeout_seconds = cfg.timeout_seconds if cfg else None
        max_retries = (cfg.max_retries or 0) if cfg else 0
        allowed_tools_override = (
            set(cfg.allowed_tools) if (cfg and cfg.allowed_tools is not None) else None
        )

        try:
            resolved_prompt = resolve_prompt_template(
                prompt_template,
                state,
                max_bytes=self._max_state_bytes,
            )
        except TemplateValidationError as exc:
            raise AppError(str(exc), code="invalid_prompt_template", status_code=400) from exc

        async with self._io_lock:
            await self._persistence.set_current_node(self._execution, node.key)
            seq = await self._persistence.next_sequence_number(self._execution.id)
            step = await self._persistence.create_step(
                workflow_execution_id=self._execution.id,
                node_key=node.key,
                agent_id=node.agent_id,
                sequence_number=seq,
                input_json={"prompt": resolved_prompt},
                task_metadata_json={
                    "role": "agent",
                    "task_id": str(uuid4()),
                    "timeout_seconds": timeout_seconds,
                    "max_retries": max_retries,
                    "allowed_tools_override": sorted(allowed_tools_override)
                    if allowed_tools_override is not None
                    else None,
                },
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

        started = time.perf_counter()
        try:
            agent_exec, attempts = await self._run_agent_with_controls(
                agent_id=node.agent_id,
                message=resolved_prompt,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
                allowed_tools_override=allowed_tools_override,
            )
        except AppError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            async with self._io_lock:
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
            async with self._io_lock:
                await self._persistence.fail_step(
                    step=step,
                    error_code="workflow_step_error",
                    error_message="Unexpected failure while executing workflow step",
                    duration_ms=duration_ms,
                )
            raise

        output_text = agent_exec.output_message or ""
        duration_ms = int((time.perf_counter() - started) * 1000)

        candidate_outputs = {**state["node_outputs"], node.key: output_text}
        if (
            _estimate_state_bytes(
                {"original_input": state["original_input"], "node_outputs": candidate_outputs}
            )
            > self._max_state_bytes
        ):
            async with self._io_lock:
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

        async with self._io_lock:
            step.task_metadata_json = {
                **(step.task_metadata_json or {}),
                "attempts": attempts,
            }
            await self._persistence.complete_step(
                step=step,
                execution=self._execution,
                agent_execution_id=agent_exec.id,
                output_json={
                    "response": output_text,
                    "model_name": agent_exec.model_name,
                    "provider": agent_exec.provider,
                    "tool_call_count": len(getattr(agent_exec, "tool_calls", [])),
                    "attempts": attempts,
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
                        "attempts": attempts,
                    },
                    commit=True,
                )

        # Return only the delta for parallel-safe reducer merging in LangGraph!
        return {
            "node_outputs": {node.key: output_text},
            "completed_nodes": [node.key],
            "current_node_key": node.key,
            "last_output": output_text,
            "step_results": [
                {
                    "node_key": node.key,
                    "node_type": "agent",
                    "agent_id": str(node.agent_id),
                    "agent_execution_id": str(agent_exec.id),
                    "output": output_text,
                    "duration_ms": duration_ms,
                    "attempts": attempts,
                }
            ],
        }

    async def run_supervisor_node(
        self,
        node: WorkflowNodeCreate,
        state: WorkflowState,
    ) -> dict[str, Any]:
        """Execute a supervisor-worker delegation loop with allowlist and loop protection."""
        await self._check_cancelled()

        if node.agent_id is None or node.config is None or not node.config.delegate_agent_ids:
            raise AppError(
                f"Supervisor node '{node.key}' requires agent_id and delegate_agent_ids.",
                code="invalid_workflow_node",
                status_code=400,
            )

        cfg = node.config
        delegate_ids = list(cfg.delegate_agent_ids)
        delegate_allowlist = {str(aid) for aid in delegate_ids}
        max_delegations = cfg.max_delegations or 3
        strategy = cfg.delegation_strategy or "auto"
        timeout_seconds = cfg.timeout_seconds
        max_retries = cfg.max_retries or 0
        allowed_tools_override = set(cfg.allowed_tools) if cfg.allowed_tools is not None else None

        try:
            task_prompt = resolve_prompt_template(
                cfg.prompt_template,
                state,
                max_bytes=self._max_state_bytes,
            )
        except TemplateValidationError as exc:
            raise AppError(str(exc), code="invalid_prompt_template", status_code=400) from exc

        async with self._io_lock:
            await self._persistence.set_current_node(self._execution, node.key)
            parent_seq = await self._persistence.next_sequence_number(self._execution.id)
            parent_step = await self._persistence.create_step(
                workflow_execution_id=self._execution.id,
                node_key=node.key,
                agent_id=node.agent_id,
                sequence_number=parent_seq,
                input_json={"prompt": task_prompt, "strategy": strategy},
                task_metadata_json={
                    "role": "supervisor",
                    "strategy": strategy,
                    "max_delegations": max_delegations,
                    "delegate_agent_ids": [str(aid) for aid in delegate_ids],
                },
            )
            if self._events is not None:
                await self._events.record(
                    execution_id=self._execution.id,
                    workflow_id=self._execution.workflow_id,
                    owner_id=self._owner_id,
                    event_type="node_started",
                    metadata={
                        "node_key": node.key,
                        "role": "supervisor",
                        "strategy": strategy,
                    },
                    commit=True,
                )

        started = time.perf_counter()
        delegated_transcript: list[dict[str, Any]] = []
        seen_dispatches: set[tuple[str, str]] = set()
        final_output = ""
        last_supervisor_exec_id: UUID | None = None
        last_model_name = "supervisor"
        last_provider = "ollama"

        try:
            for idx in range(max_delegations):
                await self._check_cancelled()

                if strategy == "round_robin":
                    target_worker_id = delegate_ids[idx % len(delegate_ids)]
                    prev_text = (
                        delegated_transcript[-1]["output"] if delegated_transcript else task_prompt
                    )
                    worker_task = (
                        f"Original request:\n{task_prompt}\n\nPrior worker output:\n{prev_text}"
                        if delegated_transcript
                        else task_prompt
                    )
                else:
                    workers_desc = "\n".join(
                        f"- {aid}: {self._agent_names.get(aid, str(aid))}" for aid in delegate_ids
                    )
                    history_text = (
                        "\n".join(
                            f"[{i + 1}] worker={entry['worker_name']} "
                            f"task={entry['task']} -> {entry['output'][:600]}"
                            for i, entry in enumerate(delegated_transcript)
                        )
                        or "(none yet)"
                    )
                    instructions = (cfg.instructions or "").strip()
                    supervisor_prompt = (
                        f"You are coordinating specialized worker agents.\n"
                        f"{instructions}\n"
                        f"Task:\n{task_prompt}\n\n"
                        f"Allowed workers:\n{workers_desc}\n\n"
                        f"Completed delegations:\n{history_text}\n\n"
                        "Respond ONLY with valid JSON matching one of:\n"
                        '{"action":"delegate","worker_agent_id":"<uuid>","task":"<clear task>"}\n'
                        '{"action":"finish","final_answer":"<final synthesized answer>"}'
                    )
                    sup_exec, _ = await self._run_agent_with_controls(
                        agent_id=node.agent_id,
                        message=supervisor_prompt,
                        timeout_seconds=timeout_seconds,
                        max_retries=max_retries,
                        allowed_tools_override=None,
                    )
                    last_supervisor_exec_id = sup_exec.id
                    last_model_name = sup_exec.model_name
                    last_provider = sup_exec.provider
                    raw_decision = sup_exec.output_message or ""
                    decision = _parse_supervisor_decision(raw_decision)
                    if decision is None:
                        # Small local models may answer directly instead of strict JSON.
                        final_output = raw_decision
                        break
                    if decision["action"] == "finish":
                        final_output = decision["final_answer"]
                        break
                    worker_id_str = decision["worker_agent_id"]
                    if worker_id_str not in delegate_allowlist:
                        raise AppError(
                            f"Supervisor attempted unauthorized delegation to '{worker_id_str}'.",
                            code="unauthorized_delegate",
                            status_code=403,
                        )
                    target_worker_id = UUID(worker_id_str)
                    worker_task = decision["task"]

                dispatch_key = (str(target_worker_id), " ".join(worker_task.lower().split()))
                if dispatch_key in seen_dispatches:
                    # Loop detection: prevent repeating identical worker+task pairs.
                    final_output = (
                        delegated_transcript[-1]["output"] if delegated_transcript else task_prompt
                    )
                    break
                seen_dispatches.add(dispatch_key)

                worker_name = self._agent_names.get(target_worker_id, str(target_worker_id))
                task_id = str(uuid4())
                async with self._io_lock:
                    child_seq = await self._persistence.next_sequence_number(self._execution.id)
                    child_step = await self._persistence.create_step(
                        workflow_execution_id=self._execution.id,
                        node_key=f"{node.key}:delegate:{idx + 1}",
                        agent_id=target_worker_id,
                        parent_step_id=parent_step.id,
                        sequence_number=child_seq,
                        input_json={"task": worker_task},
                        task_metadata_json={
                            "role": "delegate",
                            "task_id": task_id,
                            "delegation_index": idx + 1,
                            "parent_node_key": node.key,
                            "worker_agent_id": str(target_worker_id),
                            "worker_name": worker_name,
                        },
                    )

                child_started = time.perf_counter()
                try:
                    worker_exec, worker_attempts = await self._run_agent_with_controls(
                        agent_id=target_worker_id,
                        message=worker_task,
                        timeout_seconds=timeout_seconds,
                        max_retries=max_retries,
                        allowed_tools_override=allowed_tools_override,
                    )
                except AppError as exc:
                    child_ms = int((time.perf_counter() - child_started) * 1000)
                    async with self._io_lock:
                        await self._persistence.fail_step(
                            step=child_step,
                            error_code=exc.code,
                            error_message=exc.message,
                            duration_ms=child_ms,
                        )
                    raise
                except Exception:
                    child_ms = int((time.perf_counter() - child_started) * 1000)
                    async with self._io_lock:
                        await self._persistence.fail_step(
                            step=child_step,
                            error_code="delegate_step_error",
                            error_message="Unexpected failure in delegated worker agent",
                            duration_ms=child_ms,
                        )
                    raise

                worker_output = worker_exec.output_message or ""
                child_ms = int((time.perf_counter() - child_started) * 1000)
                async with self._io_lock:
                    child_step.task_metadata_json = {
                        **(child_step.task_metadata_json or {}),
                        "attempts": worker_attempts,
                        "status": "succeeded",
                    }
                    await self._persistence.complete_step(
                        step=child_step,
                        execution=self._execution,
                        agent_execution_id=worker_exec.id,
                        output_json={
                            "response": worker_output,
                            "model_name": worker_exec.model_name,
                            "provider": worker_exec.provider,
                            "tool_call_count": len(getattr(worker_exec, "tool_calls", [])),
                            "attempts": worker_attempts,
                        },
                        duration_ms=child_ms,
                        advance_completed=False,
                    )

                delegated_transcript.append(
                    {
                        "task_id": task_id,
                        "worker_agent_id": str(target_worker_id),
                        "worker_name": worker_name,
                        "task": worker_task,
                        "output": worker_output,
                        "duration_ms": child_ms,
                    }
                )
                last_model_name = worker_exec.model_name
                last_provider = worker_exec.provider

            if not final_output:
                if delegated_transcript:
                    final_output = delegated_transcript[-1]["output"]
                else:
                    final_output = task_prompt
        except AppError as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            async with self._io_lock:
                await self._persistence.fail_step(
                    step=parent_step,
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
                            "role": "supervisor",
                            "error_code": exc.code,
                            "duration_ms": duration_ms,
                        },
                        commit=True,
                    )
            raise
        except Exception:
            duration_ms = int((time.perf_counter() - started) * 1000)
            async with self._io_lock:
                await self._persistence.fail_step(
                    step=parent_step,
                    error_code="supervisor_step_error",
                    error_message="Unexpected failure in supervisor node",
                    duration_ms=duration_ms,
                )
            raise

        duration_ms = int((time.perf_counter() - started) * 1000)
        async with self._io_lock:
            parent_step.task_metadata_json = {
                **(parent_step.task_metadata_json or {}),
                "delegations_completed": len(delegated_transcript),
                "delegations": [
                    {
                        "task_id": d["task_id"],
                        "worker_agent_id": d["worker_agent_id"],
                        "worker_name": d["worker_name"],
                        "duration_ms": d["duration_ms"],
                    }
                    for d in delegated_transcript
                ],
            }
            await self._persistence.complete_step(
                step=parent_step,
                execution=self._execution,
                agent_execution_id=last_supervisor_exec_id,
                output_json={
                    "response": final_output,
                    "model_name": last_model_name,
                    "provider": last_provider,
                    "delegations_completed": len(delegated_transcript),
                    "strategy": strategy,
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
                        "role": "supervisor",
                        "delegations_completed": len(delegated_transcript),
                        "duration_ms": duration_ms,
                    },
                    commit=True,
                )

        return {
            "node_outputs": {node.key: final_output},
            "completed_nodes": [node.key],
            "current_node_key": node.key,
            "last_output": final_output,
            "step_results": [
                {
                    "node_key": node.key,
                    "node_type": "supervisor",
                    "agent_id": str(node.agent_id),
                    "delegations_completed": len(delegated_transcript),
                    "output": final_output,
                    "duration_ms": duration_ms,
                }
            ],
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

        async with self._io_lock:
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

        resume_value = interrupt(
            {
                "approval_id": str(approval.id),
                "node_key": node.key,
                "display_name": display_name,
                "instructions": instructions,
                "context": context_text,
            }
        )

        await self._check_cancelled()

        decision = (
            resume_value.get("decision") if isinstance(resume_value, dict) else str(resume_value)
        )
        comment = resume_value.get("comment") if isinstance(resume_value, dict) else None

        if decision != "approved":
            async with self._io_lock:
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
        async with self._io_lock:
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

        return {
            "node_outputs": {node.key: approval_output},
            "completed_nodes": [node.key],
            "current_node_key": node.key,
            "last_output": state["last_output"],
            "step_results": [
                {
                    "node_key": node.key,
                    "node_type": "approval",
                    "approval_id": str(approval.id),
                    "decision": "approved",
                    "output": approval_output,
                    "duration_ms": duration_ms,
                }
            ],
        }
