"""Service layer for user-scoped agent configuration management."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.agent import Agent
from app.schemas.agent import AgentCreate, AgentUpdate

_NON_NULLABLE_UPDATE_FIELDS = frozenset(
    {"name", "system_prompt", "provider", "model_name", "temperature", "max_tokens", "is_active"}
)


def _agent_not_found_error() -> AppError:
    """Return a uniform 404 whether an agent is missing or owned by another user."""
    return AppError(
        "Agent not found",
        code="agent_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


class AgentService:
    """Encapsulates strictly owner-scoped CRUD operations for Agent records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_agent(self, *, owner_id: UUID, data: AgentCreate) -> Agent:
        """Create and persist a new agent owned by the authenticated user."""
        agent = Agent(
            owner_id=owner_id,
            name=data.name,
            description=data.description,
            system_prompt=data.system_prompt,
            provider=data.provider,
            model_name=data.model_name,
            temperature=data.temperature,
            max_tokens=data.max_tokens,
            is_active=data.is_active,
        )
        self._session.add(agent)
        await self._session.commit()
        await self._session.refresh(agent)
        return agent

    async def get_agent(self, *, owner_id: UUID, agent_id: UUID) -> Agent:
        """Retrieve an agent by ID only if it belongs to the authenticated user."""
        stmt = select(Agent).where(Agent.id == agent_id, Agent.owner_id == owner_id)
        result = await self._session.execute(stmt)
        agent = result.scalar_one_or_none()
        if agent is None:
            raise _agent_not_found_error()
        return agent

    async def list_agents(
        self,
        *,
        owner_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[Agent], int]:
        """List agents belonging to the authenticated user with pagination."""
        count_stmt = select(func.count()).select_from(Agent).where(Agent.owner_id == owner_id)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        items_stmt = (
            select(Agent)
            .where(Agent.owner_id == owner_id)
            .order_by(Agent.created_at.desc(), Agent.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return items, total

    async def update_agent(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        data: AgentUpdate,
    ) -> Agent:
        """Partially update an agent owned by the authenticated user."""
        agent = await self.get_agent(owner_id=owner_id, agent_id=agent_id)
        updates = data.model_dump(exclude_unset=True)

        null_non_nullable = sorted(
            field
            for field, value in updates.items()
            if value is None and field in _NON_NULLABLE_UPDATE_FIELDS
        )
        if null_non_nullable:
            fields_list = ", ".join(null_non_nullable)
            raise AppError(
                f"Fields cannot be null: {fields_list}",
                code="invalid_agent_update",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        for field, value in updates.items():
            setattr(agent, field, value)

        await self._session.commit()
        await self._session.refresh(agent)
        return agent

    async def delete_agent(self, *, owner_id: UUID, agent_id: UUID) -> None:
        """Delete an agent owned by the authenticated user."""
        agent = await self.get_agent(owner_id=owner_id, agent_id=agent_id)
        await self._session.delete(agent)
        await self._session.commit()
