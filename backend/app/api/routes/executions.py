"""Agent execution and execution-history API routes."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, ExecutionServiceDep
from app.models.execution import AgentExecution
from app.models.tool_call import AgentExecutionToolCall
from app.schemas.execution import (
    AgentRunRequest,
    AgentRunResponse,
    ExecutionListResponse,
    ExecutionResponse,
    RetrievalMetadataResponse,
    ToolCallResponse,
)

router = APIRouter(tags=["executions"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


def _decode_json_field(raw: str | None) -> dict[str, Any] | list[Any] | str | None:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _serialize_tool_calls(
    records: list[AgentExecutionToolCall],
) -> tuple[list[ToolCallResponse], int]:
    serialized: list[ToolCallResponse] = []
    total_duration = 0
    for record in records:
        if record.duration_ms is not None:
            total_duration += record.duration_ms
        serialized.append(
            ToolCallResponse(
                id=record.id,
                round_number=record.round_number,
                sequence_number=record.sequence_number,
                tool_name=record.tool_name,
                arguments=_decode_json_field(record.arguments_json),
                status=record.status,
                output=_decode_json_field(record.output_json),
                error_code=record.error_code,
                error_message=record.error_message,
                duration_ms=record.duration_ms,
                created_at=record.created_at,
            )
        )
    return serialized, total_duration


def _serialize_retrieval(
    raw: dict[str, object] | None,
) -> RetrievalMetadataResponse | None:
    if not raw:
        return None
    return RetrievalMetadataResponse.model_validate(raw)


def _serialize_execution(execution: AgentExecution) -> ExecutionResponse:
    tool_calls, total_tool_duration = _serialize_tool_calls(execution.tool_calls)
    return ExecutionResponse(
        id=execution.id,
        agent_id=execution.agent_id,
        owner_id=execution.owner_id,
        input_message=execution.input_message,
        output_message=execution.output_message,
        model_name=execution.model_name,
        provider=execution.provider,
        status=execution.status,
        error_code=execution.error_code,
        error_message=execution.error_message,
        prompt_tokens=execution.prompt_tokens,
        completion_tokens=execution.completion_tokens,
        total_duration_ms=execution.total_duration_ms,
        tool_calls=tool_calls,
        tool_call_count=len(tool_calls),
        total_tool_duration_ms=total_tool_duration,
        retrieval=_serialize_retrieval(execution.retrieval_metadata_json),
        created_at=execution.created_at,
        completed_at=execution.completed_at,
    )


@router.post(
    "/agents/{agent_id}/run",
    response_model=AgentRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute an owned agent with a message",
)
async def run_agent(
    agent_id: UUID,
    payload: AgentRunRequest,
    current_user: CurrentUser,
    execution_service: ExecutionServiceDep,
) -> AgentRunResponse:
    """Run an active owned agent with optional bounded tool-calling orchestration."""
    execution = await execution_service.run_agent(
        owner_id=current_user.id,
        agent_id=agent_id,
        message=payload.message,
    )
    tool_calls, total_tool_duration = _serialize_tool_calls(execution.tool_calls)
    return AgentRunResponse(
        execution_id=execution.id,
        agent_id=execution.agent_id,
        status=execution.status,
        response=execution.output_message,
        model_name=execution.model_name,
        provider=execution.provider,
        prompt_tokens=execution.prompt_tokens,
        completion_tokens=execution.completion_tokens,
        total_duration_ms=execution.total_duration_ms,
        tool_calls=tool_calls,
        tool_call_count=len(tool_calls),
        total_tool_duration_ms=total_tool_duration,
        retrieval=_serialize_retrieval(execution.retrieval_metadata_json),
        created_at=execution.created_at,
        completed_at=execution.completed_at,
    )


@router.get(
    "/agents/{agent_id}/executions",
    response_model=ExecutionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List execution history for an owned agent",
)
async def list_agent_executions(
    agent_id: UUID,
    current_user: CurrentUser,
    execution_service: ExecutionServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> ExecutionListResponse:
    """Return paginated execution history scoped to the authenticated owner."""
    items, total = await execution_service.list_executions(
        owner_id=current_user.id,
        agent_id=agent_id,
        limit=limit,
        offset=offset,
    )
    return ExecutionListResponse(
        items=[_serialize_execution(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/executions/{execution_id}",
    response_model=ExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single execution owned by the authenticated user",
)
async def get_execution(
    execution_id: UUID,
    current_user: CurrentUser,
    execution_service: ExecutionServiceDep,
) -> ExecutionResponse:
    """Fetch execution details belonging strictly to the authenticated user."""
    execution = await execution_service.get_execution(
        owner_id=current_user.id,
        execution_id=execution_id,
    )
    return _serialize_execution(execution)
