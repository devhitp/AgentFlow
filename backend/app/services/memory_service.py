"""Service layer for explicit, owner- and agent-scoped persistent memory."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.embeddings.base import EmbeddingError, EmbeddingProvider
from app.memory.schemas import MemoryCreate, MemoryUpdate
from app.models.agent_memory import AgentMemory
from app.services.agent import AgentService


def _memory_not_found() -> AppError:
    return AppError(
        "Memory not found",
        code="memory_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class MemoryService:
    """Manages explicit user-approved persistent memories isolated per (owner, agent)."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._embedding_provider = embedding_provider

    async def _try_embed(self, text: str) -> tuple[list[float] | None, str | None, int | None]:
        """Optionally embed memory text without failing explicit CRUD if model is unavailable."""
        if self._embedding_provider is None:
            return None, None, None
        try:
            res = await self._embedding_provider.embed_query(text)
            return list(res.embeddings[0]), res.model, res.dimensions
        except EmbeddingError:
            return None, None, None

    async def create_memory(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        data: MemoryCreate,
    ) -> AgentMemory:
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)
        vector, model, dims = await self._try_embed(data.content)
        memory = AgentMemory(
            owner_id=owner_id,
            agent_id=agent_id,
            memory_type=data.memory_type,
            content=data.content,
            metadata_json=data.metadata_json,
            embedding=vector,
            embedding_model=model,
            embedding_dimensions=dims,
            is_active=data.is_active,
        )
        self._session.add(memory)
        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def list_memories(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        limit: int,
        offset: int,
        memory_type: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[AgentMemory], int]:
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        conditions = [
            AgentMemory.owner_id == owner_id,
            AgentMemory.agent_id == agent_id,
        ]
        if memory_type is not None:
            conditions.append(AgentMemory.memory_type == memory_type)
        if is_active is not None:
            conditions.append(AgentMemory.is_active.is_(is_active))

        total = int(
            (
                await self._session.execute(
                    select(func.count()).select_from(AgentMemory).where(*conditions)
                )
            ).scalar_one()
        )
        rows = list(
            (
                await self._session.execute(
                    select(AgentMemory)
                    .where(*conditions)
                    .order_by(desc(AgentMemory.updated_at), desc(AgentMemory.id))
                    .limit(limit)
                    .offset(offset)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def get_memory(self, *, owner_id: UUID, agent_id: UUID, memory_id: UUID) -> AgentMemory:
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)
        stmt = select(AgentMemory).where(
            AgentMemory.id == memory_id,
            AgentMemory.owner_id == owner_id,
            AgentMemory.agent_id == agent_id,
        )
        memory = (await self._session.execute(stmt)).scalar_one_or_none()
        if memory is None:
            raise _memory_not_found()
        return memory

    async def update_memory(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        memory_id: UUID,
        data: MemoryUpdate,
    ) -> AgentMemory:
        memory = await self.get_memory(owner_id=owner_id, agent_id=agent_id, memory_id=memory_id)
        updates = data.model_dump(exclude_unset=True)

        if "memory_type" in updates:
            if updates["memory_type"] is None:
                raise AppError(
                    "memory_type cannot be null", code="invalid_memory_update", status_code=422
                )
            memory.memory_type = updates["memory_type"]
        if "is_active" in updates:
            if updates["is_active"] is None:
                raise AppError(
                    "is_active cannot be null", code="invalid_memory_update", status_code=422
                )
            memory.is_active = updates["is_active"]
        if "metadata_json" in updates:
            memory.metadata_json = updates["metadata_json"]
        if "content" in updates:
            if updates["content"] is None:
                raise AppError(
                    "content cannot be null", code="invalid_memory_update", status_code=422
                )
            memory.content = updates["content"]
            vector, model, dims = await self._try_embed(updates["content"])
            memory.embedding = vector
            memory.embedding_model = model
            memory.embedding_dimensions = dims

        await self._session.commit()
        await self._session.refresh(memory)
        return memory

    async def delete_memory(self, *, owner_id: UUID, agent_id: UUID, memory_id: UUID) -> None:
        memory = await self.get_memory(owner_id=owner_id, agent_id=agent_id, memory_id=memory_id)
        await self._session.delete(memory)
        await self._session.commit()

    async def get_active_memories_for_execution(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        top_k: int = 5,
    ) -> list[AgentMemory]:
        """Return active memories strictly scoped to (owner_id, agent_id)."""
        stmt = (
            select(AgentMemory)
            .where(
                AgentMemory.owner_id == owner_id,
                AgentMemory.agent_id == agent_id,
                AgentMemory.is_active.is_(True),
            )
            .order_by(desc(AgentMemory.updated_at), desc(AgentMemory.id))
            .limit(top_k)
        )
        return list((await self._session.execute(stmt)).scalars().all())
