"""Service layer for executing owned agents with bounded tool orchestration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.providers import SUPPORTED_PROVIDERS
from app.models.execution import AgentExecution
from app.models.tool_call import AgentExecutionToolCall
from app.providers.base import (
    ChatGenerationRequest,
    ChatMessage,
    ModelProvider,
    ProviderError,
)
from app.services.agent import AgentService
from app.services.tools import ToolBindingService
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry

_MAX_ERROR_MESSAGE_LENGTH = 500


@dataclass(frozen=True, slots=True)
class ExecutionLimits:
    """Server-enforced bounds for a single agent tool-calling execution."""

    max_rounds: int = 5
    max_calls_per_execution: int = 10
    max_context_bytes: int = 32768


def _execution_not_found_error() -> AppError:
    """Return a uniform 404 whether an execution is missing or owned by another user."""
    return AppError(
        "Execution not found",
        code="execution_not_found",
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _truncate_error(message: str) -> str:
    return message.strip()[:_MAX_ERROR_MESSAGE_LENGTH]


def _estimate_message_bytes(messages: list[ChatMessage]) -> int:
    total = 0
    for msg in messages:
        total += len(msg.content.encode("utf-8"))
        for call in msg.tool_calls:
            total += len(call.name.encode("utf-8")) + len(str(call.arguments).encode("utf-8"))
    return total


class AgentExecutionService:
    """Coordinates agent execution, bounded tool calling, and owner-scoped history."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        providers: dict[str, ModelProvider],
        tool_binding_service: ToolBindingService,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        limits: ExecutionLimits | None = None,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._providers = providers
        self._tool_binding_service = tool_binding_service
        self._tool_registry = tool_registry
        self._tool_executor = tool_executor
        self._limits = limits or ExecutionLimits()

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

    async def _reload_with_tool_calls(self, execution_id: UUID) -> AgentExecution:
        stmt = (
            select(AgentExecution)
            .where(AgentExecution.id == execution_id)
            .options(selectinload(AgentExecution.tool_calls))
        )
        return (await self._session.execute(stmt)).scalar_one()

    async def run_agent(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        message: str,
    ) -> AgentExecution:
        """Execute an active owned agent with bounded tool-calling rounds."""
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
            raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc

        if not is_available:
            raise AppError(
                f"Model '{agent.model_name}' is not installed locally. "
                "Pull the model in Ollama before running this agent.",
                code="model_not_available",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        enabled_tool_names = await self._tool_binding_service.get_enabled_tool_names(
            agent_id=agent.id
        )
        enabled_tool_defs = tuple(self._tool_registry.get_definitions_for(enabled_tool_names))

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

        messages: list[ChatMessage] = [
            ChatMessage(role="system", content=agent.system_prompt),
            ChatMessage(role="user", content=message),
        ]
        total_prompt_tokens: int | None = None
        total_completion_tokens: int | None = None
        total_duration_ms: int | None = None
        final_model_name = agent.model_name
        total_tool_calls = 0
        sequence_number = 0

        try:
            for round_number in range(1, self._limits.max_rounds + 1):
                if _estimate_message_bytes(messages) > self._limits.max_context_bytes:
                    raise AppError(
                        "Conversation context exceeded the maximum allowed size.",
                        code="tool_context_limit_exceeded",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

                chat_request = ChatGenerationRequest(
                    model=agent.model_name,
                    system_prompt=agent.system_prompt,
                    user_message=message,
                    temperature=agent.temperature,
                    max_tokens=agent.max_tokens,
                    messages=tuple(messages),
                    tools=enabled_tool_defs,
                )
                result = await provider.generate_chat(chat_request)

                final_model_name = result.model_name
                if result.prompt_tokens is not None:
                    total_prompt_tokens = (total_prompt_tokens or 0) + result.prompt_tokens
                if result.completion_tokens is not None:
                    total_completion_tokens = (
                        total_completion_tokens or 0
                    ) + result.completion_tokens
                if result.total_duration_ms is not None:
                    total_duration_ms = (total_duration_ms or 0) + result.total_duration_ms

                if not result.tool_calls:
                    execution.output_message = result.response
                    execution.model_name = final_model_name
                    execution.prompt_tokens = total_prompt_tokens
                    execution.completion_tokens = total_completion_tokens
                    execution.total_duration_ms = total_duration_ms
                    execution.status = "succeeded"
                    execution.completed_at = datetime.now(UTC)
                    await self._session.commit()
                    return await self._reload_with_tool_calls(execution.id)

                # Guard against exceeding total tool calls across this execution.
                if total_tool_calls + len(result.tool_calls) > self._limits.max_calls_per_execution:
                    raise AppError(
                        f"Execution exceeded maximum allowed tool calls "
                        f"({self._limits.max_calls_per_execution}).",
                        code="tool_call_limit_exceeded",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )

                messages.append(
                    ChatMessage(
                        role="assistant",
                        content=result.response,
                        tool_calls=result.tool_calls,
                    )
                )

                for call in result.tool_calls:
                    sequence_number += 1
                    total_tool_calls += 1

                    tool_result = await self._tool_executor.execute(
                        call,
                        allowed_tools=enabled_tool_names,
                    )
                    self._session.add(
                        AgentExecutionToolCall(
                            execution_id=execution.id,
                            agent_id=agent.id,
                            owner_id=owner_id,
                            round_number=round_number,
                            sequence_number=sequence_number,
                            tool_name=tool_result.tool_name,
                            arguments_json=tool_result.arguments_json,
                            status=tool_result.status,
                            output_json=tool_result.output_json,
                            error_code=tool_result.error_code,
                            error_message=tool_result.error_message,
                            duration_ms=tool_result.duration_ms,
                        )
                    )
                    await self._session.commit()

                    messages.append(
                        ChatMessage(
                            role="tool",
                            content=tool_result.model_content,
                            tool_name=tool_result.tool_name,
                        )
                    )

            raise AppError(
                f"Execution exceeded maximum allowed tool-call rounds ({self._limits.max_rounds}).",
                code="tool_round_limit_exceeded",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        except AppError as exc:
            execution.model_name = final_model_name
            execution.prompt_tokens = total_prompt_tokens
            execution.completion_tokens = total_completion_tokens
            execution.total_duration_ms = total_duration_ms
            await self._mark_failed(
                execution,
                error_code=exc.code,
                error_message=exc.message,
            )
            raise
        except ProviderError as exc:
            await self._mark_failed(
                execution,
                error_code=exc.code,
                error_message=exc.message,
            )
            raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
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

    async def list_executions(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[AgentExecution], int]:
        """List paginated executions for an owned agent with tool calls eagerly loaded."""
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
            .options(selectinload(AgentExecution.tool_calls))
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
        stmt = (
            select(AgentExecution)
            .where(
                AgentExecution.id == execution_id,
                AgentExecution.owner_id == owner_id,
            )
            .options(selectinload(AgentExecution.tool_calls))
        )
        execution = (await self._session.execute(stmt)).scalar_one_or_none()
        if execution is None:
            raise _execution_not_found_error()
        return execution
