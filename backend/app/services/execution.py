"""Service layer for executing owned agents and persisting execution history."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.providers import SUPPORTED_PROVIDERS
from app.models.execution import AgentExecution
from app.providers.base import (
    ChatGenerationRequest,
    ModelProvider,
    ProviderError,
)
from app.services.agent import AgentService

_MAX_ERROR_MESSAGE_LENGTH = 500


def _execution_not_found_error() -> AppError:
    """Return a uniform 404 whether an execution is missing or owned by another user."""
    return AppError(
        "Execution not found",
        code="execution_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _truncate_error(message: str) -> str:
    return message.strip()[:_MAX_ERROR_MESSAGE_LENGTH]


class AgentExecutionService:
    """Coordinates agent execution lifecycle, provider calls, and owner-scoped history."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        providers: dict[str, ModelProvider],
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._providers = providers

    async def _mark_failed(
        self,
        execution: AgentExecution,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        execution.status = "failed"
        execution.error_code = error_code[:64]
        execution.error_message = _truncate_error(error_message)
        execution.completed_at = datetime.now(UTC)
        await self._session.commit()
        await self._session.refresh(execution)

    async def run_agent(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        message: str,
    ) -> AgentExecution:
        """Execute an active owned agent once and persist the full lifecycle record."""
        agent = await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        if not agent.is_active:
            raise AppError(
                "Inactive agents cannot be executed",
                code="agent_inactive",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if agent.provider not in SUPPORTED_PROVIDERS or agent.provider not in self._providers:
            raise AppError(
                f"Provider '{agent.provider}' is not supported",
                code="unsupported_provider",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        provider = self._providers[agent.provider]

        try:
            is_available = await provider.is_model_available(agent.model_name)
        except ProviderError as exc:
            raise AppError(
                exc.message,
                code=exc.code,
                status_code=exc.status_code,
            ) from exc

        if not is_available:
            raise AppError(
                f"Model '{agent.model_name}' is not installed locally. "
                "Pull the model in Ollama before running this agent.",
                code="model_not_available",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        execution = AgentExecution(
            agent_id=agent.id,
            owner_id=owner_id,
            input_message=message,
            model_name=agent.model_name,
            provider=agent.provider,
            status="pending",
        )
        self._session.add(execution)
        await self._session.commit()
        await self._session.refresh(execution)

        execution.status = "running"
        await self._session.commit()

        chat_request = ChatGenerationRequest(
            model=agent.model_name,
            system_prompt=agent.system_prompt,
            user_message=message,
            temperature=agent.temperature,
            max_tokens=agent.max_tokens,
        )

        try:
            result = await provider.generate_chat(chat_request)
        except ProviderError as exc:
            await self._mark_failed(
                execution,
                error_code=exc.code,
                error_message=exc.message,
            )
            raise AppError(
                exc.message,
                code=exc.code,
                status_code=exc.status_code,
            ) from exc
        except asyncio.CancelledError:
            await self._session.rollback()
            await asyncio.shield(
                self._mark_failed(
                    execution,
                    error_code="execution_cancelled",
                    error_message="Execution was cancelled before completion",
                )
            )
            raise
        except Exception as exc:
            await self._session.rollback()
            await self._mark_failed(
                execution,
                error_code="internal_execution_error",
                error_message="An unexpected error occurred during agent execution",
            )
            raise AppError(
                "An unexpected error occurred during agent execution",
                code="internal_execution_error",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        execution.output_message = result.response
        execution.model_name = result.model_name
        execution.prompt_tokens = result.prompt_tokens
        execution.completion_tokens = result.completion_tokens
        execution.total_duration_ms = result.total_duration_ms
        execution.status = "succeeded"
        execution.completed_at = datetime.now(UTC)

        await self._session.commit()
        await self._session.refresh(execution)
        return execution

    async def list_executions(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[AgentExecution], int]:
        """List paginated executions for an owned agent."""
        await self._agent_service.get_agent(owner_id=owner_id, agent_id=agent_id)

        count_stmt = (
            select(func.count())
            .select_from(AgentExecution)
            .where(
                AgentExecution.owner_id == owner_id,
                AgentExecution.agent_id == agent_id,
            )
        )
        total = int((await self._session.execute(count_stmt)).scalar_one())

        items_stmt = (
            select(AgentExecution)
            .where(
                AgentExecution.owner_id == owner_id,
                AgentExecution.agent_id == agent_id,
            )
            .order_by(AgentExecution.created_at.desc(), AgentExecution.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.execute(items_stmt)).scalars().all())
        return items, total

    async def get_execution(
        self,
        *,
        owner_id: UUID,
        execution_id: UUID,
    ) -> AgentExecution:
        """Retrieve a single execution owned by the authenticated user."""
        stmt = select(AgentExecution).where(
            AgentExecution.id == execution_id,
            AgentExecution.owner_id == owner_id,
        )
        execution = (await self._session.execute(stmt)).scalar_one_or_none()
        if execution is None:
            raise _execution_not_found_error()
        return execution
