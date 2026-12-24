"""Tool registry discovery and per-agent tool configuration routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, ToolBindingServiceDep, ToolRegistryDep
from app.schemas.tool import (
    AgentToolsResponse,
    AgentToolsUpdateRequest,
    ToolDefinitionResponse,
    ToolListResponse,
)

router = APIRouter(tags=["tools"])


@router.get(
    "/tools",
    response_model=ToolListResponse,
    status_code=status.HTTP_200_OK,
    summary="List registered tools",
)
async def list_tools(
    _current_user: CurrentUser,
    tool_registry: ToolRegistryDep,
) -> ToolListResponse:
    """Return metadata and strict input schemas for all registered tools."""
    return ToolListResponse(
        items=[
            ToolDefinitionResponse(
                name=defn.name,
                description=defn.description,
                input_schema=defn.input_schema,
                permission=defn.permission,
                timeout_seconds=defn.timeout_seconds,
            )
            for defn in tool_registry.list_definitions()
        ]
    )


@router.get(
    "/agents/{agent_id}/tools",
    response_model=AgentToolsResponse,
    status_code=status.HTTP_200_OK,
    summary="List tool bindings for an owned agent",
)
async def get_agent_tools(
    agent_id: UUID,
    current_user: CurrentUser,
    tool_binding_service: ToolBindingServiceDep,
) -> AgentToolsResponse:
    """Return all registered tools paired with their enabled state for this agent."""
    items = await tool_binding_service.list_agent_tools(
        owner_id=current_user.id,
        agent_id=agent_id,
    )
    return AgentToolsResponse(agent_id=str(agent_id), items=items)


@router.put(
    "/agents/{agent_id}/tools",
    response_model=AgentToolsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update enabled tool bindings for an owned agent",
)
async def update_agent_tools(
    agent_id: UUID,
    payload: AgentToolsUpdateRequest,
    current_user: CurrentUser,
    tool_binding_service: ToolBindingServiceDep,
) -> AgentToolsResponse:
    """Update explicit tool permissions for an owned agent."""
    items = await tool_binding_service.update_agent_tools(
        owner_id=current_user.id,
        agent_id=agent_id,
        updates=payload.bindings,
    )
    return AgentToolsResponse(agent_id=str(agent_id), items=items)
