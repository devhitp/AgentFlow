"""Service layer for managing owner-scoped agent tool bindings."""

from __future__ import annotations

from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models.tool_binding import AgentToolBinding
from app.schemas.tool import AgentToolBindingItem, ToolBindingUpdate
from app.services.agent import AgentService
from app.tools.registry import ToolRegistry


class ToolBindingService:
    """Enforces ownership and registry validation for per-agent tool permissions."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        registry: ToolRegistry,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._registry = registry

    async def get_enabled_tool_names(self, *, agent_id: UUID) -> frozenset[str]:
        """Return registered tool names explicitly enabled for the given agent."""
        stmt = select(AgentToolBinding.tool_name).where(
            AgentToolBinding.agent_id == agent_id,
            AgentToolBinding.enabled.is_(True),
        )
        names = (await self._session.execute(stmt)).scalars().all()
        return frozenset(name for name in names if self._registry.has(name))

    async def list_agent_tools(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
    ) -> list[AgentToolBindingItem]:
        """Return every registered tool paired with its binding state for an owned agent."""
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        stmt = select(AgentToolBinding).where(AgentToolBinding.agent_id == agent_id)
        bindings = {
            row.tool_name: row for row in (await self._session.execute(stmt)).scalars().all()
        }

        items: list[AgentToolBindingItem] = []
        for definition in self._registry.list_definitions():
            binding = bindings.get(definition.name)
            items.append(
                AgentToolBindingItem(
                    name=definition.name,
                    description=definition.description,
                    input_schema=definition.input_schema,
                    permission=definition.permission,
                    timeout_seconds=definition.timeout_seconds,
                    enabled=binding.enabled if binding is not None else False,
                    updated_at=binding.updated_at if binding is not None else None,
                )
            )
        return items

    async def update_agent_tools(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        updates: list[ToolBindingUpdate],
    ) -> list[AgentToolBindingItem]:
        """Validate and upsert tool bindings for an owned agent."""
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        seen: set[str] = set()
        for entry in updates:
            if not self._registry.has(entry.tool_name):
                raise AppError(
                    f"Tool '{entry.tool_name}' is not registered",
                    code="unknown_tool",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if entry.tool_name in seen:
                raise AppError(
                    f"Duplicate tool binding for '{entry.tool_name}'",
                    code="duplicate_tool_binding",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            seen.add(entry.tool_name)

        stmt = select(AgentToolBinding).where(AgentToolBinding.agent_id == agent_id)
        existing = {
            row.tool_name: row for row in (await self._session.execute(stmt)).scalars().all()
        }

        for entry in updates:
            row = existing.get(entry.tool_name)
            if row is not None:
                row.enabled = entry.enabled
            else:
                self._session.add(
                    AgentToolBinding(
                        agent_id=agent_id,
                        tool_name=entry.tool_name,
                        enabled=entry.enabled,
                    )
                )

        await self._session.commit()
        return await self.list_agent_tools(owner_id=owner_id, agent_id=agent_id)
