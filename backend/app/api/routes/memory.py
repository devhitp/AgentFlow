"""Explicit persistent agent memory API routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, MemoryServiceDep
from app.memory.schemas import (
    MemoryCreate,
    MemoryListResponse,
    MemoryResponse,
    MemoryUpdate,
)
from app.models.agent_memory import MemoryType

router = APIRouter(prefix="/agents/{agent_id}/memories", tags=["memory"])

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100


@router.post(
    "",
    response_model=MemoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Explicitly store a persistent memory for an owned agent",
)
async def create_memory(
    agent_id: UUID,
    payload: MemoryCreate,
    current_user: CurrentUser,
    memory_service: MemoryServiceDep,
) -> MemoryResponse:
    memory = await memory_service.create_memory(
        owner_id=current_user.id,
        agent_id=agent_id,
        data=payload,
    )
    return MemoryResponse.model_validate(memory)


@router.get(
    "",
    response_model=MemoryListResponse,
    summary="List persistent memories for an owned agent",
)
async def list_memories(
    agent_id: UUID,
    current_user: CurrentUser,
    memory_service: MemoryServiceDep,
    memory_type: Annotated[MemoryType | None, Query()] = None,
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> MemoryListResponse:
    items, total = await memory_service.list_memories(
        owner_id=current_user.id,
        agent_id=agent_id,
        limit=limit,
        offset=offset,
        memory_type=memory_type,
        is_active=is_active,
    )
    return MemoryListResponse(
        items=[MemoryResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{memory_id}",
    response_model=MemoryResponse,
    summary="Retrieve a persistent memory belonging to an owned agent",
)
async def get_memory(
    agent_id: UUID,
    memory_id: UUID,
    current_user: CurrentUser,
    memory_service: MemoryServiceDep,
) -> MemoryResponse:
    memory = await memory_service.get_memory(
        owner_id=current_user.id,
        agent_id=agent_id,
        memory_id=memory_id,
    )
    return MemoryResponse.model_validate(memory)


@router.patch(
    "/{memory_id}",
    response_model=MemoryResponse,
    summary="Update or activate/deactivate a persistent memory",
)
async def update_memory(
    agent_id: UUID,
    memory_id: UUID,
    payload: MemoryUpdate,
    current_user: CurrentUser,
    memory_service: MemoryServiceDep,
) -> MemoryResponse:
    memory = await memory_service.update_memory(
        owner_id=current_user.id,
        agent_id=agent_id,
        memory_id=memory_id,
        data=payload,
    )
    return MemoryResponse.model_validate(memory)


@router.delete(
    "/{memory_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a persistent memory",
)
async def delete_memory(
    agent_id: UUID,
    memory_id: UUID,
    current_user: CurrentUser,
    memory_service: MemoryServiceDep,
) -> Response:
    await memory_service.delete_memory(
        owner_id=current_user.id,
        agent_id=agent_id,
        memory_id=memory_id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
