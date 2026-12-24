"""Agent management CRUD API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import AgentServiceDep, CurrentUser
from app.schemas.agent import (
    AgentCreate,
    AgentListResponse,
    AgentResponse,
    AgentUpdate,
)

router = APIRouter(prefix="/agents", tags=["agents"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


@router.post(
    "",
    response_model=AgentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new agent configuration",
)
async def create_agent(
    payload: AgentCreate,
    current_user: CurrentUser,
    agent_service: AgentServiceDep,
) -> AgentResponse:
    """Create a new AI agent owned by the authenticated user."""
    agent = await agent_service.create_agent(owner_id=current_user.id, data=payload)
    return AgentResponse.model_validate(agent)


@router.get(
    "",
    response_model=AgentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List the authenticated user's agents",
)
async def list_agents(
    current_user: CurrentUser,
    agent_service: AgentServiceDep,
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> AgentListResponse:
    """Return a paginated list of agents owned by the authenticated user."""
    agents, total = await agent_service.list_agents(
        owner_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return AgentListResponse(
        items=[AgentResponse.model_validate(agent) for agent in agents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{agent_id}",
    response_model=AgentResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve an owned agent by ID",
)
async def get_agent(
    agent_id: UUID,
    current_user: CurrentUser,
    agent_service: AgentServiceDep,
) -> AgentResponse:
    """Fetch a single agent owned by the authenticated user."""
    agent = await agent_service.get_agent(owner_id=current_user.id, agent_id=agent_id)
    return AgentResponse.model_validate(agent)


@router.patch(
    "/{agent_id}",
    response_model=AgentResponse,
    status_code=status.HTTP_200_OK,
    summary="Update an owned agent configuration",
)
async def update_agent(
    agent_id: UUID,
    payload: AgentUpdate,
    current_user: CurrentUser,
    agent_service: AgentServiceDep,
) -> AgentResponse:
    """Partially update an agent owned by the authenticated user."""
    agent = await agent_service.update_agent(
        owner_id=current_user.id,
        agent_id=agent_id,
        data=payload,
    )
    return AgentResponse.model_validate(agent)


@router.delete(
    "/{agent_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an owned agent",
)
async def delete_agent(
    agent_id: UUID,
    current_user: CurrentUser,
    agent_service: AgentServiceDep,
) -> Response:
    """Delete an agent owned by the authenticated user."""
    await agent_service.delete_agent(owner_id=current_user.id, agent_id=agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
