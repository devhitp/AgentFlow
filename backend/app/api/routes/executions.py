"""Agent execution and execution-history API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, ExecutionServiceDep
from app.schemas.execution import (
    AgentRunRequest,
    AgentRunResponse,
    ExecutionListResponse,
    ExecutionResponse,
)

router = APIRouter(tags=["executions"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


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
    """Run an active owned agent against its configured local model provider."""
    execution = await execution_service.run_agent(
        owner_id=current_user.id,
        agent_id=agent_id,
        message=payload.message,
    )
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
        items=[ExecutionResponse.model_validate(item) for item in items],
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
    return ExecutionResponse.model_validate(execution)
