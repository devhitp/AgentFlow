"""Concrete Ollama implementation of the ModelProvider interface."""

from __future__ import annotations

import json
from typing import Any

from app.providers.base import (
    ChatGenerationRequest,
    ChatGenerationResult,
    ChatMessage,
    InstalledModel,
    ProviderError,
    ProviderModelNotFoundError,
    ProviderResponseError,
    ProviderStatus,
)
from app.providers.ollama.client import OllamaClient
from app.providers.ollama.schemas import (
    OllamaChatMessage,
    OllamaChatOptions,
    OllamaChatRequest,
    OllamaTool,
    OllamaToolCall,
    OllamaToolCallFunction,
    OllamaToolFunction,
)
from app.tools.schemas import ToolCallRequest


def _split_model_name_and_tag(raw_name: str) -> tuple[str, str | None]:
    """Extract normalized model name and tag (if present)."""
    cleaned = raw_name.strip()
    if ":" in cleaned:
        _, tag = cleaned.rsplit(":", 1)
        return cleaned, tag or None
    return cleaned, None


def _matches_installed_model(requested: str, installed_name: str) -> bool:
    """Match exact name or implicit `:latest` tag for Ollama models."""
    req = requested.strip().lower()
    inst = installed_name.strip().lower()
    if req == inst:
        return True
    return ":" not in req and inst == f"{req}:latest"


def _serialize_message(message: ChatMessage) -> OllamaChatMessage:
    """Convert a normalized ChatMessage into Ollama's native message schema."""
    ollama_tool_calls: list[OllamaToolCall] | None = None
    if message.tool_calls:
        ollama_tool_calls = [
            OllamaToolCall(
                id=call.call_id,
                function=OllamaToolCallFunction(name=call.name, arguments=call.arguments),
            )
            for call in message.tool_calls
        ]
    return OllamaChatMessage(
        role=message.role,
        content=message.content,
        tool_calls=ollama_tool_calls,
        tool_name=message.tool_name,
    )


def _parse_tool_calls(raw_calls: list[OllamaToolCall] | None) -> tuple[ToolCallRequest, ...]:
    """Strictly parse Ollama tool calls into normalized ToolCallRequest objects."""
    if not raw_calls:
        return ()

    parsed: list[ToolCallRequest] = []
    for entry in raw_calls:
        name = entry.function.name.strip()
        if not name:
            raise ProviderResponseError("Ollama returned a tool call with an empty name")

        raw_args: Any = entry.function.arguments
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = raw_args
        elif isinstance(raw_args, str):
            try:
                decoded = json.loads(raw_args)
            except ValueError as exc:
                raise ProviderResponseError(
                    "Ollama returned a tool call with malformed JSON arguments"
                ) from exc
            if not isinstance(decoded, dict):
                raise ProviderResponseError(
                    "Ollama returned a tool call whose arguments are not a JSON object"
                )
            arguments = decoded
        else:
            raise ProviderResponseError(
                "Ollama returned a tool call with unsupported argument encoding"
            )

        parsed.append(ToolCallRequest(name=name, arguments=arguments, call_id=entry.id))

    return tuple(parsed)


class OllamaProvider:
    """ModelProvider implementation backed by a local Ollama instance."""

    provider_id = "ollama"

    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    async def check_health(self) -> ProviderStatus:
        try:
            version_info = await self._client.get_version()
            return ProviderStatus(
                provider=self.provider_id,
                status="connected",
                version=version_info.version,
            )
        except ProviderError:
            return ProviderStatus(
                provider=self.provider_id,
                status="disconnected",
                version=None,
            )

    async def list_models(self) -> list[InstalledModel]:
        tags = await self._client.list_tags()
        models: list[InstalledModel] = []
        for entry in tags.models:
            name, tag = _split_model_name_and_tag(entry.name or entry.model or "")
            if not name:
                continue
            models.append(
                InstalledModel(
                    name=name,
                    tag=tag,
                    size_bytes=entry.size,
                    modified_at=entry.modified_at,
                )
            )
        return models

    async def is_model_available(self, model_name: str) -> bool:
        models = await self.list_models()
        return any(_matches_installed_model(model_name, model.name) for model in models)

    async def generate_chat(self, request: ChatGenerationRequest) -> ChatGenerationResult:
        if not request.model.strip():
            raise ProviderModelNotFoundError("Model name cannot be empty")

        ollama_tools: list[OllamaTool] | None = None
        if request.tools:
            ollama_tools = [
                OllamaTool(
                    function=OllamaToolFunction(
                        name=tool.name,
                        description=tool.description,
                        parameters=tool.input_schema,
                    )
                )
                for tool in request.tools
            ]

        payload = OllamaChatRequest(
            model=request.model.strip(),
            messages=[_serialize_message(msg) for msg in request.resolved_messages()],
            stream=False,
            options=OllamaChatOptions(
                temperature=request.temperature,
                num_predict=request.max_tokens,
            ),
            tools=ollama_tools,
            format=request.response_format,
        )
        result = await self._client.chat(payload)
        tool_calls = _parse_tool_calls(result.message.tool_calls)

        total_duration_ms: int | None = None
        if result.total_duration is not None and result.total_duration >= 0:
            total_duration_ms = result.total_duration // 1_000_000

        return ChatGenerationResult(
            response=result.message.content,
            model_name=result.model or request.model,
            prompt_tokens=result.prompt_eval_count,
            completion_tokens=result.eval_count,
            total_duration_ms=total_duration_ms,
            tool_calls=tool_calls,
        )

    async def close(self) -> None:
        await self._client.close()
