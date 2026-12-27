"""Service layer for executing owned agents with RAG, memory, and bounded tools."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.core.providers import SUPPORTED_PROVIDERS
from app.knowledge.ranking import format_knowledge_context
from app.knowledge.retrieval import KnowledgeRetrievalService
from app.memory.retrieval import format_memory_context
from app.models.execution import AgentExecution
from app.models.tool_call import AgentExecutionToolCall
from app.providers.base import (
    ChatGenerationRequest,
    ChatMessage,
    ModelProvider,
    ProviderError,
)
from app.services.agent import AgentService
from app.services.knowledge_service import KnowledgeService
from app.services.memory_service import MemoryService
from app.services.tools import ToolBindingService
from app.tools.executor import ToolExecutor
from app.tools.registry import ToolRegistry

_MAX_ERROR_MESSAGE_LENGTH = 500
_MAX_EXCERPT_LENGTH = 360


@dataclass(frozen=True, slots=True)
class ToolCallOutcome:
    """In-memory normalized record of a single tool invocation."""

    round_number: int
    sequence_number: int
    tool_name: str
    arguments_json: str
    status: str
    output_json: str | None
    error_code: str | None
    error_message: str | None
    duration_ms: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "round_number": self.round_number,
            "sequence_number": self.sequence_number,
            "tool_name": self.tool_name,
            "arguments_json": self.arguments_json,
            "status": self.status,
            "output_json": self.output_json,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True, slots=True)
class AgentLoopOutcome:
    """Outcome returned by the shared bounded agent loop (isolated or persisted)."""

    agent_id: UUID
    provider: str
    model_name: str
    status: str  # "succeeded" | "failed"
    output_message: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_duration_ms: int | None
    retrieval_metadata: dict[str, Any] | None
    tool_calls: tuple[ToolCallOutcome, ...]
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionLimits:
    """Server-enforced bounds for a single agent execution."""

    max_rounds: int = 5
    max_calls_per_execution: int = 10
    max_context_bytes: int = 32768
    max_input_bytes: int = 16384
    max_duration_seconds: int = 300
    knowledge_top_k: int = 5
    knowledge_similarity_threshold: float = 0.25
    knowledge_max_context_bytes: int = 12288
    memory_top_k: int = 5
    memory_max_context_bytes: int = 4096


def _execution_not_found_error() -> AppError:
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
    """Coordinates agent execution, optional RAG/memory injection, and bounded tools."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        agent_service: AgentService,
        providers: dict[str, ModelProvider],
        tool_binding_service: ToolBindingService,
        tool_registry: ToolRegistry,
        tool_executor: ToolExecutor,
        knowledge_service: KnowledgeService | None = None,
        retrieval_service: KnowledgeRetrievalService | None = None,
        memory_service: MemoryService | None = None,
        limits: ExecutionLimits | None = None,
    ) -> None:
        self._session = session
        self._agent_service = agent_service
        self._providers = providers
        self._tool_binding_service = tool_binding_service
        self._tool_registry = tool_registry
        self._tool_executor = tool_executor
        self._knowledge_service = knowledge_service
        self._retrieval_service = retrieval_service
        self._memory_service = memory_service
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

    async def _resolve_runnable_agent(
        self, *, owner_id: UUID, agent_id: UUID
    ) -> tuple[Any, ModelProvider]:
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
        return agent, provider

    async def run_agent(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        message: str,
        allowed_tools_override: set[str] | None = None,
    ) -> AgentExecution:
        """Execute an active owned agent with optional RAG, memory, and tool calling.

        If ``allowed_tools_override`` is supplied, effective tools are the intersection
        of the agent's bound tools and the override (narrowing only, never escalating).
        """
        agent, provider = await self._resolve_runnable_agent(owner_id=owner_id, agent_id=agent_id)
        if len(message.encode("utf-8")) > self._limits.max_input_bytes:
            raise AppError(
                "Input message exceeds the maximum allowed size.",
                code="input_too_large",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        (
            enabled_tool_names,
            enabled_tool_defs,
            memory_context_text,
            knowledge_context_text,
            retrieval_meta,
        ) = await self._prepare_agent_context(
            owner_id=owner_id,
            agent=agent,
            message=message,
            allowed_tools_override=allowed_tools_override,
        )

        execution = AgentExecution(
            agent_id=agent.id,
            owner_id=owner_id,
            input_message=message,
            model_name=agent.model_name,
            provider=agent.provider,
            status="pending",
            retrieval_metadata_json=retrieval_meta,
        )
        self._session.add(execution)
        await self._session.commit()
        await self._session.refresh(execution)

        execution.status = "running"
        await self._session.commit()

        try:
            await asyncio.wait_for(
                self._execute_bounded_loop(
                    owner_id=owner_id,
                    agent=agent,
                    provider=provider,
                    message=message,
                    enabled_tool_names=enabled_tool_names,
                    enabled_tool_defs=enabled_tool_defs,
                    memory_context_text=memory_context_text,
                    knowledge_context_text=knowledge_context_text,
                    retrieval_meta=retrieval_meta,
                    persist_execution=execution,
                ),
                timeout=self._limits.max_duration_seconds,
            )
        except asyncio.TimeoutError as exc:
            await self._mark_failed(
                execution,
                error_code="execution_timeout",
                error_message="Execution exceeded the maximum allowed duration.",
            )
            raise AppError(
                "Execution exceeded the maximum allowed duration.",
                code="execution_timeout",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            ) from exc
        return await self._reload_with_tool_calls(execution.id)

    async def run_agent_isolated(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        message: str,
    ) -> AgentLoopOutcome:
        """Execute an active owned agent WITHOUT creating any agent_executions rows.

        Used exclusively by the evaluation subsystem so benchmarks never pollute
        normal execution history, tool-call audit tables, or production metrics.
        """
        agent, provider = await self._resolve_runnable_agent(owner_id=owner_id, agent_id=agent_id)
        (
            enabled_tool_names,
            enabled_tool_defs,
            memory_context_text,
            knowledge_context_text,
            retrieval_meta,
        ) = await self._prepare_agent_context(owner_id=owner_id, agent=agent, message=message)

        try:
            return await asyncio.wait_for(
                self._execute_bounded_loop(
                    owner_id=owner_id,
                    agent=agent,
                    provider=provider,
                    message=message,
                    enabled_tool_names=enabled_tool_names,
                    enabled_tool_defs=enabled_tool_defs,
                    memory_context_text=memory_context_text,
                    knowledge_context_text=knowledge_context_text,
                    retrieval_meta=retrieval_meta,
                    persist_execution=None,
                ),
                timeout=self._limits.max_duration_seconds,
            )
        except asyncio.TimeoutError as exc:
            return AgentLoopOutcome(
                agent_id=agent.id,
                provider=agent.provider,
                model_name=agent.model_name,
                status="failed",
                output_message=None,
                prompt_tokens=None,
                completion_tokens=None,
                total_duration_ms=None,
                retrieval_metadata=retrieval_meta,
                tool_calls=tuple(),
                error_code="execution_timeout",
                error_message="Execution exceeded the maximum allowed duration.",
            )

    async def _prepare_agent_context(
        self,
        *,
        owner_id: UUID,
        agent: Any,
        message: str,
        allowed_tools_override: set[str] | None = None,
    ) -> tuple[set[str], tuple[Any, ...], str, str, dict[str, Any] | None]:
        enabled_tool_names = await self._tool_binding_service.get_enabled_tool_names(
            agent_id=agent.id
        )
        if allowed_tools_override is not None:
            enabled_tool_names = enabled_tool_names & allowed_tools_override
        enabled_tool_defs = tuple(self._tool_registry.get_definitions_for(enabled_tool_names))

        enabled_kb_ids: list[UUID] = []
        if self._knowledge_service is not None:
            enabled_kb_ids = await self._knowledge_service.get_enabled_kb_ids_for_agent(
                owner_id=owner_id,
                agent_id=agent.id,
            )

        knowledge_context_text = ""
        memory_context_text = ""
        retrieval_meta: dict[str, Any] | None = None

        if enabled_kb_ids:
            if self._retrieval_service is None:
                raise AppError(
                    "Knowledge retrieval service is not configured.",
                    code="retrieval_unavailable",
                    status_code=status.HTTP_501_NOT_IMPLEMENTED,
                )
            bundle = await self._retrieval_service.retrieve(
                owner_id=owner_id,
                knowledge_base_ids=enabled_kb_ids,
                query=message,
                top_k=self._limits.knowledge_top_k,
                similarity_threshold=self._limits.knowledge_similarity_threshold,
            )
            knowledge_context_text, included_chunks = format_knowledge_context(
                bundle.results,
                max_bytes=self._limits.knowledge_max_context_bytes,
            )
            retrieval_meta = {
                "knowledge_bases_searched": [str(kid) for kid in enabled_kb_ids],
                "retrieved_chunk_ids": [str(c.chunk_id) for c in included_chunks],
                "retrieved_document_ids": sorted({str(c.document_id) for c in included_chunks}),
                "embedding_model": bundle.embedding_model,
                "retrieval_duration_ms": bundle.duration_ms,
                "memory_count": 0,
                "memory_ids": [],
                "sources": [
                    {
                        "chunk_id": str(c.chunk_id),
                        "document_id": str(c.document_id),
                        "knowledge_base_id": str(c.knowledge_base_id),
                        "source_filename": c.source_filename,
                        "page_number": c.page_number,
                        "chunk_index": c.chunk_index,
                        "excerpt": c.text[:_MAX_EXCERPT_LENGTH],
                        "similarity_score": c.similarity_score,
                    }
                    for c in included_chunks
                ],
            }

        if self._memory_service is not None:
            memories = await self._memory_service.get_active_memories_for_execution(
                owner_id=owner_id,
                agent_id=agent.id,
                top_k=self._limits.memory_top_k,
            )
            memory_context_text, included_memories = format_memory_context(
                memories,
                max_bytes=self._limits.memory_max_context_bytes,
            )
            if included_memories:
                if retrieval_meta is None:
                    retrieval_meta = {
                        "knowledge_bases_searched": [],
                        "retrieved_chunk_ids": [],
                        "retrieved_document_ids": [],
                        "embedding_model": None,
                        "retrieval_duration_ms": None,
                        "memory_count": 0,
                        "memory_ids": [],
                        "sources": [],
                    }
                retrieval_meta["memory_count"] = len(included_memories)
                retrieval_meta["memory_ids"] = [str(m.id) for m in included_memories]

        return (
            enabled_tool_names,
            enabled_tool_defs,
            memory_context_text,
            knowledge_context_text,
            retrieval_meta,
        )

    async def _execute_bounded_loop(
        self,
        *,
        owner_id: UUID,
        agent: Any,
        provider: ModelProvider,
        message: str,
        enabled_tool_names: set[str],
        enabled_tool_defs: tuple[Any, ...],
        memory_context_text: str,
        knowledge_context_text: str,
        retrieval_meta: dict[str, Any] | None,
        persist_execution: AgentExecution | None,
    ) -> AgentLoopOutcome:
        # Keep system instructions, memory notes, untrusted knowledge, and user input distinct.
        messages: list[ChatMessage] = [
            ChatMessage(role="system", content=agent.system_prompt),
        ]
        if memory_context_text:
            messages.append(ChatMessage(role="system", content=memory_context_text))
        if knowledge_context_text:
            messages.append(ChatMessage(role="system", content=knowledge_context_text))
        messages.append(ChatMessage(role="user", content=message))

        total_prompt_tokens: int | None = None
        total_completion_tokens: int | None = None
        total_duration_ms: int | None = None
        final_model_name = agent.model_name
        total_tool_calls = 0
        sequence_number = 0
        recorded_tools: list[ToolCallOutcome] = []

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
                    if persist_execution is not None:
                        persist_execution.output_message = result.response
                        persist_execution.model_name = final_model_name
                        persist_execution.prompt_tokens = total_prompt_tokens
                        persist_execution.completion_tokens = total_completion_tokens
                        persist_execution.total_duration_ms = total_duration_ms
                        persist_execution.status = "succeeded"
                        persist_execution.completed_at = datetime.now(UTC)
                        await self._session.commit()
                    return AgentLoopOutcome(
                        agent_id=agent.id,
                        provider=agent.provider,
                        model_name=final_model_name,
                        status="succeeded",
                        output_message=result.response,
                        prompt_tokens=total_prompt_tokens,
                        completion_tokens=total_completion_tokens,
                        total_duration_ms=total_duration_ms,
                        retrieval_metadata=retrieval_meta,
                        tool_calls=tuple(recorded_tools),
                    )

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
                    recorded_tools.append(
                        ToolCallOutcome(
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
                    if persist_execution is not None:
                        self._session.add(
                            AgentExecutionToolCall(
                                execution_id=persist_execution.id,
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
            if persist_execution is not None:
                persist_execution.model_name = final_model_name
                persist_execution.prompt_tokens = total_prompt_tokens
                persist_execution.completion_tokens = total_completion_tokens
                persist_execution.total_duration_ms = total_duration_ms
                await self._mark_failed(
                    persist_execution,
                    error_code=exc.code,
                    error_message=exc.message,
                )
                raise
            return AgentLoopOutcome(
                agent_id=agent.id,
                provider=agent.provider,
                model_name=final_model_name,
                status="failed",
                output_message=None,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                total_duration_ms=total_duration_ms,
                retrieval_metadata=retrieval_meta,
                tool_calls=tuple(recorded_tools),
                error_code=exc.code,
                error_message=_truncate_error(exc.message),
            )
        except ProviderError as exc:
            if persist_execution is not None:
                await self._mark_failed(
                    persist_execution,
                    error_code=exc.code,
                    error_message=exc.message,
                )
                raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
            return AgentLoopOutcome(
                agent_id=agent.id,
                provider=agent.provider,
                model_name=final_model_name,
                status="failed",
                output_message=None,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                total_duration_ms=total_duration_ms,
                retrieval_metadata=retrieval_meta,
                tool_calls=tuple(recorded_tools),
                error_code=exc.code,
                error_message=_truncate_error(exc.message),
            )
        except asyncio.CancelledError:
            if persist_execution is not None:
                await self._session.rollback()
                await asyncio.shield(
                    self._mark_failed(
                        persist_execution,
                        error_code="execution_cancelled",
                        error_message="Execution was cancelled before completion",
                    )
                )
            raise
        except Exception as exc:
            if persist_execution is not None:
                await self._session.rollback()
                await self._mark_failed(
                    persist_execution,
                    error_code="internal_execution_error",
                    error_message="An unexpected error occurred during agent execution",
                )
                raise AppError(
                    "An unexpected error occurred during agent execution",
                    code="internal_execution_error",
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                ) from exc
            return AgentLoopOutcome(
                agent_id=agent.id,
                provider=agent.provider,
                model_name=final_model_name,
                status="failed",
                output_message=None,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                total_duration_ms=total_duration_ms,
                retrieval_metadata=retrieval_meta,
                tool_calls=tuple(recorded_tools),
                error_code="internal_execution_error",
                error_message="An unexpected error occurred during agent execution",
            )

    async def list_executions(
        self,
        *,
        owner_id: UUID,
        agent_id: UUID,
        limit: int,
        offset: int,
    ) -> tuple[list[AgentExecution], int]:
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
